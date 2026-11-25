"""Byte budget for the desktop's managed files and its SQLite database."""

import json
import os
import shutil
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.config import settings
from app.core.exceptions import AppException

_lock = threading.RLock()
_reserved: dict[Path, int] = {}


class StorageFull(AppException):
    status_code = 507
    code = "STORAGE_FULL"
    message = "로컬 저장 한도 또는 남은 디스크 공간을 확인하세요."


def usage(root: Path | None = None) -> dict[str, int]:
    root = (root or settings.MEDIA_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    config = root / ".storage-limit.json"
    limit = (
        json.loads(config.read_text())["limit_bytes"]
        if config.is_file()
        else settings.STORAGE_SOFT_LIMIT_BYTES
    )
    db_path = settings.sqlite_db_path
    database = {db_path, Path(str(db_path) + "-wal"), Path(str(db_path) + "-shm")}
    with _lock:
        db_bytes = 0
        for path in database:
            try:
                db_bytes += path.stat().st_size
            except FileNotFoundError:
                continue
        files = 0
        for folder, _, filenames in os.walk(root):
            for name in filenames:
                path = Path(folder) / name
                if path in database or path.is_symlink():
                    continue
                try:
                    files += path.stat().st_size
                except FileNotFoundError:
                    continue
    return {
        "used_bytes": db_bytes + files,
        "files_bytes": files,
        "database_bytes": db_bytes,
        "limit_bytes": limit,
        "free_bytes": shutil.disk_usage(root).free,
    }


def set_limit(limit: int) -> dict[str, int]:
    root = settings.MEDIA_DIR.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        with NamedTemporaryFile(dir=root, mode="w", delete=False) as tmp:
            json.dump({"limit_bytes": limit}, tmp)
        Path(tmp.name).replace(root / ".storage-limit.json")
        return usage(root)


def database_headroom() -> int:
    """Bytes still available to the configured database after pending file writes."""
    root = settings.MEDIA_DIR.resolve()
    with _lock:
        state = usage(root)
        pending = _reserved.get(root, 0)
        return max(
            0, min(state["limit_bytes"] - state["used_bytes"], state["free_bytes"]) - pending
        )


@contextmanager
def reserve_bytes(size: int, root: Path | None = None) -> Generator[None]:
    root = (root or settings.MEDIA_DIR).resolve()
    with _lock:
        state = usage(root)
        total = size + _reserved.get(root, 0)
        if state["used_bytes"] + total > state["limit_bytes"] or total > state["free_bytes"]:
            raise StorageFull()
        _reserved[root] = total
    try:
        yield
    except OSError as exc:
        import errno

        if exc.errno in {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}:
            raise StorageFull() from exc
        raise
    finally:
        with _lock:
            _reserved[root] -= size
            if not _reserved[root]:
                del _reserved[root]
