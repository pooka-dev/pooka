"""Immutable workbook versions are ChatFiles. Each room owns its current-version pointer."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UTCDateTime


class WorkbookHead(Base):
    __tablename__ = "workbook_heads"
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    workbook_id: Mapped[UUID] = mapped_column(
        ForeignKey("chat_files.id", ondelete="CASCADE"), primary_key=True
    )
    edit_draft_id: Mapped[UUID | None] = mapped_column()
    current_file_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id"), nullable=False)


class DocumentRun(Base, TimestampMixin):
    __tablename__ = "document_runs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    workbook_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id", ondelete="CASCADE"))
    source_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id", ondelete="CASCADE"))
    base_version_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id"))
    notice_business_date: Mapped[date | None]
    notice_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notice_run_id: Mapped[UUID | None]
    edit_revision_id: Mapped[UUID | None] = mapped_column()
    base_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    evidence_ir: Mapped[dict] = mapped_column(JSON)
    workbook_ir: Mapped[dict] = mapped_column(JSON)
    changes: Mapped[list] = mapped_column(JSON, default=list)
    excluded_changes: Mapped[list | None] = mapped_column(JSON)
    proposal_file_id: Mapped[UUID | None] = mapped_column(ForeignKey("chat_files.id"))
    proposal_sha256: Mapped[str | None] = mapped_column(String(64))
    draft_file_id: Mapped[UUID | None] = mapped_column(ForeignKey("chat_files.id"))
    draft_sha256: Mapped[str | None] = mapped_column(String(64))
    workbook_filename: Mapped[str] = mapped_column(String(255))
    source_filename: Mapped[str] = mapped_column(String(255))


class DocumentImage(Base):
    __tablename__ = "document_images"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    original_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id", ondelete="CASCADE"))
    text_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id", ondelete="CASCADE"))
    redacted_id: Mapped[UUID] = mapped_column(ForeignKey("chat_files.id", ondelete="CASCADE"))


class ProtectedColumn(Base):
    __tablename__ = "protected_columns"
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    workbook_id: Mapped[UUID] = mapped_column(
        ForeignKey("chat_files.id", ondelete="CASCADE"), primary_key=True
    )
    sheet: Mapped[str] = mapped_column(String(31), primary_key=True)
    column: Mapped[str] = mapped_column(String(3), primary_key=True)
    header_row: Mapped[int]
    header_fingerprint: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(12))
    revision: Mapped[UUID] = mapped_column(default=uuid4)
    enabled: Mapped[bool] = mapped_column(server_default=true())
