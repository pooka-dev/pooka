"""Per-chat workspace layout, switching, LRU eviction, and PD-30 cleanup (Phase 1, F10/F11)."""

import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from pipeline.privacy.document import token_shaped
from pipeline.privacy.normalization import strip_ignorable_with_offsets
from pipeline.privacy.rules import detect

logger = logging.getLogger(__name__)

DEFAULT_FILES_LIMIT_BYTES = 10_000_000_000  # 10 GB decimal (PD-28)
_MARKER = ".pooka-chat"
# Folders and entries named by `YYMMDD-hash_topic` record this version; older managed folders
# are removed after the update (PD-37, PD-42).
NAME_FORMAT_VERSION = 2
_TOPIC_MAX = 20
_INVALID_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]+')
_TOKEN_SHAPE = re.compile(r"\[[^\[\]\n]{0,40}#[^\[\]\n]{0,16}\]")
_RESERVED_NAMES = frozenset({".", "..", "context", "files", "downloads"})
_SYSTEM_DIRS_POSIX = frozenset(
    {
        "/",
        "/System",
        "/Library",
        "/Applications",
        "/usr",
        "/etc",
        "/var",
        "/bin",
        "/sbin",
        "/private",
        "/private/etc",
        "/private/var",
    }
)
_CLOUD_SYNC_MARKERS = (
    "mobile documents",
    "clouddocs",
    "icloud",
    "dropbox",
    "google drive",
    "googledrive",
    "my drive",
    "onedrive",
)


def default_workspace_root(configured_path: str | None = None) -> Path:
    """Return the user's configured default workspace root, or ``~/pooka``."""
    if configured_path and configured_path.strip():
        return Path(configured_path).expanduser().resolve()
    return (Path.home() / "pooka").resolve()


def sanitize_chat_folder_name(title: str | None, fallback_id: UUID | str) -> str:
    """Create a filesystem-safe folder / context file stem from a conversation title."""
    raw = (title or "").strip()
    cleaned = _INVALID_NAME.sub("_", raw).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)[:80].strip(" .")
    if not cleaned or cleaned in {".", "..", "context", "files", "downloads"}:
        return f"chat-{str(fallback_id)[:8]}"
    return cleaned


def is_cloud_synced_folder(path: Path) -> bool:
    """Detect whether ``path`` sits inside a known cloud-sync folder (iCloud/Dropbox/Drive/OneDrive)."""
    lowered = str(path.expanduser().resolve()).lower()
    parts = [p.lower() for p in path.expanduser().resolve().parts]
    return any(marker in lowered or marker in parts for marker in _CLOUD_SYNC_MARKERS)


_POSIX_FORBIDDEN_ROOTS = (
    "/System",
    "/Library",
    "/Applications",
    "/usr",
    "/etc",
    "/private/etc",
    "/private/var/db",
    "/private/var/log",
    "/private/var/root",
    "/private/var/run",
    "/var/db",
    "/var/log",
    "/var/root",
    "/var/run",
    "/bin",
    "/sbin",
)


def _is_forbidden_os_dir(resolved: Path) -> bool:
    if str(resolved) in _SYSTEM_DIRS_POSIX or str(resolved) in ("/var", "/private/var", "/private"):
        return True
    for sys_root in _POSIX_FORBIDDEN_ROOTS:
        sys_path = Path(sys_root)
        if resolved == sys_path or sys_path in resolved.parents:
            return True
    if os.name == "nt":
        win_root = os.environ.get("SYSTEMROOT", r"C:\Windows").lower()
        prog = os.environ.get("PROGRAMFILES", r"C:\Program Files").lower()
        prog86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)").lower()
        low = str(resolved).lower()
        if low.startswith(win_root) or low.startswith(prog) or low.startswith(prog86):
            return True
    return False


def _is_forbidden_workspace(
    candidate: Path,
    *,
    default_root: Path,
    app_data_dir: Path | None = None,
) -> str | None:
    """Return error reason if ``candidate`` cannot be chosen as a workspace (F10/F11 + Rule 1)."""
    resolved = candidate.expanduser().resolve()
    home = Path.home().resolve()
    data_dir = (app_data_dir or settings.sqlite_db_path.parent).resolve()

    if resolved == resolved.parent:
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    if resolved == home:
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    if _is_forbidden_os_dir(resolved):
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    # App data directory and its children/parents
    if resolved == data_dir or data_dir in resolved.parents or resolved in data_dir.parents:
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    # Rule 1: {default_workspace} itself, its parents, AND any descendant inside default_root
    def_res = default_root.resolve()
    if resolved == def_res or resolved in def_res.parents or def_res in resolved.parents:
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    # Rule 1: another chat's managed workspace root itself
    if (resolved / _MARKER).is_file():
        marker = _read_marker(resolved)
        if marker.get("managed"):
            return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    # Rule 1: another chat's managed subfolders (context/, files/, downloads/)
    if resolved.name in {"context", "files", "downloads"} and (resolved.parent / _MARKER).is_file():
        return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    for parent in resolved.parents:
        if parent.name in {"context", "files", "downloads"} and (parent.parent / _MARKER).is_file():
            return "이 폴더는 워크스페이스로 선택할 수 없습니다"
    return None


def validate_workspace_choice(
    candidate: Path,
    *,
    default_root: Path,
    is_default_root_target: bool = False,
    app_data_dir: Path | None = None,
) -> Path:
    """Validate a workspace folder selection and raise BadRequestError if forbidden."""
    resolved = candidate.expanduser().resolve()
    if is_default_root_target:
        # For changing default workspace itself, exclude root/home/system/app-data (POSIX & Windows)
        home = Path.home().resolve()
        data_dir = (app_data_dir or settings.sqlite_db_path.parent).resolve()
        if (
            resolved == resolved.parent
            or resolved in (home, data_dir)
            or _is_forbidden_os_dir(resolved)
            or data_dir in resolved.parents
            or resolved in data_dir.parents
        ):
            raise BadRequestError(message="이 폴더는 워크스페이스로 선택할 수 없습니다")
        return resolved

    reason = _is_forbidden_workspace(resolved, default_root=default_root, app_data_dir=app_data_dir)
    if reason is not None:
        raise BadRequestError(message=reason)
    return resolved


