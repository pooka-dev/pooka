from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.conversation import Conversation
from app.db.models.document import DocumentRun, WorkbookHead
from app.db.models.monitor import MonitorRule, MonitorRun
from app.services.monitoring import consent


class AttentionItem(BaseModel):
    kind: Literal["login", "consent", "document", "notice"]
    room_id: UUID
    room_title: str | None
    run_id: UUID
    title: str
    occurred_at: datetime
    rule_id: UUID | None = None


async def pending_attention(db: AsyncSession, owner: UUID) -> list[AttentionItem]:
    now = datetime.now(UTC)
    recent = aliased(MonitorRun)
    latest_run = (
        select(recent.id)
        .where(recent.rule_id == MonitorRule.id)
        .order_by(recent.created_at.desc(), recent.id.desc())
        .limit(1)
        .correlate(MonitorRule)
        .scalar_subquery()
    )
    base = (
        select(
            Conversation.id,
            Conversation.title,
            MonitorRun.id,
            MonitorRule,
            MonitorRun.status,
            MonitorRun.created_at,
        )
        .select_from(Conversation)
        .join(MonitorRule, MonitorRule.conversation_id == Conversation.id)
        .join(MonitorRun, MonitorRun.rule_id == MonitorRule.id)
        .where(Conversation.user_id == owner)
    )
    schedules = await db.stream(
        base.where(
            (
                (MonitorRule.active_id == MonitorRun.id)
                & (MonitorRun.status == "WAITING_AUTH")
                & MonitorRun.space_id.is_not(None)
                & (MonitorRun.lease_until > now)
            )
            | ((MonitorRun.status == "NOTICE_CONFIRMATION_REQUIRED") & MonitorRule.enabled)
            | (
                (MonitorRule.last_status == "EXTERNAL_CONSENT_REQUIRED")
                & MonitorRule.enabled
                & MonitorRule.summary_engine.in_(("managed", "claude-managed", "company"))
                & MonitorRule.active_id.is_(None)
                & (MonitorRun.id == latest_run)
                & (MonitorRun.status == "EXTERNAL_CONSENT_REQUIRED")
            )
        )
        .order_by(MonitorRun.created_at.desc(), MonitorRun.id.desc())
        .execution_options(yield_per=100)
    )
    pending = []
    try:
        async for room, title, run, rule, status, created_at in schedules:
            if status == "EXTERNAL_CONSENT_REQUIRED" and consent.current(rule, now):
                continue
            pending.append(
                AttentionItem(
                    kind={
                        "WAITING_AUTH": "login",
                        "NOTICE_CONFIRMATION_REQUIRED": "notice",
                        "EXTERNAL_CONSENT_REQUIRED": "consent",
                    }[status],
                    room_id=room,
                    room_title=title,
                    run_id=run,
                    rule_id=rule.id,
                    title=rule.name,
                    occurred_at=created_at,
                )
            )
            if len(pending) == 100:
                break
    finally:
        await schedules.close()
    documents = await db.execute(
        select(
            Conversation.id,
            Conversation.title,
            DocumentRun.id,
            DocumentRun.workbook_filename,
            DocumentRun.created_at,
        )
        .join(Conversation, Conversation.id == DocumentRun.conversation_id)
        .join(
            WorkbookHead,
            (WorkbookHead.conversation_id == DocumentRun.conversation_id)
            & (WorkbookHead.workbook_id == DocumentRun.workbook_id)
            & (WorkbookHead.current_file_id == DocumentRun.base_version_id),
        )
        .where(
            Conversation.user_id == owner,
            DocumentRun.status.in_(("DRAFT_READY", "REVIEW_REQUIRED")),
        )
        .order_by(DocumentRun.updated_at.desc(), DocumentRun.id.desc())
        .limit(100)
    )
    return pending + [
        AttentionItem(
            kind="document",
            room_id=room,
            room_title=title,
            run_id=run,
            title=filename,
            occurred_at=created_at,
        )
        for room, title, run, filename, created_at in documents
    ]
