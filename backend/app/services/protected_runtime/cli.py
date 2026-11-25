"""Opt-in single-turn CLI chat. Protected document runs are never routed here."""

import asyncio
import json
import os
import shutil
import signal
import tempfile
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager, suppress
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException, ExternalServiceError
from app.db.session import get_db_context
from app.services.protected_runtime.doctor import _cli, cli_environment
from app.services.protected_runtime.engines import protected_projection
from app.services.protected_runtime.models import CliTurn
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import RestoredStream


class CliRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    engine: Literal["codex", "claude"]
    text: str = Field(min_length=1, max_length=12000)
    allow_external: Literal[True]
    protected: Literal[False]


_LIMIT = 512 * 1024


@asynccontextmanager
async def _child(
    binary: str, args: list[str], cwd: str, *, isolated_env: dict[str, str] | None = None
) -> AsyncGenerator[asyncio.subprocess.Process]:
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        cwd=cwd,
        env=cli_environment() if isolated_env is None else isolated_env,
        limit=_LIMIT,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=os.name == "posix",
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                if os.name == "posix" and os.getpgid(proc.pid) == proc.pid:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except PermissionError:
                        if proc.returncode is None:
                            proc.kill()
                else:
                    proc.kill()
        # Consume residual pipes so a full pipe cannot hang wait() during disconnect.
        with suppress(TimeoutError, BrokenPipeError, ConnectionResetError):
            await asyncio.wait_for(proc.communicate(), timeout=2)


async def _send(proc: asyncio.subprocess.Process, frame: dict[str, Any]) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(frame, ensure_ascii=False).encode() + b"\n")
    await proc.stdin.drain()


async def _read(proc: asyncio.subprocess.Process) -> dict[str, Any]:
    assert proc.stdout is not None
    line = await proc.stdout.readline()
    if not line or len(line) > _LIMIT:
        raise ExternalServiceError()
    obj = json.loads(line)
    if not isinstance(obj, dict):
        raise ExternalServiceError()
    return obj


async def _rpc(
    proc: asyncio.subprocess.Process, number: int, method: str, params: dict[str, Any]
) -> dict[str, Any]:
    await _send(proc, {"id": number, "method": method, "params": params})
    for _ in range(128):
        frame = await _read(proc)
        if "method" in frame and "id" in frame:
            raise ExternalServiceError()
        if frame.get("id") == number:
            if not isinstance(frame.get("result"), dict):
                raise ExternalServiceError()
            return frame["result"]
    raise ExternalServiceError()


async def _codex(binary: str, cwd: str, text: str) -> AsyncGenerator[str]:
    opts = [
        "app-server",
        "--listen",
        "stdio://",
        "-c",
        'web_search="disabled"',
        "-c",
        "mcp_servers={}",
    ]
    for name in (
        "shell_tool",
        "apps",
        "hooks",
        "plugins",
        "computer_use",
        "in_app_browser",
        "multi_agent",
        "multi_agent_v2",
    ):
        opts.extend(["--disable", name])
    async with _child(binary, opts, cwd) as proc:
        await _rpc(proc, 1, "initialize", {"clientInfo": {"name": "pooka", "version": "1"}})
        await _send(proc, {"method": "initialized"})
        session = await _rpc(
            proc,
            2,
            "thread/start",
            {
                "cwd": cwd,
                "ephemeral": True,
                "sandbox": "read-only",
                "approvalPolicy": "on-request",
                "developerInstructions": "Answer this text only. Do not use any tools, files or actions.",
            },
        )
        thread = session["thread"]["id"]
        turn = (
            await _rpc(
                proc,
                3,
                "turn/start",
                {
                    "threadId": thread,
                    "input": [{"type": "text", "text": text}],
                    "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
                },
            )
        )["turn"]["id"]
        for _ in range(8192):
            frame = await _read(proc)
            if "method" in frame and "id" in frame:
                raise ExternalServiceError(
                    message="이 채팅은 도구와 권한 요청을 지원하지 않습니다."
                )
            method = frame.get("method")
            params = frame.get("params", {})
            if params.get("threadId") != thread:
                continue
            if method == "item/agentMessage/delta" and params.get("turnId") == turn:
                yield params["delta"]
            if method == "turn/completed" and params["turn"]["id"] == turn:
                if params["turn"]["status"] != "completed":
                    raise ExternalServiceError()
                return
        raise ExternalServiceError()


