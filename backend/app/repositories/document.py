"""Room-scoped runs and compare-and-swap updates for immutable workbook heads."""

from contextlib import suppress
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.document import DocumentImage, DocumentRun, ProtectedColumn, WorkbookHead
from app.db.models.monitor import MonitorRule, MonitorRun, ScheduleProposal

_ACTIVE_MONITOR_RUN_STATUSES = (
    "QUEUED",
    "RUNNING",
    "RUNNING_PROMPT",
    "SUMMARIZING",
    "WAITING_AUTH",
    "WAITING_CAPTCHA",
)


def _extract_task_file_ids(payload: Any) -> set[UUID]:
    """Collect every ChatFile UUID referenced by a monitor task or schedule proposal payload."""
    found: set[UUID] = set()
    if not isinstance(payload, dict):
        return found
    task = (
        payload.get("task")
        if "task" in payload and isinstance(payload.get("task"), dict)
        else payload
    )
    if not isinstance(task, dict):
        return found
    raw_ids: list[Any] = list(task.get("source_file_ids") or ())
    if raw_source := task.get("source_id"):
        raw_ids.append(raw_source)
    notice_scope = task.get("notice_scope")
    if isinstance(notice_scope, dict):
        raw_ids.extend(notice_scope.get("source_ids") or ())
        if wb := notice_scope.get("workbook_id"):
            raw_ids.append(wb)
    change = task.get("change")
    if isinstance(change, dict) and (wb := change.get("workbook_id")):
        raw_ids.append(wb)
    for raw_id in raw_ids:
        with suppress(ValueError):
            found.add(UUID(str(raw_id)))
    return found


def conflict() -> AlreadyExistsError:
    return AlreadyExistsError(
        message="The run or workbook version changed. Refresh before continuing.",
        code="VERSION_CONFLICT",
    )


async def lock_owned_room(db: AsyncSession, room: UUID, owner: UUID) -> None:
    locked = await db.scalar(
        update(Conversation)
        .where(Conversation.id == room, Conversation.user_id == owner)
        .values(updated_at=Conversation.updated_at)
        .returning(Conversation.id)
    )
    if locked is None:
        raise NotFoundError(message="Owned conversation not found.")


async def open_head(db: AsyncSession, room: UUID, book: UUID) -> UUID:
    await db.execute(
        insert(WorkbookHead)
        .values(conversation_id=room, workbook_id=book, current_file_id=book)
        .on_conflict_do_nothing()
    )
    return await head(db, room, book)


async def head(db: AsyncSession, room: UUID, book: UUID) -> UUID:
    result = await db.execute(
        select(WorkbookHead.current_file_id).where(
            WorkbookHead.conversation_id == room, WorkbookHead.workbook_id == book
        )
    )
    return result.scalar_one()


async def head_state(db: AsyncSession, room: UUID, book: UUID) -> tuple[UUID, UUID | None]:
    row = (
        await db.execute(
            select(WorkbookHead.current_file_id, WorkbookHead.edit_draft_id).where(
                WorkbookHead.conversation_id == room, WorkbookHead.workbook_id == book
            )
        )
    ).one()
    return row.current_file_id, row.edit_draft_id


async def publish(
    db: AsyncSession,
    room: UUID,
    book: UUID,
    expected: UUID,
    version: UUID,
    *,
    edit_id: UUID | None = None,
    check_edit: bool = True,
) -> None:
    query = update(WorkbookHead).where(
        WorkbookHead.conversation_id == room,
        WorkbookHead.workbook_id == book,
        WorkbookHead.current_file_id == expected,
    )
    if check_edit:
        query = query.where(WorkbookHead.edit_draft_id == edit_id)
    result = await db.execute(
        query.values(current_file_id=version, edit_draft_id=None).returning(
            WorkbookHead.current_file_id
        )
    )
    if result.scalar_one_or_none() is None:
        raise conflict()


async def edit_revision(db: AsyncSession, room: UUID, workbook: UUID) -> UUID | None:
    return await db.scalar(
        select(WorkbookHead.edit_draft_id).where(
            WorkbookHead.conversation_id == room, WorkbookHead.workbook_id == workbook
        )
    )


