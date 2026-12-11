"""Conversation repository."""

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, String, delete, func, select, tuple_
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_expression

from app.db.models import CliTurn
from app.db.models.conversation import Conversation, Message, ToolCall
from app.db.models.document import DocumentRun, WorkbookHead
from app.db.models.user import User
from app.services.protected_runtime.models import RoomCliPreferences


async def list_room_engines(db: AsyncSession, *, room_ids: list[UUID]) -> dict[UUID, str | None]:
    last_turn = (
        select(CliTurn.engine)
        .where(CliTurn.conversation_id == Conversation.id)
        .order_by(CliTurn.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Conversation.id, func.coalesce(RoomCliPreferences.engine, last_turn))
        .outerjoin(RoomCliPreferences, RoomCliPreferences.conversation_id == Conversation.id)
        .where(Conversation.id.in_(room_ids))
    )
    return dict(rows.tuples().all())


async def recent_approved_workbook(db: AsyncSession, *, owner: UUID) -> DocumentRun | None:
    return await db.scalar(
        select(DocumentRun)
        .join(Conversation, Conversation.id == DocumentRun.conversation_id)
        .join(
            WorkbookHead,
            (WorkbookHead.conversation_id == DocumentRun.conversation_id)
            & (WorkbookHead.workbook_id == DocumentRun.workbook_id)
            & (WorkbookHead.current_file_id == DocumentRun.draft_file_id),
        )
        .where(Conversation.user_id == owner, DocumentRun.status == "APPROVED")
        .order_by(DocumentRun.updated_at.desc(), DocumentRun.id.desc())
        .limit(1)
    )


def _message_count(
    *, include_cli: bool = True, viewer_id: UUID | None = None
) -> ColumnElement[int]:
    """Each completed private CLI turn contains one prompt and one answer."""
    legacy = (
        select(func.count(Message.id))
        .where(Message.conversation_id == Conversation.id)
        .correlate(Conversation)
        .scalar_subquery()
    )
    if not include_cli:
        return legacy
    cli = select(func.count(CliTurn.id)).where(CliTurn.conversation_id == Conversation.id)
    if viewer_id is not None:
        cli = cli.where(Conversation.user_id == viewer_id)
    return legacy + 2 * cli.correlate(Conversation).scalar_subquery()


async def get_conversation_by_id(
    db: AsyncSession,
    conversation_id: UUID,
    *,
    include_messages: bool = False,
    include_cli_count: bool = False,
    viewer_id: UUID | None = None,
) -> Conversation | None:
    """Get conversation by ID, optionally with messages."""
    if include_messages:
        query = (
            select(Conversation)
            .options(
                with_expression(
                    Conversation.message_count,
                    _message_count(include_cli=include_cli_count, viewer_id=viewer_id),
                ),
                selectinload(Conversation.messages).selectinload(Message.tool_calls),
                selectinload(Conversation.messages).selectinload(Message.files),
            )
            .where(Conversation.id == conversation_id)
            .execution_options(populate_existing=True)
        )
        result = await db.execute(query)
        return result.scalar_one_or_none()
    return await db.get(Conversation, conversation_id)


