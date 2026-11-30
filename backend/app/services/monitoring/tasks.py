"""Execute bounded room-local schedule tasks through the document approval workflow."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException, BadRequestError, NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.repositories.monitor import lock_rule_for_run
from app.schemas.documents import CellChange, Evidence, Proposal, RunCreate, Target
from app.schemas.monitor import ScheduledTask, ScheduleSource
from app.services.documents import DocumentService
from app.services.file_storage import get_file_storage

_TEXT_TYPES = frozenset({"text", "hwp", "hwpx", "docx", "csv", "pdf", "markdown"})


async def sources(db: AsyncSession, room: UUID) -> list[ScheduleSource]:
    rows = await db.scalars(
        select(ChatFile)
        .join(Message, ChatFile.message_id == Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.id == room,
            ChatFile.user_id == Conversation.user_id,
            ChatFile.file_type.in_(_TEXT_TYPES | {"xlsx"}),
            (ChatFile.file_type == "xlsx") | (ChatFile.parsed_content.is_not(None)),
        )
        .order_by(ChatFile.created_at.desc())
        .limit(100)
    )
    return [
        ScheduleSource(
            id=file.id,
            filename=file.filename,
            format="workbook" if file.file_type == "xlsx" else "text",
        )
        for file in rows
        if file.file_type == "xlsx" or file.parsed_content
    ]


async def set_checklist_item(
    db: AsyncSession,
    room: UUID,
    owner: UUID,
    rule_id: UUID,
    run_id: UUID,
    index: int,
    checked: bool,
) -> None:
    # Set one element against the current row so concurrent checks keep their siblings.
    owned_rule = (
        select(MonitorRule.id)
        .join(Conversation, Conversation.id == MonitorRule.conversation_id)
        .where(MonitorRule.id == rule_id, Conversation.id == room, Conversation.user_id == owner)
    )
    changed = await db.scalar(
        update(MonitorRun)
        .where(
            MonitorRun.id == run_id,
            MonitorRun.rule_id.in_(owned_rule),
            MonitorRun.status == "CHECKLIST_POSTED",
            func.json_array_length(MonitorRun.checklist) > index,
        )
        .values(
            checklist=func.json_set(
                MonitorRun.checklist,
                f"$[{index}].checked",
                func.json("true" if checked else "false"),
            )
        )
        .returning(MonitorRun.id)
    )
    if changed is None:
        raise NotFoundError("이 방의 체크리스트 항목을 찾을 수 없습니다.")


async def _room_file(db: AsyncSession, room: UUID, file_id: UUID) -> ChatFile:
    file = await db.scalar(
        select(ChatFile)
        .join(Message, ChatFile.message_id == Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.id == room,
            ChatFile.id == file_id,
            ChatFile.user_id == Conversation.user_id,
        )
    )
    if file is None:
        raise BadRequestError("이 방에 첨부한 자료를 선택하세요.", code="TASK_SOURCE_UNAVAILABLE")
    return file


async def validate_task(db: AsyncSession, room: UUID, task: ScheduledTask | None) -> None:
    if task is None or task.source_id is None:
        return
    source = await _room_file(db, room, task.source_id)
    if source.file_type not in _TEXT_TYPES or not source.parsed_content:
        raise BadRequestError(
            "텍스트를 읽을 수 있는 자료를 선택하세요.", code="TASK_SOURCE_UNAVAILABLE"
        )
    if task.change and (await _room_file(db, room, task.change.workbook_id)).file_type != "xlsx":
        raise BadRequestError("수정할 XLSX 파일을 선택하세요.", code="TASK_SOURCE_UNAVAILABLE")


async def _draft(
    db: AsyncSession, room: UUID, owner: UUID, task: ScheduledTask, run: MonitorRun
) -> tuple[str, str, str | None]:
    assert task.change and task.source_id
    change = task.change
    service = DocumentService(db, room, owner)
    started = await service.start(
        RunCreate(
            workbook_id=change.workbook_id,
            source_id=task.source_id,
            sheet=change.sheet,
            cell=change.cell,
        ),
        check_web_freshness=False,
    )
    source, work = await service.sources(started.id)
    target = next(unit for unit in work.units if isinstance(unit, Target))
    if type(target.expected_value) is type(change.value) and target.expected_value == change.value:
        raise BadRequestError("기준 셀이 이미 같은 값입니다.", code="SKIPPED_NO_CHANGE")
    # Choose exact matching evidence where available. Treat any other value as a user-requested
    # change pending review. The existing document validator enforces type and grounding.
    evidence = [item for item in source.units if isinstance(item, Evidence)]
    if not evidence:
        raise BadRequestError("변경 검토에 사용할 근거가 없습니다.", code="TASK_SOURCE_UNAVAILABLE")
    matching = next(
        (item for item in evidence if item.exact and item.text.strip() == str(change.value)),
        None,
    )
    chosen = matching or evidence[0]
    draft = await service.propose(
        started.id,
        Proposal(
            schema_version=1,
            changes=[
                CellChange(
                    op="set_cell_value",
                    target_ref=target.target_ref,
                    value=change.value,
                    basis="direct" if matching else "derived",
                    evidence_refs=[chosen.evidence_ref],
                )
            ],
        ),
    )
    file_key = (
        await db.scalar(select(ChatFile.storage_path).where(ChatFile.id == draft.draft_file_id))
        if draft.draft_file_id
        else None
    )
    run.document_run_id = draft.id
    return (
        "DOCUMENT_REVIEW_REQUIRED" if draft.status == "REVIEW_REQUIRED" else "DOCUMENT_DRAFT_READY",
        f"{started.workbook_filename} · {change.sheet}!{change.cell} 변경 제안 · 승인 대기",
        file_key,
    )


async def process(db: AsyncSession, run_id: UUID) -> None:
    """Publish a non-web room task without launching a browser or a model."""
    run = await db.get(MonitorRun, run_id)
    if run is None or not run.task or run.task["kind"] == "web":
        return
    rule_id = await lock_rule_for_run(db, run_id=run_id)
    if not rule_id:
        return
    await db.refresh(run)
    if run.status != "RUNNING" or not run.lease_until or run.lease_until <= datetime.now(UTC):
        return
    lease = run.lease_until
    rule = await db.get(MonitorRule, rule_id)
    assert rule is not None
    owner = await db.scalar(
        select(Conversation.user_id).where(Conversation.id == rule.conversation_id)
    )
    task = ScheduledTask.model_validate(run.task)
    run.checkpoint = "room-task"
    if owner is None:
        status, summary = "TASK_SOURCE_UNAVAILABLE", ""
    else:
        previous = run.document_run_id
        file_key = None
        try:
            async with db.begin_nested():
                await validate_task(db, rule.conversation_id, task)
                if task.kind == "modify":
                    status, summary, file_key = await _draft(
                        db, rule.conversation_id, owner, task, run
                    )
                elif task.kind == "checklist":
                    run.checklist = [{"label": label, "checked": False} for label in task.items]
                    status, summary = (
                        "CHECKLIST_POSTED",
                        "\n".join(f"• {label}" for label in task.items),
                    )
                elif task.kind == "reminder":
                    status, summary = "REMINDER_POSTED", task.instruction
                else:
                    assert task.source_id
                    source = await _room_file(db, rule.conversation_id, task.source_id)
                    assert source.parsed_content
                    content = source.parsed_content[:48_000]
                    lines = [line.strip() for line in content.splitlines() if line.strip()]
                    limit = 3 if task.kind == "summary" else 6
                    text = "\n".join(lines[:limit])[:3000]
                    status = "ROOM_SUMMARY_READY" if task.kind == "summary" else "ROOM_REVIEW_READY"
                    summary = f"{source.filename} · 발췌 {min(limit, len(lines))}줄\n{text}"
                    run.source_file_id = source.id
                if datetime.now(UTC) >= lease:
                    raise BadRequestError("실행권이 만료됐습니다.", code="EXPIRED")
                db.add(
                    Message(
                        conversation_id=rule.conversation_id,
                        role="assistant",
                        content=f"{rule.name}\n\n{summary}",
                        model_name="local-schedule",
                    )
                )
        except AppException as exc:
            if file_key:
                await get_file_storage().delete(file_key)
            await db.refresh(run)
            run.document_run_id = previous
            status, summary = exc.code, ""
    run.summary = summary
    run.status = rule.last_status = status
    rule.active_id = run.lease_until = None
