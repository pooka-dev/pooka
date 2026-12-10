"""Room schedules and durable, occurrence-scoped execution checkpoints."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utc_now


class MonitorRule(Base):
    __tablename__ = "monitor_rules"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    url: Mapped[str]
    selector: Mapped[str]
    task: Mapped[dict | None] = mapped_column(JSON)
    summary_engine: Mapped[str] = mapped_column(default="diff", server_default="diff")
    prompt_engine: Mapped[str | None]
    prompt_model: Mapped[str | None]
    prompt_effort: Mapped[str | None]
    browser: Mapped[str] = mapped_column(default="ego-lite", server_default="ego-lite")
    skip_captcha: Mapped[bool] = mapped_column(default=False, server_default="0")
    keep_screenshots: Mapped[bool] = mapped_column(default=True, server_default="1")
    allow_external: Mapped[bool] = mapped_column(default=False, server_default="0")
    external_consent_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    external_consent_destination: Mapped[str | None]
    response_scope: Mapped[dict | None] = mapped_column(JSON)
    at_time: Mapped[str | None]
    weekday: Mapped[int | None]
    interval_minutes: Mapped[int]
    timezone: Mapped[str]
    enabled: Mapped[bool] = mapped_column(default=True)
    next_due: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    pending_notice_pins: Mapped[list | None] = mapped_column(JSON)
    dismissed_notice_hashes: Mapped[dict | None] = mapped_column(JSON)
    notice_pins: Mapped[dict | None] = mapped_column(JSON)
    first_missed_due: Mapped[datetime | None] = mapped_column(UTCDateTime())
    missed_count: Mapped[int] = mapped_column(default=0)
    last_status: Mapped[str] = mapped_column(default="READY")
    active_id: Mapped[UUID | None]
    baseline_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_files.id", ondelete="SET NULL")
    )
    # Opaque label of the signed-in account, supplied by the agent or user. Never parsed.
    account: Mapped[str | None]
    # Read scope (room, account, url, selector) the baseline snapshot was captured under.
    baseline_scope: Mapped[dict | None] = mapped_column(JSON)


class MonitorRun(Base):
    __tablename__ = "monitor_runs"
    __table_args__ = (UniqueConstraint("rule_id", "occurrence"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rule_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitor_rules.id", ondelete="CASCADE"), index=True
    )
    business_date: Mapped[date | None]
    notice_review: Mapped[dict | None] = mapped_column(JSON)
    occurrence: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime())
    allow_parallel: Mapped[bool] = mapped_column(default=False, server_default="0")
    queue_position: Mapped[int | None] = mapped_column(index=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    space_id: Mapped[int | None]
    summary: Mapped[str] = mapped_column(default="")
    browser: Mapped[str] = mapped_column(default="ego-lite", server_default="ego-lite")
    source_url: Mapped[str]
    task: Mapped[dict | None] = mapped_column(JSON)
    checklist: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default="[]")
    checkpoint: Mapped[str | None]
    document_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("document_runs.id", ondelete="SET NULL")
    )
    # The read scope this run was queued for. A later rule edit cannot relabel what it reads.
    account: Mapped[str | None]
    selector: Mapped[str | None]
    response_scope: Mapped[dict | None] = mapped_column(JSON)
    source_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_files.id", ondelete="SET NULL")
    )
    screenshot_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_files.id", ondelete="SET NULL")
    )
    screenshot_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    screenshot_status: Mapped[str | None]


class ScheduleProposal(Base):
    __tablename__ = "schedule_proposals"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    data: Mapped[dict] = mapped_column(JSON)
    deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    cancelled: Mapped[bool] = mapped_column(default=False)
    rule_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("monitor_rules.id", ondelete="SET NULL")
    )
    confirmed: Mapped[bool] = mapped_column(default=False)


class SavedPage(Base):
    __tablename__ = "saved_pages"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    url: Mapped[str]
    selector: Mapped[str]
    position: Mapped[int] = mapped_column(default=0)


class NoticeRegistrationEvent(Base):
    __tablename__ = "notice_registration_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitor_rules.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    removed: Mapped[list] = mapped_column(JSON)
    dismissed: Mapped[dict] = mapped_column(JSON)
    detached: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
