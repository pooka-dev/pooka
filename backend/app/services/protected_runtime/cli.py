"""Opt-in single-turn CLI chat. Protected document runs are never routed here."""

import asyncio
import json
import os
import signal
import tempfile
from collections import deque
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing, asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException, ExternalServiceError
from app.db.models.conversation import Conversation
from app.db.session import get_db_context
from app.services.protected_runtime.chat_models import CLI_MODELS
from app.services.protected_runtime.engines import protected_projection
from app.services.protected_runtime.models import CliTurn
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, RestoredStream
from app.services.protected_runtime.session_view import bind_signal, open_feed, run_signal
from app.services.storage_budget import StorageFull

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
_RPC_FRAME_LIMIT = 128
_TURN_ACK_BUFFER_COUNT = 256
_TURN_ACK_BUFFER_BYTES = 1024 * 1024
_TURN_NOTIFICATIONS = ("item/agentMessage/delta", "turn/completed", "model/rerouted")
_RUN_SECONDS = 120
_END = object()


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


async def _read(proc: asyncio.subprocess.Process) -> tuple[dict[str, Any], int]:
    assert proc.stdout is not None
    line = await proc.stdout.readline()
    if not line or len(line) > _LIMIT:
        raise ExternalServiceError()
    obj = json.loads(line)
    if not isinstance(obj, dict):
        raise ExternalServiceError()
    return obj, len(line)


def _notice_params(frame: dict[str, Any]) -> dict[str, Any] | None:
    params = frame.get("params")
    if isinstance(params, dict):
        return params
    if frame.get("method") in _TURN_NOTIFICATIONS:
        raise ExternalServiceError(message="Codex 턴 알림의 형식이 올바르지 않습니다.")
    return None


