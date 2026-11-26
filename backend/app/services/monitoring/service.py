"""Persist monitor state before starting browser I/O. Only the current run can publish."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import ValidationError as SchemaError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, AppException, BadRequestError, NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.db.session import get_worker_db_context
from app.repositories.monitor import lock_rule_for_run
from app.schemas.monitor import MonitorEdit, MonitorInput
from app.services.documents.images import Redaction, process_image
from app.services.file_upload import FileUploadService
from app.services.monitoring import scope
from app.services.monitoring.browser import CAPTURE_TIMEOUT, Capture, capture_page
from app.services.monitoring.schedule import elapsed, next_due
from app.services.monitoring.summary import (
    PUBLISH_MARGIN,
    SUMMARY_BOUND,
    line_diff,
    prepare,
    summarize,
)
from app.services.protected_runtime.preferences import room_dictionary
from app.services.storage_budget import StorageFull

logger = logging.getLogger(__name__)
Action = Literal["run", "resume", "confirm", "skip", "cancel"]
Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]
Job = tuple[UUID, str, str, int | None, dict | None]
Redactor = Callable[[bytes, dict[str, str], dict[str, str]], Awaitable[Redaction]]
# Local OCR of a Canvas: the child's own bound in images.recognize (45 s) plus normalization.
_OCR_BOUND = timedelta(seconds=50)
# The run lease covers the worst case of every step after the claim, so a valid summary is
# never sent only to be discarded at publication: capture, Canvas OCR, preparation, the
# slowest summary engine, and the publication margin.
RUN_LEASE = (
    timedelta(seconds=CAPTURE_TIMEOUT)
    + _OCR_BOUND
    + timedelta(seconds=10)
    + max(SUMMARY_BOUND.values())
    + PUBLISH_MARGIN
)


async def check_room(db: AsyncSession, room: UUID, user: UUID) -> None:
    if not await db.scalar(
        select(Conversation.id).where(Conversation.id == room, Conversation.user_id == user)
    ):
        raise NotFoundError("채팅방을 찾을 수 없습니다.")


async def get_rule(db: AsyncSession, room: UUID, rule_id: UUID) -> MonitorRule:
    rule = await db.scalar(
        select(MonitorRule).where(MonitorRule.id == rule_id, MonitorRule.conversation_id == room)
    )
    if rule is None:
        raise NotFoundError("모니터링 규칙을 찾을 수 없습니다.")
    return rule


async def create(db: AsyncSession, room: UUID, body: MonitorInput) -> MonitorRule:
    rule = MonitorRule(
        conversation_id=room,
        **body.model_dump(),
        next_due=next_due(
            datetime.now(UTC), body.interval_minutes, body.timezone, body.at_time, body.weekday
        ),
    )
    db.add(rule)
    await db.flush()
    return rule


async def _lock(db: AsyncSession, rule: MonitorRule) -> None:
    """Take SQLite's writer lock on the rule, then reload it.

    A copy read before the lock may predate a claim or a publication by the worker. Every
    decision after this call reads the committed row, and no other writer can change it.
    """
    await db.execute(
        update(MonitorRule)
        .where(MonitorRule.id == rule.id)
        .values(last_status=MonitorRule.last_status)
        .execution_options(synchronize_session=False)
    )
    await db.refresh(rule)


async def cancel(db: AsyncSession, rule: MonitorRule) -> None:
    await _lock(db, rule)
    if rule.active_id:
        await db.execute(
            update(MonitorRun)
            .where(MonitorRun.id == rule.active_id)
            .values(status="CANCELLED", lease_until=None)
            .execution_options(synchronize_session=False)
        )
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id)
            .values(active_id=None, last_status="CANCELLED")
            .execution_options(synchronize_session=False)
        )
        await db.refresh(rule)


async def edit(db: AsyncSession, rule: MonitorRule, patch: MonitorEdit) -> MonitorRule:
    fields = patch.model_dump(exclude_unset=True)
    await _lock(db, rule)
    enabled = fields.pop("enabled", rule.enabled)
    try:
        checked = MonitorInput.model_validate(
            {name: fields.get(name, getattr(rule, name)) for name in MonitorInput.model_fields}
        )
    except SchemaError as exc:
        raise BadRequestError("페이지 주소, 읽기 범위와 주기를 확인하세요.") from exc
    if enabled is None:
        raise BadRequestError("enabled must be a boolean")
    await cancel(db, rule)
    # A changed read scope, including a confirmed account change, starts a new baseline.
    if (
        checked.url,
        checked.selector,
        checked.model_dump()["response_scope"],
        checked.account,
    ) != (rule.url, rule.selector, rule.response_scope, rule.account):
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id)
            .values(baseline_id=None, baseline_scope=None)
            .execution_options(synchronize_session=False)
        )
        await db.refresh(rule)
    if (checked.interval_minutes, checked.timezone, checked.at_time, checked.weekday, enabled) != (
        rule.interval_minutes,
        rule.timezone,
        rule.at_time,
        rule.weekday,
        rule.enabled,
    ):
        rule.next_due = next_due(
            datetime.now(UTC),
            checked.interval_minutes,
            checked.timezone,
            checked.at_time,
            checked.weekday,
        )
        rule.missed_count = 0
    for field, value in checked.model_dump().items():
        setattr(rule, field, value)
    rule.enabled = enabled
    await db.flush()
    return rule


async def enqueue(db: AsyncSession, rule: MonitorRule, occurrence: str) -> None:
    run_id = uuid4()
    # The claim returns the committed scope under the writer lock. The caller's copy of the rule
    # may predate an edit that has since committed, so its fields are never copied.
    claim = (
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id, MonitorRule.active_id.is_(None))
            .values(active_id=run_id, last_status="QUEUED")
            .returning(
                MonitorRule.url,
                MonitorRule.account,
                MonitorRule.selector,
                MonitorRule.response_scope,
            )
            .execution_options(synchronize_session=False)
        )
    ).first()
    if claim:
        db.add(
            MonitorRun(
                id=run_id,
                rule_id=rule.id,
                occurrence=occurrence,
                status="QUEUED",
                source_url=claim.url,
                account=claim.account,
                selector=claim.selector,
                response_scope=claim.response_scope,
            )
        )
    await db.flush()
    await db.refresh(rule)


async def act(db: AsyncSession, rule: MonitorRule, action: Action) -> MonitorRule:
    if action == "cancel":
        await cancel(db, rule)
    elif action == "resume":
        run = await db.get(MonitorRun, rule.active_id) if rule.active_id else None
        if not run or run.status != "WAITING_AUTH" or run.space_id is None:
            raise AlreadyExistsError("로그인 확인을 기다리는 실행이 없습니다.")
        confirmed = await db.scalar(
            update(MonitorRun)
            .where(
                MonitorRun.id == run.id,
                MonitorRun.status == "WAITING_AUTH",
                MonitorRun.lease_until > datetime.now(UTC),
            )
            .values(status="QUEUED", lease_until=None)
            .returning(MonitorRun.id)
        )
        if not confirmed:
            raise AlreadyExistsError("로그인 확인 시간이 만료됐습니다. 새 실행을 시작하세요.")
        rule.last_status = "QUEUED"
    elif action in {"confirm", "skip"}:
        if not rule.missed_count:
            raise AlreadyExistsError("확인할 지난 회차가 없습니다.")
        if rule.active_id:
            raise AlreadyExistsError("현재 실행이 끝나면 다시 확인하세요.")
        count = rule.missed_count
        rule.missed_count = 0
        occurrence = "missed:" + rule.next_due.isoformat()
        if action == "skip":
            rule.last_status = "SKIPPED_MISSED"
            db.add(
                MonitorRun(
                    rule_id=rule.id,
                    occurrence=occurrence,
                    status=rule.last_status,
                    summary=f"지난 {count}회 건너뜀",
                    source_url=rule.url,
                )
            )
        else:
            await enqueue(db, rule, occurrence)
    elif not rule.active_id:
        await enqueue(db, rule, f"manual:{uuid4()}")
    await db.flush()
    await db.refresh(rule)
    return rule


async def advance_due(
    db: AsyncSession, now: datetime, *, recovered_at: datetime | None = None
) -> None:
    rules = list(
        await db.scalars(
            select(MonitorRule)
            .where(MonitorRule.enabled, MonitorRule.next_due <= now)
            .order_by(MonitorRule.next_due)
            .limit(50)
        )
    )
    for rule in rules:
        due = rule.next_due
        count, following = elapsed(
            due, now, rule.interval_minutes, rule.timezone, rule.at_time, rule.weekday
        )
        missed = (
            (recovered_at is not None and due <= recovered_at)
            or now - due > timedelta(seconds=20)
            or rule.missed_count > 0
            or rule.active_id is not None
        )
        values: dict[str, object] = {"next_due": following}
        if missed:
            values["missed_count"] = MonitorRule.missed_count + count
        claimed = await db.scalar(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id, MonitorRule.next_due == due)
            .values(**values)
            .returning(MonitorRule.id)
        )
        if claimed and not missed:
            await enqueue(db, rule, due.isoformat())


async def claim_job(
    db: AsyncSession, now: datetime
) -> tuple[UUID, str, str, int | None, dict | None] | None:
    # An uncertain interrupted capture may have handed control to the user. Never replay it.
    expired = list(
        await db.scalars(
            select(MonitorRun).where(
                MonitorRun.lease_until <= now,
                MonitorRun.status.in_(("RUNNING", "WAITING_AUTH", "SUMMARIZING")),
            )
        )
    )
    for run in expired:
        expired_id = await db.scalar(
            update(MonitorRun)
            .where(
                MonitorRun.id == run.id,
                MonitorRun.status == run.status,
                MonitorRun.lease_until <= now,
            )
            .values(status="EXPIRED", lease_until=None)
            .returning(MonitorRun.id)
        )
        if expired_id is None:
            continue
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.active_id == run.id)
            .values(active_id=None, last_status="EXPIRED")
        )
    pair = (
        await db.execute(
            select(MonitorRun, MonitorRule)
            .join(MonitorRule, MonitorRule.active_id == MonitorRun.id)
            .where(MonitorRun.status == "QUEUED")
            .order_by(MonitorRun.created_at)
            .limit(1)
        )
    ).first()
    if not pair:
        return None
    run, rule = pair
    claimed = await db.scalar(
        update(MonitorRun)
        .where(MonitorRun.id == run.id, MonitorRun.status == "QUEUED")
        .values(status="RUNNING", lease_until=now + RUN_LEASE)
        .returning(MonitorRun.id)
    )
    if not claimed:
        return None
    rule.last_status = "RUNNING"
    # Read exactly the scope the run was queued with (scope.of_run labels it the same way).
    where = scope.of_run(rule, run)
    return run.id, where["url"], where["selector"], run.space_id, where["response_scope"]


async def publish(
    db: AsyncSession,
    run_id: UUID,
    result: Capture,
    summary: str | None = None,
    *,
    now: datetime | None = None,
) -> None:
    # Obtain SQLite's writer lock and verify ownership of the execution before saving files.
    valid = await lock_rule_for_run(db, run_id=run_id)
    if not valid:
        return
    now = now or datetime.now(UTC)
    run = await db.scalar(
        select(MonitorRun).where(
            MonitorRun.id == run_id,
            MonitorRun.rule_id == valid,
            MonitorRun.status.in_(("RUNNING", "SUMMARIZING")),
            MonitorRun.lease_until > now,
        )
    )
    if run is None:
        return
    rule = await db.get(MonitorRule, valid)
    assert rule is not None
    if result.status == "WAITING_AUTH":
        run.space_id = result.space
        rule.last_status = run.status = "WAITING_AUTH"
        run.lease_until = now + timedelta(hours=1)
        return
    rule.active_id = run.lease_until = None
    rule.last_status = run.status = result.status
    if result.status != "COLLECTED":
        return
    if not scope.comparable(rule, run):
        # Another room, account, URL or selector: never diff across scopes or replace the baseline.
        rule.last_status = run.status = "SCOPE_MISMATCH"
        return
    owner = await db.scalar(
        select(Conversation.user_id).where(Conversation.id == rule.conversation_id)
    )
    previous = await db.get(ChatFile, rule.baseline_id) if rule.baseline_id else None
    previous_text = previous.parsed_content if previous else None
    if previous_text == result.text:
        rule.last_status = run.status = "SKIPPED_NO_CHANGE"
        return
    if not owner:
        raise NotFoundError()
    label = "기준 페이지 저장" if previous is None else "페이지 변경 감지"
    diff = line_diff(previous_text or "", result.text)
    try:
        source = await FileUploadService(db).upload(
            user_id=owner,
            file_data=result.text.encode(),
            filename=f"monitor-{run.id}.txt",
            content_type="text/plain",
        )
    except StorageFull:
        rule.last_status = run.status = "STORAGE_FULL"
        return
    message = Message(
        conversation_id=rule.conversation_id,
        role="assistant",
        content=f"{label} · {rule.name}\n{rule.url}" + (f"\n\n{summary}" if summary else ""),
        model_name="local-monitor",
    )
    db.add(message)
    await db.flush()
    source.message_id = message.id
    rule.baseline_id = run.source_file_id = source.id
    rule.baseline_scope = scope.of_run(rule, run)
    run.summary = summary or (diff[:4000] if previous else label)
    rule.last_status = run.status = "CHANGED" if previous else "BASELINE_SAVED"


async def schedule_loop() -> None:
    recovered_at = datetime.now(UTC)
    while True:
        try:
            async with get_worker_db_context() as db:
                now = datetime.now(UTC)
                await advance_due(db, now, recovered_at=recovered_at)
        except Exception as exc:
            logger.warning("Monitor schedule unavailable (%s)", type(exc).__name__)
        await asyncio.sleep(3)


async def read_canvas(
    image: bytes,
    terms: dict[str, str],
    aliases: dict[str, str],
    redactor: Redactor | None = None,
) -> Capture:
    """Local OCR and redaction of a Canvas. Only the redacted text is ever published."""
    try:
        redacted = await (redactor or process_image)(image, terms, aliases)
    except AppException as exc:
        return Capture(exc.code)
    return Capture("COLLECTED", redacted.text)


async def run_job(
    job: Job,
    sessions: Sessions = get_worker_db_context,
    capture: Callable[..., Awaitable[Capture]] | None = None,
) -> None:
    """Capture one claimed run, summarize a comparable change, and publish the outcome."""
    run_id = job[0]
    result = await (capture or capture_page)(*job)
    if result.status == "CANVAS_READY" and result.image is not None:
        async with sessions() as db:
            room = await db.scalar(
                select(MonitorRule.conversation_id).where(MonitorRule.active_id == run_id)
            )
            if room is None:
                return
            terms, aliases = await room_dictionary(db, room)
        result = await read_canvas(result.image, terms, aliases)
    summary = None
    if result.status == "COLLECTED":
        async with sessions() as db:
            request = await prepare(db, run_id, result.text)
        if request is not None:
            try:
                summary = await summarize(request)
            except AppException as exc:
                result = Capture(exc.code)
            except Exception:
                result = Capture("SUMMARY_FAILED")
    async with sessions() as db:
        await publish(db, run_id, result, summary)


async def capture_loop() -> None:
    while True:
        try:
            async with get_worker_db_context() as db:
                job = await claim_job(db, datetime.now(UTC))
            if job:
                await run_job(job)
                continue
        except Exception as exc:
            logger.warning("Monitor worker could not finish cycle (%s)", type(exc).__name__)
        await asyncio.sleep(3)


async def monitor_loop() -> None:
    async with asyncio.TaskGroup() as group:
        group.create_task(schedule_loop())
        group.create_task(capture_loop())
