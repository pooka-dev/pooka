"""Publish a completed monitor run into its room's local files and SQLite state."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.repositories.monitor import lock_rule_for_run
from app.services import storage_budget
from app.services.file_upload import FileUploadService
from app.services.monitoring import scope
from app.services.monitoring.browser import Capture
from app.services.monitoring.screenshot import SCREENSHOT_TTL
from app.services.storage_budget import StorageFull

_MAX_SCREENSHOT_TOTAL_BYTES = 100 * 1024 * 1024
_TEXT_SNAPSHOT_RESERVE_BYTES = 16 * 1024 * 1024


async def _store_visit_screenshot(
    db: AsyncSession,
    owner: UUID,
    rule: MonitorRule,
    run: MonitorRun,
    screenshot_png: bytes | None,
    screenshot_status: str | None,
    now: datetime,
) -> None:
    if not rule.keep_screenshots:
        return
    if screenshot_status == "REDACTION_FAILED":
        run.screenshot_status = "REDACTION_FAILED"
        return
    if not screenshot_png:
        return
    # Dedicated screenshot ceiling (max 25% of storage limit, capped at 100 MiB) plus reserved
    # shared headroom prevents visit images from pushing subsequent text snapshots into STORAGE_FULL.
    budget = storage_budget.usage()
    screenshot_cap = min(_MAX_SCREENSHOT_TOTAL_BYTES, budget["limit_bytes"] // 4)
    reserve = min(_TEXT_SNAPSHOT_RESERVE_BYTES, budget["limit_bytes"] // 10)
    used_screenshots = int(
        await db.scalar(
            select(func.coalesce(func.sum(ChatFile.size), 0)).where(
                ChatFile.file_type == "monitor_screenshot"
            )
        )
        or 0
    )
    if (
        used_screenshots + len(screenshot_png) > screenshot_cap
        or budget["used_bytes"] + len(screenshot_png) > budget["limit_bytes"] - reserve
    ):
        run.screenshot_status = "STORAGE_FULL"
        return
    try:
        saved = await FileUploadService(db).save_file(
            user_id=owner,
            filename=f"monitor-visit-{run.id}.png",
            data=screenshot_png,
            mime_type="image/png",
            file_type="monitor_screenshot",
        )
    except StorageFull:
        # ADR 0006 Decision 3: stop storing new visit images when quota is reached without
        # discarding the text snapshot or failing the run itself.
        run.screenshot_status = "STORAGE_FULL"
        return
    run.screenshot_file_id = saved.id
    run.screenshot_expires_at = now + SCREENSHOT_TTL
    run.screenshot_status = "SAVED"


async def publish(
    db: AsyncSession,
    run_id: UUID,
    result: Capture,
    summary: str | None = None,
    *,
    now: datetime | None = None,
    screenshot_png: bytes | None = None,
    screenshot_status: str | None = None,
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
    if result.status in {"WAITING_AUTH", "WAITING_CAPTCHA"}:
        run.checkpoint = (
            "browser-captcha" if result.status == "WAITING_CAPTCHA" else "browser-login"
        )
        run.space_id = result.space
        rule.last_status = run.status = result.status
        run.lease_until = now + timedelta(hours=1)
        return
    rule.active_id = run.lease_until = None
    rule.last_status = run.status = result.status
    if result.status != "COLLECTED":
        return
    run.checkpoint = "collected"
    previous = await db.get(ChatFile, rule.baseline_id) if rule.baseline_id else None
    comparison = scope.compare(
        rule, run, previous.parsed_content if previous else None, result.text
    )
    if comparison.kind == "scope_mismatch":
        rule.last_status = run.status = "SCOPE_MISMATCH"
        return
    owner = await db.scalar(
        select(Conversation.user_id).where(Conversation.id == rule.conversation_id)
    )
    if not owner:
        raise NotFoundError()
    if comparison.kind == "unchanged":
        # Skip screenshot persistence on unchanged runs so high-frequency monitors cannot exhaust
        # local storage with identical frames (ADR 0006 Decision 3).
        rule.last_status = run.status = "SKIPPED_NO_CHANGE"
        return
    label = "기준 페이지 저장" if previous is None else "페이지 변경 감지"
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
    await _store_visit_screenshot(db, owner, rule, run, screenshot_png, screenshot_status, now)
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
    run.summary = summary or (comparison.difference[:4000] if previous else label)
    run.checkpoint = "published"
    rule.last_status = run.status = "CHANGED" if previous else "BASELINE_SAVED"
