"""Persist monitor state before starting browser I/O. Only the current run can publish."""

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, TypedDict
from uuid import UUID, uuid4
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo

import psutil
from pydantic import ValidationError as SchemaError
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from app.core.exceptions import (
    AlreadyExistsError,
    AppException,
    BadRequestError,
    ExternalServiceError,
    NotFoundError,
)
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation
from app.db.models.monitor import MonitorRule, MonitorRun
from app.db.models.user import User
from app.db.session import get_worker_db_context
from app.repositories.document import lock_owned_room, open_head, remove_unused_files
from app.schemas.monitor import (
    MissedSchedule,
    MissedScheduleBatch,
    MissedScheduleBatchResult,
    MissedScheduleSelection,
    MonitorBrowser,
    MonitorEdit,
    MonitorInput,
    NoticeScope,
    ScheduledTask,
)
from app.services.documents.cleanup import after_files_deleted
from app.services.documents.images import Redaction, process_image

_DEFAULT_PROCESS_IMAGE = process_image
from app.services.file_storage import get_file_storage
from app.services.monitoring import consent, notice_registry, scope
from app.services.monitoring.browser import CAPTURE_TIMEOUT, Capture, capture_page
from app.services.monitoring.power import read_power_state
from app.services.monitoring.prompt_runner import run as run_prompt_job
from app.services.monitoring.publication import publish as publish
from app.services.monitoring.schedule import at_date, next_due, plan_occurrence
from app.services.monitoring.screenshot import redact_visit_screenshot
from app.services.monitoring.summary import (
    PUBLISH_MARGIN,
    SUMMARY_BOUND,
    prepare,
    summarize,
)
from app.services.monitoring.tasks import process as process_local_task
from app.services.monitoring.tasks import validate_task
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.outbound_guard import MaskedField, verify_masked_fields
from app.services.protected_runtime.preferences import room_dictionary
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

logger = logging.getLogger(__name__)
_started_at: datetime | None = None
_recovery_ready: asyncio.Event | None = None
_SCHEDULE_EVENTS: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event] = WeakKeyDictionary()
_CAPTURE_EVENTS: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event] = WeakKeyDictionary()
_IDLE_POLL_SECONDS = 60.0
_ACTIVE_POLL_SECONDS = 3.0
# Below the 20 s due grace of plan_occurrence: a wake later than that turns an on-time occurrence
# into a missed one, and a clock jump or an out-of-process next_due change sends no wake event.
_SCHEDULE_IDLE_POLL_SECONDS = 15.0


def _loop_event(
    table: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event],
) -> asyncio.Event:
    loop = asyncio.get_running_loop()
    event = table.get(loop)
    if event is None:
        event = asyncio.Event()
        table[loop] = event
    return event


def _fire_event(table: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event]) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if ev := table.get(loop):
        ev.set()


_NOTIFY_KEY = "_monitor_notify_pending"


def _fire_table_on_loop(
    table: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event],
    loop: asyncio.AbstractEventLoop | None,
) -> None:
    if loop is not None:
        if not loop.is_closed() and (ev := table.get(loop)):
            loop.call_soon_threadsafe(ev.set)
    else:
        _fire_event(table)


@event.listens_for(Session, "after_commit")
def _dispatch_monitor_notifications(session: Session) -> None:
    pending: (
        dict[Any, dict[str, tuple[WeakKeyDictionary, asyncio.AbstractEventLoop | None]]] | None
    ) = session.info.get(_NOTIFY_KEY)
    if not pending:
        return
    tx = session.get_nested_transaction() or session.get_transaction()
    entries = pending.pop(tx, None)
    if not entries:
        return
    if tx and tx.parent:
        pending.setdefault(tx.parent, {}).update(entries)
        return
    for table, loop in entries.values():
        _fire_table_on_loop(table, loop)


@event.listens_for(Session, "after_transaction_end")
def _discard_monitor_notifications(session: Session, tx: SessionTransaction) -> None:
    pending = session.info.get(_NOTIFY_KEY)
    if not pending:
        return
    pending.pop(tx, None)
    if not pending:
        session.info.pop(_NOTIFY_KEY, None)


def _notify_after_commit(
    db: AsyncSession | None,
    key: str,
    table: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event],
) -> None:
    if db is None:
        _fire_event(table)
        return
    sync_session = db.sync_session
    tx = sync_session.get_nested_transaction() or sync_session.get_transaction()
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if tx is None:
        _fire_table_on_loop(table, loop)
        return
    sync_session.info.setdefault(_NOTIFY_KEY, {}).setdefault(tx, {})[key] = (table, loop)


def notify_schedule_changed(db: AsyncSession | None = None) -> None:
    _notify_after_commit(db, "schedule", _SCHEDULE_EVENTS)


def notify_queue_changed(db: AsyncSession | None = None) -> None:
    _notify_after_commit(db, "queue", _CAPTURE_EVENTS)


async def _wait_or_wake(
    table: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Event], timeout: float
) -> None:
    event = _loop_event(table)
    if event.is_set():
        event.clear()
        return
    with suppress(TimeoutError):
        await asyncio.wait_for(event.wait(), timeout=timeout)
    event.clear()


Action = Literal["run", "resume", "confirm", "skip", "cancel"]
Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]
Job = tuple[UUID, str, str, int | None, dict | None]
Redactor = Callable[[bytes, dict[str, str], dict[str, str]], Awaitable[Redaction]]
_OCR_BOUND = timedelta(seconds=50)
AVAILABLE_MEMORY_PER_CAPTURE = 512 * 1024**2
# Budget the full run so a valid external summary can still be published.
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


