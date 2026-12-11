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

    async def _chat_workspace_file(
        self,
        conversation_id: UUID,
        user_id: UUID,
        name: str,
        *,
        section: str | None = None,
        directory: str | None = None,
    ) -> tuple[Path, str] | None:
        import mimetypes

        from app.services.chat_workspace import resolve_section_file

        conv = await self.conversations.get_conversation(conversation_id, user_id=user_id)
        ws_path_str = getattr(conv, "workspace_path", None)
        if not ws_path_str:
            return None
        ws_root = Path(ws_path_str)
        subdirs = (section,) if section in ("files", "downloads") else ("files", "downloads")
        for sub in subdirs:
            candidate = resolve_section_file(ws_root, sub, directory, name)
            if candidate is not None:
                guessed, _ = mimetypes.guess_type(candidate.name)
                return candidate, guessed or "application/octet-stream"
        return None

    async def get_file(
        self,
        conversation_id: UUID,
        user_id: UUID,
        name: str,
        *,
        section: str | None = None,
        directory: str | None = None,
    ) -> tuple[Path, str]:
        """Path and media type of one workspace file (supports legacy Office + chat workspace)."""
        from app.core.exceptions import NotFoundError

        if directory and section not in ("files", "downloads"):
            raise NotFoundError(message="Workspace file not found")
        if section in ("files", "downloads"):
            found = await self._chat_workspace_file(
                conversation_id, user_id, name, section=section, directory=directory
            )
            if found is not None:
                return found
            raise NotFoundError(message="Workspace file not found")

        workspace = await self._workspace(conversation_id, user_id)
        try:
            path = self.office.resolve_file(workspace, name)
            files = {f.name: f for f in self.office.list_files(workspace)}
            media_type = files[name].media_type if name in files else "application/octet-stream"
            return path, media_type
        except NotFoundError:
            found = await self._chat_workspace_file(conversation_id, user_id, name)
            if found is not None:
                return found
            raise

    async def preview(
        self,
        conversation_id: UUID,
        user_id: UUID,
        name: str,
        *,
        section: str | None = None,
        directory: str | None = None,
    ) -> str:
        """Standalone HTML rendering of a workspace document."""
        from app.core.exceptions import NotFoundError

        if directory and section not in ("files", "downloads"):
            raise NotFoundError(message="Workspace file not found")
        if section in ("files", "downloads"):
            found = await self._chat_workspace_file(
                conversation_id, user_id, name, section=section, directory=directory
            )
            if found is not None:
                return await self.office.render_preview(found[0].parent, found[0].name)
            raise NotFoundError(message="Workspace file not found")

        workspace = await self._workspace(conversation_id, user_id)
        try:
            return await self.office.render_preview(workspace, name)
        except NotFoundError:
            found = await self._chat_workspace_file(conversation_id, user_id, name)
            if found is not None:
                return await self.office.render_preview(found[0].parent, found[0].name)
            raise