async def get_conversations_by_user(
    db: AsyncSession,
    user_id: UUID | None = None,
    *,
    skip: int = 0,
    limit: int = 50,
    include_archived: bool = False,
) -> list[Conversation]:
    """Get conversations for a user with pagination."""
    query = (
        select(Conversation)
        .options(with_expression(Conversation.message_count, _message_count()))
        .execution_options(populate_existing=True)
    )
    if user_id:
        query = query.where(Conversation.user_id == user_id)
    if not include_archived:
        query = query.where(Conversation.is_archived == False)  # noqa: E712
    query = (
        query.order_by(func.coalesce(Conversation.updated_at, Conversation.created_at).desc())
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_all_conversations_with_count(
    db: AsyncSession,
    *,
    skip: int = 0,
    limit: int = 50,
    include_archived: bool = False,
    search: str | None = None,
) -> tuple[list[tuple[Conversation, int]], int]:
    """Get all conversations with message counts for admin (paginated).

    Returns list of (conversation, message_count) tuples and total count.
    """
    message_count_subq = _message_count()

    query = select(Conversation, message_count_subq.label("message_count"))
    count_query = select(func.count(Conversation.id))
    if not include_archived:
        query = query.where(Conversation.is_archived == False)  # noqa: E712
        count_query = count_query.where(Conversation.is_archived == False)  # noqa: E712
    if search:
        safe_search = search.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        matches = Conversation.title.ilike(f"%{safe_search}%", escape="\\")
        # SQLAlchemy stores UUIDs as compact hex in SQLite. Accept copied UUIDs and prefixes.
        id_prefix = search.replace("-", "").lower()
        if re.fullmatch(r"[0-9a-f]{1,32}", id_prefix):
            matches = matches | Conversation.id.cast(String).startswith(id_prefix)
        query = query.where(matches)
        count_query = count_query.where(matches)

    query = (
        query.order_by(func.coalesce(Conversation.updated_at, Conversation.created_at).desc())
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(query)
    rows = result.all()

    total: int = (await db.execute(count_query)).scalar() or 0

    return [tuple(row) for row in rows], total


async def export_chunk(
    db: AsyncSession,
    *,
    last_created_at: datetime | None,
    last_id: UUID | None,
    limit: int,
) -> list[Conversation]:
    """Keyset-paginated chunk for admin export of all conversations."""
    query = (
        select(Conversation)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
        .limit(limit)
    )
    if last_created_at is not None and last_id is not None:
        query = query.where(
            tuple_(Conversation.created_at, Conversation.id) < (last_created_at, last_id)
        )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_demo_conversations_with_count(
    db: AsyncSession,
    *,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[tuple[Conversation, int, str | None]], int]:
    """Get admin-curated demo conversations with message count + first user prompt preview."""
    message_count_subq = _message_count(include_cli=False)
    preview_subq = (
        select(Message.content)
        .where(Message.conversation_id == Conversation.id, Message.role == "user")
        .correlate(Conversation)
        .order_by(Message.created_at.asc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(
            Conversation,
            message_count_subq.label("message_count"),
            preview_subq.label("preview"),
        )
        .where(Conversation.is_demo.is_(True))
        .order_by(func.coalesce(Conversation.updated_at, Conversation.created_at).desc())
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(query)
    rows = result.all()

    total: int = (
        await db.execute(select(func.count(Conversation.id)).where(Conversation.is_demo.is_(True)))
    ).scalar() or 0

    return [tuple(row) for row in rows], total  # type: ignore[return-value]


async def admin_list_with_users(
    db: AsyncSession,
    *,
    skip: int = 0,
    limit: int = 50,
    search: str | None = None,
    user_id: UUID | None = None,
    include_archived: bool = False,
    archived_only: bool = False,
    sort_by: str = "updated_at",
    sort_dir: str = "desc",
) -> tuple[list[tuple[Conversation, int, str | None]], int]:
    """Admin: list conversations across all users with message counts and owner email.

    Returns list of (conversation, message_count, user_email) tuples and total count.
    """
    msg_count_col = _message_count().label("message_count")
    query = select(Conversation, msg_count_col, User.email.label("user_email")).outerjoin(
        User, User.id == Conversation.user_id
    )
    count_query = select(func.count()).select_from(Conversation)

    if search:
        query = query.where(Conversation.title.ilike(f"%{search}%"))
        count_query = count_query.where(Conversation.title.ilike(f"%{search}%"))
    if user_id is not None:
        query = query.where(Conversation.user_id == user_id)
        count_query = count_query.where(Conversation.user_id == user_id)
    if archived_only:
        query = query.where(Conversation.is_archived.is_(True))
        count_query = count_query.where(Conversation.is_archived.is_(True))
    elif not include_archived:
        query = query.where(Conversation.is_archived.is_(False))
        count_query = count_query.where(Conversation.is_archived.is_(False))

    sort_columns: dict[str, Any] = {
        "title": Conversation.title,
        "created_at": Conversation.created_at,
        "updated_at": Conversation.updated_at,
        "owner": User.email,
        "messages": msg_count_col,
    }
    sort_col = sort_columns.get(sort_by, Conversation.updated_at)
    sort_col = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    query = query.order_by(sort_col).offset(skip).limit(limit)

    total = await db.scalar(count_query) or 0
    rows = (await db.execute(query)).all()
    return [(conv, msg_count, email) for conv, msg_count, email in rows], total


async def count_conversations(
    db: AsyncSession,
    user_id: UUID | None = None,
    *,
    include_archived: bool = False,
) -> int:
    """Count conversations for a user."""
    query = select(func.count(Conversation.id))
    if user_id:
        query = query.where(Conversation.user_id == user_id)
    if not include_archived:
        query = query.where(Conversation.is_archived == False)  # noqa: E712
    result = await db.execute(query)
    return result.scalar() or 0


async def create_conversation(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    title: str | None = None,
) -> Conversation:
    """Create a new conversation."""
    conversation = Conversation(
        user_id=user_id,
        title=title,
    )
    db.add(conversation)
    await db.flush()
    await db.refresh(conversation)
    return conversation


async def update_conversation(
    db: AsyncSession,
    *,
    db_conversation: Conversation,
    update_data: dict[str, Any],
) -> Conversation:
    """Update a conversation."""
    for field, value in update_data.items():
        setattr(db_conversation, field, value)

    db.add(db_conversation)
    await db.flush()
    await db.refresh(db_conversation)
    return db_conversation


async def archive_conversation(
    db: AsyncSession,
    *,
    db_conversation: Conversation,
) -> Conversation:
    """Archive a conversation."""
    db_conversation.is_archived = True
    db.add(db_conversation)
    await db.flush()
    await db.refresh(db_conversation)
    return db_conversation


async def delete_conversation(db: AsyncSession, *, db_conversation: Conversation) -> list[str]:
    """Drop the room and return paths whose owning file rows were removed."""
    from app.repositories.document import detach_room_files, remove_unused_files

    candidates = await detach_room_files(db, db_conversation.id)
    # Use database cascades after detaching files, including for already-loaded messages.
    await db.execute(delete(Conversation).where(Conversation.id == db_conversation.id))
    return await remove_unused_files(db, candidates)


async def get_message_by_id(db: AsyncSession, message_id: UUID) -> Message | None:
    """Get message by ID."""
    return await db.get(Message, message_id)


async def get_messages_by_conversation(
    db: AsyncSession,
    conversation_id: UUID,
    *,
    skip: int = 0,
    limit: int = 100,
    include_tool_calls: bool = False,
) -> list[Message]:
    """Get messages for a conversation with pagination."""
    query = select(Message).where(Message.conversation_id == conversation_id)
    if include_tool_calls:
        query = query.options(selectinload(Message.tool_calls))
    query = query.options(selectinload(Message.files))
    query = query.order_by(Message.created_at.asc()).offset(skip).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def count_messages(db: AsyncSession, conversation_id: UUID) -> int:
    """Count messages in a conversation."""
    query = select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
    result = await db.execute(query)
    return result.scalar() or 0


async def create_message(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    role: str,
    content: str,
    thinking: str | None = None,
    model_name: str | None = None,
    tokens_used: int | None = None,
) -> Message:
    """Create a new message."""
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        thinking=thinking,
        model_name=model_name,
        tokens_used=tokens_used,
    )
    db.add(message)
    await db.flush()
    await db.refresh(message)

    await db.execute(
        sql_update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(updated_at=message.created_at)
    )

    return message


async def delete_message(db: AsyncSession, message_id: UUID) -> bool:
    """Delete a message."""
    message = await get_message_by_id(db, message_id)
    if message:
        await db.delete(message)
        await db.flush()
        return True
    return False


async def get_tool_call_by_id(db: AsyncSession, tool_call_id: UUID) -> ToolCall | None:
    """Get tool call by ID."""
    return await db.get(ToolCall, tool_call_id)


async def get_tool_calls_by_message(
    db: AsyncSession,
    message_id: UUID,
) -> list[ToolCall]:
    """Get tool calls for a message."""
    query = (
        select(ToolCall)
        .where(ToolCall.message_id == message_id)
        .order_by(ToolCall.started_at.asc())
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def create_tool_call(
    db: AsyncSession,
    *,
    message_id: UUID,
    tool_call_id: str,
    tool_name: str,
    args: dict[str, Any],
    started_at: datetime,
) -> ToolCall:
    """Create a new tool call record."""
    tool_call = ToolCall(
        message_id=message_id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        args=args,
        started_at=started_at,
        status="running",
    )
    db.add(tool_call)
    await db.flush()
    await db.refresh(tool_call)
    return tool_call


async def complete_tool_call(
    db: AsyncSession,
    *,
    db_tool_call: ToolCall,
    result: str,
    completed_at: datetime,
    success: bool = True,
) -> ToolCall:
    """Mark a tool call as completed."""
    db_tool_call.result = result
    db_tool_call.completed_at = completed_at
    db_tool_call.status = "completed" if success else "failed"

    if db_tool_call.started_at:
        delta = completed_at - db_tool_call.started_at
        db_tool_call.duration_ms = int(delta.total_seconds() * 1000)

    db.add(db_tool_call)
    await db.flush()
    await db.refresh(db_tool_call)
    return db_tool_call


async def list_workspace_rows(db: AsyncSession) -> list[Any]:
    """Every conversation's id, owner, start time and workspace folder (for folder upkeep)."""
    result = await db.execute(
        select(
            Conversation.id,
            Conversation.user_id,
            Conversation.created_at,
            Conversation.workspace_path,
            Conversation.workspace_is_custom,
        )
    )
    return list(result.all())


async def clear_workspace_path(db: AsyncSession, *, conversation_id: UUID, path: str) -> None:
    """Forget a removed folder, unless the chat already moved to another one."""
    await db.execute(
        sql_update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.workspace_path == path)
        .values(workspace_path=None, workspace_is_custom=False)
    )
