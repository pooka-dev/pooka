"""Shared connection settings for the SQLite runtime and migrations."""

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine, ExceptionContext

from app.core.config import settings
from app.core.exceptions import AppException
from app.services.storage_budget import (
    StorageFull,
    StorageSettingsUnreadable,
    database_headroom,
    policy,
)

SQLITE_TIMEOUT_SECONDS = 10


class SQLiteMemoryFull(AppException):
    status_code = 503
    code = "SQLITE_MEMORY_FULL"
    message = "SQLite 메모리가 부족합니다. 데이터베이스 캐시 한도를 낮추거나 다른 앱을 닫고 다시 시도하세요."


def enable_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    """SQLite foreign key enforcement is local to each connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
    finally:
        cursor.close()


def guard_capacity(engine: Engine, database: Path) -> None:
    """Limit page allocations on the app's SQLite file and leave read-only queries untouched."""

    @event.listens_for(engine, "checkout")
    def configure_cache(connection: Any, record: Any, _proxy: Any) -> None:
        if database != settings.sqlite_db_path:
            return
        try:
            kib = policy()["sqlite_cache_kib"]
        except StorageSettingsUnreadable:
            return  # A broken policy must still allow existing data to be read.
        if record.info.get("pooka_cache_kib") != kib:
            cursor = connection.cursor()
            try:
                cursor.execute(f"PRAGMA cache_size = {-kib}")
            finally:
                cursor.close()
            record.info["pooka_cache_kib"] = kib

    @event.listens_for(engine, "before_cursor_execute")
    def check(
        conn: Connection,
        cursor: Any,
        statement: str,
        _parameters: Any,
        context: Any,
        _executemany: bool,
    ) -> None:
        is_insert = context.isinsert
        if not (is_insert or context.isupdate or context.isdelete):
            prefix = statement.split(None, 1)
            verb = prefix[0].upper() if prefix else ""
            if verb not in {"INSERT", "REPLACE", "UPDATE", "DELETE"}:
                return
            is_insert = verb in {"INSERT", "REPLACE"}
        if database != settings.sqlite_db_path:
            return
        tx = conn.get_transaction()
        last = conn.info.get("sqlite_capacity")
        if last is None or last[0] is not tx:
            cursor.execute("PRAGMA page_size")
            page_size = cursor.fetchone()[0]
            cursor.execute("PRAGMA page_count")
            current_pages = cursor.fetchone()[0]
            cursor.execute("PRAGMA journal_mode")
            wal = cursor.fetchone()[0] == "wal"
            headroom = database_headroom()
            # In WAL mode budget for a new database page and a journal frame during checkpoint.
            page_cost = 2 * page_size + 24 if wal else page_size
            growth = headroom // page_cost
            maximum = min(4_294_967_294, max(1, current_pages + growth))
            cursor.execute(f"PRAGMA max_page_count = {maximum}")
            cursor.fetchone()
            last = conn.info["sqlite_capacity"] = (tx, headroom)
        if is_insert and not last[1]:
            raise StorageFull()

    @event.listens_for(engine, "handle_error", retval=True)
    def translate(context: ExceptionContext) -> Exception | None:
        code = getattr(context.original_exception, "sqlite_errorcode", None)
        if isinstance(code, int):
            if code & 0xFF == sqlite3.SQLITE_FULL:
                return StorageFull()
            if code & 0xFF == sqlite3.SQLITE_NOMEM:
                return SQLiteMemoryFull()
        return None