async def set_edit_revision(
    db: AsyncSession, room: UUID, workbook: UUID, base: UUID, expected: UUID | None, revision: UUID
) -> None:
    reference = await db.scalar(
        update(WorkbookHead)
        .where(
            WorkbookHead.conversation_id == room,
            WorkbookHead.workbook_id == workbook,
            WorkbookHead.current_file_id == base,
            WorkbookHead.edit_draft_id == expected,
        )
        .values(edit_draft_id=revision)
        .returning(WorkbookHead.workbook_id)
    )
    if reference is None:
        raise conflict()


async def has_other_room_file(db: AsyncSession, room: UUID, file: UUID) -> bool:
    references = (
        select(DocumentRun.conversation_id)
        .where(
            or_(
                DocumentRun.workbook_id == file,
                DocumentRun.source_id == file,
                DocumentRun.base_version_id == file,
                DocumentRun.draft_file_id == file,
                DocumentRun.proposal_file_id == file,
            )
        )
        .union(
            select(WorkbookHead.conversation_id).where(
                or_(WorkbookHead.workbook_id == file, WorkbookHead.current_file_id == file)
            ),
            select(DocumentImage.conversation_id).where(
                or_(
                    DocumentImage.original_id == file,
                    DocumentImage.text_id == file,
                    DocumentImage.redacted_id == file,
                )
            ),
        )
        .subquery()
    )
    rooms = set(await db.scalars(select(references.c.conversation_id)))
    return bool(rooms) and room not in rooms


async def file_owned_by_other_room(db: AsyncSession, room: UUID, file: UUID) -> bool:
    """True if an unattached ChatFile is already referenced by another room's work or schedules."""
    if await has_other_room_file(db, room, file):
        return True
    direct_other = await db.scalar(
        select(MonitorRule.conversation_id)
        .where(MonitorRule.conversation_id != room, MonitorRule.baseline_id == file)
        .union(
            select(MonitorRule.conversation_id)
            .join(MonitorRun, MonitorRun.rule_id == MonitorRule.id)
            .where(
                MonitorRule.conversation_id != room,
                or_(MonitorRun.source_file_id == file, MonitorRun.screenshot_file_id == file),
            ),
            select(ProtectedColumn.conversation_id).where(
                ProtectedColumn.conversation_id != room, ProtectedColumn.workbook_id == file
            ),
        )
        .limit(1)
    )
    if direct_other is not None:
        return True
    other_rule_tasks = await db.scalars(
        select(MonitorRule.task).where(
            MonitorRule.conversation_id != room,
            MonitorRule.task.is_not(None),
        )
    )
    for task in other_rule_tasks:
        if file in _extract_task_file_ids(task):
            return True
    other_run_tasks = await db.scalars(
        select(MonitorRun.task)
        .join(MonitorRule, MonitorRule.id == MonitorRun.rule_id)
        .where(
            MonitorRule.conversation_id != room,
            MonitorRun.task.is_not(None),
            MonitorRun.status.in_(_ACTIVE_MONITOR_RUN_STATUSES),
        )
    )
    for task in other_run_tasks:
        if file in _extract_task_file_ids(task):
            return True
    now = datetime.now(UTC)
    other_proposals = await db.scalars(
        select(ScheduleProposal.data).where(
            ScheduleProposal.conversation_id != room,
            ~ScheduleProposal.cancelled,
            ~ScheduleProposal.confirmed,
            ScheduleProposal.deadline > now,
        )
    )
    return any(file in _extract_task_file_ids(data) for data in other_proposals)


async def create(db: AsyncSession, **fields: Any) -> DocumentRun:
    run = DocumentRun(**fields)
    db.add(run)
    await db.flush()
    return run


async def has_later_notice(
    db: AsyncSession, room: UUID, book: UUID, run: MonitorRun, cells: set[tuple[str, str]]
) -> bool:
    assert run.business_date
    rows = await db.execute(
        select(DocumentRun.changes, DocumentRun.workbook_ir).where(
            DocumentRun.conversation_id == room,
            DocumentRun.workbook_id == book,
            DocumentRun.status == "APPROVED",
            (DocumentRun.notice_business_date > run.business_date)
            | (
                (DocumentRun.notice_business_date == run.business_date)
                & (DocumentRun.notice_created_at > run.created_at)
            ),
        )
    )
    for changes, workbook in rows:
        refs = {change["target_ref"] for change in changes}
        if any(
            (t["sheet"], t["cell"]) in cells for t in workbook["units"] if t["target_ref"] in refs
        ):
            return True
    return False