async def default_browser(db: AsyncSession, room: UUID) -> MonitorBrowser:
    choice = await db.scalar(
        select(User.monitor_browser)
        .join(Conversation, Conversation.user_id == User.id)
        .where(Conversation.id == room)
    )
    return "chrome" if choice == "chrome" else "ego-lite"


async def ego_profile(db: AsyncSession, owner: UUID) -> str | None:
    """The ego lite profile the user chose; None reads with ego lite's own default profile."""
    return await db.scalar(select(User.browser_profile).where(User.id == owner))


async def create(
    db: AsyncSession, room: UUID, body: MonitorInput, *, first_due: datetime | None = None
) -> MonitorRule:
    await validate_task(db, room, body.task)
    if body.task and body.task.notice_scope:
        await open_head(db, room, body.task.notice_scope.workbook_id)
    if "browser" not in body.model_fields_set and (body.task is None or body.task.kind == "web"):
        body = body.model_copy(update={"browser": await default_browser(db, room)})
    rule = MonitorRule(
        conversation_id=room,
        **body.model_dump(mode="json", exclude={"external_consent_destination"}),
        next_due=first_due
        or next_due(
            datetime.now(UTC),
            body.interval_minutes,
            body.timezone,
            body.at_time,
            body.weekday,
            first_valid=bool(body.task and body.task.notice_scope),
        ),
    )
    if body.allow_external and body.external_consent_destination:
        consent.grant(rule, body.external_consent_destination)
    db.add(rule)
    await db.flush()
    if body.task and body.task.notice_scope:
        await notice_registry.apply(db, rule, body.task.notice_scope.source_ids, [], replace=False)
    notify_schedule_changed(db)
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


async def cancel(db: AsyncSession, rule: MonitorRule, *, expected_run: UUID | None = None) -> None:
    await _lock(db, rule)
    if expected_run is not None and rule.active_id != expected_run:
        raise AlreadyExistsError("선택한 회차가 바뀌었습니다. 예약 상태를 다시 확인하세요.")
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


async def grant_blocked_run_consent(
    db: AsyncSession,
    rule: MonitorRule,
    run_id: UUID,
    destination: str,
    engine: str,
    timezone: str,
) -> MonitorRule:
    """Grant today's outbound permission without editing a rule or operating a run."""
    await _lock(db, rule)
    latest = await db.scalar(
        select(MonitorRun)
        .where(MonitorRun.rule_id == rule.id)
        .order_by(MonitorRun.created_at.desc(), MonitorRun.id.desc())
        .limit(1)
    )
    is_prompt = bool(rule.task and rule.task.get("kind") == "prompt")
    if (
        not rule.enabled
        or rule.active_id is not None
        or rule.last_status != "EXTERNAL_CONSENT_REQUIRED"
        or latest is None
        or latest.id != run_id
        or latest.status != "EXTERNAL_CONSENT_REQUIRED"
        or consent.rule_engine(rule) != engine
        or rule.timezone != timezone
        or (
            latest.task != rule.task
            if is_prompt
            else scope.of_run(rule, latest) != scope.of_rule(rule)
        )
    ):
        raise AlreadyExistsError("확인할 회차나 읽기 범위가 바뀌었습니다.")
    consent.grant(rule, destination)
    rule.allow_external = True
    await db.flush()
    return rule


async def register_notices(
    db: AsyncSession,
    rule: MonitorRule,
    source_ids: list[UUID],
    *,
    remove_ids: list[UUID] | None = None,
    detach_ids: list[UUID] | None = None,
) -> MonitorRule:
    await _lock(db, rule)
    await notice_registry.apply(
        db,
        rule,
        source_ids,
        remove_ids or [],
        replace=remove_ids is not None,
        detach_ids=detach_ids,
    )
    return rule


async def convert_notice(
    db: AsyncSession, rule: MonitorRule, scope: NoticeScope, *, confirm_target_change: bool = False
) -> MonitorRule:
    await _lock(db, rule)
    task = ScheduledTask.model_validate(rule.task) if rule.task else None
    if task and task.notice_scope == scope:
        return rule
    if not task or not task.change or task.kind != "modify" or rule.missed_count:
        raise AlreadyExistsError("지난 회차를 처리한 뒤 기존 고정값 예약을 전환하세요.")
    if task.change.workbook_id != scope.workbook_id:
        raise BadRequestError("기존 장부를 유지하세요.")
    if {(task.change.sheet, task.change.cell)} != {
        (t.sheet, t.cell) for t in scope.targets
    } and not confirm_target_change:
        raise BadRequestError(
            "전환으로 변경되는 대상 셀을 확인하세요.", code="TARGET_CONFIRMATION_REQUIRED"
        )
    updated = task.model_copy(update={"source_id": None, "change": None, "notice_scope": scope})
    await validate_task(db, rule.conversation_id, updated)
    await open_head(db, rule.conversation_id, scope.workbook_id)
    if rule.at_time:
        zone = ZoneInfo(rule.timezone)
        day = rule.next_due.astimezone(zone).date()
        if rule.next_due == at_date(day, rule.at_time, zone):
            rule.next_due = at_date(day, rule.at_time, zone, first_valid=True)
    rule.task = updated.model_dump(mode="json")
    await notice_registry.apply(db, rule, scope.source_ids, [], replace=True)
    await db.flush()
    return rule


