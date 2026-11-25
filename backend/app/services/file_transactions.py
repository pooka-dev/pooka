"""Tie new local files to the SQL transaction that records them."""

import logging
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

logger = logging.getLogger(__name__)
_KEY = "new_local_files"


def track_file(db: AsyncSession, path: Path) -> None:
    session = db.sync_session
    transaction = session.get_nested_transaction() or session.get_transaction()
    if transaction is None:
        raise RuntimeError("The uploaded file requires an active database transaction.")
    session.info.setdefault(_KEY, {}).setdefault(transaction, set()).add(path)


@event.listens_for(Session, "after_commit")
def _keep_files(session: Session) -> None:
    pending = session.info.get(_KEY)
    if not pending:
        return
    transaction = session.get_nested_transaction() or session.get_transaction()
    paths = pending.pop(transaction, set())
    if transaction and transaction.parent and paths:
        pending.setdefault(transaction.parent, set()).update(paths)


@event.listens_for(Session, "after_transaction_end")
def _discard_uncommitted(session: Session, transaction: SessionTransaction) -> None:
    pending = session.info.get(_KEY)
    if not pending:
        return
    for path in pending.pop(transaction, set()):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not reclaim an uncommitted local file.")
    if not pending:
        session.info.pop(_KEY, None)
