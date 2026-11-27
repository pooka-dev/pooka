"""SQLite ownership checks shared by monitor publication and summary preparation."""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.monitor import MonitorRule


async def lock_rule_for_run(db: AsyncSession, *, run_id: UUID) -> UUID | None:
    """Acquire the SQLite writer lock while checking that the rule still owns the run."""
    return await db.scalar(
        update(MonitorRule)
        .where(MonitorRule.active_id == run_id)
        .values(last_status=MonitorRule.last_status)
        .returning(MonitorRule.id)
    )
