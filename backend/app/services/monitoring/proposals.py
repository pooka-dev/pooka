"""Review a local schedule before writing its one executable rule."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.db.models.monitor import MonitorRule, ScheduleProposal
from app.schemas.monitor import MonitorInput
from app.services.monitoring import service
from app.services.monitoring.tasks import validate_task

_LIFETIME = timedelta(minutes=15)


async def propose(
    db: AsyncSession, room: UUID, owner: UUID, data: MonitorInput
) -> ScheduleProposal:
    await validate_task(db, room, data.task)
    now = datetime.now(UTC)
    await db.execute(
        delete(ScheduleProposal).where(
            ScheduleProposal.conversation_id == room,
            ScheduleProposal.owner_id == owner,
            ~ScheduleProposal.confirmed,
            ScheduleProposal.deadline <= now,
        )
    )
    proposal = ScheduleProposal(
        conversation_id=room,
        owner_id=owner,
        data=data.model_dump(mode="json"),
        deadline=now + _LIFETIME,
    )
    db.add(proposal)
    await db.flush()
    return proposal


async def _lock(db: AsyncSession, room: UUID, owner: UUID, proposal_id: UUID) -> ScheduleProposal:
    # Lock before checking disposition, so concurrent confirmations see the committed rule.
    saved_id = await db.scalar(
        update(ScheduleProposal)
        .where(
            ScheduleProposal.id == proposal_id,
            ScheduleProposal.conversation_id == room,
            ScheduleProposal.owner_id == owner,
        )
        .values(cancelled=ScheduleProposal.cancelled)
        .returning(ScheduleProposal.id)
    )
    if saved_id is None:
        raise NotFoundError("예약 제안을 찾을 수 없습니다.")
    proposal = await db.scalar(
        select(ScheduleProposal)
        .where(ScheduleProposal.id == saved_id)
        .execution_options(populate_existing=True)
    )
    assert proposal is not None
    return proposal


async def confirm(db: AsyncSession, room: UUID, owner: UUID, proposal_id: UUID) -> MonitorRule:
    proposal = await _lock(db, room, owner, proposal_id)
    if proposal.confirmed and proposal.rule_id is not None:
        return await service.get_rule(db, room, proposal.rule_id)
    if proposal.cancelled or proposal.confirmed or proposal.deadline <= datetime.now(UTC):
        raise AlreadyExistsError("만료되거나 취소된 제안입니다. 새 예약을 검토하세요.")
    saved = await service.create(db, room, MonitorInput.model_validate(proposal.data))
    proposal.confirmed = True
    proposal.rule_id = saved.id
    proposal.data = {}  # The executable rule now owns the instructions.
    await db.flush()
    return saved


async def cancel(db: AsyncSession, room: UUID, owner: UUID, proposal_id: UUID) -> None:
    proposal = await _lock(db, room, owner, proposal_id)
    if proposal.confirmed:
        raise AlreadyExistsError("이미 등록한 예약입니다. 예약 목록에서 변경하세요.")
    proposal.cancelled = True
    proposal.data = {}
