"""Compare-and-swap persistence for ciphertext, with no access to raw values."""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.file_pseudonym import FilePseudonymVault


async def read(db: AsyncSession, room: UUID) -> FilePseudonymVault | None:
    return await db.get(FilePseudonymVault, room)


async def store(db: AsyncSession, *, room: UUID, revision: int | None, ciphertext: str) -> bool:
    if revision is None:
        statement = (
            insert(FilePseudonymVault)
            .values(conversation_id=room, revision=1, ciphertext=ciphertext)
            .on_conflict_do_nothing(index_elements=["conversation_id"])
        )
    else:
        statement = (
            update(FilePseudonymVault)
            .where(
                FilePseudonymVault.conversation_id == room, FilePseudonymVault.revision == revision
            )
            .values(revision=revision + 1, ciphertext=ciphertext)
        )
    result = await db.execute(statement.returning(FilePseudonymVault.conversation_id))
    await db.flush()
    return result.scalar_one_or_none() is not None
