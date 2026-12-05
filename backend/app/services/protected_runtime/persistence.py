"""SQLite persistence for completed chat runner turns and their token usage."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.conversation import Conversation
from app.services.protected_runtime.api_runners import TurnUsage
from app.services.protected_runtime.models import ApiTurnUsage, CliTurn


async def save_cli_turn(
    db: AsyncSession,
    *,
    room: UUID,
    engine: str,
    prompt: str,
    answer: str,
    started_at: datetime,
    usage: TurnUsage | None = None,
) -> CliTurn | None:
    """Save the turn, its token counts and the room's touch in one transaction if the room
    still exists."""
    saved_room = await db.scalar(
        update(Conversation)
        .where(Conversation.id == room)
        .values(updated_at=datetime.now(UTC))
        .returning(Conversation.id)
    )
    if saved_room is None:
        return None
    turn = CliTurn(
        conversation_id=room, engine=engine, prompt=prompt, answer=answer, started_at=started_at
    )
    db.add(turn)
    await db.flush()
    await db.refresh(turn)
    if usage is not None:
        db.add(
            ApiTurnUsage(
                turn_id=turn.id,
                conversation_id=room,
                engine=usage.engine,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
            )
        )
        await db.flush()
    return turn


def _usage(row: ApiTurnUsage) -> dict[str, Any]:
    return {
        "engine": row.engine,
        "model": row.model,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "total_tokens": row.input_tokens + row.output_tokens,
        "cache_read_tokens": row.cache_read_tokens,
        "cache_write_tokens": row.cache_write_tokens,
    }


async def cli_history(db: AsyncSession, room: UUID) -> dict[str, list[dict[str, Any]]]:
    rows = list(
        await db.execute(
            select(CliTurn, ApiTurnUsage)
            .outerjoin(ApiTurnUsage, ApiTurnUsage.turn_id == CliTurn.id)
            .where(CliTurn.conversation_id == room)
            .order_by(CliTurn.id.desc())
            .limit(100)
        )
    )
    messages = []
    for row, usage in reversed(rows):
        # Old turns predate the room timeline. Their original order is still known.
        timestamp = {"started_at": row.started_at.isoformat()} if row.started_at else {}
        reply = {"usage": _usage(usage)} if usage is not None else {}
        messages.extend(
            [
                {"role": "user", "content": row.prompt, **timestamp},
                {"role": "assistant", "content": row.answer, **timestamp, **reply},
            ]
        )
    return {"messages": messages}


async def token_usage_totals(
    db: AsyncSession, *, user_id: UUID, room: UUID | None = None
) -> list[dict[str, Any]]:
    """Token totals per API runner across the user's rooms, or in one room.

    Totals follow the saved turns: deleting a room removes its counts with it.
    """
    query = (
        select(
            ApiTurnUsage.engine,
            func.count(),
            func.sum(ApiTurnUsage.input_tokens),
            func.sum(ApiTurnUsage.output_tokens),
            func.sum(ApiTurnUsage.cache_read_tokens),
            func.sum(ApiTurnUsage.cache_write_tokens),
        )
        .join(Conversation, Conversation.id == ApiTurnUsage.conversation_id)
        .where(Conversation.user_id == user_id)
        .group_by(ApiTurnUsage.engine)
        .order_by(ApiTurnUsage.engine)
    )
    if room is not None:
        query = query.where(ApiTurnUsage.conversation_id == room)
    return [
        {
            "engine": engine,
            "turns": turns,
            "input_tokens": inputs or 0,
            "output_tokens": outputs or 0,
            "total_tokens": (inputs or 0) + (outputs or 0),
            "cache_read_tokens": reads or 0,
            "cache_write_tokens": writes or 0,
        }
        for engine, turns, inputs, outputs, reads, writes in await db.execute(query)
    ]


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
