"""Room-owned, encrypted replacement values for pseudonymized files."""

from uuid import UUID

from sqlalchemy import ForeignKey, Integer, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FilePseudonymVault(Base):
    __tablename__ = "file_pseudonym_vaults"

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)

    def __repr__(self) -> str:
        return f"<FilePseudonymVault(conversation_id={self.conversation_id}, revision={self.revision})>"