def _read_marker(folder: Path) -> dict[str, Any]:
    marker = folder / _MARKER
    if not marker.is_file():
        return {"chats": {}, "managed": False}
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            chats = data.get("chats")
            read: dict[str, Any] = {
                "chats": chats if isinstance(chats, dict) else {},
                "managed": bool(data.get("managed", False)),
            }
            if data.get("format") == NAME_FORMAT_VERSION:
                read["format"] = NAME_FORMAT_VERSION
            return read
    except (OSError, ValueError):
        pass
    return {"chats": {}, "managed": False}


def _write_marker(folder: Path, data: dict[str, Any]) -> None:
    """Replace `.pooka-chat` atomically so a reader never sees a half-written marker."""
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".pooka-chat.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2))
        os.replace(tmp, folder / _MARKER)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _unique_dest(dst_dir: Path, name: str) -> Path:
    dest = dst_dir / name
    if not dest.exists():
        return dest
    stem = Path(name).stem
    suffix = Path(name).suffix
    idx = 2
    while (dst_dir / f"{stem} ({idx}){suffix}").exists():
        idx += 1
    return dst_dir / f"{stem} ({idx}){suffix}"


# One lock per chat: a rename from the API and the post-reply update run on different threads.
_ROOM_LOCKS: dict[UUID, threading.Lock] = {}
_ROOM_LOCKS_GUARD = threading.Lock()


def folder_lock(folder: Path) -> threading.RLock:
    """The lock guarding one folder's `.pooka-chat`; take it after any chat lock."""
    return _folder_lock(folder)


def room_lock(room: UUID) -> threading.Lock:
    """The per-chat lock for its folder entry; take it before any folder lock."""
    return _room_lock(room)


_FOLDER_LOCKS: dict[str, threading.RLock] = {}


def _folder_lock(folder: Path) -> threading.RLock:
    """Lock for one folder's `.pooka-chat`: chats sharing a user folder update the same file."""
    key = str(folder.expanduser().resolve())
    with _ROOM_LOCKS_GUARD:
        return _FOLDER_LOCKS.setdefault(key, threading.RLock())


@contextlib.contextmanager
def _folders_lock(*folders: Path | None) -> Generator[None]:
    """Lock several folders' markers in a fixed order so two moves cannot deadlock."""
    locks = {str(f.expanduser().resolve()): _folder_lock(f) for f in folders if f is not None}
    with contextlib.ExitStack() as stack:
        for key in sorted(locks):
            stack.enter_context(locks[key])
        yield


def _room_lock(room: UUID) -> threading.Lock:
    with _ROOM_LOCKS_GUARD:
        return _ROOM_LOCKS.setdefault(room, threading.Lock())


def _remove_known(text: str, known_values: Iterable[str]) -> str:
    cleaned_values: set[str] = set()
    for raw in known_values:
        if not raw:
            continue
        stripped, _ = strip_ignorable_with_offsets(raw)
        if len(stripped.strip()) >= 2:
            cleaned_values.add(stripped)
    for value in sorted(cleaned_values, key=len, reverse=True):
        text = re.sub(re.escape(value), " ", text, flags=re.IGNORECASE)
    return text


def _merge_spans(spans: Iterable[tuple[int, int, str]]) -> list[tuple[int, int]]:
    ordered = sorted((s, e) for s, e, _kind in spans if e > s)
    merged: list[tuple[int, int]] = []
    for start, stop in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
        else:
            merged.append((start, stop))
    return merged


def _context_stems(folder: Path, *, exclude: str | None = None) -> list[str]:
    ctx = folder / "context"
    if not ctx.is_dir() or ctx.is_symlink():
        return []
    stems: list[str] = []
    try:
        for child in ctx.iterdir():
            if child.suffix.lower() == ".md" and child.stem and child.stem != exclude:
                stems.append(child.stem)
    except OSError:
        return []
    return stems


