"""Room schedules and durable, occurrence-scoped execution checkpoints."""

from datetime import datetime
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
    summary_engine: Mapped[str] = mapped_column(default="diff", server_default="diff")
    allow_external: Mapped[bool] = mapped_column(default=False, server_default="0")
    response_scope: Mapped[dict | None] = mapped_column(JSON)
    at_time: Mapped[str | None]
    weekday: Mapped[int | None]
    interval_minutes: Mapped[int]
    timezone: Mapped[str]
    enabled: Mapped[bool] = mapped_column(default=True)
    next_due: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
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
    occurrence: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    space_id: Mapped[int | None]
    summary: Mapped[str] = mapped_column(default="")
    source_url: Mapped[str]
    # The read scope this run was queued for. A later rule edit cannot relabel what it reads.
    account: Mapped[str | None]
    selector: Mapped[str | None]
    response_scope: Mapped[dict | None] = mapped_column(JSON)
    source_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_files.id", ondelete="SET NULL")
    )


class SavedPage(Base):
    __tablename__ = "saved_pages"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    url: Mapped[str]
    selector: Mapped[str]
    position: Mapped[int] = mapped_column(default=0)