async def edit(db: AsyncSession, rule: MonitorRule, patch: MonitorEdit) -> MonitorRule:
    fields = patch.model_dump(exclude_unset=True)
    await _lock(db, rule)
    enabled = fields.pop("enabled", rule.enabled)
    existing_kind = rule.task["kind"] if rule.task else "web"
    if fields and existing_kind not in {"web", "prompt"}:
        raise BadRequestError(
            "이 예약의 지시나 범위를 바꿀 때는 새 제안을 검토하세요.",
            code="SCHEDULE_PROPOSAL_REQUIRED",
        )
    if "task" in fields:
        incoming_task = fields["task"]
        if (
            existing_kind != "prompt"
            or not isinstance(incoming_task, dict)
            or incoming_task.get("kind") != "prompt"
        ):
            raise BadRequestError(
                "이 예약의 지시나 범위를 바꿀 때는 새 제안을 검토하세요.",
                code="SCHEDULE_PROPOSAL_REQUIRED",
            )
    merged = {name: fields.get(name, getattr(rule, name)) for name in MonitorInput.model_fields}
    if "prompt_engine" in fields and fields["prompt_engine"] != rule.prompt_engine:
        if "prompt_model" not in fields:
            merged["prompt_model"] = None
        if "prompt_effort" not in fields:
            merged["prompt_effort"] = None
    if merged.get("prompt_engine") == "local" and "prompt_effort" not in fields:
        merged["prompt_effort"] = None
    try:
        checked = MonitorInput.model_validate(merged)
    except SchemaError as exc:
        raise BadRequestError("페이지 주소, 읽기 범위와 주기를 확인하세요.") from exc
    if enabled is None:
        raise BadRequestError("enabled must be a boolean")
    if enabled or "task" in fields:
        await validate_task(db, rule.conversation_id, checked.task)
    await cancel(db, rule)
    old_prompt_file_ids: set[UUID] = set()
    if isinstance(rule.task, dict):
        for raw_id in rule.task.get("source_file_ids") or ():
            with suppress(ValueError):
                old_prompt_file_ids.add(UUID(str(raw_id)))
    checked_dump = checked.model_dump(mode="json")
    changed_scope = (
        checked.browser,
        checked.url,
        checked.selector,
        checked_dump["response_scope"],
        checked.account,
    ) != (rule.browser, rule.url, rule.selector, rule.response_scope, rule.account)
    changed_prompt = (
        rule.prompt_engine != checked.prompt_engine
        or rule.prompt_model != checked.prompt_model
        or rule.prompt_effort != checked.prompt_effort
        or rule.task != checked_dump["task"]
    )
    if changed_scope:
        if rule.last_status == "EXTERNAL_CONSENT_REQUIRED":
            rule.last_status = "READY"
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id)
            .values(baseline_id=None, baseline_scope=None)
            .execution_options(synchronize_session=False)
        )
        await db.refresh(rule)
        # Invalidate today's external consent on same-room prompt rules referencing this web rule,
        # so the new URL/selector's content requires fresh consent before external CLI transmission.
        ref_id = str(rule.id)
        dependent_rules = list(
            await db.scalars(
                select(MonitorRule).where(
                    MonitorRule.conversation_id == rule.conversation_id,
                    MonitorRule.id != rule.id,
                    MonitorRule.task.is_not(None),
                )
            )
        )
        for dep in dependent_rules:
            if (
                isinstance(dep.task, dict)
                and dep.task.get("kind") == "prompt"
                and ref_id in {str(x) for x in (dep.task.get("monitor_rule_ids") or ())}
            ):
                dep.external_consent_at = None
                dep.external_consent_destination = None
    elif (
        changed_prompt
        or (rule.summary_engine != checked.summary_engine and not checked.allow_external)
    ) and rule.last_status == "EXTERNAL_CONSENT_REQUIRED":
        rule.last_status = "READY"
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
            first_valid=bool(checked.task and checked.task.notice_scope),
        )
        rule.missed_count = 0
        rule.first_missed_due = None
    if (
        changed_scope
        or changed_prompt
        or rule.summary_engine != checked.summary_engine
        or rule.timezone != checked.timezone
        or not checked.allow_external
    ):
        rule.external_consent_at = None
        rule.external_consent_destination = None
    for field, value in checked.model_dump(
        mode="json", exclude={"external_consent_destination"}
    ).items():
        setattr(rule, field, value)
    rule.enabled = enabled
    if patch.allow_external is True and patch.external_consent_destination:
        consent.grant(rule, patch.external_consent_destination)
    await db.flush()
    new_prompt_file_ids: set[UUID] = set()
    if isinstance(rule.task, dict):
        for raw_id in rule.task.get("source_file_ids") or ():
            with suppress(ValueError):
                new_prompt_file_ids.add(UUID(str(raw_id)))
    dropped_file_ids = old_prompt_file_ids - new_prompt_file_ids
    if dropped_file_ids:
        paths = await remove_unused_files(db, dropped_file_ids)
        after_files_deleted(db, paths)
    notify_schedule_changed(db)
    return rule


async def enqueue(
    db: AsyncSession,
    rule: MonitorRule,
    occurrence: str,
    *,
    scheduled_for: datetime | None = None,
    allow_parallel: bool = False,
) -> None:
    run_id = uuid4()
    # Use the scope read under the writer lock; the caller may hold an older revision.
    claim = (
        await db.execute(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id, MonitorRule.active_id.is_(None))
            .values(active_id=run_id, last_status="QUEUED")
            .returning(
                MonitorRule.browser,
                MonitorRule.url,
                MonitorRule.account,
                MonitorRule.selector,
                MonitorRule.response_scope,
                MonitorRule.task,
            )
            .execution_options(synchronize_session=False)
        )
    ).first()
    if claim:
        position = await db.scalar(select(func.max(MonitorRun.queue_position)))
        db.add(
            MonitorRun(
                id=run_id,
                rule_id=rule.id,
                occurrence=occurrence,
                scheduled_for=scheduled_for,
                allow_parallel=allow_parallel,
                queue_position=(position or 0) + 1,
                business_date=(scheduled_for or datetime.now(UTC))
                .astimezone(ZoneInfo(rule.timezone))
                .date(),
                status="QUEUED",
                browser=claim.browser,
                source_url=claim.url,
                account=claim.account,
                selector=claim.selector,
                response_scope=claim.response_scope,
                task=claim.task,
                checkpoint="queued",
            )
        )
    await db.flush()
    await db.refresh(rule)
    if claim:
        notify_queue_changed(db)


