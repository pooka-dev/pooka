"""SQLite persistence for completed local CLI turns."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.conversation import Conversation
from app.services.protected_runtime.models import CliTurn


async def save_cli_turn(
    db: AsyncSession, *, room: UUID, engine: str, prompt: str, answer: str
) -> CliTurn | None:
    """Save the turn and touch its room in the same transaction if the room still exists."""
    saved_room = await db.scalar(
        update(Conversation)
        .where(Conversation.id == room)
        .values(updated_at=datetime.now(UTC))
        .returning(Conversation.id)
    )
    if saved_room is None:
        return None
    turn = CliTurn(conversation_id=room, engine=engine, prompt=prompt, answer=answer)
    db.add(turn)
    await db.flush()
    await db.refresh(turn)
    return turn


async def cli_history(db: AsyncSession, room: UUID) -> dict[str, list[dict[str, str]]]:
    rows = list(
        await db.scalars(
            select(CliTurn)
            .where(CliTurn.conversation_id == room)
            .order_by(CliTurn.id.desc())
            .limit(100)
        )
    )
    messages = []
    for row in reversed(rows):
        messages.extend(
            [{"role": "user", "content": row.prompt}, {"role": "assistant", "content": row.answer}]
        )
    return {"messages": messages}


async def recent_cli_turns(
    db: AsyncSession, room: UUID, *, limit: int = 3
) -> list[tuple[str, str]]:
    """Take a contiguous suffix of complete turns, within a 12k-character context budget."""
    turns = []
    remaining = 12000
    rows = await db.execute(
        select(CliTurn.prompt, CliTurn.answer)
        .where(CliTurn.conversation_id == room)
        .order_by(CliTurn.id.desc())
        .limit(limit)
    )
    for prompt, answer in rows:
        size = len(prompt) + len(answer)
        if size > remaining:
            break
        turns.append((prompt, answer))
        remaining -= size
    return list(reversed(turns))
