"""Conversation artifacts API routes (Phase 2, F2)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import ConversationSvc, CurrentUser, DBSession, DBWriteSession
from app.core.exceptions import NotFoundError
from app.services.analytics import track
from app.services.artifacts import (
    diff_artifact_versions,
    export_artifact_to_downloads,
    export_formats_for_kind,
    get_room_artifact,
    list_room_artifacts,
    read_artifact_version_content,
    save_artifact_version,
)
from app.services.chat_workspace import default_workspace_root, ensure_chat_workspace
from app.services.protected_runtime.preferences import read_extension_settings

router = APIRouter(prefix="/conversations/{room}/artifacts", tags=["artifacts"])


class ArtifactVersionRead(BaseModel):
    version: int
    origin: str
    size_bytes: int
    evicted: bool
    created_at: str


class ArtifactRead(BaseModel):
    id: UUID
    title: str
    kind: str
    current_version: int
    export_formats: list[str]
    updated_at: str
    versions: list[ArtifactVersionRead]


class ArtifactListRead(BaseModel):
    items: list[ArtifactRead]


class ArtifactContentRead(BaseModel):
    artifact_id: UUID
    title: str
    kind: str
    version: int
    origin: str
    evicted: bool
    too_large: bool
    content: str | None = None


class ArtifactDiffRead(BaseModel):
    artifact_id: UUID
    from_version: int
    to_version: int
    lines: list[str]


class ArtifactEditCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=4_000_000)


class ArtifactExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int | None = Field(default=None, ge=1)
    format: str | None = Field(default=None, max_length=16)
    # The single-file HTML the app built for a React artifact (PD-65); ignored for other kinds.
    rendered_html: str | None = Field(default=None, max_length=16 * 1024 * 1024)


class ArtifactExportRead(BaseModel):
    filename: str
    path: str
    folder: str


def _serialize(art: Any) -> ArtifactRead:
    return ArtifactRead(
        id=art.id,
        title=art.title,
        kind=art.kind,
        current_version=art.current_version,
        export_formats=export_formats_for_kind(art.kind),
        updated_at=(art.updated_at or art.created_at).isoformat(),
        versions=[
            ArtifactVersionRead(
                version=v.version,
                origin=v.origin,
                size_bytes=v.size_bytes,
                evicted=v.evicted,
                created_at=v.created_at.isoformat(),
            )
            for v in art.versions
        ],
    )


async def _room_ws(room: UUID, user: CurrentUser, db: Any, conversations: ConversationSvc) -> Path:
    conv = await conversations.get_conversation(room, user_id=user.id)
    if conv.user_id != user.id:
        raise NotFoundError(message="Conversation not found")
    ext = await read_extension_settings(db, user.id)
    def_root = default_workspace_root(ext.default_workspace_path)
    ws, fell_back = await asyncio.to_thread(
        ensure_chat_workspace,
        room=room,
        title=conv.title,
        configured_workspace=conv.workspace_path,
        is_custom=conv.workspace_is_custom,
        default_root=def_root,
        started_at=conv.created_at,
    )
    if conv.workspace_path != str(ws) or fell_back:
        conv.workspace_path = str(ws)
        if fell_back:
            conv.workspace_is_custom = False
        await db.flush()
    return ws


@router.get("", response_model=ArtifactListRead)
async def list_artifacts(
    room: UUID, user: CurrentUser, db: DBSession, conversations: ConversationSvc
) -> Any:
    conv = await conversations.get_conversation(room, user_id=user.id)
    if conv.user_id != user.id:
        raise NotFoundError(message="Conversation not found")
    items = await list_room_artifacts(db, room=room)
    return ArtifactListRead(items=[_serialize(art) for art in items])


@router.get("/{artifact_id}", response_model=ArtifactRead)
async def get_artifact(
    room: UUID,
    artifact_id: UUID,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
) -> Any:
    conv = await conversations.get_conversation(room, user_id=user.id)
    if conv.user_id != user.id:
        raise NotFoundError(message="Conversation not found")
    art = await get_room_artifact(db, room=room, artifact_id=artifact_id)
    return _serialize(art)


@router.get("/{artifact_id}/versions/{version}", response_model=ArtifactContentRead)
async def read_artifact_version(
    room: UUID,
    artifact_id: UUID,
    version: int,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
) -> Any:
    ws = await _room_ws(room, user, db, conversations)
    art = await get_room_artifact(db, room=room, artifact_id=artifact_id)
    ver, text, evicted, too_large = read_artifact_version_content(ws, art, version)
    return ArtifactContentRead(
        artifact_id=art.id,
        title=art.title,
        kind=art.kind,
        version=ver.version,
        origin=ver.origin,
        evicted=evicted,
        too_large=too_large,
        content=text,
    )


@router.get("/{artifact_id}/diff", response_model=ArtifactDiffRead)
async def diff_artifact(
    room: UUID,
    artifact_id: UUID,
    user: CurrentUser,
    db: DBSession,
    conversations: ConversationSvc,
    from_version: int = Query(..., alias="from", ge=1),
    to_version: int = Query(..., alias="to", ge=1),
) -> Any:
    ws = await _room_ws(room, user, db, conversations)
    art = await get_room_artifact(db, room=room, artifact_id=artifact_id)
    lines = diff_artifact_versions(ws, art, from_version, to_version)
    return ArtifactDiffRead(
        artifact_id=art.id,
        from_version=from_version,
        to_version=to_version,
        lines=lines,
    )


@router.post("/{artifact_id}/edits", response_model=ArtifactRead)
async def save_artifact_edit(
    room: UUID,
    artifact_id: UUID,
    body: ArtifactEditCreate,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> Any:
    """Explicit user edit save (`편집 완료 / 저장`) -> creates v+1 with origin='user_edit'."""
    ws = await _room_ws(room, user, db, conversations)
    existing = await get_room_artifact(db, room=room, artifact_id=artifact_id)
    art, _ = await save_artifact_version(
        db,
        room=room,
        workspace=ws,
        title=existing.title,
        kind=existing.kind,
        data=body.content.encode("utf-8"),
        artifact_id=existing.id,
        origin="user_edit",
    )
    return _serialize(art)


@router.post("/{artifact_id}/export", response_model=ArtifactExportRead)
async def export_artifact(
    room: UUID,
    artifact_id: UUID,
    body: ArtifactExportRequest,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> Any:
    ws = await _room_ws(room, user, db, conversations)
    art = await get_room_artifact(db, room=room, artifact_id=artifact_id)
    ver_num = body.version or art.current_version
    dest, filename = await export_artifact_to_downloads(
        db,
        workspace=ws,
        artifact=art,
        version_num=ver_num,
        fmt=body.format,
        rendered=body.rendered_html.encode("utf-8") if body.rendered_html is not None else None,
    )
    track("artifact_exported", format=dest.suffix.lstrip(".").lower())
    return ArtifactExportRead(
        filename=filename,
        path=str(dest),
        folder=str(dest.parent),
    )
