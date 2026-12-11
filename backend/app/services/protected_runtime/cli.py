"""Opt-in single-turn CLI chat. Protected document runs are never routed here."""

import asyncio
import contextvars
import inspect
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unicodedata
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Iterable, Iterator
from contextlib import aclosing, asynccontextmanager, contextmanager, suppress
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.exceptions import AppException, ExternalServiceError
from app.db.models.conversation import Conversation
from app.db.session import get_db_context
from app.schemas.runtime import CliEffort, CliEngine
from app.services.analytics import track
from app.services.chat_workspace import (
    apply_turn_meta,
    default_workspace_root,
    ensure_chat_workspace,
    read_chat_context_summary,
)
from app.services.chat_workspace.manager import _room_lock as _workspace_room_lock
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
from app.services.protected_runtime.live_input import LiveInput, PageMode, register_input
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
from app.services.protected_runtime.preferences import (
    read_cli_preferences,
    read_extension_settings,
    update_extension_settings,
)
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, RestoredStream
from app.services.protected_runtime.room_vault import (
    load_room_chat_vault,
    room_known_values,
    save_room_chat_vault,
)
from app.services.protected_runtime.session_view import bind_signal, open_feed, run_signal
from app.services.protected_runtime.turn_meta import MetaSplitter, meta_instruction, parse_meta
from app.services.storage_budget import StorageFull
from app.services.tool_gateway import (
    PermissionLevel,
    ToolActivityRecord,
    ToolApprovalPrompt,
    ToolApprovalResponse,
    ToolDefinition,
    ToolGateway,
    resolve_cli_permission_mode,
)
from pipeline.privacy.rules import detect
from pipeline.runtime import (
    MAX_OUTPUT,
    AgyPageChannel,
    ClaudeContinuation,
    ClaudeQuestion,
    ClaudeQuestionCancelled,
    GatewayToolCall,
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
    # Optional POOKA 5-level permission override for this turn (PD-19).
    permission_level: int | None = Field(default=None, ge=1, le=5)
    # Explicit `/` skill chip IDs selected in the composer (F8).
    skill_ids: list[str] = Field(default_factory=list, max_length=12)
    # True only when the user explicitly chose "send as ordinary message" on a schedule candidate.
    allow_schedule_text: bool = False
    allow_external: Literal[True]
    protected: Literal[False]


logger = logging.getLogger(__name__)
_RUN_SECONDS = 120
_MAX_INPUT_DISPLAY_BYTES = 128 * 1024
_child = open_cli_process
_END = object()
_tool_approval_wait: contextvars.ContextVar[list[float] | None] = contextvars.ContextVar(
    "_tool_approval_wait", default=None
)


async def _stream_local_cli(
    engine: CliEngine,
    binary: str,
    cwd: str,
    text: str,
    effort: CliEffort,
    *,
    model: str | None = None,
    fast: bool = False,
    permission_mode: str | None = None,
    extra_instructions: str | None = None,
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
            permission_mode=permission_mode,
            extra_instructions=extra_instructions,
        )
        async with aclosing(output):
            async for chunk in output:
                yield chunk
    except LocalCliError as exc:
        raise ExternalServiceError(message=str(exc) or None) from exc


_codex = partial(_stream_local_cli, "codex")
_claude = partial(_stream_local_cli, "claude")
_agy = partial(_stream_local_cli, "agy")


def _accepts_extra_instructions(fn: Callable[..., Any]) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "extra_instructions" in params or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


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
) -> AsyncGenerator[tuple[DocumentVault, str, int]]:
    vault_revision = 0
    if request.selection is None:
        resuming: DocumentVault | None = None
        if owner is not None:
            candidate = DocumentVault(terms, aliases)
            try:
                async with get_db_context() as db:
                    vault_revision = await load_room_chat_vault(db, room=room, vault=candidate)
                resuming = candidate
            except SQLAlchemyError:
                candidate.close()
                vault_revision = 0
            except BaseException:
                candidate.close()
                raise
        async with protected_projection(
            chat_projection(request, history), terms, aliases, resuming=resuming
        ) as (vault, prompt):
            yield vault, prompt, vault_revision
        return
    if owner is None:
        raise ProtectionError()
    # Preserve existing room vault revision so input-plan turns merge instead of clobbering (A6).
    existing_rev = 0
    prior_entries: list[dict[str, str]] = []
    prior_counts: dict[str, int] = {}
    prior_scope: str | None = None
    probe = DocumentVault(terms, aliases)
    try:
        async with get_db_context() as db:
            existing_rev = await load_room_chat_vault(db, room=room, vault=probe)
        if existing_rev > 0:
            prior_state = probe.export_room_state()
            prior_scope = str(prior_state.get("scope") or "")
            prior_entries = list(prior_state.get("entries", []))
            prior_counts = dict(prior_state.get("counts", {}))
    except SQLAlchemyError:
        existing_rev = 0
    finally:
        probe.close()
    vault, prompt = consume_input_plan(
        owner, room, request, request.selection, request.text, terms, aliases
    )
    with vault:
        if prior_entries and prior_scope:
            cur_state = vault.export_room_state()
            merged_entries = list(prior_entries)
            seen = {str(e["token"]) for e in merged_entries}
            for e in cur_state.get("entries", []):
                if str(e["token"]) not in seen:
                    merged_entries.append(e)
            merged_counts = dict(prior_counts)
            for k, v in cur_state.get("counts", {}).items():
                merged_counts[k] = max(int(merged_counts.get(k, 0)), int(v))
            vault.load_room_state(
                scope=prior_scope,
                entries=merged_entries,
                counts=merged_counts,
            )
        vault.retain_input_tokens(prompt)
        yield vault, prompt, existing_rev


