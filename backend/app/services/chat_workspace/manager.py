"""Per-chat workspace layout, switching, LRU eviction, and PD-30 cleanup (Phase 1, F10/F11)."""

import contextlib
import json
import logging
import os
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError

logger = logging.getLogger(__name__)

DEFAULT_FILES_LIMIT_BYTES = 10_000_000_000  # 10 GB decimal (PD-28)
_MARKER = ".pooka-chat"
_INVALID_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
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
            return {
                "chats": chats if isinstance(chats, dict) else {},
                "managed": bool(data.get("managed", False)),
            }
    except (OSError, ValueError):
        pass
    return {"chats": {}, "managed": False}


def _write_marker(folder: Path, data: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / _MARKER).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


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


def record_chat_owned_file(workspace: Path, room: UUID, rel_under_files: str) -> None:
    """Record a file created under ``files/`` as owned by ``room`` for PD-30 cleanup."""
    clean = rel_under_files.strip().replace("\\", "/").lstrip("/")
    if not clean:
        return
    marker = _read_marker(workspace)
    chats = marker["chats"]
    entry = chats.get(str(room))
    if not isinstance(entry, dict):
        entry = {
            "name": sanitize_chat_folder_name(None, room),
            "files": [],
            "updated_at": datetime.now(UTC).isoformat(),
        }
        chats[str(room)] = entry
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
) -> tuple[Path, bool]:
    """Ensure the chat's workspace structure exists.

    Returns ``(workspace_path, fell_back_to_default)``.
    """
    fell_back = False
    if configured_workspace:
        candidate = Path(configured_workspace).expanduser()
        if is_custom and not candidate.exists():
            # F11: inaccessible custom workspace falls back to default workspace
            fell_back = True
            target = _allocate_default_chat_dir(default_root, room, title)
            managed = True
        else:
            target = candidate.resolve()
            managed = not is_custom
    else:
        target = _allocate_default_chat_dir(default_root, room, title)
        managed = True

    (target / "context").mkdir(parents=True, exist_ok=True)
    (target / "files").mkdir(parents=True, exist_ok=True)
    (target / "downloads").mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_chat_folder_name(title, room)
    marker = _read_marker(target)
    if managed:
        marker["managed"] = True
    chats = marker["chats"]
    if str(room) not in chats:
        chats[str(room)] = {
            "name": safe_name,
            "files": [],
            "created_at": datetime.now(UTC).isoformat(),
        }
        _write_marker(target, marker)
    return target, fell_back


def _allocate_default_chat_dir(default_root: Path, room: UUID, title: str | None) -> Path:
    default_root.mkdir(parents=True, exist_ok=True)
    base = sanitize_chat_folder_name(title, room)
    candidate = default_root / base
    if candidate.exists():
        marker = _read_marker(candidate)
        if str(room) in marker["chats"]:
            return candidate
        idx = 2
        while (default_root / f"{base} ({idx})").exists():
            m = _read_marker(default_root / f"{base} ({idx})")
            if str(room) in m["chats"]:
                return default_root / f"{base} ({idx})"
            idx += 1
        candidate = default_root / f"{base} ({idx})"
    return candidate


def write_chat_context_summary(
    workspace: Path, *, room: UUID, title: str | None, pseudonymized_summary: str
) -> Path:
    """Persist compact pseudonymized context summary into ``context/{chat_name}.md``."""
    safe_name = sanitize_chat_folder_name(title, room)
    marker = _read_marker(workspace)
    entry = marker["chats"].get(str(room))
    if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]:
        safe_name = entry["name"]
    ctx_dir = workspace / "context"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    ctx_file = ctx_dir / f"{safe_name}.md"
    ctx_file.write_text(pseudonymized_summary.strip() + "\n", encoding="utf-8")
    return ctx_file


def rename_chat_workspace(
    workspace: Path,
    *,
    room: UUID,
    new_title: str,
    is_custom: bool,
    default_root: Path,
) -> Path:
    """Rename standalone default chat folder, or rename only `context/{name}.md` when shared/custom."""
    if not workspace.is_dir():
        return workspace
    marker = _read_marker(workspace)
    chats = marker["chats"]
    old_entry = chats.get(str(room), {})
    old_name = old_entry.get("name") if isinstance(old_entry, dict) else None
    new_name = sanitize_chat_folder_name(new_title, room)

    if old_name and old_name != new_name:
        old_ctx = workspace / "context" / f"{old_name}.md"
        new_ctx = workspace / "context" / f"{new_name}.md"
        if old_ctx.is_file() and not new_ctx.exists():
            old_ctx.rename(new_ctx)

    if isinstance(old_entry, dict):
        old_entry["name"] = new_name
        chats[str(room)] = old_entry
    else:
        chats[str(room)] = {"name": new_name, "files": []}
    _write_marker(workspace, marker)

    # Standalone default-workspace chat renames its folder too
    if not is_custom and len(chats) <= 1 and workspace.parent.resolve() == default_root.resolve():
        desired = default_root / new_name
        if desired != workspace and not desired.exists():
            workspace.rename(desired)
            return desired
    return workspace