async def _rpc(
    proc: asyncio.subprocess.Process,
    number: int,
    method: str,
    params: dict[str, Any],
    *,
    before_ack: deque[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    await _send(proc, {"id": number, "method": method, "params": params})
    frame_limit = _RPC_FRAME_LIMIT
    if before_ack is not None:
        frame_limit += _TURN_ACK_BUFFER_COUNT
    buffered_bytes = 0
    for _ in range(frame_limit):
        frame, frame_size = await _read(proc)
        if "method" in frame and "id" in frame:
            raise ExternalServiceError()
        if frame.get("id") == number:
            if not isinstance(frame.get("result"), dict):
                raise ExternalServiceError()
            return frame["result"]
        if before_ack is not None and "method" in frame:
            notice = _notice_params(frame)
            if notice is None or notice.get("threadId") != params["threadId"]:
                continue
            buffered_bytes += frame_size
            if len(before_ack) >= _TURN_ACK_BUFFER_COUNT or buffered_bytes > _TURN_ACK_BUFFER_BYTES:
                raise ExternalServiceError(
                    message="Codex 턴 시작 확인 전에 너무 많은 알림을 받았습니다."
                )
            before_ack.append(frame)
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
        if not isinstance(thread, str) or not thread:
            raise ExternalServiceError()
        early: deque[dict[str, Any]] = deque()
        run_signal("sent")
        started = await _rpc(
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
            before_ack=early,
        )
        turn = started["turn"]["id"]
        if not isinstance(turn, str) or not turn:
            raise ExternalServiceError()
        run_signal("ready")
        for _ in range(8192):
            if early:
                frame = early.popleft()
            else:
                frame, _ = await _read(proc)
            if "method" in frame and "id" in frame:
                raise ExternalServiceError(
                    message="이 채팅은 도구와 권한 요청을 지원하지 않습니다."
                )
            method = frame.get("method")
            params = _notice_params(frame)
            if params is None or params.get("threadId") != thread:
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
        run_signal("sent")
        proc.stdin.write(text.encode())
        await proc.stdin.drain()
        proc.stdin.close()
        pieces: list[str] = []
        emitted = 0
        verified = False

        def verify(model: object) -> None:
            if model != CLI_MODELS["claude"]:
                raise ExternalServiceError(
                    message="Claude Code 응답의 모델을 확인할 수 없어 실행을 중단했습니다."
                )
            run_signal("ready")

        for _ in range(8192):
            frame, _ = await _read(proc)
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
                    part = delta["text"]
                    if not isinstance(part, str):
                        raise ExternalServiceError()
                    emitted += len(part)
                    if emitted > _LIMIT:
                        raise ExternalServiceError()
                    pieces.append(part)
                    yield part
            if frame.get("type") == "result":
                if frame.get("is_error") or frame.get("subtype") != "success" or not verified:
                    raise ExternalServiceError()
                final = frame.get("result")
                if not isinstance(final, str) or not final.startswith("".join(pieces)):
                    raise ExternalServiceError(
                        message="Claude Code의 최종 응답이 수신한 내용과 일치하지 않습니다."
                    )
                if suffix := final[emitted:]:
                    yield suffix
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


_HISTORY_PREAMBLE = "Answer the final user message in this conversation.\n"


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
    return _HISTORY_PREAMBLE + json.dumps(messages, ensure_ascii=False)


def _sent_parts(prompt: str) -> list[str]:
    """The texts the CLI received, so the session view can hide a response that repeats them."""
    if not prompt.startswith(_HISTORY_PREAMBLE):
        return [prompt]
    try:
        messages = json.loads(prompt[len(_HISTORY_PREAMBLE) :])
    except ValueError:
        return [prompt]
    return [prompt] + [
        item["content"]
        for item in messages
        if isinstance(item, dict) and isinstance(item.get("content"), str)
    ]


def chat_projection(
    request: CliRequest, history: list[tuple[str, str]]
) -> Callable[[DocumentVault], str]:
    """The pseudonymized CLI input of one turn. Recent completed turns join only on opt-in."""
    turns = history if request.include_recent else []
    return lambda vault: _chat_prompt(vault, request.text, turns)


async def stream_cli(
    room: UUID,
    request: CliRequest,
    binary: str,
    terms: dict[str, str],
    aliases: dict[str, str],
    history: list[tuple[str, str]],
    *,
    owner: UUID | None = None,
) -> AsyncGenerator[bytes]:
    """Chat NDJSON: `start` (accepted, with the run id), `text`, `saving`, then `done` or `error`.

    The same attempt publishes its allowed display events to the session view feed. That feed
    only observes: it never changes what is sent, streamed or saved here.
    """

    def event(kind: str, text: str = "", **extra: str) -> bytes:
        body = {"type": kind, "text": text, **extra}
        return (json.dumps(body, ensure_ascii=False) + "\n").encode()

    project = chat_projection(request, history)
    feed = None
    try:
        async with protected_projection(project, terms, aliases) as (vault, prompt):
            stream = RestoredStream(vault)
            with tempfile.TemporaryDirectory(prefix="pooka-turn-") as cwd:
                runner = _codex if request.engine == "codex" else _claude
                chunks = []
                total = 0
                feed = open_feed(
                    room,
                    owner,
                    request.engine,
                    sent=_sent_parts(prompt),
                    terms=[*terms, *aliases, *aliases.values()],
                )
                bind_signal(feed)
                yield event("start", run=str(feed.id), engine=request.engine)
                deadline = asyncio.get_running_loop().time() + _RUN_SECONDS
                try:
                    async with aclosing(runner(binary, cwd, prompt, request.effort)) as output:
                        while True:
                            # The deadline bounds CLI reads only, so it never fires while this
                            # generator waits at a yield for the HTTP client to take a chunk.
                            async with asyncio.timeout_at(deadline):
                                chunk = await anext(output, _END)
                            if chunk is _END:
                                break
                            if not isinstance(chunk, str):
                                raise ExternalServiceError()
                            total += len(chunk)
                            if total > _LIMIT:
                                raise ExternalServiceError()
                            feed.output(chunk)
                            part = stream.feed(chunk)
                            if part:
                                chunks.append(part)
                                yield event("text", part)
                        tail = stream.finish()
                        if tail:
                            chunks.append(tail)
                            yield event("text", tail)
                except (GeneratorExit, asyncio.CancelledError):
                    feed.stopping()
                    raise
        if not chunks:
            raise ExternalServiceError()
        feed.completed()
        try:
            yield event("saving")
        except GeneratorExit:
            feed.stopping("저장 전에 중단됨 · 답변을 저장하지 않았습니다")
            raise
        try:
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
        except (SQLAlchemyError, StorageFull):
            feed.fail("저장")
            yield event("error", "응답을 저장하지 못했습니다. 로컬 저장 상태를 확인하세요.")
            return
        except asyncio.CancelledError:
            feed.stopping("중단됨 · 답변 저장 여부를 확인하지 못했습니다")
            raise
        feed.close("saved", "채팅 답변 저장 완료")
        yield event("done")
    except ExternalServiceError as exc:
        message = (
            exc.message
            if exc.message != ExternalServiceError.message
            else "CLI 실행이 중단됐습니다. 모델과 계정 상태를 확인하세요."
        )
        if feed is not None:
            feed.fail(message)
        yield event("error", message)
    except ProtectionError as exc:
        # Includes an answer whose tokens fail the whole-answer check; no turn is saved.
        if feed is not None:
            feed.fail(exc.message)
        yield event("error", exc.message)
    except (AppException, OSError, TimeoutError, ValueError, KeyError, TypeError):
        message = "실행이 중단됐습니다. 설치·로그인 상태를 확인하고 다시 요청하세요."
        if feed is not None:
            feed.fail(message)
        yield event("error", message)
    finally:
        # The child process and work directory are released by now.
        if feed is not None:
            feed.settle()