async def act(
    db: AsyncSession,
    rule: MonitorRule,
    action: Action,
    *,
    clock: Callable[[], datetime] | None = None,
    expected_run: UUID | None = None,
    expected_missed: MissedScheduleSelection | None = None,
    allow_parallel: bool = False,
) -> MonitorRule:
    if action == "cancel":
        await cancel(db, rule, expected_run=expected_run)
        return rule
    await _lock(db, rule)
    if action in {"run", "resume", "confirm"}:
        paused, woke_at = read_power_state()
        if paused:
            raise AlreadyExistsError("절전 뒤 예약 확인이 끝나면 다시 시도하세요.")
        if action == "run" and rule.enabled and woke_at and rule.next_due <= woke_at:
            raise AlreadyExistsError(
                "절전 중 놓친 예약을 확인 중입니다. 잠시 후 목록을 확인하세요."
            )
    if action == "resume":
        if expected_run is not None and rule.active_id != expected_run:
            raise AlreadyExistsError("선택한 인증 대기가 끝났습니다. 예약 상태를 다시 확인하세요.")
        run = await db.get(MonitorRun, rule.active_id) if rule.active_id else None
        if not run or run.status not in {"WAITING_AUTH", "WAITING_CAPTCHA"} or run.space_id is None:
            raise AlreadyExistsError("사용자 인증을 기다리는 실행이 없습니다.")
        confirmed = await db.scalar(
            update(MonitorRun)
            .where(
                MonitorRun.id == run.id,
                MonitorRun.status == run.status,
                MonitorRun.lease_until > datetime.now(UTC),
            )
            .values(status="QUEUED")
            .returning(MonitorRun.id)
        )
        if not confirmed:
            raise AlreadyExistsError("인증 대기 시간이 만료됐습니다. 새 실행을 시작하세요.")
        rule.last_status = "QUEUED"
    elif action in {"confirm", "skip"}:
        if not rule.enabled or not rule.missed_count:
            raise AlreadyExistsError("확인할 지난 회차가 없습니다.")
        if rule.active_id:
            raise AlreadyExistsError("현재 실행이 끝나면 다시 확인하세요.")
        if expected_missed and (
            rule.missed_count != expected_missed.missed_count
            or rule.first_missed_due != expected_missed.first_due
            or _definition_revision(rule) != expected_missed.definition_revision
        ):
            raise AlreadyExistsError("놓친 예약이 바뀌었습니다. 목록을 다시 확인하세요.")
        count = rule.missed_count
        pending = plan_occurrence(
            rule.next_due,
            clock() if clock else datetime.now(UTC),
            rule.interval_minutes,
            rule.timezone,
            rule.at_time,
            rule.weekday,
            first_valid=bool(rule.task and rule.task.get("notice_scope")),
            awaiting_confirmation=True,
        )
        if pending and expected_missed:
            raise AlreadyExistsError("놓친 예약이 바뀌었습니다. 목록을 다시 확인하세요.")
        if pending:
            count += pending.missed_count
        scheduled_for = rule.first_missed_due
        remaining = 0
        next_missed = None
        if action == "confirm" and rule.task and rule.task.get("notice_scope"):
            if not scheduled_for:
                raise AlreadyExistsError("누락 회차의 원래 예정일을 확인할 수 없습니다.")
            remaining = count - 1
            if remaining:
                next_missed = next_due(
                    scheduled_for,
                    rule.interval_minutes,
                    rule.timezone,
                    rule.at_time,
                    rule.weekday,
                    first_valid=True,
                )
            count = 1
        if pending:
            rule.next_due = pending.next_due
        rule.first_missed_due = next_missed
        rule.missed_count = remaining
        occurrence = f"missed:{count}:{uuid4().hex}"
        if action == "skip":
            rule.last_status = "SKIPPED_MISSED"
            db.add(
                MonitorRun(
                    rule_id=rule.id,
                    occurrence=occurrence,
                    status=rule.last_status,
                    summary=f"지난 {count}회 건너뜀",
                    source_url=rule.url,
                    task=rule.task,
                    checkpoint="removed",
                )
            )
        else:
            await enqueue(
                db, rule, occurrence, scheduled_for=scheduled_for, allow_parallel=allow_parallel
            )
    elif rule.missed_count:
        raise AlreadyExistsError("놓친 예약의 실행 여부를 먼저 확인하세요.")
    elif not rule.active_id:
        await enqueue(db, rule, f"manual:{uuid4()}", scheduled_for=clock() if clock else None)
    await db.flush()
    await db.refresh(rule)
    if action in {"run", "resume", "confirm"}:
        notify_queue_changed(db)
    return rule


async def advance_due(
    db: AsyncSession, now: datetime, *, recovered_at: datetime | None = None
) -> int:
    rules = list(
        await db.scalars(
            select(MonitorRule)
            .where(MonitorRule.enabled, MonitorRule.next_due <= now)
            .order_by(MonitorRule.next_due)
            .limit(50)
        )
    )
    for rule in rules:
        await _lock(db, rule)
        if not rule.enabled:
            continue
        due = rule.next_due
        plan = plan_occurrence(
            due,
            now,
            rule.interval_minutes,
            rule.timezone,
            rule.at_time,
            rule.weekday,
            recovered_at=recovered_at,
            first_valid=bool(rule.task and rule.task.get("notice_scope")),
            awaiting_confirmation=rule.missed_count > 0,
            active=rule.active_id is not None,
        )
        if plan is None:
            continue
        values: dict[str, object] = {"next_due": plan.next_due}
        if plan.missed_count:
            if not rule.missed_count:
                values["first_missed_due"] = due
            values["missed_count"] = MonitorRule.missed_count + plan.missed_count
        claimed = await db.scalar(
            update(MonitorRule)
            .where(MonitorRule.id == rule.id, MonitorRule.next_due == due)
            .values(**values)
            .returning(MonitorRule.id)
        )
        if claimed and plan.occurrence is not None:
            await enqueue(db, rule, plan.occurrence, scheduled_for=due)
    return len(rules)