def switch_chat_workspace(
    *,
    room: UUID,
    title: str | None,
    old_workspace: Path | None,
    old_is_custom: bool,
    new_workspace: Path,
    new_is_custom: bool,
) -> tuple[Path, bool]:
    """Move a chat's working files to ``new_workspace`` (F11).

    Returns ``(resolved_new_workspace, was_shared)``.
    """
    target = new_workspace.expanduser().resolve()
    (target / "context").mkdir(parents=True, exist_ok=True)
    (target / "files").mkdir(parents=True, exist_ok=True)
    (target / "downloads").mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_chat_folder_name(title, room)
    final_name = safe_name
    was_shared = False
    transferred_files: list[str] = []
    same_folder = old_workspace is not None and old_workspace.resolve() == target

    if old_workspace is not None and not same_folder and old_workspace.is_dir():
        old_marker = _read_marker(old_workspace)
        old_chats = old_marker["chats"]
        was_shared = old_is_custom or len(old_chats) > 1
        old_entry = old_chats.pop(str(room), None)
        old_name = (
            old_entry.get("name")
            if isinstance(old_entry, dict) and isinstance(old_entry.get("name"), str)
            else safe_name
        )

        # Move this chat's context file safely without clobbering another chat's same-named context
        old_ctx = old_workspace / "context" / f"{old_name}.md"
        if old_ctx.is_file():
            dst_ctx = _unique_dest(target / "context", f"{safe_name}.md")
            shutil.move(str(old_ctx), str(dst_ctx))
            final_name = dst_ctx.stem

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

    new_marker = _read_marker(target)
    if not new_is_custom:
        new_marker["managed"] = True
    existing_entry = new_marker["chats"].get(str(room))
    if same_folder and isinstance(existing_entry, dict):
        preserved_name = (
            existing_entry.get("name")
            if isinstance(existing_entry.get("name"), str)
            else final_name
        )
        preserved_files = (
            list(existing_entry.get("files", []))
            if isinstance(existing_entry.get("files"), list)
            else []
        )
        new_marker["chats"][str(room)] = {
            "name": preserved_name,
            "files": preserved_files,
            "updated_at": datetime.now(UTC).isoformat(),
        }
    else:
        new_marker["chats"][str(room)] = {
            "name": final_name,
            "files": transferred_files,
            "updated_at": datetime.now(UTC).isoformat(),
        }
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
    ctx_file = workspace / "context" / f"{chat_name}.md"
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


def restore_backup_file(workspace: Path, backup_name: str, target_rel: str) -> Path:
    """Restore a backup file from ``files/backups/`` to ``target_rel``, backing up current first."""
    backups_dir = (workspace / "files" / "backups").resolve()
    backup_path = (backups_dir / Path(backup_name).name).resolve()
    if (
        backups_dir not in backup_path.parents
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
    if target.is_file():
        ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        current_backup = backups_dir / f"{target.stem}-before-restore-{ts}{target.suffix}"
        shutil.copy2(target, current_backup)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_path, target)
    return target


def list_workspace_sections(workspace: Path) -> dict[str, list[dict[str, Any]]]:
    """List ``files`` and ``downloads`` sections for the chat workspace panel."""
    sections: dict[str, list[dict[str, Any]]] = {"files": [], "downloads": [], "backups": []}
    for key, rel in (("files", "files"), ("downloads", "downloads"), ("backups", "files/backups")):
        folder = workspace / rel
        if not folder.is_dir():
            continue
        items: list[dict[str, Any]] = []
        for entry in folder.iterdir():
            if entry.name.startswith(".") or not entry.is_file() or entry.is_symlink():
                continue
            st = entry.stat()
            items.append(
                {
                    "name": entry.name,
                    "size": st.st_size,
                    "modified_at": datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
                }
            )
        items.sort(key=lambda x: x["modified_at"], reverse=True)
        sections[key] = items
    return sections