def topic_suffix(
    text: str | None,
    *,
    known_values: Iterable[str] | None = (),
    find_names: Callable[[str], list[tuple[int, int, str]]] | None = None,
) -> str | None:
    """Shorten a topic or chat title into the folder suffix, or None when it cannot be used.

    ``known_values=None`` means the chat's masked values could not be read: no suffix.

    Values already masked in this chat (``known_values``: the room vault and aliases), names the
    local detector finds, tokens, digits and characters not allowed in file names are removed;
    the rest is checked again and dropped entirely when anything is still detected (PD-39, PD-43).
    """
    if not text or known_values is None:
        return None
    stripped, _ = strip_ignorable_with_offsets(text)
    cleaned = _remove_known(stripped, known_values)
    try:
        if find_names is not None:
            for start, stop in reversed(_merge_spans(find_names(cleaned))):
                cleaned = cleaned[:start] + " " + cleaned[stop:]
    except Exception:
        # A detector that cannot answer never lets a possible name reach the disk.
        return None
    cleaned = _TOKEN_SHAPE.sub(" ", cleaned)
    cleaned = re.sub(r"\d", "", cleaned)
    cleaned = _INVALID_NAME.sub(" ", cleaned)
    cleaned = re.sub(r"\.{2,}|…", " ", cleaned)
    cleaned = re.sub(r"\s+", "-", cleaned.strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-. ")
    cleaned = cleaned[:_TOPIC_MAX].strip("-. ")
    if not cleaned or cleaned.lower() in _RESERVED_NAMES:
        return None
    probe = cleaned.replace("-", " ")
    try:
        found_name = find_names is not None and bool(find_names(probe))
    except Exception:
        return None
    if token_shaped(cleaned) or detect(probe) or found_name:
        return None
    return cleaned


def _safe_name(name: Any) -> bool:
    return (
        isinstance(name, str)
        and 0 < len(name) <= 200
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
        and ".." not in name
        and not _INVALID_NAME.search(name)
    )


def _date_part(started_at: datetime | None) -> str:
    moment = started_at or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone().strftime("%y%m%d")


def _base_taken(names: list[str], base: str) -> bool:
    return any(name == base or name.startswith(base + "_") for name in names)


def _allocate_base(room: UUID, started_at: datetime | None, taken: list[str]) -> str:
    """`YYMMDD-hash` with the room id's first 4 hex digits, lengthened while another name uses it."""
    date = _date_part(started_at)
    hex_id = room.hex
    for width in range(4, len(hex_id) + 1):
        base = f"{date}-{hex_id[:width]}"
        if not _base_taken(taken, base):
            return base
    return f"{date}-{hex_id}"


def _named_for(room: UUID, name: str) -> bool:
    """Whether a folder name is this room's `YYMMDD-hash[_topic]` name."""
    return re.match(rf"^\d{{6}}-{room.hex[:4]}[0-9a-f]*(?:_|$)", name) is not None


def _entry_name(entry: dict[str, Any]) -> str:
    base = str(entry.get("base") or "")
    suffix = entry.get("suffix")
    return f"{base}_{suffix}" if base and isinstance(suffix, str) and suffix else base


def _new_entry(base: str) -> dict[str, Any]:
    return {
        "name": base,
        "base": base,
        "suffix": None,
        "topic_set": False,
        "format": NAME_FORMAT_VERSION,
        "files": [],
        "created_at": datetime.now(UTC).isoformat(),
    }


def _is_current_entry(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and entry.get("format") == NAME_FORMAT_VERSION
        and _safe_name(entry.get("base"))
        and _safe_name(entry.get("name"))
    )


def _other_names(marker: dict[str, Any], room: UUID) -> list[str]:
    return [
        str(e.get("name"))
        for key, e in marker["chats"].items()
        if key != str(room) and isinstance(e, dict) and e.get("name")
    ]


def _context_file(workspace: Path, name: str) -> Path | None:
    return workspace / "context" / f"{name}.md" if _safe_name(name) else None


def _legacy_context_file(workspace: Path, name: Any) -> Path | None:
    """Summary file of a pre-PD-37 entry: any single file name inside ``context/``."""
    if _safe_name(name):
        return workspace / "context" / f"{name}.md"
    if not isinstance(name, str) or not name or "/" in name or "\\" in name:
        return None
    if name in (".", "..") or "\x00" in name:
        return None
    context = (workspace / "context").resolve()
    candidate = workspace / "context" / f"{name}.md"
    return candidate if candidate.resolve().parent == context else None


def record_chat_owned_file(workspace: Path, room: UUID, rel_under_files: str) -> None:
    """Record a file created under ``files/`` as owned by ``room`` for PD-30 cleanup."""
    clean = rel_under_files.strip().replace("\\", "/").lstrip("/")
    if not clean:
        return
    with _room_lock(room), _folder_lock(workspace):
        if not workspace.is_dir():
            return
        marker = _read_marker(workspace)
        chats = marker["chats"]
        entry = chats.get(str(room))
        if not isinstance(entry, dict):
            # The chat was deleted (or never opened here); a late write must not bring it back.
            return
        owned = entry.get("files")
        if not isinstance(owned, list):
            owned = []
        if clean not in owned:
            owned.append(clean)
            entry["files"] = owned
            entry["updated_at"] = datetime.now(UTC).isoformat()
            _write_marker(workspace, marker)


def ensure_chat_workspace(
    *,
    room: UUID,
    title: str | None,
    configured_workspace: str | None,
    is_custom: bool,
    default_root: Path,
    started_at: datetime | None = None,
) -> tuple[Path, bool]:
    """Ensure the chat's workspace structure exists.

    Default-workspace chats get a POOKA folder named `YYMMDD-hash` (PD-37). A stored folder is
    kept when it is this room's current folder (by marker or by name); one that no longer exists
    or predates that format is replaced by a new folder. Returns
    ``(workspace_path, fell_back_to_default)``.
    """
    del title  # Chat titles are never written to disk (PD-37).
    fell_back = False
    target: Path | None = None
    managed = True
    if configured_workspace:
        candidate = Path(configured_workspace).expanduser()
        if is_custom:
            if candidate.exists():
                target = candidate.resolve()
                managed = False
            else:
                # F11: inaccessible custom workspace falls back to default workspace
                fell_back = True
        elif candidate.is_dir():
            current = _read_marker(candidate)
            if (
                current.get("format") == NAME_FORMAT_VERSION and str(room) in current["chats"]
            ) or _named_for(room, candidate.name):
                target = candidate.resolve()
    if target is None:
        target = _allocate_default_chat_dir(default_root, room, started_at)
        managed = True

    (target / "context").mkdir(parents=True, exist_ok=True)
    (target / "files").mkdir(parents=True, exist_ok=True)
    (target / "downloads").mkdir(parents=True, exist_ok=True)

    with _room_lock(room), _folder_lock(target):
        marker = _read_marker(target)
        changed = False
        if managed and (not marker.get("managed") or marker.get("format") != NAME_FORMAT_VERSION):
            marker["managed"] = True
            marker["format"] = NAME_FORMAT_VERSION
            changed = True
        entry = marker["chats"].get(str(room))
        if not _is_current_entry(entry):
            if managed:
                base = (
                    target.name.split("_", 1)[0] if _named_for(room, target.name) else target.name
                )
                fresh = _new_entry(base)
                if target.name != base:
                    fresh["suffix"] = target.name.split("_", 1)[1]
                    fresh["name"] = target.name
                    fresh["topic_set"] = True
            else:
                old_name = entry.get("name") if isinstance(entry, dict) else None
                taken = [
                    *_other_names(marker, room),
                    *_context_stems(
                        target, exclude=old_name if isinstance(old_name, str) else None
                    ),
                ]
                fresh = _new_entry(_allocate_base(room, started_at, taken))
                old_ctx = _legacy_context_file(target, old_name)
                new_ctx = _context_file(target, fresh["name"])
                if old_ctx is not None and (old_ctx.is_file() or old_ctx.is_symlink()):
                    try:
                        if new_ctx is None or new_ctx.exists() or old_ctx.is_symlink():
                            raise OSError("summary file cannot be renamed")
                        old_ctx.rename(new_ctx)
                    except OSError:
                        # Keep the old entry so the startup rename retries it (PD-48).
                        if changed:
                            _write_marker(target, marker)
                        return target, fell_back
            if isinstance(entry, dict) and isinstance(entry.get("files"), list):
                fresh["files"] = list(entry["files"])
            marker["chats"][str(room)] = fresh
            changed = True
        if changed:
            _write_marker(target, marker)
    return target, fell_back


def _allocate_default_chat_dir(default_root: Path, room: UUID, started_at: datetime | None) -> Path:
    default_root.mkdir(parents=True, exist_ok=True)
    taken: list[str] = []
    for child in default_root.iterdir():
        if not child.is_dir():
            continue
        if _named_for(room, child.name) and not _read_marker(child)["chats"].keys() - {str(room)}:
            return child
        taken.append(child.name)
    return default_root / _allocate_base(room, started_at, taken)


def write_chat_context_summary(
    workspace: Path, *, room: UUID, title: str | None, pseudonymized_summary: str
) -> Path:
    """Persist compact pseudonymized context summary into ``context/{chat_name}.md``."""
    del title
    marker = _read_marker(workspace)
    entry = marker["chats"].get(str(room))
    name = entry.get("name") if isinstance(entry, dict) else None
    ctx_file = _context_file(workspace, name) if isinstance(name, str) else None
    if ctx_file is None:
        taken = [*_other_names(marker, room), *_context_stems(workspace)]
        ctx_file = workspace / "context" / f"{_allocate_base(room, None, taken)}.md"
    ctx_file.parent.mkdir(parents=True, exist_ok=True)
    ctx_file.write_text(pseudonymized_summary.strip() + "\n", encoding="utf-8")
    return ctx_file


def read_chat_context_summary(workspace: Path, *, room: UUID) -> str | None:
    """This chat's stored pseudonymized summary, or None."""
    entry = _read_marker(workspace)["chats"].get(str(room))
    name = entry.get("name") if isinstance(entry, dict) else None
    ctx_file = _context_file(workspace, name) if isinstance(name, str) else None
    if ctx_file is None or not ctx_file.is_file() or ctx_file.is_symlink():
        return None
    text = ctx_file.read_text(encoding="utf-8", errors="replace").strip()
    return text or None


def _apply_suffix(
    workspace: Path,
    *,
    room: UUID,
    suffix: str | None,
    is_custom: bool,
    default_root: Path,
    set_topic: bool = False,
) -> Path:
    """Rename this chat's folder (standalone default only), then its summary file and entry.

    Nothing is renamed when the new name is taken or the folder/summary file cannot be moved: the
    previous name stays everywhere (PD-43).
    """
    if not workspace.is_dir():
        return workspace
    marker = _read_marker(workspace)
    entry = marker["chats"].get(str(room))
    if not _is_current_entry(entry):
        return workspace
    assert isinstance(entry, dict)
    old_name = str(entry["name"])
    new_name = f"{entry['base']}_{suffix}" if suffix else str(entry["base"])
    if not _safe_name(new_name):
        suffix, new_name = None, str(entry["base"])
    if new_name == old_name:
        if set_topic and not entry.get("topic_set"):
            entry["topic_set"] = True
            _write_marker(workspace, marker)
        return workspace
    if _base_taken(_other_names(marker, room), new_name):
        return workspace

    standalone = (
        not is_custom
        and marker.get("managed")
        and len(marker["chats"]) <= 1
        and workspace.parent.resolve() == default_root.resolve()
    )
    target = workspace
    if standalone and workspace.name != new_name:
        desired = default_root / new_name
        if desired.exists():
            return workspace
        try:
            workspace.rename(desired)
        except OSError:
            logger.warning("Could not rename the chat folder; keeping the previous name")
            return workspace
        target = desired

    old_ctx = _context_file(target, old_name)
    new_ctx = _context_file(target, new_name)
    if old_ctx is not None and old_ctx.is_file():
        if new_ctx is None or new_ctx.exists() or old_ctx.is_symlink():
            if target != workspace:
                with contextlib.suppress(OSError):
                    target.rename(workspace)
            return workspace
        try:
            old_ctx.rename(new_ctx)
        except OSError:
            logger.warning("Could not rename the chat summary file; keeping the previous name")
            if target != workspace:
                with contextlib.suppress(OSError):
                    target.rename(workspace)
            return workspace
    entry["suffix"] = suffix
    entry["name"] = new_name
    if set_topic:
        entry["topic_set"] = True
    entry["updated_at"] = datetime.now(UTC).isoformat()
    _write_marker(target, marker)
    return target


def rename_chat_workspace(
    workspace: Path,
    *,
    room: UUID,
    new_title: str,
    is_custom: bool,
    default_root: Path,
    running: bool | Callable[[], bool] = False,
    known_values: Iterable[str] | None = (),
    find_names: Callable[[str], list[tuple[int, int, str]]] | None = None,
) -> Path:
    """Apply a user-chosen chat title to the folder suffix (PD-43), or defer it while a reply runs (PD-45).

    Only the shortened suffix is kept, never the title itself.
    """
    if not workspace.is_dir():
        return workspace
    suffix = topic_suffix(new_title, known_values=known_values, find_names=find_names)
    with _room_lock(room), _folder_lock(workspace):
        if not workspace.is_dir():
            return workspace
        marker = _read_marker(workspace)
        entry = marker["chats"].get(str(room))
        if not _is_current_entry(entry):
            return workspace
        assert isinstance(entry, dict)
        is_active = running() if callable(running) else running
        if is_active:
            entry["topic_set"] = True
            entry["pending_rename"] = True
            entry["pending_suffix"] = suffix
            _write_marker(workspace, marker)
            return workspace
        entry.pop("pending_rename", None)
        entry.pop("pending_suffix", None)
        entry["topic_set"] = True
        _write_marker(workspace, marker)
        return _apply_suffix(
            workspace,
            room=room,
            suffix=suffix,
            is_custom=is_custom,
            default_root=default_root,
            set_topic=True,
        )


def apply_turn_meta(
    workspace: Path,
    *,
    room: UUID,
    topic: str | None,
    summary: str | None,
    is_custom: bool,
    default_root: Path,
    rename: bool = True,
    known_values: Iterable[str] | None = (),
    find_names: Callable[[str], list[tuple[int, int, str]]] | None = None,
) -> Path:
    """After a reply: apply a deferred rename, the first usable topic, then the summary.

    The topic is attached once, on the first reply whose topic survives `topic_suffix`; replies
    that end without a usable topic leave it for the next one. With ``rename=False`` (another
    reply of the chat is still running) only the summary is written (PD-39, PD-44, PD-45).
    """
    if not workspace.is_dir():
        return workspace
    # Name checks can call the local NER; run them before taking the chat lock.
    candidate = (
        topic_suffix(topic, known_values=known_values, find_names=find_names)
        if rename and topic
        else None
    )
    with _room_lock(room), _folder_lock(workspace):
        marker = _read_marker(workspace)
        entry = marker["chats"].get(str(room))
        if not _is_current_entry(entry):
            return workspace
        assert isinstance(entry, dict)
        if rename and entry.get("pending_rename"):
            pending = entry.get("pending_suffix")
            entry.pop("pending_rename", None)
            entry.pop("pending_suffix", None)
            _write_marker(workspace, marker)
            workspace = _apply_suffix(
                workspace,
                room=room,
                suffix=pending if isinstance(pending, str) and _safe_name(pending) else None,
                is_custom=is_custom,
                default_root=default_root,
                set_topic=True,
            )
        elif rename and not entry.get("topic_set") and candidate:
            workspace = _apply_suffix(
                workspace,
                room=room,
                suffix=candidate,
                is_custom=is_custom,
                default_root=default_root,
                set_topic=True,
            )
        if summary and summary.strip() and known_values is not None:
            try:
                write_chat_context_summary(
                    workspace, room=room, title=None, pseudonymized_summary=summary
                )
            except OSError:
                logger.warning("Could not write the chat summary; retrying after the next reply")
    return workspace


def switch_chat_workspace(
    *,
    room: UUID,
    title: str | None,
    old_workspace: Path | None,
    old_is_custom: bool,
    new_workspace: Path,
    new_is_custom: bool,
    started_at: datetime | None = None,
) -> tuple[Path, bool]:
    with _room_lock(room), _folders_lock(old_workspace, new_workspace):
        return _switch_chat_workspace_unlocked(
            room=room,
            title=title,
            old_workspace=old_workspace,
            old_is_custom=old_is_custom,
            new_workspace=new_workspace,
            new_is_custom=new_is_custom,
            started_at=started_at,
        )


def _switch_chat_workspace_unlocked(
    *,
    room: UUID,
    title: str | None,
    old_workspace: Path | None,
    old_is_custom: bool,
    new_workspace: Path,
    new_is_custom: bool,
    started_at: datetime | None = None,
) -> tuple[Path, bool]:
    """Move a chat's working files to ``new_workspace`` (F11).

    Returns ``(resolved_new_workspace, was_shared)``.
    """
    del title
    target = new_workspace.expanduser().resolve()
    (target / "context").mkdir(parents=True, exist_ok=True)
    (target / "files").mkdir(parents=True, exist_ok=True)
    (target / "downloads").mkdir(parents=True, exist_ok=True)

    new_marker = _read_marker(target)
    target_names = _other_names(new_marker, room)
    carried: dict[str, Any] | None = None
    was_shared = False
    transferred_files: list[str] = []
    same_folder = old_workspace is not None and old_workspace.resolve() == target

    if old_workspace is not None and not same_folder and old_workspace.is_dir():
        old_marker = _read_marker(old_workspace)
        old_chats = old_marker["chats"]
        was_shared = old_is_custom or len(old_chats) > 1
        old_entry = old_chats.pop(str(room), None)
        if _is_current_entry(old_entry):
            assert isinstance(old_entry, dict)
            carried = dict(old_entry)
        old_name = (
            str(old_entry.get("name"))
            if isinstance(old_entry, dict) and isinstance(old_entry.get("name"), str)
            else None
        )
        if carried is None or _base_taken(target_names, _entry_name(carried)):
            fresh = _new_entry(_allocate_base(room, started_at, target_names))
            if carried is not None:
                fresh["topic_set"] = bool(carried.get("topic_set"))
            carried = fresh

        old_ctx = _context_file(old_workspace, old_name) if old_name else None
        dst_ctx = _context_file(target, _entry_name(carried))
        if (
            old_ctx is not None
            and dst_ctx is not None
            and old_ctx.is_file()
            and not dst_ctx.exists()
        ):
            shutil.move(str(old_ctx), str(dst_ctx))

        def _move_tree_preserving_subdirs(src_file: Path, src_root: Path, dst_root: Path) -> str:
            rel_path = src_file.relative_to(src_root)
            dst_parent = dst_root / rel_path.parent
            dst_parent.mkdir(parents=True, exist_ok=True)
            dest = _unique_dest(dst_parent, rel_path.name)
            shutil.move(str(src_file), str(dest))
            return dest.relative_to(dst_root).as_posix()

        if not was_shared:
            # Standalone default chat: move files/ (preserving artifact subdirs) and downloads/
            for sub in ("files", "downloads"):
                src_dir = old_workspace / sub
                dst_dir = target / sub
                if src_dir.is_dir():
                    for item in list(src_dir.rglob("*")):
                        if item.is_file() and not item.is_symlink():
                            moved_rel = _move_tree_preserving_subdirs(item, src_dir, dst_dir)
                            if sub == "files":
                                transferred_files.append(moved_rel)
            # Only remove old default workspace if no unmoved user files remain (PD-30)
            leftovers = [
                p
                for sub in ("files", "downloads")
                if (old_workspace / sub).is_dir()
                for p in (old_workspace / sub).rglob("*")
                if p.is_file()
            ]
            if not leftovers:
                shutil.rmtree(old_workspace, ignore_errors=True)
            else:
                (old_workspace / _MARKER).unlink(missing_ok=True)
        else:
            # Shared/custom folder: move ONLY files tracked to this chat, preserving subdir layout (R2-A #8)
            owned_files = old_entry.get("files", []) if isinstance(old_entry, dict) else []
            for rel in owned_files:
                src = old_workspace / "files" / str(rel)
                if src.is_file():
                    moved_rel = _move_tree_preserving_subdirs(
                        src, old_workspace / "files", target / "files"
                    )
                    transferred_files.append(moved_rel)
            if old_chats:
                _write_marker(old_workspace, old_marker)
            else:
                (old_workspace / _MARKER).unlink(missing_ok=True)

    if not new_is_custom:
        new_marker["managed"] = True
        new_marker["format"] = NAME_FORMAT_VERSION
    existing_entry = new_marker["chats"].get(str(room))
    if same_folder and _is_current_entry(existing_entry):
        assert isinstance(existing_entry, dict)
        existing_entry["updated_at"] = datetime.now(UTC).isoformat()
    else:
        entry = carried or _new_entry(_allocate_base(room, started_at, target_names))
        entry["name"] = _entry_name(entry)
        entry["files"] = transferred_files
        entry["updated_at"] = datetime.now(UTC).isoformat()
        new_marker["chats"][str(room)] = entry
    _write_marker(target, new_marker)
    return target, was_shared


def move_default_workspace_root(old_root: Path, new_root: Path) -> None:
    """Move managed chat folders from ``old_root`` to ``new_root`` with rollback on failure (F10)."""
    src = old_root.expanduser().resolve()
    dst = new_root.expanduser().resolve()
    if src == dst:
        return
    dst.mkdir(parents=True, exist_ok=True)
    if not src.is_dir():
        return
    moved: list[tuple[Path, Path]] = []
    try:
        for entry in list(src.iterdir()):
            if not entry.is_dir() or not (entry / _MARKER).is_file():
                continue
            target = dst / entry.name
            if target.exists():
                raise OSError(f"대상 위치에 같은 이름의 폴더가 이미 있습니다: {entry.name}")
            shutil.move(str(entry), str(target))
            moved.append((entry, target))
    except Exception:
        # Rollback all moved folders
        for orig, target in reversed(moved):
            try:
                if target.exists() and not orig.exists():
                    shutil.move(str(target), str(orig))
            except OSError:
                logger.warning("Rollback failed for %s", target)
        raise BadRequestError(message="옮기지 못했습니다. 원래 위치를 그대로 씁니다.") from None


def cleanup_chat_workspace_on_delete(
    workspace: Path,
    *,
    room: UUID,
    is_custom: bool,
) -> None:
    with _room_lock(room), _folder_lock(workspace):
        return _cleanup_chat_workspace_on_delete_unlocked(workspace, room=room, is_custom=is_custom)


def _cleanup_chat_workspace_on_delete_unlocked(
    workspace: Path,
    *,
    room: UUID,
    is_custom: bool,
) -> None:
    """PD-30 workspace cleanup when a conversation is deleted.

    Never deletes ``downloads/`` or user-owned custom folders/files!
    """
    if not workspace.is_dir():
        return
    marker = _read_marker(workspace)
    chats = marker["chats"]
    entry = chats.pop(str(room), None)
    chat_name = (
        entry.get("name")
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
        else sanitize_chat_folder_name(None, room)
    )

    # Remove this chat's context file
    ctx_file = _legacy_context_file(workspace, chat_name)
    if ctx_file is not None:
        ctx_file.unlink(missing_ok=True)

    remaining = len(chats)
    if not is_custom and remaining == 0:
        # Standalone default workspace: clear files/, keep downloads/
        files_dir = workspace / "files"
        if files_dir.is_dir():
            shutil.rmtree(files_dir, ignore_errors=True)
        ctx_dir = workspace / "context"
        if ctx_dir.is_dir() and not any(ctx_dir.iterdir()):
            ctx_dir.rmdir()
        (workspace / _MARKER).unlink(missing_ok=True)
        dl_dir = workspace / "downloads"
        if dl_dir.is_dir() and not any(dl_dir.iterdir()):
            dl_dir.rmdir()
        if not any(workspace.iterdir()):
            workspace.rmdir()
        return

    # Shared or custom F11 workspace: remove only this chat's tracked files
    owned_files = entry.get("files", []) if isinstance(entry, dict) else []
    for rel in owned_files:
        (workspace / "files" / str(rel)).unlink(missing_ok=True)

    if remaining > 0:
        _write_marker(workspace, marker)
        return

    # Last chat leaving custom folder: remove marker & empty context/files only; keep folder & downloads
    (workspace / _MARKER).unlink(missing_ok=True)
    for sub in ("context", "files"):
        sub_dir = workspace / sub
        if sub_dir.is_dir() and not any(sub_dir.iterdir()):
            sub_dir.rmdir()


@dataclass(frozen=True)
class EvictionReport:
    files_bytes_before: int
    files_bytes_after: int
    downloads_bytes: int
    evicted_paths: tuple[str, ...]
    protected_over_limit: bool


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            with contextlib.suppress(OSError):
                total += item.stat().st_size
    return total


def enforce_files_lru_limit(
    roots: list[Path],
    *,
    limit_bytes: int = DEFAULT_FILES_LIMIT_BYTES,
    protected_paths: set[Path] | frozenset[Path] = frozenset(),
    active_workspace: Path | None = None,
) -> EvictionReport:
    """Enforce ``files/`` LRU cap across workspaces while never touching ``downloads/`` (PD-28)."""
    protected_resolved = {p.resolve() for p in protected_paths}
    active_resolved = active_workspace.resolve() if active_workspace is not None else None

    files_entries: list[tuple[float, int, Path, bool]] = []
    downloads_bytes = 0
    seen_roots: set[Path] = set()

    for root in roots:
        if not root.is_dir():
            continue
        r = root.resolve()
        if r in seen_roots:
            continue
        seen_roots.add(r)
        downloads_bytes += _dir_size(r / "downloads")
        files_dir = r / "files"
        if not files_dir.is_dir():
            continue
        is_active_chat = active_resolved is not None and r == active_resolved
        for item in files_dir.rglob("*"):
            if not item.is_file() or item.is_symlink():
                continue
            try:
                st = item.stat()
            except OSError:
                continue
            resolved_item = item.resolve()
            is_protected = (
                is_active_chat
                or resolved_item in protected_resolved
                or (
                    active_resolved is not None
                    and (active_resolved / "files" / "backups") in resolved_item.parents
                )
            )
            files_entries.append((st.st_atime, st.st_size, resolved_item, is_protected))

    total_before = sum(size for _, size, _, _ in files_entries)
    total_now = total_before
    evicted: list[str] = []

    if total_now > limit_bytes:
        evictable = sorted(
            (entry for entry in files_entries if not entry[3]),
            key=lambda e: e[0],
        )
        for _atime, size, path, _ in evictable:
            if total_now <= limit_bytes:
                break
            try:
                path.unlink(missing_ok=True)
                total_now -= size
                evicted.append(str(path))
            except OSError:
                continue

    protected_bytes = sum(size for _, size, _, prot in files_entries if prot)
    return EvictionReport(
        files_bytes_before=total_before,
        files_bytes_after=total_now,
        downloads_bytes=downloads_bytes,
        evicted_paths=tuple(evicted),
        protected_over_limit=protected_bytes > limit_bytes,
    )


_BACKUP_INDEX = ".pooka-backups.json"


def _clean_origin(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 1024:
        return None
    parts = Path(value).parts
    if value.startswith("/") or "\\" in value or not parts or ".." in parts:
        return None
    return value


def _backups_linked(workspace: Path) -> bool:
    """`files/` or `files/backups/` pointing elsewhere would put backups outside the workspace."""
    return (workspace / "files").is_symlink() or (workspace / "files" / "backups").is_symlink()


def unique_backup_path(backups_dir: Path, stem: str, suffix: str) -> Path:
    """`{stem}{suffix}` in ``backups_dir``, or `{stem}-N{suffix}` when that name is taken."""
    dest = backups_dir / f"{stem}{suffix}"
    idx = 2
    while dest.exists():
        dest = backups_dir / f"{stem}-{idx}{suffix}"
        idx += 1
    return dest


def _read_backup_index(backups_dir: Path) -> dict[str, str]:
    index = backups_dir / _BACKUP_INDEX
    if index.is_symlink() or not index.is_file():
        return {}
    try:
        raw = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {name: origin for name, value in raw.items() if (origin := _clean_origin(value))}


def record_backup_origin(workspace: Path, backup: Path, original_rel: str) -> None:
    """Remember where a backup came from so restoring puts it back there (PD-32).

    Best effort: a backup without an entry restores to `files/{original name}` as before.
    """
    origin = _clean_origin(Path(original_rel).as_posix())
    backups_dir = workspace / "files" / "backups"
    if origin is None or _backups_linked(workspace):
        return
    with _folder_lock(workspace):
        tmp: str | None = None
        try:
            if backup.parent.resolve() != backups_dir.resolve():
                return
            data = _read_backup_index(backups_dir)
            data[backup.name] = origin
            live = {entry.name for entry in backups_dir.iterdir()}
            data = {name: value for name, value in data.items() if name in live}
            fd, tmp = tempfile.mkstemp(prefix=".pooka-backups.", dir=backups_dir)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(data, ensure_ascii=False, indent=2))
            os.replace(tmp, backups_dir / _BACKUP_INDEX)
        except OSError:
            if tmp is not None:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
            logger.warning("Could not record a backup's original location.")


def restore_backup_file(workspace: Path, backup_name: str, target_rel: str) -> Path:
    """Restore a backup file from ``files/backups/`` to ``target_rel``, backing up current first."""
    if _backups_linked(workspace):
        raise BadRequestError(message="심볼릭 링크 경로에는 복원할 수 없습니다.")
    backups_dir = (workspace / "files" / "backups").resolve()
    backup_path = (backups_dir / Path(backup_name).name).resolve()
    if (
        Path(backup_name).name.startswith(".")
        or backups_dir not in backup_path.parents
        or not backup_path.is_file()
        or backup_path.is_symlink()
    ):
        raise NotFoundError(message="백업 파일을 찾을 수 없습니다.")
    clean = target_rel.strip().replace("\\", "/")
    parts = Path(clean).parts
    if not clean or not parts or clean.startswith("/") or ".." in parts:
        raise BadRequestError(message="워크스페이스 바깥 경로에는 복원할 수 없습니다.")
    # Reject symlinks on every path component before resolving (A4).
    cur = workspace
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise BadRequestError(message="심볼릭 링크 경로에는 복원할 수 없습니다.")
    # Case-insensitive protection for POOKA-managed metadata, context, downloads, artifacts, backups (R2-A #6).
    first_low = parts[0].lower()
    second_low = parts[1].lower() if len(parts) >= 2 else ""
    if (
        first_low in {_MARKER.lower(), "context", "downloads"}
        or first_low.startswith(".")
        or (first_low == "files" and second_low in {"artifacts", "backups"})
    ):
        raise BadRequestError(message="POOKA 관리 영역에는 백업을 덮어쓸 수 없습니다.")
    target = cur.resolve()
    ws_res = workspace.resolve()
    if ws_res not in target.parents:
        raise BadRequestError(message="워크스페이스 바깥 경로에는 복원할 수 없습니다.")
    # Same lock as the runner's workspace_write, so a write cannot slip between backup and copy.
    with _folder_lock(workspace):
        if target.is_file():
            ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            current_backup = unique_backup_path(
                backups_dir, f"{target.stem}-before-restore-{ts}", target.suffix
            )
            shutil.copy2(target, current_backup)
            record_backup_origin(workspace, current_backup, target.relative_to(ws_res).as_posix())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, target)
    return target