async def claim_job(
    db: AsyncSession, now: datetime, *, clock: Callable[[], datetime] | None = None
) -> tuple[UUID, str, str, int | None, dict | None] | None:
    claimed = await _claim_next_job(db, now, clock=clock)
    return claimed[0] if claimed else None


async def _claim_next_job(
    db: AsyncSession,
    now: datetime,
    *,
    clock: Callable[[], datetime] | None = None,
    require_parallel: bool = False,
    can_start: bool = True,
) -> tuple[Job, bool] | None:
    # An uncertain interrupted capture may have handed control to the user. Never replay it.
    expired = list(
        await db.scalars(
            select(MonitorRun).where(
                MonitorRun.lease_until <= now,
                MonitorRun.status.in_(
                    (
                        "RUNNING",
                        "WAITING_AUTH",
                        "WAITING_CAPTCHA",
                        "SUMMARIZING",
                        "RUNNING_PROMPT",
                        "QUEUED",
                    )
                ),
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
    if not can_start:
        return None
    pair = (
        await db.execute(
            select(MonitorRun, MonitorRule)
            .join(MonitorRule, MonitorRule.active_id == MonitorRun.id)
            .where(MonitorRun.status == "QUEUED")
            .order_by(MonitorRun.queue_position.nulls_first(), MonitorRun.created_at, MonitorRun.id)
            .limit(1)
        )
    ).first()
    if not pair:
        return None
    run, rule = pair
    if require_parallel and not run.allow_parallel:
        return None
    await _lock(db, rule)
    if rule.active_id != run.id:
        return None
    claim_time = clock() if clock else now
    claimed = await db.scalar(
        update(MonitorRun)
        .where(
            MonitorRun.id == run.id,
            MonitorRun.status == "QUEUED",
            (MonitorRun.lease_until.is_(None)) | (MonitorRun.lease_until > claim_time),
        )
        .values(status="RUNNING", checkpoint="running", lease_until=claim_time + RUN_LEASE)
        .returning(MonitorRun.id)
    )
    if not claimed:
        return None
    rule.last_status = "RUNNING"
    where = scope.of_run(rule, run)
    response_scope = where["response_scope"]
    if response_scope and response_scope.get("account_field"):
        response_scope = {**response_scope, "expected_account": where["account"]}
    return (
        run.id,
        where["url"],
        where["selector"],
        run.space_id,
        response_scope,
    ), run.allow_parallel


async def recover_interrupted(db: AsyncSession, started_at: datetime) -> None:
    pairs = await db.execute(
        select(MonitorRun, MonitorRule)
        .join(MonitorRule, MonitorRule.active_id == MonitorRun.id)
        .where(
            MonitorRun.created_at <= started_at,
            MonitorRun.status.in_(("QUEUED", "RUNNING", "SUMMARIZING", "RUNNING_PROMPT")),
        )
    )
    for run, rule in pairs:
        await _lock(db, rule)
        await db.refresh(run)
        if rule.active_id != run.id or run.status not in {
            "QUEUED",
            "RUNNING",
            "SUMMARIZING",
            "RUNNING_PROMPT",
        }:
            continue
        if rule.enabled and run.task and run.task.get("notice_scope") and run.business_date:
            # The local review, draft pointer and post commit together.
            run.status = rule.last_status = "QUEUED"
            run.lease_until = None
            continue
        # Reuse the same browser Space while the original authentication lease is live.
        if run.status == "QUEUED" and run.space_id is not None:
            if rule.enabled and run.lease_until and run.lease_until > started_at:
                rule.last_status = run.status = (
                    "WAITING_CAPTCHA" if run.checkpoint == "browser-captcha" else "WAITING_AUTH"
                )
                continue
        elif rule.enabled and run.status == "QUEUED" and not run.occurrence.startswith("manual:"):
            prefix, _, remainder = run.occurrence.partition(":")
            count, _, _ = remainder.partition(":")
            rule.missed_count += int(count) if prefix == "missed" and count.isdecimal() else 1
            due = run.scheduled_for
            if due is None:
                with suppress(ValueError):
                    legacy_due = datetime.fromisoformat(run.occurrence)
                    if legacy_due.tzinfo is not None:
                        due = legacy_due
            if due and (rule.first_missed_due is None or due < rule.first_missed_due):
                rule.first_missed_due = due
        # Started runs can have already read or sent data. Do not replay them on restart.
        run.status, run.lease_until = "INTERRUPTED", None
        rule.active_id, rule.last_status = None, "INTERRUPTED"

    # A startup view must account for every due rule before it lists missed occurrences.
    while await advance_due(db, started_at, recovered_at=started_at):
        pass


async def _next_schedule_delay(db: AsyncSession, now: datetime) -> float:
    earliest = await db.scalar(
        select(func.min(MonitorRule.next_due)).where(MonitorRule.enabled.is_(True))
    )
    if earliest is None:
        return _SCHEDULE_IDLE_POLL_SECONDS
    remaining = (earliest - now).total_seconds()
    return max(1.0, min(_SCHEDULE_IDLE_POLL_SECONDS, remaining))


async def schedule_loop(recovered_at: datetime) -> None:
    while True:
        delay = _ACTIVE_POLL_SECONDS
        try:
            paused, woke_at = read_power_state()
            if not paused:
                async with get_worker_db_context() as db:
                    now = datetime.now(UTC)
                    cutoff = min(now, max(recovered_at, woke_at)) if woke_at else recovered_at
                    advanced = await advance_due(db, now, recovered_at=cutoff)
                    delay = (
                        _ACTIVE_POLL_SECONDS
                        if advanced
                        else await _next_schedule_delay(db, datetime.now(UTC))
                    )
        except Exception as exc:
            logger.warning("Monitor schedule unavailable (%s)", type(exc).__name__)
        await _wait_or_wake(_SCHEDULE_EVENTS, delay)


async def read_canvas(
    image: bytes,
    terms: dict[str, str],
    aliases: dict[str, str],
    redactor: Redactor | None = None,
) -> Capture:
    """Local OCR and redaction of a Canvas. Only verified redacted text and PNG are retained."""
    fn = redactor or process_image
    try:
        redacted = (
            await fn(image, terms, aliases, verify_output=True)
            if fn is _DEFAULT_PROCESS_IMAGE
            else await fn(image, terms, aliases)
        )
    except AppException as exc:
        return Capture(exc.code)
    png = getattr(redacted, "png", None)
    screenshot_error = False
    if png is not None:
        visible_unredacted = redacted.text.replace("[가림]", "").strip()
        if visible_unredacted:
            try:
                profile = active_profile()[0]
                ner_found = (
                    await asyncio.to_thread(ner_spans, visible_unredacted)
                    if profile is not None
                    else []
                )
                with DocumentVault(terms, aliases) as vault:
                    if profile is None and vault.free_text(visible_unredacted):
                        raise ProtectionError()
                    if ner_found or vault.mask(visible_unredacted) != visible_unredacted:
                        raise ProtectionError()
                    verify_masked_fields(
                        vault,
                        [
                            (
                                MaskedField(visible_unredacted, [], {"field": "canvas"}),
                                visible_unredacted,
                            )
                        ],
                    )
            except ProtectionError:
                png = None
                screenshot_error = True
    return Capture(
        "COLLECTED",
        redacted.text,
        screenshot=png,
        screenshot_error=screenshot_error,
        pre_redacted=png is not None,
    )


class CaptureOptions(TypedDict, total=False):
    skip_captcha: bool
    chrome_owner: UUID
    ego_profile: str
    capture_screenshot: bool


async def run_job(
    job: Job,
    sessions: Sessions = get_worker_db_context,
    capture: Callable[..., Awaitable[Capture]] | None = None,
) -> None:
    """Capture one claimed run, summarize a comparable change, and publish the outcome."""
    run_id = job[0]
    if not job[1]:
        async with sessions() as db:
            run_task = await db.scalar(select(MonitorRun.task).where(MonitorRun.id == run_id))
        if isinstance(run_task, dict) and run_task.get("kind") == "prompt":
            await run_prompt_job(run_id, sessions=sessions)
        else:
            async with sessions() as db:
                await process_local_task(db, run_id)
        return
    async with sessions() as db:
        options = (
            await db.execute(
                select(
                    MonitorRule.skip_captcha,
                    MonitorRule.keep_screenshots,
                    MonitorRule.conversation_id,
                    MonitorRun.browser,
                    Conversation.user_id,
                    User.browser_profile,
                )
                .select_from(MonitorRun)
                .join(MonitorRule, MonitorRule.active_id == MonitorRun.id)
                .join(Conversation, Conversation.id == MonitorRule.conversation_id)
                .outerjoin(User, User.id == Conversation.user_id)
                .where(
                    MonitorRun.id == run_id,
                    MonitorRun.status == "RUNNING",
                    MonitorRun.lease_until > datetime.now(UTC),
                )
            )
        ).one_or_none()
        if options is None:
            return
    capture_options: CaptureOptions = {}
    if options.skip_captcha:
        capture_options["skip_captcha"] = True
    if options.browser == "chrome":
        capture_options["chrome_owner"] = options.user_id
    elif options.browser_profile:
        capture_options["ego_profile"] = options.browser_profile
    if options.keep_screenshots and capture is None:
        capture_options["capture_screenshot"] = True
    capture_page_fn = capture or capture_page
    result = await capture_page_fn(*job, **capture_options)
    if result.status == "CANVAS_READY" and result.image is not None:
        async with sessions() as db:
            room = await db.scalar(
                select(MonitorRule.conversation_id).where(MonitorRule.active_id == run_id)
            )
            if room is None:
                return
            terms, aliases = await room_dictionary(db, room)
        result = await read_canvas(result.image, terms, aliases)
    screenshot_png: bytes | None = None
    screenshot_status: str | None = None
    if result.status == "COLLECTED" and options.keep_screenshots:
        if result.pre_redacted and result.screenshot is not None:
            screenshot_png = result.screenshot
        elif result.screenshot is not None and result.screenshot_meta is not None:
            try:
                async with sessions() as db:
                    terms, aliases = await room_dictionary(db, options.conversation_id)
                screenshot_png = await asyncio.to_thread(
                    redact_visit_screenshot,
                    result.screenshot,
                    result.text,
                    result.screenshot_meta,
                    terms=terms,
                    aliases=aliases,
                )
            except Exception:
                screenshot_png = None
                screenshot_status = "REDACTION_FAILED"
        elif result.screenshot_error:
            screenshot_status = "REDACTION_FAILED"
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
        await publish(
            db,
            run_id,
            result,
            summary,
            screenshot_png=screenshot_png,
            screenshot_status=screenshot_status,
        )


def _capture_capacity() -> int:
    return psutil.virtual_memory().available // AVAILABLE_MEMORY_PER_CAPTURE


async def _run_claimed_job(job: Job) -> None:
    try:
        await run_job(job)
    except Exception as exc:
        logger.warning("Monitor worker could not finish a job (%s)", type(exc).__name__)


async def _next_capture_delay(db: AsyncSession, now: datetime) -> float:
    earliest_lease = await db.scalar(
        select(func.min(MonitorRun.lease_until)).where(
            MonitorRun.status.in_(("RUNNING", "SUMMARIZING", "RUNNING_PROMPT")),
            MonitorRun.lease_until.is_not(None),
        )
    )
    if earliest_lease is None:
        return _IDLE_POLL_SECONDS
    remaining = (earliest_lease - now).total_seconds()
    return max(1.0, min(15.0, remaining))


async def capture_loop() -> None:
    running: dict[asyncio.Task[None], bool] = {}
    async with asyncio.TaskGroup() as workers:
        while True:
            running = {task: parallel for task, parallel in running.items() if not task.done()}
            can_start = True
            idle_delay = _IDLE_POLL_SECONDS
            try:
                paused, _ = read_power_state()
                if paused:
                    idle_delay = min(_IDLE_POLL_SECONDS, 15.0)
                else:
                    can_start = len(running) < _capture_capacity() and all(running.values())
                    async with get_worker_db_context() as db:
                        now = datetime.now(UTC)
                        claimed = await _claim_next_job(
                            db,
                            now,
                            clock=lambda: datetime.now(UTC),
                            require_parallel=bool(running),
                            can_start=can_start,
                        )
                        if not claimed:
                            idle_delay = await _next_capture_delay(db, now)
                    if claimed:
                        job, parallel = claimed
                        running[workers.create_task(_run_claimed_job(job))] = parallel
                        continue
            except Exception as exc:
                logger.warning("Monitor worker could not finish cycle (%s)", type(exc).__name__)
            if running:
                await asyncio.wait(
                    running, timeout=_ACTIVE_POLL_SECONDS, return_when=asyncio.FIRST_COMPLETED
                )
            else:
                delay = _ACTIVE_POLL_SECONDS if not can_start else idle_delay
                await _wait_or_wake(_CAPTURE_EVENTS, delay)


def _definition_revision(rule: MonitorRule) -> str:
    definition = (
        scope.of_rule(rule),
        rule.name,
        rule.task,
        rule.keep_screenshots,
        rule.interval_minutes,
        rule.timezone,
        rule.at_time,
        rule.weekday,
        rule.summary_engine,
        rule.prompt_engine,
        rule.prompt_model,
        rule.prompt_effort,
        rule.allow_external,
        rule.skip_captcha,
        rule.browser,
        rule.external_consent_destination,
        rule.external_consent_at.isoformat() if rule.external_consent_at else None,
    )
    return hashlib.sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest()


async def missed_schedules(db: AsyncSession, owner: UUID) -> list[MissedSchedule]:
    if _recovery_ready is not None:
        try:
            await asyncio.wait_for(_recovery_ready.wait(), timeout=5)
        except TimeoutError as exc:
            raise ExternalServiceError(
                "놓친 예약을 확인하고 있습니다. 잠시 후 다시 열어 주세요."
            ) from exc
    elif _started_at is not None:
        await recover_interrupted(db, _started_at)
    paused, woke_at = read_power_state()
    if not paused and woke_at:
        cutoff = min(datetime.now(UTC), woke_at)
        while await advance_due(db, cutoff, recovered_at=cutoff):
            pass
    rows = await db.execute(
        select(MonitorRule, Conversation.title)
        .join(Conversation, Conversation.id == MonitorRule.conversation_id)
        .where(Conversation.user_id == owner, MonitorRule.enabled, MonitorRule.missed_count > 0)
        .order_by(MonitorRule.first_missed_due.nulls_last(), MonitorRule.id)
    )
    return [
        MissedSchedule(
            room_id=rule.conversation_id,
            rule_id=rule.id,
            room_title=title,
            rule_name=rule.name,
            missed_count=rule.missed_count,
            first_due=rule.first_missed_due,
            definition_revision=_definition_revision(rule),
            can_run=rule.active_id is None,
            timezone=rule.timezone,
        )
        for rule, title in rows
    ]


async def queue_missed_batch(
    db: AsyncSession, owner: UUID, batch: MissedScheduleBatch
) -> MissedScheduleBatchResult:
    if read_power_state()[0]:
        raise AlreadyExistsError("절전 뒤 예약 확인이 끝나면 다시 시도하세요.")
    selected = {entry.rule_id: entry for entry in batch.schedules}
    if len(selected) != len(batch.schedules):
        raise BadRequestError("같은 예약을 두 번 선택했습니다.")
    rules = list(
        await db.scalars(
            select(MonitorRule)
            .join(Conversation, Conversation.id == MonitorRule.conversation_id)
            .where(Conversation.user_id == owner, MonitorRule.id.in_(selected))
            .order_by(MonitorRule.first_missed_due.nulls_last(), MonitorRule.id)
        )
    )
    if len(rules) != len(selected):
        raise NotFoundError("예약을 찾을 수 없습니다.")
    queued = 0
    for rule in rules:
        try:
            await act(
                db,
                rule,
                "confirm",
                expected_missed=selected[rule.id],
                allow_parallel=batch.mode == "parallel",
            )
        except AlreadyExistsError:
            continue
        queued += 1
    return MissedScheduleBatchResult(queued=queued, skipped=len(selected) - queued)


async def delete_rule(db: AsyncSession, rule: MonitorRule) -> None:
    """Delete a monitor rule and reclaim its unreferenced visit screenshots and attachments."""
    await _lock(db, rule)
    file_ids: set[UUID] = {
        fid
        for fid in await db.scalars(
            select(MonitorRun.screenshot_file_id).where(
                MonitorRun.rule_id == rule.id,
                MonitorRun.screenshot_file_id.is_not(None),
            )
        )
        if fid is not None
    }
    if isinstance(rule.task, dict):
        for raw_id in rule.task.get("source_file_ids") or ():
            with suppress(ValueError):
                file_ids.add(UUID(str(raw_id)))
    await db.delete(rule)
    await db.flush()
    if file_ids:
        paths = await remove_unused_files(db, file_ids)
        after_files_deleted(db, paths)
    notify_schedule_changed(db)


async def get_run_screenshot_path(db: AsyncSession, room: UUID, run_id: UUID) -> str:
    """Return the local storage path of a non-expired visit screenshot in ``room``."""
    row = (
        await db.execute(
            select(
                MonitorRun.screenshot_file_id,
                MonitorRun.screenshot_expires_at,
                ChatFile.storage_path,
            )
            .join(MonitorRule, MonitorRule.id == MonitorRun.rule_id)
            .join(ChatFile, ChatFile.id == MonitorRun.screenshot_file_id)
            .where(
                MonitorRun.id == run_id,
                MonitorRule.conversation_id == room,
                MonitorRun.screenshot_file_id.is_not(None),
                ChatFile.file_type == "monitor_screenshot",
            )
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("저장된 방문 화면이 없습니다.")
    _, expires_at, storage_path = row
    if expires_at is None or expires_at <= datetime.now(UTC):
        raise NotFoundError("방문 화면 보관 기한이 만료되었습니다.")
    full = get_file_storage().get_full_path(storage_path)
    if full is None or not full.is_file():
        raise NotFoundError("방문 화면 파일을 찾을 수 없습니다.")
    return str(full)


async def delete_run_screenshot(
    db: AsyncSession, room: UUID, run_id: UUID, *, owner_id: UUID | None = None
) -> None:
    """Manually delete one visit screenshot before its 7-day retention expires."""
    # Acquire SQLite's writer lock as the first statement so concurrent publish() cannot trigger SQLITE_BUSY.
    if owner_id is not None:
        await lock_owned_room(db, room, owner_id)
    locked_rule = await db.scalar(
        update(MonitorRule)
        .where(
            MonitorRule.conversation_id == room,
            MonitorRule.id
            == select(MonitorRun.rule_id).where(MonitorRun.id == run_id).scalar_subquery(),
        )
        .values(enabled=MonitorRule.enabled)
        .returning(MonitorRule.id)
    )
    if locked_rule is None:
        raise NotFoundError("이 방의 예약 회차를 찾을 수 없습니다.")
    run = await db.scalar(
        select(MonitorRun).where(MonitorRun.id == run_id, MonitorRun.rule_id == locked_rule)
    )
    if run is None:
        raise NotFoundError("이 방의 예약 회차를 찾을 수 없습니다.")
    file_id = run.screenshot_file_id
    if file_id is None:
        return
    run.screenshot_file_id = None
    run.screenshot_expires_at = None
    run.screenshot_status = "DELETED"
    await db.flush()
    paths = await remove_unused_files(db, {file_id})
    after_files_deleted(db, paths)


async def purge_expired_screenshots(db: AsyncSession, now: datetime | None = None) -> int:
    """Expire visit screenshots past their 7-day retention window and delete local files."""
    cutoff = now or datetime.now(UTC)
    expired_ids_subq = (
        select(MonitorRun.id)
        .where(
            MonitorRun.screenshot_file_id.is_not(None),
            MonitorRun.screenshot_expires_at.is_not(None),
            MonitorRun.screenshot_expires_at <= cutoff,
        )
        .limit(200)
        .scalar_subquery()
    )
    # Single write statement acquires SQLite's write lock up front without a deferred read upgrade.
    # Capture file IDs before nulling via a write-locked read after taking the lock on matching rows.
    locked_rows = list(
        await db.scalars(
            update(MonitorRun)
            .where(MonitorRun.id.in_(expired_ids_subq))
            .values(screenshot_status="EXPIRED")
            .returning(MonitorRun.id)
        )
    )
    if not locked_rows:
        return 0
    expired = list(await db.scalars(select(MonitorRun).where(MonitorRun.id.in_(locked_rows))))
    file_ids: set[UUID] = set()
    for run in expired:
        if run.screenshot_file_id is not None:
            file_ids.add(run.screenshot_file_id)
        run.screenshot_file_id = None
        run.screenshot_status = "EXPIRED"
    await db.flush()
    paths = await remove_unused_files(db, file_ids)
    after_files_deleted(db, paths)
    return len(expired)


async def screenshot_cleanup_loop() -> None:
    while True:
        sleep_seconds = 3600
        try:
            async with get_worker_db_context() as db:
                while await purge_expired_screenshots(db):
                    pass
        except Exception as exc:
            logger.warning("Screenshot cleanup unavailable (%s)", type(exc).__name__)
            sleep_seconds = 60
        await asyncio.sleep(sleep_seconds)


async def monitor_loop() -> None:
    global _recovery_ready, _started_at
    _started_at = datetime.now(UTC)
    _recovery_ready = asyncio.Event()
    try:
        while not _recovery_ready.is_set():
            try:
                async with get_worker_db_context() as db:
                    await recover_interrupted(db, _started_at)
                _recovery_ready.set()
            except Exception as exc:
                logger.warning("Monitor startup recovery unavailable (%s)", type(exc).__name__)
                await asyncio.sleep(3)
        async with asyncio.TaskGroup() as group:
            group.create_task(schedule_loop(_started_at))
            group.create_task(capture_loop())
            group.create_task(screenshot_cleanup_loop())
    finally:
        _recovery_ready = None
        _started_at = None
