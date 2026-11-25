"""Opt-in single-turn CLI chat. Protected document runs are never routed here."""

import asyncio
import json
import os
import signal
import tempfile
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException, ExternalServiceError
from app.db.models.conversation import Conversation
from app.db.session import get_db_context
from app.services.protected_runtime.chat_models import CLI_MODELS
from app.services.protected_runtime.engines import protected_projection
from app.services.protected_runtime.models import CliTurn
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import DocumentVault, RestoredStream

Effort = Literal["low", "medium", "high"]


class CliRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    engine: Literal["codex", "claude"]
    effort: Effort = "medium"
    text: str = Field(min_length=1, max_length=12000)
    include_recent: bool = False
    allow_external: Literal[True]
    protected: Literal[False]


_LIMIT = 512 * 1024


def cli_environment() -> dict[str, str]:
    # Existing CLI account credentials are managed by the CLI. Do not inherit
    # the application's provider keys, database settings or desktop session token.
    allowed = (
        "HOME",
        "USERPROFILE",
        "PATH",
        "SystemRoot",
        "SYSTEMROOT",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
    )
    return {key: os.environ[key] for key in allowed if key in os.environ}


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


@asynccontextmanager
async def codex_session(
    binary: str, cwd: str
) -> AsyncGenerator[tuple[asyncio.subprocess.Process, set[str]]]:
    """Open the signed-in app server and check its flagship model and supported efforts."""
    opts = [
        "app-server",
        "--listen",
        "stdio://",
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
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
        account = await _rpc(proc, 2, "account/read", {"refreshToken": False})
        if (account.get("account") or {}).get("type") != "chatgpt":
            raise ExternalServiceError(message="codex login으로 ChatGPT 계정에 로그인하세요.")
        params: dict[str, Any] = {"modelProvider": "openai", "includeHidden": False, "limit": 100}
        for page in range(16):
            catalog = await _rpc(proc, 10 + page, "model/list", params)
            for row in catalog["data"]:
                if row.get("model") == CLI_MODELS["codex"] and not row.get("hidden", False):
                    yield (
                        proc,
                        {item["reasoningEffort"] for item in row["supportedReasoningEfforts"]},
                    )
                    return
            if not catalog.get("nextCursor"):
                break
            params["cursor"] = catalog["nextCursor"]
        raise ExternalServiceError(
            message="Codex와 계정 모델 목록을 갱신해 GPT-6.2 Astra 접근을 확인하세요."
        )


async def _codex(binary: str, cwd: str, text: str, effort: Effort) -> AsyncGenerator[str]:
    async with codex_session(binary, cwd) as (proc, efforts):
        if effort not in efforts:
            raise ExternalServiceError(
                message="선택한 노력 수준을 이 Codex 모델에서 지원하지 않습니다."
            )
        session = await _rpc(
            proc,
            30,
            "thread/start",
            {
                "cwd": cwd,
                "model": CLI_MODELS["codex"],
                "modelProvider": "openai",
                "ephemeral": True,
                "sandbox": "read-only",
                "approvalPolicy": "on-request",
                "developerInstructions": "Answer this text only. Do not use any tools, files or actions.",
            },
        )
        if session.get("model") != CLI_MODELS["codex"] or session.get("modelProvider") != "openai":
            raise ExternalServiceError(message="Codex가 선택한 모델을 확인할 수 없습니다.")
        thread = session["thread"]["id"]
        turn = (
            await _rpc(
                proc,
                31,
                "turn/start",
                {
                    "threadId": thread,
                    "model": CLI_MODELS["codex"],
                    "effort": effort,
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
            if method == "model/rerouted" and params.get("turnId") == turn:
                raise ExternalServiceError(
                    message="Codex가 다른 모델로 전환해 실행을 중단했습니다."
                )
            if method == "item/agentMessage/delta" and params.get("turnId") == turn:
                yield params["delta"]
            if method == "turn/completed" and params["turn"]["id"] == turn:
                if params["turn"]["status"] != "completed":
                    raise ExternalServiceError()
                return
        raise ExternalServiceError()


async def _claude(binary: str, cwd: str, text: str, effort: Effort) -> AsyncGenerator[str]:
    opts = [
        "--print",
        "--model",
        CLI_MODELS["claude"],
        "--effort",
        effort,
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
        verified = False

        def verify(model: object) -> None:
            if model != CLI_MODELS["claude"]:
                raise ExternalServiceError(
                    message="Claude Code 응답의 모델을 확인할 수 없어 실행을 중단했습니다."
                )

        for _ in range(8192):
            frame = await _read(proc)
            if frame.get("type") == "system" and frame.get("subtype") == "init":
                verify(frame.get("model"))
            if frame.get("type") == "assistant":
                verify(frame.get("message", {}).get("model"))
                verified = True
            if frame.get("type") == "stream_event":
                event = frame.get("event", {})
                if event.get("type") == "message_start":
                    verify(event.get("message", {}).get("model"))
                    verified = True
                delta = event.get("delta", {})
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    if not verified:
                        raise ExternalServiceError(
                            message="Claude 응답에서 모델 정보를 찾을 수 없습니다."
                        )
                    emitted = True
                    yield delta["text"]
            if frame.get("type") == "result":
                if frame.get("is_error") or frame.get("subtype") != "success" or not verified:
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


async def recent_cli_turns(db: AsyncSession, room: UUID) -> list[tuple[str, str]]:
    """Take a contiguous suffix of complete turns, within a 12k-character context budget."""
    turns = []
    remaining = 12000
    rows = await db.execute(
        select(CliTurn.prompt, CliTurn.answer)
        .where(CliTurn.conversation_id == room)
        .order_by(CliTurn.id.desc())
        .limit(3)
    )
    for prompt, answer in rows:
        size = len(prompt) + len(answer)
        if size > remaining:
            break
        turns.append((prompt, answer))
        remaining -= size
    return list(reversed(turns))


def _chat_prompt(vault: DocumentVault, text: str, history: list[tuple[str, str]]) -> str:
    def mask(value: str) -> str:
        return vault.mask(value, entities=ner_spans(value))

    if not history:
        return mask(text)
    messages = []
    for prompt, answer in history:
        messages.extend(
            [
                {"role": "user", "content": mask(prompt)},
                {"role": "assistant", "content": mask(answer)},
            ]
        )
    messages.append({"role": "user", "content": mask(text)})
    return "Answer the final user message in this conversation.\n" + json.dumps(
        messages, ensure_ascii=False
    )


async def stream_cli(
    room: UUID,
    request: CliRequest,
    binary: str,
    terms: dict[str, str],
    aliases: dict[str, str],
    history: list[tuple[str, str]],
) -> AsyncGenerator[bytes]:
    def event(kind: str, text: str = "") -> bytes:
        return (json.dumps({"type": kind, "text": text}, ensure_ascii=False) + "\n").encode()

    try:
        async with protected_projection(
            lambda vault: _chat_prompt(
                vault, request.text, history if request.include_recent else []
            ),
            terms,
            aliases,
        ) as (vault, prompt):
            stream = RestoredStream(vault)
            with tempfile.TemporaryDirectory(prefix="pooka-turn-") as cwd:
                runner = _codex if request.engine == "codex" else _claude
                chunks = []
                total = 0
                yield event("start")
                async with (
                    asyncio.timeout(120),
                    aclosing(runner(binary, cwd, prompt, request.effort)) as output,
                ):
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
                    saved_room = await db.scalar(
                        update(Conversation)
                        .where(Conversation.id == room)
                        .values(updated_at=datetime.now(UTC))
                        .returning(Conversation.id)
                    )
                    if saved_room is None:
                        raise ExternalServiceError(
                            message="채팅방이 삭제되어 이 응답을 저장할 수 없습니다."
                        )
                    db.add(
                        CliTurn(
                            conversation_id=room,
                            engine=request.engine,
                            prompt=request.text,
                            answer="".join(chunks),
                        )
                    )
                yield event("done")
    except ExternalServiceError as exc:
        yield event(
            "error",
            exc.message
            if exc.message != ExternalServiceError.message
            else "CLI 실행이 중단됐습니다. 모델과 계정 상태를 확인하세요.",
        )
    except (AppException, OSError, TimeoutError, ValueError, KeyError, TypeError):
        yield event("error", "실행이 중단됐습니다. 설치·로그인 상태를 확인하고 다시 요청하세요.")