def _section_items(
    folder: Path, *, recursive: bool, skip: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    if not folder.is_dir():
        return []
    items: list[dict[str, Any]] = []
    entries = folder.rglob("*") if recursive else folder.iterdir()
    for entry in entries:
        rel = entry.relative_to(folder)
        if any(part.startswith(".") for part in rel.parts) or (rel.parts and rel.parts[0] in skip):
            continue
        if not entry.is_file() or entry.is_symlink():
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        items.append(
            {
                "name": entry.name,
                "dir": rel.parent.as_posix() if rel.parent.as_posix() != "." else "",
                "size": st.st_size,
                "modified_at": datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
            }
        )
    items.sort(key=lambda x: x["modified_at"], reverse=True)
    return items


def list_workspace_sections(workspace: Path) -> dict[str, list[dict[str, Any]]]:
    """List ``files`` (recursive, without backups), ``downloads`` and ``files/backups``.

    Each backup carries ``original``, the workspace-relative path it was taken from, when known.
    """
    return {
        "files": _section_items(workspace / "files", recursive=True, skip=frozenset({"backups"})),
        "downloads": _section_items(workspace / "downloads", recursive=False),
        "backups": _backup_items(workspace / "files" / "backups"),
    }


def _backup_items(backups_dir: Path) -> list[dict[str, Any]]:
    if _backups_linked(backups_dir.parent.parent):
        return []
    items = _section_items(backups_dir, recursive=False)
    origins = _read_backup_index(backups_dir)
    for item in items:
        item["original"] = origins.get(item["name"])
    return items


def resolve_section_file(
    workspace: Path, section: str, directory: str | None, name: str
) -> Path | None:
    """A regular file under ``files/`` or ``downloads/`` (optionally in a subdirectory), or None."""
    if section not in ("files", "downloads"):
        return None
    if "\x00" in name or (directory is not None and "\x00" in directory):
        return None
    if not name or Path(name).name != name or name.startswith("."):
        return None
    rel_dir = (directory or "").strip().replace("\\", "/").strip("/")
    parts = [p for p in rel_dir.split("/") if p] if rel_dir else []
    if any(p in (".", "..") or p.startswith(".") or ":" in p for p in parts):
        return None
    root = (workspace / section).resolve()
    cur = workspace / section
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            return None
    candidate = cur / name
    if candidate.is_symlink():
        return None
    resolved = candidate.resolve()
    if root not in resolved.parents or not resolved.is_file():
        return None
    return resolved


@dataclass(frozen=True)
class LegacyCleanup:
    removed: tuple[Path, ...]
    failed: tuple[Path, ...]


def _is_legacy_managed(folder: Path, known_rooms: set[str] | frozenset[str]) -> bool:
    marker_path = folder / _MARKER
    if (
        not folder.is_dir()
        or folder.is_symlink()
        or not marker_path.is_file()
        or marker_path.is_symlink()
    ):
        return False
    marker = _read_marker(folder)
    if marker.get("format") == NAME_FORMAT_VERSION or any(
        _is_current_entry(entry) for entry in marker["chats"].values()
    ):
        return False
    return bool(marker.get("managed")) and any(key in known_rooms for key in marker["chats"])


def _remove_keeping_marker(folder: Path) -> bool:
    """Delete a folder's contents first and its `.pooka-chat` last, so a folder that could not
    be fully removed is still recognized and retried on the next start."""
    complete = True
    for child in folder.iterdir():
        if child.name == _MARKER:
            continue
        try:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        except OSError:
            complete = False
    if not complete:
        return False
    try:
        (folder / _MARKER).unlink(missing_ok=True)
        folder.rmdir()
    except OSError:
        return False
    return True


def remove_legacy_chat_folders(
    default_root: Path, known_rooms: set[str] | frozenset[str]
) -> LegacyCleanup:
    """Delete POOKA-managed chat folders created before `YYMMDD-hash` naming (PD-42).

    The whole folder goes, ``downloads/`` included. Only folders whose `.pooka-chat` names a
    chat of this app's database are touched, so another install's folders and user-chosen
    folders stay. Folders that cannot be removed are reported and retried on the next start.
    """
    root = default_root.expanduser()
    if not root.is_dir() or root.is_symlink():
        return LegacyCleanup(removed=(), failed=())
    removed: list[Path] = []
    failed: list[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not _is_legacy_managed(child, known_rooms):
            continue
        if _remove_keeping_marker(child):
            removed.append(child)
        else:
            logger.warning("Could not remove a legacy chat folder; will retry on next start")
            failed.append(child)
    return LegacyCleanup(removed=tuple(removed), failed=tuple(failed))


def rename_legacy_entries(folder: Path, *, started_at: dict[str, datetime]) -> tuple[int, int]:
    """Give pre-PD-37 chat entries in a user-chosen folder a `YYMMDD-hash` name (PD-48).

    Renames only POOKA's summary file and the `.pooka-chat` entry name; folder, user files and
    summary contents stay as they are. Each entry is updated under its chat lock and then the
    folder lock (the order every marker writer uses). Returns ``(renamed, failed)``.
    """
    marker_path = folder / _MARKER
    if (
        not folder.is_dir()
        or folder.is_symlink()
        or not marker_path.is_file()
        or marker_path.is_symlink()
    ):
        return 0, 0
    marker = _read_marker(folder)
    if marker.get("managed"):
        return 0, 0
    renamed = failed = 0
    for key in list(marker["chats"]):
        if key not in started_at:
            continue
        try:
            room = UUID(key)
        except ValueError:
            continue
        with _room_lock(room), _folder_lock(folder):
            current = _read_marker(folder)
            entry = current["chats"].get(key)
            if entry is None or _is_current_entry(entry):
                continue
            old_name = entry.get("name") if isinstance(entry, dict) else None
            taken = [
                *_other_names(current, room),
                *_context_stems(folder, exclude=old_name if isinstance(old_name, str) else None),
            ]
            base = _allocate_base(room, started_at[key], taken)
            fresh = _new_entry(base)
            if isinstance(entry, dict) and isinstance(entry.get("files"), list):
                fresh["files"] = list(entry["files"])
            old_ctx = _legacy_context_file(folder, old_name)
            new_ctx = _context_file(folder, base)
            moved = False
            if old_ctx is not None and old_ctx.is_file():
                try:
                    if old_ctx.is_symlink() or new_ctx is None or new_ctx.exists():
                        raise OSError("summary file name is taken")
                    old_ctx.rename(new_ctx)
                    moved = True
                except OSError:
                    failed += 1
                    continue
            current["chats"][key] = fresh
            try:
                _write_marker(folder, current)
            except OSError:
                if moved and old_ctx is not None and new_ctx is not None:
                    with contextlib.suppress(OSError):
                        new_ctx.rename(old_ctx)
                failed += 1
                continue
            renamed += 1
    return renamed, failed
