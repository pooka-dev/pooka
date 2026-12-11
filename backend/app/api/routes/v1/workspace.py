"""Conversation document workspace: files the agent created or edited with OfficeCLI."""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, HTMLResponse

from app.api.deps import CurrentUser, WorkspaceSvc
from app.schemas.workspace import WorkspaceFileList, WorkspaceFileRead
from app.services.office import PREVIEW_CSP

router = APIRouter()


@router.get("/{conversation_id}/workspace", response_model=WorkspaceFileList)
async def list_workspace_files(
    conversation_id: UUID, service: WorkspaceSvc, user: CurrentUser
) -> Any:
    """List the documents in a conversation's workspace (newest first)."""
    files = await service.list_files(conversation_id, user.id)
    return WorkspaceFileList(
        items=[
            WorkspaceFileRead(
                name=f.name,
                size=f.size,
                modified_at=f.modified_at,
                media_type=f.media_type,
                is_document=f.is_document,
            )
            for f in files
        ],
        total=len(files),
        office_available=service.office.available,
    )


@router.get("/{conversation_id}/workspace/{name}", response_model=None)
async def download_workspace_file(
    conversation_id: UUID,
    name: str,
    service: WorkspaceSvc,
    user: CurrentUser,
    section: Literal["files", "downloads"] | None = Query(default=None),
    dir: str | None = Query(default=None, max_length=512),
) -> Any:
    """Download one workspace file (always as an attachment)."""
    path, media_type = await service.get_file(
        conversation_id, user.id, name, section=section, directory=dir
    )
    return FileResponse(path=path, media_type=media_type, filename=name)


@router.get("/{conversation_id}/workspace/{name}/preview", response_class=HTMLResponse)
async def preview_workspace_file(
    conversation_id: UUID,
    name: str,
    service: WorkspaceSvc,
    user: CurrentUser,
    section: Literal["files", "downloads"] | None = Query(default=None),
    dir: str | None = Query(default=None, max_length=512),
) -> Any:
    """Rendered HTML preview of a .docx/.xlsx/.pptx (OfficeCLI's renderer), or a
    workspace .html such as an Archify diagram viewer, served as is.

    Served with a sandboxing CSP: the page runs in an opaque origin, cannot
    call the API and may only be framed by the app itself.
    """
    html = await service.preview(conversation_id, user.id, name, section=section, directory=dir)
    return HTMLResponse(
        content=html,
        headers={
            "Content-Security-Policy": PREVIEW_CSP,
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "private, no-cache",
        },
    )