async def _persist_room_vault(
    owner: UUID | None, room: UUID, vault: DocumentVault, revision: int
) -> int:
    if owner is None:
        return revision
    try:
        async with get_db_context() as db:
            return await save_room_chat_vault(db, room=room, vault=vault, current_revision=revision)
    except SQLAlchemyError:
        return revision


async def _resolve_turn_policy(
    owner: UUID | None, room: UUID, request: CliRequest
) -> tuple[PermissionLevel, set[str]]:
    requested = request.permission_level
    trusted: set[str] = set()
    if owner is not None:
        with suppress(SQLAlchemyError):
            async with get_db_context() as db:
                ext_settings = await read_extension_settings(db, owner)
                trusted = set(ext_settings.trusted_connectors)
                if requested is None:
                    prefs = await read_cli_preferences(db, room)
                    requested = (
                        prefs.permission_level if prefs is not None else None
                    ) or ext_settings.default_permission_level
    return PermissionLevel.coerce(requested, default=3), trusted


def _serialize_tool_prompt(prompt: ToolApprovalPrompt) -> dict[str, Any]:
    return {
        "id": prompt.request_id,
        "tool": prompt.tool_name,
        "kind": prompt.tool_kind,
        "connector_id": prompt.connector_id,
        "connector_name": prompt.connector_name,
        "remote_host": prompt.remote_host,
        "arguments": prompt.arguments_preview,
        "real_value_count": prompt.real_value_count,
        "seconds": prompt.seconds,
        "queue_index": prompt.queue_index,
        "queue_total": prompt.queue_total,
        "can_trust": prompt.can_trust,
        "already_trusted": prompt.already_trusted,
        "source_detail": prompt.source_detail,
    }


def _serialize_tool_activity(record: ToolActivityRecord) -> dict[str, Any]:
    return {
        "tool": record.tool_name,
        "kind": record.tool_kind,
        "connector_id": record.connector_id,
        "connector_name": record.connector_name,
        "status": record.status,
        "summary": record.summary,
        "pseudonymized": record.pseudonymized,
        "detail": record.detail,
    }


# Rooms with a reply in progress; a chat rename waits for the reply to finish (PD-45).
_RUNNING_ROOMS: Counter[UUID] = Counter()


def room_running(room: UUID) -> bool:
    return _RUNNING_ROOMS[room] > 0


