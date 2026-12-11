"""One-time cleanup of chat folders named before `YYMMDD-hash` (PD-42, PD-48)."""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from uuid import UUID

from app.db.session import get_db_context
from app.repositories import conversation as conversation_repo
from app.repositories import extensions as ext_repo
from app.services.chat_workspace.manager import (
    default_workspace_root,
    remove_legacy_chat_folders,
    rename_legacy_entries,
)
from app.services.protected_runtime.preferences import add_workspace_notice

logger = logging.getLogger(__name__)

_ACTIVE_CLEANUP: asyncio.Task[None] | None = None


def track_legacy_cleanup(task: asyncio.Task[None]) -> None:
    """Register the startup cleanup task so initial settings reads can await it."""
    global _ACTIVE_CLEANUP
    _ACTIVE_CLEANUP = task

    def _clear(done: asyncio.Task[None]) -> None:
        global _ACTIVE_CLEANUP
        if _ACTIVE_CLEANUP is done:
            _ACTIVE_CLEANUP = None

    task.add_done_callback(_clear)


async def wait_legacy_cleanup(timeout: float = 5.0) -> None:
    """Wait briefly for startup legacy cleanup to finish before reading the one-time notice."""
    task = _ACTIVE_CLEANUP
    if task is None or task.done():
        return
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
    except asyncio.CancelledError:
        raise
    except Exception:
        return


def _resolved(path: Path | str) -> Path:
    return Path(path).expanduser().resolve()


async def clean_legacy_workspaces() -> None:
    """Remove this database's pre-PD-37 POOKA chat folders and rename legacy summary files.

    Runs at every start until nothing is left. Each root's result is committed right after its
    folders are removed, so the one-time notice survives an interrupted start; folders that
    could not be removed are retried next time.
    """
    try:
        async with get_db_context() as db:
            rows = await conversation_repo.list_workspace_rows(db)
            configured = await ext_repo.list_default_workspace_paths(db)

        by_root_user: dict[tuple[Path, UUID | None], set[str]] = defaultdict(set)
        for row in rows:
            root = default_workspace_root(
                configured.get(row.user_id) if row.user_id is not None else None
            )
            by_root_user[(root, row.user_id)].add(str(row.id))

        for (root, user_id), known_rooms in by_root_user.items():
            result = await asyncio.to_thread(remove_legacy_chat_folders, root, known_rooms)
            removed_resolved = {_resolved(path) for path in result.removed}
            if not removed_resolved and not result.failed:
                continue
            async with get_db_context() as db:
                for row in rows:
                    if row.user_id != user_id or not row.workspace_path:
                        continue
                    try:
                        matched = _resolved(row.workspace_path) in removed_resolved
                    except OSError:
                        matched = False
                    if matched:
                        await conversation_repo.clear_workspace_path(
                            db, conversation_id=row.id, path=row.workspace_path
                        )
                if user_id is not None:
                    await add_workspace_notice(
                        db, user_id, cleaned=len(result.removed), failed=len(result.failed)
                    )

        custom: dict[str, dict[str, datetime]] = defaultdict(dict)
        for row in rows:
            if row.workspace_is_custom and row.workspace_path:
                custom[row.workspace_path][str(row.id)] = row.created_at
        for folder, started in custom.items():
            await asyncio.to_thread(rename_legacy_entries, Path(folder), started_at=started)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning("Legacy chat folder cleanup did not finish; retrying on the next start")
