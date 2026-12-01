"""Publish a completed monitor run into its room's local files and SQLite state."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.repositories.monitor import lock_rule_for_run
from app.services.file_upload import FileUploadService
from app.services.monitoring import scope
from app.services.monitoring.browser import Capture
from app.services.storage_budget import StorageFull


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
    if comparison.kind == "unchanged":
        rule.last_status = run.status = "SKIPPED_NO_CHANGE"
        return
    owner = await db.scalar(
        select(Conversation.user_id).where(Conversation.id == rule.conversation_id)
    )
    if not owner:
        raise NotFoundError()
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