def _release_room(room: UUID) -> None:
    with _workspace_room_lock(room):
        if _RUNNING_ROOMS[room] > 0:
            _RUNNING_ROOMS[room] -= 1
        if _RUNNING_ROOMS[room] <= 0:
            _RUNNING_ROOMS.pop(room, None)


_TOKEN_TEXT = re.compile(r"\[[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-f]{2,12}\]")


def _norm_probe(text: str) -> str:
    from pipeline.privacy.normalization import strip_ignorable_with_offsets

    stripped, _ = strip_ignorable_with_offsets(text)
    return unicodedata.normalize("NFKC", stripped)


def _vault_originals(vault: DocumentVault) -> list[str]:
    entries = vault.export_room_state().get("entries")
    return [
        str(entry["original"])
        for entry in (entries if isinstance(entries, list) else [])
        if isinstance(entry, dict) and entry.get("original")
    ]


def _summary_is_clean(summary: str, vault: DocumentVault, extra_values: Iterable[str]) -> bool:
    """True only when every token belongs to ``vault`` and no real value appears outside tokens."""
    vault.restore(summary)
    plain = _TOKEN_TEXT.sub(" ", summary)
    norm_plain = _norm_probe(plain)
    folded = norm_plain.casefold()
    if detect(plain) or detect(norm_plain) or ner_spans(norm_plain):
        return False
    values = [*_vault_originals(vault), *extra_values]
    for value in values:
        if not value:
            continue
        norm_val = _norm_probe(value).strip()
        if len(norm_val) >= 2 and norm_val.casefold() in folded:
            return False
    return True


def _mask_summary_for_disk(
    raw_summary: str, vault: DocumentVault, known_values: Iterable[str]
) -> str | None:
    """Ensure a model-generated summary contains only pseudonymized text before writing to disk.

    Preserves room-issued tokens, masks any detected PII/NER/known originals or aliases via the
    room vault, and fails closed (returns None) if cleanliness cannot be verified.
    """
    from pipeline.privacy.document import _MAX_FIELD as VAULT_MAX_FIELD
    from pipeline.privacy.document import _RESERVED as VAULT_RESERVED
    from pipeline.privacy.normalization import strip_ignorable_with_offsets

    text = raw_summary.strip()
    if not text:
        return None
    try:
        _, issued_values = vault.protection_snapshot()
        nonce = uuid4().hex[:10]
        preserved: dict[str, str] = {}

        def _preserve_or_neutralize(match: re.Match[str]) -> str:
            token = match.group(0)
            if token in issued_values:
                marker = f"POOKASUM{nonce}X{len(preserved)}X"
                preserved[marker] = token
                return marker
            return token.replace("[", "(").replace("]", ")").replace("#", ":")

        sanitized = _TOKEN_TEXT.sub(_preserve_or_neutralize, text[:VAULT_MAX_FIELD])
        sanitized, _ = strip_ignorable_with_offsets(sanitized)
        sanitized = unicodedata.normalize("NFKC", sanitized)
        sanitized = sanitized.translate(
            str.maketrans(
                {"\uff3b": "[", "\uff3d": "]", "\u3010": "[", "\u3011": "]", "\uff03": "#"}
            )
        )
        sanitized = VAULT_RESERVED.sub(
            lambda m: re.sub(
                r"(?i)pii",
                "P-I-I",
                m.group(0).replace("[", "(").replace("]", ")").replace("#", ":"),
            ),
            sanitized,
        )
        sanitized = re.sub(
            r"\[\s*([A-Za-z0-9_\s]+?)\s*#\s*([A-Za-z0-9_\s]*)\s*\]",
            lambda m: f"({m.group(1).strip()}:{m.group(2).strip()})",
            sanitized,
        )
        sanitized = re.sub(r"(?i)\[\s*PII\b", "(P-I-I", sanitized)
        sanitized = re.sub(r"(?i)\bPII(\s*[:_])", r"P-I-I\1", sanitized)
        if len(sanitized) > VAULT_MAX_FIELD:
            sanitized = sanitized[:VAULT_MAX_FIELD]
            cut = sanitized.rfind(f"POOKASUM{nonce}")
            if cut != -1 and not sanitized[cut:].endswith("X"):
                sanitized = sanitized[:cut]
        spans = ner_spans(sanitized)
        masked = vault.mask(sanitized, entities=spans or (), include_known=True)
        for marker, orig_token in preserved.items():
            masked = masked.replace(marker, orig_token)
        if not _summary_is_clean(masked, vault, known_values):
            return None
        return masked
    except Exception:
        return None


