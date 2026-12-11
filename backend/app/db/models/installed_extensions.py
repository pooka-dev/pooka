"""ORM model for installed user skills, external MCP connectors, and plugins (Phase 3-4)."""

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class InstalledExtension(Base, TimestampMixin):
    """User-added or discovered extension (skill, MCP connector, or plugin parent/child)."""

    __tablename__ = "installed_extensions"
    __table_args__ = (UniqueConstraint("user_id", "slug", name="uq_installed_ext_user_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # skill | connector | plugin
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    source_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    parent_plugin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("installed_extensions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    transport: Mapped[str | None] = mapped_column(String(16), nullable=True)  # stdio | http
    endpoint_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    command_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    env_keys_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tools_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    auth_state: Mapped[str] = mapped_column(String(24), nullable=False, default="ready")
    # Name the server reported in `initialize`; shown once a tool call has succeeded (PD-47).
    server_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    name_from_server: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
