"""Per-conversation document workspaces on the local filesystem.

Layout: ``{OFFICE_WORKSPACE_DIR}/{conversation_id}/<files>``. Files
are flat (no sub-folders); rendered previews are cached in a hidden
``.preview/`` folder that listings skip. Access control is the conversation's:
callers check that the user may read (API) or write (agent) the conversation.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core.exceptions import NotFoundError
from app.services.office.guard import safe_workspace_name
from app.services.storage_budget import reserve_bytes

_UNSAFE_CHARS = re.compile(r"[^\w.\- ]+", re.UNICODE)

MEDIA_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".glb": "model/gltf-binary",
}


@dataclass(frozen=True)
class WorkspaceFile:
    """One file in a workspace."""

    name: str
    size: int
    modified_at: datetime
    media_type: str

    @property
    def is_document(self) -> bool:
        return Path(self.name).suffix.lower() in {".docx", ".xlsx", ".pptx"}


def sanitize_filename(filename: str) -> str:
    """Turn an arbitrary upload name into a plain workspace file name."""
    base = Path(filename.replace("\\", "/")).name.replace("\x00", "")
    cleaned = _UNSAFE_CHARS.sub("_", base).strip(" ._")
    return cleaned[:200] or "file"


def _segment(value: object) -> str:
    """A path segment for a conversation id (UUIDs in practice)."""
    text = str(value)
    try:
        return str(uuid.UUID(text))
    except ValueError:
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", text)[:64]
        if not safe:
            raise NotFoundError(message="Workspace not found") from None
        return safe


class WorkspaceManager:
    """Resolves and manages workspace folders under one root."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path_for(self, conversation_id: object, *, create: bool = True) -> Path:
        path = self.root / _segment(conversation_id)
        if create:
            path.mkdir(parents=True, exist_ok=True)
        return path

    def list_files(self, workspace: Path) -> list[WorkspaceFile]:
        if not workspace.is_dir():
            return []
        files: list[WorkspaceFile] = []
        for entry in workspace.iterdir():
            if entry.name.startswith(".") or not entry.is_file() or entry.is_symlink():
                continue
            stat = entry.stat()
            files.append(
                WorkspaceFile(
                    name=entry.name,
                    size=stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                    media_type=MEDIA_TYPES.get(entry.suffix.lower(), "application/octet-stream"),
                )
            )
        files.sort(key=lambda f: f.modified_at, reverse=True)
        return files

    def resolve_file(self, workspace: Path, name: str) -> Path:
        """Path of an existing workspace file; NotFoundError otherwise."""
        try:
            safe_workspace_name(name)
        except Exception:
            raise NotFoundError(message="File not found", details={"file": name}) from None
        path = workspace / name
        if not path.is_file() or path.is_symlink():
            raise NotFoundError(message="File not found", details={"file": name})
        return path

    def add_file(self, workspace: Path, filename: str, data: bytes) -> str:
        """Write ``data`` under a free, sanitized name; return that name."""
        workspace.mkdir(parents=True, exist_ok=True)
        name = sanitize_filename(filename)
        stem, suffix = Path(name).stem, Path(name).suffix
        candidate, n = name, 1
        while (workspace / candidate).exists():
            candidate = f"{stem}-{n}{suffix}"
            n += 1
        with reserve_bytes(len(data)):
            (workspace / candidate).write_bytes(data)
        return candidate

    def preview_cache_path(self, workspace: Path, name: str) -> Path:
        """Cache file for ``name``'s rendered preview, keyed by its mtime and size."""
        stat = (workspace / name).stat()
        cache_dir = workspace / ".preview"
        cache_dir.mkdir(exist_ok=True)
        return cache_dir / f"{name}.{stat.st_mtime_ns}.{stat.st_size}.html"

    def drop_stale_previews(self, workspace: Path, name: str, keep: Path) -> None:
        cache_dir = workspace / ".preview"
        pattern = re.compile(rf"^{re.escape(name)}\.\d+\.\d+\.html$")
        for old in cache_dir.iterdir():
            if old != keep and pattern.match(old.name):
                old.unlink(missing_ok=True)
