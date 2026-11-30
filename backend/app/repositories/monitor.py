"""SQLite ownership checks shared by monitor publication and summary preparation."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule


async def lock_rule_for_run(db: AsyncSession, *, run_id: UUID) -> UUID | None:
    """Acquire the SQLite writer lock while checking that the rule still owns the run."""
    return await db.scalar(
        update(MonitorRule)
        .where(MonitorRule.active_id == run_id)
        .values(last_status=MonitorRule.last_status)
        .returning(MonitorRule.id)
    )


async def room_file(db: AsyncSession, room: UUID, file_id: UUID) -> ChatFile:
    file = await db.scalar(
        select(ChatFile)
        .join(Message, ChatFile.message_id == Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.id == room,
            ChatFile.id == file_id,
            ChatFile.user_id == Conversation.user_id,
        )
    )
    if file is None:
        raise BadRequestError("이 방에 첨부한 자료를 선택하세요.", code="TASK_SOURCE_UNAVAILABLE")
    return file