async def lock_notice_draft(db: AsyncSession, room: UUID, run: DocumentRun) -> None:
    await db.execute(
        update(DocumentRun)
        .where(DocumentRun.id == run.id, DocumentRun.conversation_id == room)
        .values(status=DocumentRun.status)
    )
    await db.refresh(run)


async def get(db: AsyncSession, room: UUID, run_id: UUID) -> DocumentRun:
    result = await db.scalar(
        select(DocumentRun).where(DocumentRun.conversation_id == room, DocumentRun.id == run_id)
    )
    if result is None:
        raise NotFoundError(message="Document run not found.")
    return result


async def list_runs(
    db: AsyncSession, room: UUID, limit: int, skip: int, current_only: bool
) -> list[tuple[DocumentRun, UUID]]:
    query = (
        select(DocumentRun, WorkbookHead.current_file_id)
        .join(
            WorkbookHead,
            (DocumentRun.conversation_id == WorkbookHead.conversation_id)
            & (DocumentRun.workbook_id == WorkbookHead.workbook_id),
        )
        .where(DocumentRun.conversation_id == room)
        .order_by(DocumentRun.created_at.desc(), DocumentRun.id.desc())
        .limit(limit)
        .offset(skip)
    )
    if current_only:
        query = query.where(
            DocumentRun.status == "APPROVED",
            DocumentRun.draft_file_id == WorkbookHead.current_file_id,
        )
    result = await db.execute(query)
    return [(run, current) for run, current in result]


async def runs_selecting_column(
    db: AsyncSession, room: UUID, workbook: UUID, sheet: str, column: str
) -> list[tuple[UUID, str]]:
    units = func.json_each(DocumentRun.workbook_ir, "$.units").table_valued("value")
    matches = (
        select(1)
        .select_from(units)
        .where(
            func.json_extract(units.c.value, "$.sheet") == sheet,
            func.json_extract(units.c.value, "$.cell").op("GLOB")(f"{column}[0-9]*"),
        )
        .correlate(DocumentRun)
        .exists()
    )
    result = await db.execute(
        select(DocumentRun.id, DocumentRun.status).where(
            DocumentRun.conversation_id == room, DocumentRun.workbook_id == workbook, matches
        )
    )
    return [(run_id, status) for run_id, status in result]


async def transition(db: AsyncSession, run: DocumentRun, status: str, **fields: Any) -> None:
    result = await db.execute(
        update(DocumentRun)
        .where(DocumentRun.id == run.id, DocumentRun.status == run.status)
        .values(status=status, **fields)
        .returning(DocumentRun.id)
    )
    if result.scalar_one_or_none() is None:
        raise conflict()
    await db.refresh(run)


async def snapshot_url(db: AsyncSession, room: UUID, source: UUID) -> str | None:
    return await db.scalar(
        select(MonitorRun.source_url)
        .join(MonitorRule, MonitorRule.id == MonitorRun.rule_id)
        .where(
            MonitorRun.source_file_id == source,
            MonitorRun.source_url != "",
            MonitorRule.conversation_id == room,
        )
    )


async def lock_current_snapshot(db: AsyncSession, room: UUID, source: UUID) -> None:
    snapshot_rule = select(MonitorRun.rule_id).where(
        MonitorRun.source_file_id == source, MonitorRun.source_url != ""
    )
    # Lock the rule until the workbook head has been updated. A concurrent capture may
    # replace the baseline, even when the reviewed workbook itself has not changed.
    locked = await db.scalar(
        update(MonitorRule)
        .where(
            MonitorRule.id.in_(snapshot_rule),
            MonitorRule.conversation_id == room,
            MonitorRule.baseline_id == source,
        )
        .values(baseline_id=MonitorRule.baseline_id)
        .returning(MonitorRule.id)
    )
    if locked is None:
        raise AlreadyExistsError(
            message="웹 근거가 바뀌었거나 접근 범위가 변경됐습니다. 최신 근거로 다시 비교하세요.",
            code="STALE_NOTICE",
        )


