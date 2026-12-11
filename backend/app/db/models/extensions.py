"""SQLite models for per-room chat pseudonym vaults and user extension settings."""

from uuid import UUID

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class RoomChatPseudonymVault(Base, TimestampMixin):
    """Encrypted per-room chat pseudonym map, separate from ADR 0008 file_pseudonym_vaults."""

    __tablename__ = "room_chat_pseudonym_vaults"

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)

    def __repr__(self) -> str:
        return f"<RoomChatPseudonymVault(conversation_id={self.conversation_id}, revision={self.revision})>"


class UserExtensionSettings(Base, TimestampMixin):
    """Per-user defaults for permission level, pseudonym preview, trusted connectors, and workspace."""

    __tablename__ = "user_extension_settings"

    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    default_permission_level: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    pseudonym_preview_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    trusted_connectors: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    disabled_extensions: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    dismissed_discoveries: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    default_workspace_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    files_limit_bytes: Mapped[int] = mapped_column(
        BigInteger, default=10_000_000_000, nullable=False
    )
    # JSON object: discovered slug -> failure reason (folder_missing | unreadable | import_failed).
    discovery_failures: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    # JSON object {"cleaned": n, "failed": m} shown once after the legacy folder cleanup (PD-42).
    workspace_notice: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<UserExtensionSettings(user_id={self.user_id}, "
            f"default_permission_level={self.default_permission_level})>"
        )
