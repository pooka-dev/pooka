"""Review a local schedule before writing its one executable rule."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.db.base import utc_now
from app.db.models.monitor import MonitorRule, ScheduleProposal
from app.schemas.monitor import MonitorInput, ScheduleProposalRead
from app.services.monitoring import notice_registry, service
from app.services.monitoring.schedule import next_due
from app.services.monitoring.tasks import validate_task

_LIFETIME = timedelta(minutes=15)


async def propose(
    db: AsyncSession, room: UUID, owner: UUID, data: MonitorInput
) -> ScheduleProposalRead:
    await validate_task(db, room, data.task)
    payload = data.model_dump(mode="json")
    if "browser" not in data.model_fields_set and (data.task is None or data.task.kind == "web"):
        payload["browser"] = await service.default_browser(db, room)
    pins = {}
    if data.task and data.task.notice_scope:
        pins = {
            str(fid): await notice_registry.pin(db, room, fid)
            for fid in data.task.notice_scope.source_ids
        }
        payload["preview_pins"] = pins
    now = utc_now()
    first_due = next_due(
        now,
        data.interval_minutes,
        data.timezone,
        data.at_time,
        data.weekday,
        first_valid=bool(data.task and data.task.notice_scope),
    )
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
        data={**payload, "preview_next_due": first_due.isoformat()},
        deadline=now + _LIFETIME,
    )
    db.add(proposal)
    await db.flush()
    return ScheduleProposalRead(
        id=proposal.id,
        notice_pins=pins,
        deadline=proposal.deadline,
        next_due=first_due,
    )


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
    now = utc_now()
    if proposal.cancelled or proposal.confirmed or proposal.deadline <= now:
        raise AlreadyExistsError("만료되거나 취소된 제안입니다. 새 예약을 검토하세요.")
    rule_data = proposal.data.copy()
    rule_data.setdefault("browser", "ego-lite")
    preview_pins = rule_data.pop("preview_pins", None)
    preview_due = rule_data.pop("preview_next_due", None)
    first_due = datetime.fromisoformat(preview_due) if preview_due is not None else None
    if first_due is None or first_due <= now:
        raise AlreadyExistsError(
            "첫 실행 시각을 다시 확인해야 합니다. 새 예약 제안을 검토하세요.",
            code="SCHEDULE_REVIEW_REQUIRED",
        )
    saved = await service.create(
        db, room, MonitorInput.model_validate(rule_data), first_due=first_due
    )
    if saved.task and saved.task.get("notice_scope") and preview_pins != (saved.notice_pins or {}):
        raise AlreadyExistsError(
            "제안 이후 공지가 바뀌었습니다. 새 제안에서 확인하세요.",
            code="SCHEDULE_REVIEW_REQUIRED",
        )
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