async def detach_room_files(db: AsyncSession, room: UUID) -> set[UUID]:
    """Keep an attachment alive across the message cascade until other room references are checked."""
    messages = select(Message.id).where(Message.conversation_id == room)
    # Take the SQLite writer lock before reading run references.
    attached = set(
        await db.scalars(
            update(ChatFile)
            .where(ChatFile.message_id.in_(messages))
            .values(message_id=None)
            .returning(ChatFile.id)
        )
    )
    versions = await db.execute(
        select(
            DocumentRun.workbook_id,
            DocumentRun.source_id,
            DocumentRun.base_version_id,
            DocumentRun.draft_file_id,
            DocumentRun.proposal_file_id,
        ).where(DocumentRun.conversation_id == room)
    )
    for row in versions:
        attached.update(file_id for file_id in row if file_id is not None)
    images = await db.execute(
        select(DocumentImage.original_id, DocumentImage.text_id, DocumentImage.redacted_id).where(
            DocumentImage.conversation_id == room
        )
    )
    for image in images:
        attached.update(image)
    monitor_files = await db.execute(
        select(MonitorRun.source_file_id, MonitorRun.screenshot_file_id)
        .join(MonitorRule, MonitorRule.id == MonitorRun.rule_id)
        .where(MonitorRule.conversation_id == room)
    )
    for row in monitor_files:
        attached.update(file_id for file_id in row if file_id is not None)
    room_rules = await db.execute(
        select(MonitorRule.baseline_id, MonitorRule.task).where(MonitorRule.conversation_id == room)
    )
    for baseline_id, task in room_rules:
        if baseline_id is not None:
            attached.add(baseline_id)
        attached.update(_extract_task_file_ids(task))
    for data in await db.scalars(
        select(ScheduleProposal.data).where(ScheduleProposal.conversation_id == room)
    ):
        attached.update(_extract_task_file_ids(data))
    return attached


async def remove_unused_files(db: AsyncSession, candidates: set[UUID]) -> list[str]:
    """Reclaim only files collected from the deleted room and unused by every surviving owner."""
    if not candidates:
        return []
    referenced_in_tasks: set[UUID] = set()
    for task in await db.scalars(select(MonitorRule.task).where(MonitorRule.task.is_not(None))):
        referenced_in_tasks.update(_extract_task_file_ids(task))
    for task in await db.scalars(
        select(MonitorRun.task).where(
            MonitorRun.task.is_not(None),
            MonitorRun.status.in_(_ACTIVE_MONITOR_RUN_STATUSES),
        )
    ):
        referenced_in_tasks.update(_extract_task_file_ids(task))
    now = datetime.now(UTC)
    for data in await db.scalars(
        select(ScheduleProposal.data).where(
            ~ScheduleProposal.cancelled,
            ~ScheduleProposal.confirmed,
            ScheduleProposal.deadline > now,
        )
    ):
        referenced_in_tasks.update(_extract_task_file_ids(data))
    files = list(candidates - referenced_in_tasks)
    unlinked: list[str] = []
    for offset in range(0, len(files), 500):
        surviving = (
            select(1)
            .where(
                or_(
                    DocumentImage.original_id == ChatFile.id,
                    DocumentImage.text_id == ChatFile.id,
                    DocumentImage.redacted_id == ChatFile.id,
                )
            )
            .exists(),
            select(1)
            .where(
                or_(
                    DocumentRun.source_id == ChatFile.id,
                    DocumentRun.workbook_id == ChatFile.id,
                    DocumentRun.base_version_id == ChatFile.id,
                    DocumentRun.draft_file_id == ChatFile.id,
                    DocumentRun.proposal_file_id == ChatFile.id,
                )
            )
            .exists(),
            select(1)
            .where(
                or_(
                    WorkbookHead.current_file_id == ChatFile.id,
                    WorkbookHead.workbook_id == ChatFile.id,
                )
            )
            .exists(),
            select(1).where(ProtectedColumn.workbook_id == ChatFile.id).exists(),
            select(1).where(MonitorRun.source_file_id == ChatFile.id).exists(),
            select(1).where(MonitorRun.screenshot_file_id == ChatFile.id).exists(),
            select(1).where(MonitorRule.baseline_id == ChatFile.id).exists(),
        )
        removed = await db.scalars(
            delete(ChatFile)
            .where(
                ChatFile.id.in_(files[offset : offset + 500]),
                ChatFile.message_id.is_(None),
                ~or_(*surviving),
            )
            .returning(ChatFile.storage_path)
        )
        unlinked.extend(removed)
    return unlinked
