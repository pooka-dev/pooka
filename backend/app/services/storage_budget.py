"""Byte budget for the desktop's managed files and its SQLite database."""

import json
import os
import shutil
import threading
from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.core.config import settings
from app.core.exceptions import AppException

_lock = threading.RLock()
_reserved: dict[Path, int] = {}


class StorageFull(AppException):
    status_code = 507
    code = "STORAGE_FULL"
    message = "로컬 저장 공간이 부족합니다. 한도를 늘리거나 필요 없는 항목을 삭제하세요."


class StorageSettingsUnreadable(AppException):
    status_code = 503
    code = "STORAGE_SETTINGS_UNREADABLE"
    message = (
        "저장 설정 JSON을 읽지 못했습니다. 앱 데이터 폴더의 media/.storage-limit.json을 확인하세요."
    )


def _policy_values(path: Path, *, repair: bool = False) -> dict[str, int]:
    try:
        values = json.loads(path.read_text())
    except ValueError as exc:
        if repair:
            return {}
        raise StorageSettingsUnreadable() from exc
    except OSError as exc:
        raise StorageSettingsUnreadable() from exc
    limits = {
        "limit_bytes": (1, 2**53 - 1),
        "memory_limit_bytes": (1024**2, 64 * 1024**2),
        "warning_percent": (50, 95),
        "sqlite_cache_kib": (256, 65536),
    }
    if repair and not isinstance(values, dict):
        return {}
    if not isinstance(values, dict):
        raise StorageSettingsUnreadable()
    valid = {
        key: values[key]
        for key, (low, high) in limits.items()
        if key in values and type(values[key]) is int and low <= values[key] <= high
    }
    if not repair and any(key in values and key not in valid for key in limits):
        raise StorageSettingsUnreadable()
    return valid


@lru_cache(maxsize=16)
def _read_policy(path: Path, _version: tuple[int, int, int]) -> dict[str, int]:
    return _policy_values(path)


def _defaults() -> dict[str, int]:
    return {
        "limit_bytes": settings.STORAGE_SOFT_LIMIT_BYTES,
        "memory_limit_bytes": 8 * 1024**2,
        "warning_percent": 80,
        "sqlite_cache_kib": 2048,
    }


def policy(root: Path | None = None) -> dict[str, int]:
    path = (root or settings.MEDIA_DIR).resolve() / ".storage-limit.json"
    with _lock:
        try:
            stat = path.stat()
        except FileNotFoundError:
            return _defaults()
        except OSError as exc:
            raise StorageSettingsUnreadable() from exc
        return _defaults() | _read_policy(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))


def usage(root: Path | None = None) -> dict[str, int]:
    root = (root or settings.MEDIA_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    db_path = settings.sqlite_db_path
    database = {db_path, Path(str(db_path) + "-wal"), Path(str(db_path) + "-shm")}
    with _lock:
        config = policy(root)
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
    used = db_bytes + files
    free = shutil.disk_usage(root).free
    return {
        **config,
        "used_bytes": used,
        "files_bytes": files,
        "database_bytes": db_bytes,
        "free_bytes": free,
        "remaining_bytes": max(0, min(free, config["limit_bytes"] - used)),
    }


def set_limit(limit: int) -> dict[str, int]:
    return set_policy({"limit_bytes": limit})


def set_policy(values: dict[str, int]) -> dict[str, int]:
    root = settings.MEDIA_DIR.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        _write_policy(root / ".storage-limit.json", policy(root) | values)
        return usage(root)


def repair_policy() -> dict[str, int]:
    root = settings.MEDIA_DIR.resolve()
    path = root / ".storage-limit.json"
    with _lock:
        try:
            return usage(root)
        except StorageSettingsUnreadable:
            _write_policy(path, _defaults() | _policy_values(path, repair=True))
        return usage(root)


def _write_policy(path: Path, values: dict[str, int]) -> None:
    name: Path | None = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
            name = Path(tmp.name)
            json.dump(values, tmp, indent=2)
            tmp.flush()
            os.fsync(tmp.fileno())
        name.replace(path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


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
