"""Opt-in single-turn CLI chat. Protected document runs are never routed here."""

import asyncio
import json
import os
import re
import shutil
import tempfile
import threading
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import aclosing, asynccontextmanager, contextmanager, suppress
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.exceptions import AppException, ExternalServiceError
from app.db.session import get_db_context
from app.schemas.runtime import CliEffort, CliEngine
from app.services.analytics import track
from app.services.protected_runtime import runner_accounts
from app.services.protected_runtime.agent_pages import (
    PAGE_APPROVAL_SECONDS,
    PAGE_LOGIN_ATTEMPTS,
    PAGE_LOGIN_SECONDS,
    RUN_VAULT_LIMIT,
    address_problem,
    page_browsers,
    read_for_agent,
    real_actions,
)
from app.services.protected_runtime.api_runners import TurnUsage, stream_api
from app.services.protected_runtime.chat_models import CLI_MODELS
from app.services.protected_runtime.engines import protected_projection
from app.services.protected_runtime.input_plan import (
    CLI_TEXT_LIMIT,
    HISTORY_PREAMBLE,
    CliDestination,
    CliInputSelection,
    chat_prompt,
    consume_input_plan,
)
from app.services.protected_runtime.live_input import register_input
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.persistence import (
    cli_history as cli_history,
)
from app.services.protected_runtime.persistence import (
    recent_cli_turns as recent_cli_turns,
)
from app.services.protected_runtime.persistence import (
    save_cli_turn,
)
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, RestoredStream
from app.services.protected_runtime.session_view import bind_signal, open_feed, run_signal
from app.services.storage_budget import StorageFull
from pipeline.runtime import (
    MAX_OUTPUT,
    AgyPageChannel,
    ClaudeContinuation,
    ClaudeQuestion,
    ClaudeQuestionCancelled,
    LocalCliError,
    PageAction,
    PageRead,
    PageRequest,
    PageRequestCancelled,
    open_cli_process,
    stream_agy_pages,
    stream_claude_live,
    stream_codex_pages,
    stream_local_cli,
)
from pipeline.runtime import cli_environment as cli_environment


class CliRequest(CliDestination):
    text: str = Field(min_length=1, max_length=CLI_TEXT_LIMIT)
    selection: CliInputSelection | None = None
    live_input: bool = False
    # The approval-gated page tool of Codex and Antigravity CLI; Claude Code gets it through live input.
    page_tool: bool = False
    # True only when the user explicitly chose "send as ordinary message" on a schedule candidate.
    allow_schedule_text: bool = False
    allow_external: Literal[True]
    protected: Literal[False]


_RUN_SECONDS = 120
_MAX_INPUT_DISPLAY_BYTES = 128 * 1024
_child = open_cli_process
_END = object()


async def _stream_local_cli(
    engine: CliEngine,
    binary: str,
    cwd: str,
    text: str,
    effort: CliEffort,
    *,
    model: str | None = None,
    fast: bool = False,
) -> AsyncGenerator[str]:
    try:
        output = stream_local_cli(
            engine,
            binary,
            cwd,
            approved_text=text,
            model=model or CLI_MODELS[engine],
            effort=effort,
            on_status=run_signal,
            fast=fast,
        )
        async with aclosing(output):
            async for chunk in output:
                yield chunk
    except LocalCliError as exc:
        raise ExternalServiceError(message=str(exc) or None) from exc


_codex = partial(_stream_local_cli, "codex")
_claude = partial(_stream_local_cli, "claude")
_agy = partial(_stream_local_cli, "agy")


def _runner(engine: str) -> Callable[..., AsyncGenerator[str | TurnUsage]]:
    local: dict[str, Callable[..., AsyncGenerator[str | TurnUsage]]] = {
        "codex": _codex,
        "claude": _claude,
        "agy": _agy,
    }
    return local.get(engine) or partial(stream_api, engine)


def _workdir_root() -> Path:
    # Keep the CLI cwd outside project and app data directories.
    root = Path(tempfile.gettempdir()).resolve() / "pooka-cli-rooms"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or (hasattr(os, "getuid") and root.stat().st_uid != os.getuid()):
        raise ExternalServiceError(message="CLI 작업 폴더를 안전하게 만들 수 없습니다.")
    return root


def _room_workdir_path(room: UUID) -> Path:
    return _workdir_root() / str(room)


def _cli_project_dirs(workdir: Path) -> list[Path]:
    """Where Claude Code keeps the project state of a working directory, for every account."""
    name = re.sub(r"[^A-Za-z0-9]", "-", str(workdir))
    return [config / "projects" / name for config in runner_accounts.homes("claude")]


def _empty(path: Path) -> None:
    for child in path.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


try:
    import fcntl