def _previous_summary(
    workspace_dir: Path | None, room: UUID, vault: DocumentVault, room_terms: list[str]
) -> str | None:
    """This chat's stored summary, only when it still holds nothing but pseudonymized text.

    The file lives in a folder the user can edit, so it is sent back to the runner only if every
    token belongs to this room's vault and no real value is found outside the tokens.
    """
    if workspace_dir is None:
        return None
    try:
        summary = read_chat_context_summary(workspace_dir, room=room)
        if summary is None:
            return None
        if not _summary_is_clean(summary, vault, room_terms):
            return None
    except (OSError, ValueError, ProtectionError):
        return None
    return summary


# Post-reply folder updates scheduled from `finally`, kept referenced until they finish.
_PENDING_UPDATES: set[asyncio.Task[None]] = set()


def _schedule_turn_meta(owner: UUID | None, room: UUID) -> None:
    """Apply a rename deferred during a reply that failed or was stopped (PD-45)."""
    if owner is None or room_running(room):
        return
    task = asyncio.get_running_loop().create_task(_apply_turn_meta(owner, room, None, None))
    _PENDING_UPDATES.add(task)
    task.add_done_callback(_PENDING_UPDATES.discard)


async def _apply_turn_meta(
    owner: UUID | None,
    room: UUID,
    topic: str | None,
    summary: str | None,
    *,
    terms: dict[str, str] | None = None,
    aliases: dict[str, str] | None = None,
) -> None:
    """Name the chat folder and store the summary after a reply; never fails the turn.

    While another reply of the same chat still runs, only the summary is written and any rename
    waits for the last reply to finish (PD-45).
    """
    if owner is None:
        return
    try:
        async with get_db_context() as db:
            conv = await db.get(Conversation, room)
            if conv is None or conv.user_id != owner:
                return
            if not (topic or summary) and not conv.workspace_path:
                return
            ext = await read_extension_settings(db, owner)
            def_root = default_workspace_root(ext.default_workspace_path)
            known = await room_known_values(db, room=room)
            safe_summary: str | None = None
            if summary and summary.strip() and known is not None:
                try:
                    with DocumentVault(terms or {}, aliases or {}) as summary_vault:
                        rev = await load_room_chat_vault(db, room=room, vault=summary_vault)
                        before_count = len(_vault_originals(summary_vault))
                        safe_summary = await asyncio.to_thread(
                            _mask_summary_for_disk, summary, summary_vault, known
                        )
                        if (
                            safe_summary is not None
                            and len(_vault_originals(summary_vault)) > before_count
                        ):
                            await save_room_chat_vault(
                                db, room=room, vault=summary_vault, current_revision=rev
                            )
                except Exception:
                    logger.warning("Could not verify summary privacy; skipping summary write")
                    safe_summary = None
            workspace, fell_back = ensure_chat_workspace(
                room=room,
                title=None,
                configured_workspace=conv.workspace_path,
                is_custom=conv.workspace_is_custom,
                default_root=def_root,
                started_at=conv.created_at,
            )
            is_custom = conv.workspace_is_custom and not fell_back
            renamed = await asyncio.to_thread(
                apply_turn_meta,
                workspace,
                room=room,
                topic=topic,
                summary=safe_summary,
                is_custom=is_custom,
                default_root=def_root,
                rename=not room_running(room),
                known_values=known,
                find_names=ner_spans,
            )
            if conv.workspace_path != str(renamed) or fell_back:
                conv.workspace_path = str(renamed)
                conv.workspace_is_custom = is_custom
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning("Could not update the chat folder after a reply")


