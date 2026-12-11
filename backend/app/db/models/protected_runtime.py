"""SQLite preferences, room aliases, CLI turns and API token usage models."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UTCDateTime


class RuntimePriority(Base):
    __tablename__ = "runtime_priorities"
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    task: Mapped[str] = mapped_column(String(16), primary_key=True)
    engines: Mapped[list[str]] = mapped_column(JSON)


class RoomCliPreferences(Base):
    __tablename__ = "room_cli_preferences"
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    engine: Mapped[str] = mapped_column(String(16))
    effort: Mapped[str] = mapped_column(String(16))
    model: Mapped[str | None] = mapped_column(String(128))
    permission_level: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RoomAlias(Base):
    __tablename__ = "alias_map"
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    alias: Mapped[str] = mapped_column(String(256), primary_key=True)
    canonical: Mapped[str] = mapped_column(String(256))
    kind: Mapped[str] = mapped_column(String(12))


class CliTurn(Base):
    """A completed local CLI turn. Sharing recent turns requires an explicit request."""

    __tablename__ = "cli_turns"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    engine: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    prompt: Mapped[str] = mapped_column(String)
    answer: Mapped[str] = mapped_column(String)


class ApiTurnUsage(Base, TimestampMixin):
    """Token counts an API key runner's provider reported for one saved turn. No text or key."""

    __tablename__ = "api_turn_usage"
    turn_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("cli_turns.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    engine: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)

    def __repr__(self) -> str:
        return f"<ApiTurnUsage(turn_id={self.turn_id}, engine={self.engine})>"


class RuntimeLocalModel(Base):
    __tablename__ = "runtime_local_models"
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    base_url: Mapped[str] = mapped_column(String(256))
    model: Mapped[str] = mapped_column(String(256))


class RuntimeDefaultModel(Base):
    """A chat runner's default model the user chose. Without one the runner picks the newest."""

    __tablename__ = "runtime_default_models"
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    engine: Mapped[str] = mapped_column(String(16), primary_key=True)
    model: Mapped[str] = mapped_column(String(128))

    def __repr__(self) -> str:
        return f"<RuntimeDefaultModel(engine={self.engine}, model={self.model})>"