except ImportError:  # Windows: runs share one backend process, counted below.
    fcntl = None  # type: ignore[assignment]

_ROOM_USERS: Counter[UUID] = Counter()
_ROOM_USERS_LOCK = threading.Lock()


def _lock_path(room: UUID) -> Path:
    return _workdir_root() / f"{room}.lock"


@contextmanager
def _room_claim(room: UUID, path: Path) -> Iterator[None]:
    """A shared claim on a room directory. Only a run that is alone empties it.

    Several agents can run in one room at once, from this or another local process. Each holds
    a shared lock for its whole run; emptying needs the exclusive lock, so it happens only when
    no other run holds the directory.
    """
    if fcntl is None:
        with _ROOM_USERS_LOCK:
            if not _ROOM_USERS[room]:
                _empty(path)
            _ROOM_USERS[room] += 1
        try:
            yield
        finally:
            with _ROOM_USERS_LOCK:
                _ROOM_USERS[room] -= 1
                if not _ROOM_USERS[room]:
                    del _ROOM_USERS[room]
                    _empty(path)
        return
    fd = os.open(_lock_path(room), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fcntl.flock(fd, fcntl.LOCK_SH)
        else:
            _empty(path)
            fcntl.flock(fd, fcntl.LOCK_SH)
        yield
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            _empty(path)
    finally:
        os.close(fd)


@contextmanager
def room_workdir(room: UUID) -> Iterator[str]:
    """The CLI working directory of one room, shared by every agent that runs in the room.

    A CLI keys its local project state by working directory, so one stable directory per room
    keeps every turn of a room, from any agent, in one CLI project. The directory sits outside
    any repository and the app places nothing in it, so attachments and other rooms stay out of
    reach. Anything runs leave behind is removed once no run of the room is active.
    """
    path = _room_workdir_path(room)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _room_claim(room, path):
        yield str(path)


def forget_room_workdir(room: UUID) -> None:
    """Remove a deleted room's CLI working directory and the empty CLI project it left.

    Claude Code creates an empty project folder for the working directory even without
    session persistence. Only empty folders are removed; anything else stays with the CLI.
    """
    path = _room_workdir_path(room)
    shutil.rmtree(path, ignore_errors=True)
    _lock_path(room).unlink(missing_ok=True)
    for project in _cli_project_dirs(path):
        for folder in (project / "memory", project):
            with suppress(OSError):
                folder.rmdir()


def _chat_prompt(vault: DocumentVault, text: str, history: list[tuple[str, str]]) -> str:
    return chat_prompt(vault, text, history, detect=ner_spans)


def _sent_parts(prompt: str) -> list[str]:
    """The texts the CLI received, so the session view can hide a response that repeats them."""
    if not prompt.startswith(HISTORY_PREAMBLE):
        return [prompt]
    try:
        messages = json.loads(prompt[len(HISTORY_PREAMBLE) :])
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
    turns = history[-request.recent_limit :] if request.include_recent else []
    return lambda vault: _chat_prompt(vault, request.text, turns)


@asynccontextmanager
async def _input_projection(
    owner: UUID | None,
    room: UUID,
    request: CliRequest,
    history: list[tuple[str, str]],
    terms: dict[str, str],
    aliases: dict[str, str],
) -> AsyncGenerator[tuple[DocumentVault, str]]:
    if request.selection is None:
        async with protected_projection(
            chat_projection(request, history), terms, aliases
        ) as prepared:
            yield prepared
        return
    if owner is None:
        raise ProtectionError()
    vault, prompt = consume_input_plan(
        owner, room, request, request.selection, request.text, terms, aliases
    )
    with vault:
        vault.retain_input_tokens(prompt)
        yield vault, prompt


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

    def event(kind: str, text: str = "", **extra: Any) -> bytes:
        body = {"type": kind, "text": text, **extra}
        return (json.dumps(body, ensure_ascii=False) + "\n").encode()

    feed = None
    local_prompt = request.text
    started_at = datetime.now(UTC)
    try:
        async with _input_projection(owner, room, request, history, terms, aliases) as (
            vault,
            prompt,
        ):
            stream = RestoredStream(vault)
            with room_workdir(room) as cwd:
                runner = _runner(request.engine)
                chunks = []
                total = 0
                usage: TurnUsage | None = None
                feed = open_feed(
                    room,
                    owner,
                    request.engine,
                    sent=_sent_parts(prompt),
                    terms=[*terms, *aliases, *aliases.values()],
                )
                bind_signal(feed)
                page_mode: Literal["claude", "codex", "agy"] | None = (
                    "claude"
                    if request.engine == "claude" and request.live_input
                    else request.engine
                    if request.engine in {"codex", "agy"} and request.page_tool
                    else None
                )
                with register_input(owner, room, feed.id, vault, page_mode) as live:
                    start: dict[str, Any] = {"run": str(feed.id), "engine": request.engine}
                    if live is not None and page_mode == "claude":
                        start["followup"] = "queued"
                    if len(prompt.encode()) <= _MAX_INPUT_DISPLAY_BYTES:
                        yield event("start", **start, prepared_input=prompt)
                    else:
                        yield event("start", **start, input_display_limited=True)
                    deadline = asyncio.get_running_loop().time() + _RUN_SECONDS
                    waiting: float | None = None
                    # Approved steps with real values, kept on this device until the call runs.
                    page_steps: dict[str, list[PageAction]] = {}
                    try:
                        output = (
                            runner(
                                binary,
                                cwd,
                                prompt,
                                request.effort,
                                **({"model": request.model} if request.model else {}),
                                **({"fast": True} if request.fast else {}),
                            )
                            if live is None
                            else stream_claude_live(
                                binary,
                                cwd,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["claude"],
                                effort=request.effort,
                                on_status=run_signal,
                                continuation=live.channel,
                            )
                            if isinstance(live.channel, ClaudeContinuation)
                            else stream_agy_pages(
                                binary,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["agy"],
                                effort=request.effort,
                                channel=live.channel,
                                state_root=str(settings.sqlite_db_path.parent / "agy-runs"),
                                on_status=run_signal,
                            )
                            if isinstance(live.channel, AgyPageChannel)
                            else stream_codex_pages(
                                binary,
                                cwd,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["codex"],
                                effort=request.effort,
                                channel=live.channel,
                                on_status=run_signal,
                                fast=request.fast,
                            )
                        )
                        async with aclosing(output) as output:
                            while True:
                                # Arm the deadline only while awaiting CLI output.
                                async with asyncio.timeout_at(deadline):
                                    chunk = await anext(output, _END)
                                if chunk is _END:
                                    break
                                if live is not None:
                                    for closed in live.take_closed_pages():
                                        yield event("page_request_closed", id=closed)
                                    if waiting is not None and live.channel.page_request is None:
                                        # Give back the part of the approval allowance not used.
                                        now = asyncio.get_running_loop().time()
                                        spent = (live.page_decided_at or now) - waiting
                                        deadline -= max(0.0, PAGE_APPROVAL_SECONDS + 5 - spent)
                                        waiting = None
                                if isinstance(chunk, ClaudeQuestionCancelled):
                                    yield event("question_cancelled", id=chunk.identifier)
                                    continue
                                if isinstance(chunk, PageRequestCancelled):
                                    if live is not None:
                                        live.close_page()
                                    yield event("page_request_closed", id=chunk.identifier)
                                    continue
                                if isinstance(chunk, PageRequest) and live is not None:
                                    steps = real_actions(
                                        chunk.actions, vault.restore, vault.mentions_token
                                    )
                                    problem = address_problem(chunk.url, vault.mentions_token) or (
                                        steps if isinstance(steps, str) else None
                                    )
                                    if problem is not None or isinstance(steps, str):
                                        async with live.lock:
                                            await live.channel.decide(chunk, False, problem or "")
                                        track("agent_page_read", result="refused")
                                        yield event(
                                            "page_read",
                                            page={
                                                "id": chunk.identifier,
                                                "url": chunk.url,
                                                "status": "refused",
                                                "message": problem or "",
                                            },
                                        )
                                        continue
                                    page_steps[chunk.identifier] = steps
                                    # The user's decision and the read do not count against the
                                    # run limit; the vault lives as long, within its cap.
                                    deadline += PAGE_APPROVAL_SECONDS + 5
                                    waiting = asyncio.get_running_loop().time()
                                    vault.keep_alive(deadline - waiting + 30, limit=RUN_VAULT_LIMIT)
                                    live.open_page(chunk, PAGE_APPROVAL_SECONDS)
                                    chosen, installed = await page_browsers(room)
                                    yield event(
                                        "page_request",
                                        request={
                                            "id": chunk.identifier,
                                            "url": chunk.url,
                                            "seconds": PAGE_APPROVAL_SECONDS,
                                            "browser": chosen,
                                            "browsers": installed,
                                            **({"actions": steps} if steps else {}),
                                        },
                                    )
                                    continue
                                if (
                                    isinstance(chunk, PageRead)
                                    and live is not None
                                    and owner is not None
                                ):
                                    began = asyncio.get_running_loop().time()
                                    yield event(
                                        "page_read",
                                        page={
                                            "id": chunk.identifier,
                                            "url": chunk.url,
                                            "status": "reading",
                                        },
                                    )
                                    browser_choice = live.page_browsers.pop(chunk.identifier, None)
                                    approved_steps = page_steps.pop(chunk.identifier, [])
                                    outcome = await read_for_agent(
                                        chunk.identifier,
                                        owner,
                                        room,
                                        chunk.url,
                                        live.mask_page,
                                        browser_choice,
                                        actions=approved_steps,
                                    )
                                    already: int | None = 0
                                    for _ in range(PAGE_LOGIN_ATTEMPTS):
                                        # The runner's tool call waits while the user signs in,
                                        # only as long as the run's vault can still restore output
                                        # and the runner keeps the call open.
                                        wait = min(
                                            PAGE_LOGIN_SECONDS,
                                            vault.time_left(limit=RUN_VAULT_LIMIT) - 60,
                                        )
                                        if chunk.seconds is not None:
                                            spent = asyncio.get_running_loop().time() - began
                                            wait = min(wait, chunk.seconds - spent - 30)
                                        if not outcome.login or wait < 30:
                                            break
                                        vault.keep_alive(wait + 60, limit=RUN_VAULT_LIMIT)
                                        live.expect_login(chunk.identifier)
                                        yield event(
                                            "page_read",
                                            page={
                                                **outcome.event,
                                                "waiting": True,
                                                "seconds": int(wait),
                                            },
                                        )
                                        if not await live.wait_login(chunk.identifier, wait):
                                            break
                                        yield event(
                                            "page_read",
                                            page={
                                                "id": chunk.identifier,
                                                "url": chunk.url,
                                                "status": "reading",
                                            },
                                        )
                                        # Steps that already ran are not done twice; the
                                        # page is read as it is now.
                                        if already == 0:
                                            already = outcome.actions_done
                                        repeat = approved_steps if already == 0 else []
                                        outcome = await read_for_agent(
                                            chunk.identifier,
                                            owner,
                                            room,
                                            chunk.url,
                                            live.mask_page,
                                            browser_choice,
                                            outcome.resume,
                                            actions=repeat,
                                            not_repeated=(already, len(approved_steps))
                                            if approved_steps and not repeat
                                            else None,
                                        )
                                    async with live.lock:
                                        await live.channel.page_result(
                                            chunk, outcome.text, error=outcome.error
                                        )
                                    now = asyncio.get_running_loop().time()
                                    deadline += now - began
                                    vault.keep_alive(deadline - now + 30, limit=RUN_VAULT_LIMIT)
                                    track("agent_page_read", result=outcome.event["status"])
                                    yield event("page_read", page=outcome.event)
                                    continue
                                if isinstance(chunk, ClaudeQuestion):
                                    yield event(
                                        "question",
                                        question={
                                            "id": chunk.identifier,
                                            "items": [
                                                {
                                                    "prompt": vault.restore(row["question"]),
                                                    "choices": [
                                                        vault.restore(choice["label"])
                                                        for choice in row["options"]
                                                    ],
                                                }
                                                for row in chunk.items
                                            ],
                                        },
                                    )
                                    continue
                                if isinstance(chunk, TurnUsage) and chunk.engine == request.engine:
                                    usage = chunk
                                    continue
                                if not isinstance(chunk, str):
                                    raise ExternalServiceError()
                                total += len(chunk)
                                if total > MAX_OUTPUT:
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
                        if live is not None and live.history:
                            local_prompt = "\n\n".join([request.text, *live.history])
                    except LocalCliError as exc:
                        raise ExternalServiceError(message=str(exc) or None) from exc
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
                saved = await save_cli_turn(
                    db,
                    room=room,
                    engine=request.engine,
                    prompt=local_prompt,
                    answer="".join(chunks),
                    started_at=started_at,
                    usage=usage,
                )
                if saved is None:
                    raise ExternalServiceError(
                        message="채팅방이 삭제되어 이 응답을 저장할 수 없습니다."
                    )
        except (SQLAlchemyError, StorageFull):
            feed.fail("저장")
            yield event("error", "응답을 저장하지 못했습니다. 로컬 저장 상태를 확인하세요.")
            return
        except asyncio.CancelledError:
            feed.stopping("중단됨 · 답변 저장 여부를 확인하지 못했습니다")
            raise
        feed.close("saved", "채팅 답변 저장 완료")
        yield event("done") if usage is None else event("done", usage=usage.as_dict())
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
        if feed is not None:
            feed.fail(exc.message)
        yield event("error", exc.message)
    except (AppException, OSError, TimeoutError, ValueError, KeyError, TypeError):
        message = "실행이 중단됐습니다. 설치·로그인 상태를 확인하고 다시 요청하세요."
        if feed is not None:
            feed.fail(message)
        yield event("error", message)
    finally:
        if feed is not None:
            feed.settle()
