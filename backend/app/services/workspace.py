"""Conversation document workspaces: access-checked file listing, download, preview."""

from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.conversation import ConversationService
from app.services.office import OfficeService, WorkspaceFile, get_office_service


class WorkspaceService:
    """Read access to the files the agent produced in a conversation."""

    def __init__(self, db: AsyncSession, office: OfficeService | None = None) -> None:
        self.db = db
        self.office = office or get_office_service()
        self.conversations = ConversationService(db)

    async def _workspace(self, conversation_id: UUID, user_id: UUID) -> Path:
        # Raises NotFoundError unless the user owns the conversation or it is shared with them.
        await self.conversations.get_conversation(conversation_id, user_id=user_id)
        return self.office.existing_workspace(conversation_id)

    async def list_files(self, conversation_id: UUID, user_id: UUID) -> list[WorkspaceFile]:
        return self.office.list_files(await self._workspace(conversation_id, user_id))

    async def get_file(self, conversation_id: UUID, user_id: UUID, name: str) -> tuple[Path, str]:
        """Path and media type of one workspace file."""
        workspace = await self._workspace(conversation_id, user_id)
        path = self.office.resolve_file(workspace, name)
        files = {f.name: f for f in self.office.list_files(workspace)}
        media_type = files[name].media_type if name in files else "application/octet-stream"
        return path, media_type

    async def preview(self, conversation_id: UUID, user_id: UUID, name: str) -> str:
        """Standalone HTML rendering of a workspace document."""
        workspace = await self._workspace(conversation_id, user_id)
        return await self.office.render_preview(workspace, name)
