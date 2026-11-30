"""Pin the local attachment bytes the room owner explicitly registered."""

import asyncio
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError
from app.db.models.chat_file import ChatFile
from app.db.models.document import WorkbookHead
from app.db.models.monitor import MonitorRule, NoticeRegistrationEvent
from app.repositories.monitor import room_file
from app.services.file_storage import fingerprint, get_file_storage


async def current_hash(file: ChatFile) -> str:
    path = get_file_storage().get_full_path(file.storage_path)
    if not path:
        raise FileNotFoundError
    stamp = await asyncio.to_thread(fingerprint, path)
    file.content_fingerprint = stamp
    return stamp["sha256"]


async def pin(db: AsyncSession, room: UUID, file_id: UUID) -> str:
    file = await room_file(db, room, file_id)
    if (file.file_type, file.filename.lower().rsplit(".", 1)[-1]) not in {
        ("text", "txt"),
        ("xlsx", "xlsx"),
    }:
        raise BadRequestError("이 방의 TXT 또는 XLSX 공지를 선택하세요.")
    try:
        return await current_hash(file)
    except (ValueError, OSError) as exc:
        raise BadRequestError("이 방에 공지 원본을 다시 첨부하세요.") from exc


async def apply(
    db: AsyncSession,
    rule: MonitorRule,
    register_ids: list[UUID],
    remove_ids: list[UUID],
    *,
    replace: bool,
    detach_ids: list[UUID] | None = None,
) -> None:
    task = rule.task
    if not task or not task.get("notice_scope"):
        raise BadRequestError("유효 공지 예약을 선택하세요.")
    pins = dict(rule.notice_pins or {})
    prior = list(task["notice_scope"]["source_ids"])
    detached = {str(i) for i in detach_ids or []}
    removed = {str(i) for i in remove_ids} | detached
    if task["notice_scope"]["workbook_id"] in removed:
        raise BadRequestError("대상 장부는 공지에서 제거할 수 없습니다.")
    if removed.intersection(str(i) for i in register_ids):
        raise BadRequestError("같은 파일을 동시에 등록하고 해제할 수 없습니다.")
    ids = list(
        dict.fromkeys([*(i for i in prior if i not in removed), *(str(i) for i in register_ids)])
    )
    if len(ids) > 64 or task["notice_scope"]["workbook_id"] in ids:
        raise BadRequestError("장부 이외의 구조화 공지는 예약마다 64개까지 등록할 수 있습니다.")
    before = pins.copy()
    dismissed = dict(rule.dismissed_notice_hashes or {})
    newly_dismissed = {}
    for key in removed:
        try:
            file = await room_file(db, rule.conversation_id, UUID(key))
        except BadRequestError:
            if key not in prior:
                raise
            if key in pins:
                newly_dismissed[key] = pins[key]
            continue
        if (file.file_type, file.filename.lower().rsplit(".", 1)[-1]) not in {
            ("text", "txt"),
            ("xlsx", "xlsx"),
        }:
            raise BadRequestError("이 방의 TXT 또는 XLSX 공지를 선택하세요.")
        try:
            newly_dismissed[key] = await current_hash(file)
        except (OSError, ValueError):
            if key in pins:
                newly_dismissed[key] = pins[key]
        if key in detached:
            if await db.scalar(
                select(WorkbookHead.workbook_id)
                .where(
                    WorkbookHead.conversation_id == rule.conversation_id,
                    (WorkbookHead.workbook_id == file.id)
                    | (WorkbookHead.current_file_id == file.id),
                )
                .limit(1)
            ):
                raise BadRequestError("이 방에서 사용하는 장부는 분리할 수 없습니다.")
            file.message_id = None
    dismissed.update(newly_dismissed)
    for key in removed:
        pins.pop(key, None)
    pending = set(rule.pending_notice_pins or [])
    for file_id in register_ids:
        key = str(file_id)
        if key in pins and not replace:
            continue
        pins[key] = await pin(db, rule.conversation_id, file_id)
        dismissed = {k: v for k, v in dismissed.items() if v != pins[key]}
        if replace:
            pending.discard(key)
    pending.difference_update(removed)
    if (
        before == pins
        and prior == ids
        and dismissed == (rule.dismissed_notice_hashes or {})
        and not detached
        and pending == set(rule.pending_notice_pins or [])
    ):
        return
    rule.pending_notice_pins = sorted(pending)
    rule.dismissed_notice_hashes = dismissed
    rule.notice_pins = pins
    rule.task = {**task, "notice_scope": {**task["notice_scope"], "source_ids": ids}}
    db.add(
        NoticeRegistrationEvent(
            rule_id=rule.id,
            before=before,
            after=pins,
            removed=sorted(removed),
            detached=sorted(detached),
            dismissed=newly_dismissed,
        )
    )
    await db.flush()


async def history(db: AsyncSession, rule: MonitorRule) -> list[NoticeRegistrationEvent]:
    return list(
        await db.scalars(
            select(NoticeRegistrationEvent)
            .where(NoticeRegistrationEvent.rule_id == rule.id)
            .order_by(NoticeRegistrationEvent.id)
        )
    )
