"""Schemas for conversation document workspaces."""

from datetime import datetime

from app.schemas.base import BaseSchema


class WorkspaceFileRead(BaseSchema):
    """One file in a conversation's document workspace."""

    name: str
    size: int
    modified_at: datetime
    media_type: str
    is_document: bool


class WorkspaceFileList(BaseSchema):
    """Files in a conversation's document workspace (newest first)."""

    items: list[WorkspaceFileRead]
    total: int
    office_available: bool
