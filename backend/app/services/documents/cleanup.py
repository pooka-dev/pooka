"""Reclaim only committed room deletions; a transaction rollback leaves files usable."""

import asyncio
import logging
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from app.services.file_storage import get_file_storage
from app.services.office import get_office_service

logger = logging.getLogger(__name__)
_KEY = "deleted_document_rooms"
_FILES_KEY = "deleted_local_files"
_PREVIEW_KEY = "changed_protected_columns"


def after_room_deleted(
    db: AsyncSession,
    room: UUID,
    storage_paths: list[str],
    *,
    workspace_info: tuple[str, bool] | None = None,
) -> None:
    _queue(db, _KEY, [(room, storage_paths, workspace_info)])


def after_files_deleted(db: AsyncSession, storage_paths: list[str]) -> None:
    if storage_paths:
        _queue(db, _FILES_KEY, storage_paths)


def after_column_changed(db: AsyncSession, scopes: list[str]) -> None:
    _queue(db, _PREVIEW_KEY, scopes)


def _queue(db: AsyncSession, key: str, changes: list) -> None:
    session = db.sync_session
    tx = session.get_nested_transaction() or session.get_transaction()
    if tx is None:
        raise RuntimeError("Document cleanup requires an active transaction.")
    session.info.setdefault(key, {}).setdefault(tx, []).extend(changes)


def _committed(session: Session, key: str) -> list:
    pending = session.info.get(key)
    if not pending:
        return []
    tx = session.get_nested_transaction() or session.get_transaction()
    changes = pending.pop(tx, [])
    if tx and tx.parent:
        pending.setdefault(tx.parent, []).extend(changes)
        return []
    return changes


def _run_off_loop(func: Callable[..., object], *args: object, **kwargs: object) -> None:
    """Run a chat-folder cleanup without blocking the event loop on the shared-folder lock."""

    def run() -> None:
        try:
            func(*args, **kwargs)
        except Exception as exc:
            logger.warning("Could not clean up chat workspace on delete (%s).", type(exc).__name__)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        run()
        return
    loop.run_in_executor(None, run)


@event.listens_for(Session, "after_commit")
def _reclaim(session: Session) -> None:
    scopes = _committed(session, _PREVIEW_KEY)
    if scopes:
        from app.services.protected_runtime.preview import revoke_previews

        for scope in scopes:
            revoke_previews(scope)
    file_keys = _committed(session, _FILES_KEY)
    if file_keys:
        storage = get_file_storage()
        for key in file_keys:
            try:
                path = storage.get_full_path(key)
                if path:
                    path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove an unused local file.")
    for item in _committed(session, _KEY):
        room, keys, workspace_info = item if len(item) == 3 else (item[0], item[1], None)
        from pathlib import Path

        from app.services.chat_workspace import cleanup_chat_workspace_on_delete
        from app.services.protected_runtime.cli import forget_room_workdir
        from app.services.protected_runtime.session_view import forget_room

        forget_room(room)
        forget_room_workdir(room)
        if workspace_info is not None:
            ws_path, ws_custom = workspace_info
            _run_off_loop(
                cleanup_chat_workspace_on_delete, Path(ws_path), room=room, is_custom=ws_custom
            )
        storage = get_file_storage()
        for key in keys:
            try:
                path = storage.get_full_path(key)
                if path:
                    path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove an unused local document file.")
        get_office_service().delete_workspace(room)


@event.listens_for(Session, "after_transaction_end")
def _cancel(session: Session, tx: SessionTransaction) -> None:
    for key in (_KEY, _FILES_KEY, _PREVIEW_KEY):
        pending = session.info.get(key, {})
        pending.pop(tx, None)
        if not pending:
            session.info.pop(key, None)
