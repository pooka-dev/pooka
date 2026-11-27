"""Reclaim only committed room deletions; a transaction rollback leaves files usable."""

import logging
from uuid import UUID

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from app.services.file_storage import get_file_storage
from app.services.office import get_office_service

logger = logging.getLogger(__name__)
_KEY = "deleted_document_rooms"


def after_room_deleted(db: AsyncSession, room: UUID, storage_paths: list[str]) -> None:
    session = db.sync_session
    tx = session.get_nested_transaction() or session.get_transaction()
    if tx is None:
        raise RuntimeError("Room deletion requires an active transaction.")
    session.info.setdefault(_KEY, {}).setdefault(tx, []).append((room, storage_paths))


@event.listens_for(Session, "after_commit")
def _reclaim(session: Session) -> None:
    pending = session.info.get(_KEY)
    if not pending:
        return
    tx = session.get_nested_transaction() or session.get_transaction()
    changes = pending.pop(tx, [])
    if tx and tx.parent:
        pending.setdefault(tx.parent, []).extend(changes)
        return
    for room, keys in changes:
        from app.services.protected_runtime.cli import forget_room_workdir
        from app.services.protected_runtime.session_view import forget_room

        forget_room(room)
        forget_room_workdir(room)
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
    pending = session.info.get(_KEY, {})
    pending.pop(tx, None)
    if not pending:
        session.info.pop(_KEY, None)