async def _claude(binary: str, cwd: str, text: str) -> AsyncGenerator[str]:
    opts = [
        "--print",
        "--verbose",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--tools",
        "",
        "--permission-mode",
        "dontAsk",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--no-chrome",
        "--disable-slash-commands",
        "--setting-sources",
        "",
        "--no-session-persistence",
    ]
    async with _child(binary, opts, cwd) as proc:
        assert proc.stdin is not None
        proc.stdin.write(text.encode())
        await proc.stdin.drain()
        proc.stdin.close()
        emitted = False
        for _ in range(8192):
            frame = await _read(proc)
            if frame.get("type") == "stream_event":
                event = frame.get("event", {})
                delta = event.get("delta", {})
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    emitted = True
                    yield delta["text"]
            if frame.get("type") == "result":
                if frame.get("is_error") or frame.get("subtype") != "success":
                    raise ExternalServiceError()
                if not emitted:
                    yield frame["result"]
                return
        raise ExternalServiceError()


async def cli_history(db: AsyncSession, room: UUID) -> dict[str, list[dict[str, str]]]:
    rows = list(
        await db.scalars(
            select(CliTurn)
            .where(CliTurn.conversation_id == room)
            .order_by(CliTurn.id.desc())
            .limit(100)
        )
    )
    messages = []
    for row in reversed(rows):
        messages.extend(
            [{"role": "user", "content": row.prompt}, {"role": "assistant", "content": row.answer}]
        )
    return {"messages": messages}


async def check_cli(request: CliRequest) -> str:
    state = await _cli(request.engine)
    path = shutil.which(request.engine)
    if not path or not state.available:
        raise ExternalServiceError(message="CLI 설치·프로토콜 및 계정 로그인을 확인하세요.")
    return str(Path(path).resolve())


async def stream_cli(
    room: UUID, request: CliRequest, binary: str, terms: dict[str, str], aliases: dict[str, str]
) -> AsyncGenerator[bytes]:
    def event(kind: str, text: str = "") -> bytes:
        return (json.dumps({"type": kind, "text": text}, ensure_ascii=False) + "\n").encode()

    try:
        async with protected_projection(
            lambda vault: vault.mask(request.text, entities=ner_spans(request.text)), terms, aliases
        ) as (vault, prompt):
            stream = RestoredStream(vault)
            with tempfile.TemporaryDirectory(prefix="pooka-turn-") as cwd:
                runner = _codex if request.engine == "codex" else _claude
                chunks = []
                total = 0
                yield event("start")
                async with asyncio.timeout(120), aclosing(runner(binary, cwd, prompt)) as output:
                    async for chunk in output:
                        if not isinstance(chunk, str):
                            raise ExternalServiceError()
                        total += len(chunk)
                        if total > _LIMIT:
                            raise ExternalServiceError()
                        part = stream.feed(chunk)
                        if part:
                            chunks.append(part)
                            yield event("text", part)
                    tail = stream.finish()
                    if tail:
                        chunks.append(tail)
                        yield event("text", tail)
                if not chunks:
                    raise ExternalServiceError()
                async with get_db_context() as db:
                    db.add(
                        CliTurn(
                            conversation_id=room,
                            engine=request.engine,
                            prompt=request.text,
                            answer="".join(chunks),
                        )
                    )
                yield event("done")
    except (AppException, OSError, TimeoutError, ValueError, KeyError, TypeError):
        yield event("error", "실행이 중단됐습니다. 설치·로그인 상태를 확인하고 다시 요청하세요.")
