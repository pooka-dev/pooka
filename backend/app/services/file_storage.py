"""File storage service for chat file uploads.

Supports local filesystem storage.
Files are organized per-user: {storage_root}/{user_id}/{uuid}_{filename}
"""

import hashlib
import logging
import os
import re
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import settings
from app.db.models.chat_file import FileFingerprint
from app.services.storage_budget import reserve_bytes

logger = logging.getLogger(__name__)


def file_signature(stat: os.stat_result) -> list[int]:
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def fingerprint(path: Path) -> FileFingerprint:
    # On Windows, st_ctime is the creation time for a path but the change time for an open handle,
    # so the stored signature comes from the path and the handle is matched without ctime.
    before = file_signature(path.stat())
    with path.open("rb") as stream:
        opened = file_signature(os.fstat(stream.fileno()))
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if opened[:4] != before[:4] or file_signature(path.stat()) != before:
        raise OSError("Attachment changed while hashing")
    return {"signature": before, "sha256": sha}


ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "text/plain",
    "text/markdown",
    "text/csv",
    "text/html",
    "text/css",
    "text/xml",
    "text/x-python",
    "text/javascript",
    "text/x-yaml",
    "application/json",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/x-yaml",
}

IMAGE_MIME_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

HANCOM_MIME_TYPES = {"hwp": "application/x-hwp", "hwpx": "application/hwp+zip"}
_HANCOM_MIME_ALIASES = {
    "hwp": {"application/hwp", "application/haansofthwp", "application/vnd.hancom.hwp"},
    "hwpx": {
        "application/hwpx",
        "application/x-hwpx",
        "application/vnd.hancom.hwpx",
        "application/vnd.hancom.hwpx+zip",
        "application/zip",
    },
}

MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10MB


def hancom_file_type(mime_type: str, filename: str) -> str | None:
    """Match Hancom extensions and MIME types, including generic browser uploads."""
    ext = Path(filename).suffix.lower().removeprefix(".")
    if ext not in HANCOM_MIME_TYPES:
        return None
    if mime_type in {"", "application/octet-stream", HANCOM_MIME_TYPES[ext]}:
        return ext
    return ext if mime_type in _HANCOM_MIME_ALIASES[ext] else None


def classify_file(mime_type: str, filename: str) -> str:
    """Classify file type based on MIME type and extension."""
    if hancom_type := hancom_file_type(mime_type, filename):
        return hancom_type
    if mime_type in IMAGE_MIME_TYPES:
        return "image"
    if mime_type == "application/pdf" or filename.lower().endswith(".pdf"):
        return "pdf"
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "docx" or "wordprocessingml" in mime_type:
        return "docx"
    if ext == "xlsx" or "spreadsheetml" in mime_type:
        return "xlsx"
    if ext == "pptx" or "presentationml" in mime_type:
        return "pptx"
    return "text"


_UNSAFE_FILENAME_CHARS = re.compile(r"[^\w.\-]+")


def _sanitize_filename(filename: str) -> str:
    """Strip path separators, NULL bytes, and unsafe chars from a filename.

    The result is always a single path component with no traversal segments.
    Empty results fall back to ``"file"`` to preserve a non-empty name.
    """
    base = Path(filename).name.replace("\x00", "")
    cleaned = _UNSAFE_FILENAME_CHARS.sub("_", base).strip("._")
    return cleaned or "file"


def make_storage_filename(filename: str) -> str:
    """Create a unique storage filename to prevent collisions and path traversal."""
    safe = _sanitize_filename(filename)
    return f"{uuid.uuid4().hex[:12]}_{safe}"


class BaseFileStorage(ABC):
    """Abstract file storage backend."""

    @abstractmethod
    async def save(self, user_id: str, filename: str, data: bytes) -> str:
        """Save file and return storage path/key."""

    @abstractmethod
    async def load(self, storage_path: str) -> bytes:
        """Load file bytes by storage path."""

    @abstractmethod
    async def delete(self, storage_path: str) -> None:
        """Delete file by storage path."""

    def get_full_path(self, storage_path: str) -> Path | None:
        """Return absolute filesystem path if available (local storage only)."""
        return None  # pragma: no cover


class LocalFileStorage(BaseFileStorage):
    """Store files on local filesystem."""

    def __init__(self, base_dir: str | Path = "media"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_path: str) -> Path:
        """Resolve a storage path under base_dir, rejecting traversal attempts."""
        base = self.base_dir.resolve()
        candidate = (base / storage_path).resolve()
        if base != candidate and base not in candidate.parents:
            raise ValueError(f"Path escapes storage root: {storage_path}")
        return candidate

    async def save(self, user_id: str, filename: str, data: bytes) -> str:
        safe_user = _sanitize_filename(user_id)
        user_dir = self._resolve_safe_path(safe_user)
        user_dir.mkdir(parents=True, exist_ok=True)
        storage_name = make_storage_filename(filename)
        key = f"{safe_user}/{storage_name}"
        file_path = self._resolve_safe_path(key)
        with reserve_bytes(len(data), self.base_dir):
            file = file_path.open("xb")
            try:
                with file:
                    file.write(data)
            except OSError:
                file_path.unlink(missing_ok=True)
                raise
        return key

    async def load(self, storage_path: str) -> bytes:
        file_path = self._resolve_safe_path(storage_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {storage_path}")
        return file_path.read_bytes()

    async def delete(self, storage_path: str) -> None:
        file_path = self._resolve_safe_path(storage_path)
        if file_path.exists():
            file_path.unlink()

    def get_full_path(self, storage_path: str) -> Path | None:
        """Return absolute filesystem path for local files."""
        try:
            file_path = self._resolve_safe_path(storage_path)
        except ValueError:
            return None
        return file_path if file_path.exists() else None


def get_file_storage() -> BaseFileStorage:
    """Factory: create file storage backend based on settings."""
    media_dir = getattr(settings, "MEDIA_DIR", "media")
    return LocalFileStorage(base_dir=media_dir)