async def stream_cli(
    room: UUID,
    request: CliRequest,
    binary: str,
    terms: dict[str, str],
    aliases: dict[str, str],
    history: list[tuple[str, str]],
    *,
    owner: UUID | None = None,
    extra_tools: list[ToolDefinition] | None = None,
    extra_instructions: str | None = None,
    reported_permission_modes: list[str] | None = None,
    workspace_dir: Path | None = None,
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
    splitter = MetaSplitter()
    _RUNNING_ROOMS[room] += 1
    released = False
    try:
        effective_level, trusted_connectors = await _resolve_turn_policy(owner, room, request)
        cli_mode: str | None = None
        fallback_level: int | None = None
        from app.services.protected_runtime.doctor import cached_reported_permission_modes

        observed_modes = (
            reported_permission_modes
            if reported_permission_modes is not None
            else cached_reported_permission_modes(request.engine, binary)
        )
        has_cli_tools = bool(extra_tools) or request.page_tool
        if request.engine in {"claude", "codex", "agy"} and observed_modes is not None:
            # Plain text-only Antigravity (no ACP, no tools) has no tool execution to gate.
            skip_text_only_agy = (
                request.engine == "agy" and not observed_modes and not has_cli_tools
            )
            if not skip_text_only_agy:
                resolution = resolve_cli_permission_mode(
                    request.engine, effective_level, observed_modes
                )
                if resolution.blocked:
                    raise ExternalServiceError(
                        message=resolution.reason
                        or "이 실행기에서 선택한 권한 단계를 사용할 수 없습니다."
                    )
                effective_level = resolution.effective_level
                cli_mode = resolution.cli_mode
                fallback_level = resolution.fallback_level
        async with _input_projection(owner, room, request, history, terms, aliases) as (
            vault,
            prompt,
            vault_revision,
        ):
            vault_revision = await _persist_room_vault(owner, room, vault, vault_revision)
            previous_summary = await asyncio.to_thread(
                _previous_summary,
                workspace_dir,
                room,
                vault,
                [*terms, *aliases, *aliases.values()],
            )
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
                # Topic and summary are requested through the runner's instruction channel, so
                # the user message stays exactly what was previewed and approved (PD-44).
                instructions = "\n\n".join(
                    part
                    for part in (extra_instructions, meta_instruction(previous_summary))
                    if part
                )

                side_events: asyncio.Queue[bytes] = asyncio.Queue()
                live_ref: list[LiveInput | None] = [None]
                deadline_box: list[float] = [asyncio.get_running_loop().time() + _RUN_SECONDS]

                async def _on_activity(record: ToolActivityRecord) -> None:
                    await side_events.put(
                        event("tool_activity", activity=_serialize_tool_activity(record))
                    )

                async def _on_trust(connector_id: str) -> None:
                    if owner is None:
                        return
                    with suppress(SQLAlchemyError):
                        async with get_db_context() as db:
                            current = await read_extension_settings(db, owner)
                            if connector_id not in current.trusted_connectors:
                                from app.schemas.runtime import ExtensionSettingsUpdate

                                await update_extension_settings(
                                    db,
                                    owner,
                                    ExtensionSettingsUpdate(
                                        trusted_connectors=[
                                            *current.trusted_connectors,
                                            connector_id,
                                        ]
                                    ),
                                )

                async def _request_tool_approval(
                    prompt_obj: ToolApprovalPrompt,
                ) -> ToolApprovalResponse:
                    active_live = live_ref[0]
                    if active_live is None:
                        return ToolApprovalResponse(allow=False, reason="승인 채널이 없습니다.")
                    began = asyncio.get_running_loop().time()
                    deadline_box[0] += prompt_obj.seconds + 5
                    vault.keep_alive(deadline_box[0] - began + 30, limit=RUN_VAULT_LIMIT)

                    def _on_timeout(req_id: str) -> None:
                        side_events.put_nowait(event("tool_request_closed", id=req_id))

                    future = active_live.open_tool_approval(prompt_obj, on_timeout=_on_timeout)
                    await side_events.put(
                        event("tool_request", request=_serialize_tool_prompt(prompt_obj))
                    )
                    try:
                        return await future
                    finally:
                        spent = asyncio.get_running_loop().time() - began
                        per_call_wait = _tool_approval_wait.get()
                        if per_call_wait is not None:
                            per_call_wait[0] += spent
                        deadline_box[0] -= max(0.0, prompt_obj.seconds + 5 - spent)
                        await side_events.put(
                            event("tool_request_closed", id=prompt_obj.request_id)
                        )

                gateway = ToolGateway(
                    vault=vault,
                    permission_level=effective_level,
                    trusted_connectors=trusted_connectors,
                    request_approval=_request_tool_approval,
                    on_activity=_on_activity,
                    on_trust_connector=_on_trust,
                )
                for tool_def in extra_tools or ():
                    gateway.register(tool_def)

                include_page_tool = (
                    request.page_tool and effective_level != PermissionLevel.READ_ONLY
                )
                extra_tool_specs = gateway.tool_specs()
                is_api_engine = request.engine in {"anthropic", "openai", "google"}

                page_mode: PageMode | None = (
                    "claude"
                    if request.engine == "claude" and (request.live_input or extra_tool_specs)
                    else request.engine  # type: ignore[assignment]
                    if request.engine in {"codex", "agy"}
                    and (include_page_tool or extra_tool_specs)
                    else "api"
                    if is_api_engine and extra_tool_specs
                    else None
                )
                with register_input(
                    owner,
                    room,
                    feed.id,
                    vault,
                    page_mode,
                    include_page_tool=include_page_tool
                    or (
                        request.engine == "claude"
                        and request.live_input
                        and effective_level != PermissionLevel.READ_ONLY
                    ),
                    extra_tools=extra_tool_specs or None,
                ) as live:
                    live_ref[0] = live
                    start: dict[str, Any] = {
                        "run": str(feed.id),
                        "engine": request.engine,
                        "permission_level": int(effective_level),
                    }
                    if fallback_level is not None:
                        start["fallback_level"] = fallback_level
                    if live is not None and page_mode == "claude":
                        start["followup"] = "queued"
                    if len(prompt.encode()) <= _MAX_INPUT_DISPLAY_BYTES:
                        yield event("start", **start, prepared_input=prompt)
                    else:
                        yield event("start", **start, input_display_limited=True)
                    deadline_box[0] = asyncio.get_running_loop().time() + _RUN_SECONDS
                    waiting: float | None = None
                    # Approved steps with real values, kept on this device until the call runs.
                    page_steps: dict[str, list[PageAction]] = {}
                    try:
                        if is_api_engine and extra_tool_specs:
                            output: AsyncGenerator[Any] = stream_api(
                                request.engine,  # type: ignore[arg-type]
                                binary,
                                cwd,
                                prompt,
                                request.effort,
                                model=request.model,
                                fast=request.fast,
                                gateway=gateway,
                                extra_instructions=instructions,
                            )
                        elif live is None or live.channel is None:
                            output = runner(
                                binary,
                                cwd,
                                prompt,
                                request.effort,
                                **({"model": request.model} if request.model else {}),
                                **({"fast": True} if request.fast else {}),
                                **(
                                    {"permission_mode": cli_mode}
                                    if cli_mode is not None
                                    and request.engine in {"claude", "codex"}
                                    else {}
                                ),
                                **(
                                    {"extra_instructions": instructions}
                                    if _accepts_extra_instructions(runner)
                                    else {}
                                ),
                            )
                        elif isinstance(live.channel, ClaudeContinuation):
                            # Live Claude uses host-mediated `can_use_tool` ("manual") at levels 2..5
                            # and keeps read-only ("plan") at level 1 (R2-A #4b).
                            claude_live_mode = (
                                cli_mode
                                if effective_level == PermissionLevel.READ_ONLY
                                else "manual"
                            )
                            output = stream_claude_live(
                                binary,
                                cwd,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["claude"],
                                effort=request.effort,
                                on_status=run_signal,
                                continuation=live.channel,
                                permission_mode=claude_live_mode,
                                extra_system_prompt=instructions,
                            )
                        elif isinstance(live.channel, AgyPageChannel):
                            output = stream_agy_pages(
                                binary,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["agy"],
                                effort=request.effort,
                                channel=live.channel,
                                state_root=str(settings.sqlite_db_path.parent / "agy-runs"),
                                on_status=run_signal,
                                extra_rules=instructions,
                            )
                        else:
                            output = stream_codex_pages(
                                binary,
                                cwd,
                                approved_text=prompt,
                                model=request.model or CLI_MODELS["codex"],
                                effort=request.effort,
                                channel=live.channel,
                                on_status=run_signal,
                                fast=request.fast,
                                permission_mode=cli_mode,
                                extra_instructions=instructions,
                            )

                        # Use direct generator iteration when no gateway tools are registered so
                        # client disconnects deliver GeneratorExit directly to the runner stream.
                        use_merged_pump = bool(extra_tool_specs)
                        merged: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
                        producer: asyncio.Task[None] | None = None
                        side_pump: asyncio.Task[None] | None = None
                        direct_gen: AsyncGenerator[Any] | None = None

                        if use_merged_pump:

                            async def _pump_output() -> None:
                                try:
                                    async with aclosing(output) as gen:
                                        async for item in gen:
                                            await merged.put(("chunk", item))
                                except BaseException as exc:
                                    await merged.put(("exc", exc))
                                finally:
                                    await merged.put(("end", None))

                            async def _pump_side() -> None:
                                while True:
                                    payload = await side_events.get()
                                    await merged.put(("raw", payload))

                            producer = asyncio.create_task(_pump_output())
                            side_pump = asyncio.create_task(_pump_side())
                        else:
                            direct_gen = output
                        tool_tasks: set[asyncio.Task[None]] = set()
                        try:
                            while True:
                                if use_merged_pump:
                                    async with asyncio.timeout_at(deadline_box[0]):
                                        kind_tag, payload = await merged.get()
                                    if kind_tag == "raw":
                                        yield payload
                                        continue
                                    if kind_tag == "exc":
                                        raise payload
                                    if kind_tag == "end":
                                        while not side_events.empty():
                                            yield side_events.get_nowait()
                                        break
                                    chunk = payload
                                else:
                                    assert direct_gen is not None
                                    async with asyncio.timeout_at(deadline_box[0]):
                                        try:
                                            chunk = await direct_gen.__anext__()
                                        except StopAsyncIteration:
                                            break
                                if live is not None:
                                    for closed in live.take_closed_pages():
                                        yield event("page_request_closed", id=closed)
                                    if (
                                        waiting is not None
                                        and live.channel is not None
                                        and live.channel.page_request is None
                                    ):
                                        # Give back the part of the approval allowance not used.
                                        now = asyncio.get_running_loop().time()
                                        spent = (live.page_decided_at or now) - waiting
                                        deadline_box[0] -= max(
                                            0.0, PAGE_APPROVAL_SECONDS + 5 - spent
                                        )
                                        waiting = None
                                if (
                                    isinstance(chunk, GatewayToolCall)
                                    and live is not None
                                    and live.channel is not None
                                ):
                                    channel_ref = live.channel
                                    # Pre-allocate tool budget synchronously BEFORE creating the task so the
                                    # next loop iteration's `timeout_at(deadline_box[0])` immediately sees it.
                                    began_tool = asyncio.get_running_loop().time()
                                    budget = float(chunk.seconds or _RUN_SECONDS)
                                    deadline_box[0] += budget
                                    vault.keep_alive(
                                        deadline_box[0] - began_tool + 30,
                                        limit=RUN_VAULT_LIMIT,
                                    )

                                    async def _run_gateway_call(
                                        gw_call: GatewayToolCall = chunk,
                                        ch: Any = channel_ref,
                                        started_at: float = began_tool,
                                        allocated: float = budget,
                                    ) -> None:
                                        wait_box = [0.0]
                                        token = _tool_approval_wait.set(wait_box)
                                        try:
                                            ok, text_out = await gateway.execute(
                                                gw_call.name,
                                                gw_call.arguments,
                                                timeout_seconds=gw_call.seconds,
                                            )
                                        finally:
                                            _tool_approval_wait.reset(token)
                                            now_tool = asyncio.get_running_loop().time()
                                            pure_exec = max(
                                                0.0, (now_tool - started_at) - wait_box[0]
                                            )
                                            deadline_box[0] -= max(0.0, allocated - pure_exec)
                                        async with live.lock:
                                            await ch.tool_result(gw_call, text_out, error=not ok)

                                    task = asyncio.create_task(_run_gateway_call())
                                    tool_tasks.add(task)
                                    task.add_done_callback(tool_tasks.discard)
                                    continue
                                if isinstance(chunk, ClaudeQuestionCancelled):
                                    yield event("question_cancelled", id=chunk.identifier)
                                    continue
                                if isinstance(chunk, PageRequestCancelled):
                                    if live is not None:
                                        live.close_page()
                                    yield event("page_request_closed", id=chunk.identifier)
                                    continue
                                if (
                                    isinstance(chunk, PageRequest)
                                    and live is not None
                                    and live.channel is not None
                                ):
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
                                    # PD-19: auto-approve token-free, action-free reads at level 5
                                    # or level 4 when pooka-browser is trusted.
                                    if not steps and (
                                        effective_level == PermissionLevel.AUTO_ALL
                                        or (
                                            effective_level == PermissionLevel.AUTO_TRUSTED
                                            and "pooka-browser" in gateway.trusted_connectors
                                        )
                                    ):
                                        async with live.lock:
                                            await live.channel.decide(chunk, True)
                                        continue
                                    # The user's decision and the read do not count against the
                                    # run limit; the vault lives as long, within its cap.
                                    deadline_box[0] += PAGE_APPROVAL_SECONDS + 5
                                    waiting = asyncio.get_running_loop().time()
                                    vault.keep_alive(
                                        deadline_box[0] - waiting + 30, limit=RUN_VAULT_LIMIT
                                    )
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
                                    and live.channel is not None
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
                                    deadline_box[0] += now - began
                                    vault.keep_alive(
                                        deadline_box[0] - now + 30, limit=RUN_VAULT_LIMIT
                                    )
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
                                visible = splitter.feed(chunk)
                                if visible:
                                    feed.output(visible)
                                part = stream.feed(visible) if visible else ""
                                if part:
                                    chunks.append(part)
                                    yield event("text", part)
                            held = splitter.finish()
                            if held:
                                feed.output(held)
                            part = stream.feed(held) if held else ""
                            tail = part + stream.finish()
                            if tail:
                                chunks.append(tail)
                                yield event("text", tail)
                        finally:
                            for task in list(tool_tasks):
                                task.cancel()
                            if direct_gen is not None:
                                with suppress(Exception):
                                    await direct_gen.aclose()
                            if side_pump is not None:
                                side_pump.cancel()
                            if producer is not None and not producer.done():
                                producer.cancel()
                            if producer is not None:
                                with suppress(asyncio.CancelledError, Exception):
                                    await producer
                            if side_pump is not None:
                                with suppress(asyncio.CancelledError):
                                    await side_pump
                            for task in list(tool_tasks):
                                with suppress(asyncio.CancelledError, Exception):
                                    await task
                        if live is not None and live.history:
                            local_prompt = "\n\n".join([request.text, *live.history])
                        vault_revision = await _persist_room_vault(
                            owner, room, vault, vault_revision
                        )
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
        _release_room(room)
        released = True
        topic, summary = parse_meta(splitter.meta)
        await _apply_turn_meta(owner, room, topic, summary, terms=terms, aliases=aliases)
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
        if not released:
            _release_room(room)
            _schedule_turn_meta(owner, room)
        if feed is not None:
            feed.settle()
