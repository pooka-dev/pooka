"""Chat workspace management API routes (Phase 1: F10, F11, PD-22, PD-28)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import ConversationSvc, CurrentUser, DBSession, DBWriteSession
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.artifacts import Artifact, ArtifactVersion
from app.db.models.conversation import Conversation
from app.schemas.runtime import ALLOWED_FILES_LIMIT_BYTES, ExtensionSettingsUpdate
from app.services.analytics import track
from app.services.chat_workspace import (
    default_workspace_root,
    enforce_files_lru_limit,
    ensure_chat_workspace,
    is_cloud_synced_folder,
    list_workspace_sections,
    move_default_workspace_root,
    restore_backup_file,
    switch_chat_workspace,
    validate_workspace_choice,
)
from app.services.protected_runtime.preferences import (
    read_extension_settings,
    update_extension_settings,
)

router = APIRouter(tags=["workspaces"])


class DefaultWorkspaceRead(BaseModel):
    path: str
    is_custom: bool
    accessible: bool
    cloud_sync_warning: bool
    files_limit_bytes: int
    allowed_limits: list[int]
    files_bytes: int
    downloads_bytes: int
    protected_over_limit: bool


class DefaultWorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(default=None, min_length=1, max_length=1024)
    files_limit_bytes: int | None = None
    confirm_cloud_sync: bool = False


class RecentWorkspaceItem(BaseModel):
    path: str
    name: str
    chat_count: int
    is_default: bool


class RecentWorkspacesRead(BaseModel):
    items: list[RecentWorkspaceItem]


class WorkspaceFileEntry(BaseModel):
    name: str
    dir: str = ""
    size: int
    modified_at: str
    original: str | None = None


class ChatWorkspaceRead(BaseModel):
    room_id: UUID
    path: str
    name: str
    is_custom: bool
    is_shared: bool
    shared_chat_count: int
    fell_back_to_default: bool
    cloud_sync_warning: bool
    files: list[WorkspaceFileEntry]
    downloads: list[WorkspaceFileEntry]
    backups: list[WorkspaceFileEntry]


class ChatWorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = Field(default=None, max_length=1024)
    use_default: bool = False
    confirm_cloud_sync: bool = False


class ChatWorkspaceSwitchResult(BaseModel):
    workspace: ChatWorkspaceRead
    previous_path: str | None
    previous_is_custom: bool
    was_shared: bool
    needs_cloud_confirm: bool = False


class RestoreBackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    backup_name: str = Field(min_length=1, max_length=255)
    target_path: str = Field(min_length=1, max_length=512)


async def _user_workspace_paths(db: Any, user_id: UUID, def_root: Path) -> list[Path]:
    rows = await db.execute(
        select(Conversation.workspace_path).where(
            Conversation.user_id == user_id,
            Conversation.workspace_path.is_not(None),
        )
    )
    roots = [Path(p) for (p,) in rows.all() if p]
    if def_root.is_dir():
        for entry in def_root.iterdir():
            if entry.is_dir():
                roots.append(entry)
    return roots


async def _protected_artifact_paths(db: Any, user_id: UUID) -> set[Path]:
    """Collect current-version artifact file paths that LRU eviction must never delete (PD-28)."""
    rows = await db.execute(
        select(Conversation.workspace_path, ArtifactVersion.rel_path)
        .join(Artifact, Artifact.conversation_id == Conversation.id)
        .join(
            ArtifactVersion,
            (ArtifactVersion.artifact_id == Artifact.id)
            & (ArtifactVersion.version == Artifact.current_version),
        )
        .where(
            Conversation.user_id == user_id,
            Conversation.workspace_path.is_not(None),
        )
    )
    protected: set[Path] = set()
    for ws_path, rel_path in rows.all():
        if ws_path and rel_path:
            protected.add((Path(ws_path) / rel_path).resolve())
    return protected


async def _mark_evicted_artifact_versions(
    db: Any, user_id: UUID, evicted_paths: tuple[str, ...]
) -> None:
    if not evicted_paths:
        return
    evicted_set = {Path(p).resolve() for p in evicted_paths}
    rows = await db.execute(
        select(ArtifactVersion, Conversation.workspace_path)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .join(Conversation, Conversation.id == Artifact.conversation_id)
        .where(
            Conversation.user_id == user_id,
            Conversation.workspace_path.is_not(None),
            ArtifactVersion.evicted.is_(False),
        )
    )
    for ver, ws_path in rows.all():
        if ws_path and (Path(ws_path) / ver.rel_path).resolve() in evicted_set:
            ver.evicted = True


@router.get("/workspaces/default", response_model=DefaultWorkspaceRead)
async def get_default_workspace(user: CurrentUser, db: DBSession) -> Any:
    ext = await read_extension_settings(db, user.id)
    root = default_workspace_root(ext.default_workspace_path)
    roots = await _user_workspace_paths(db, user.id, root)
    # GET is strictly read-only: report current usage without deleting files (PD-28 / A5).
    protected = await _protected_artifact_paths(db, user.id)
    report = enforce_files_lru_limit(
        roots,
        limit_bytes=max(ext.files_limit_bytes, 1 << 60),
        protected_paths=protected,
    )
    accessible = root.exists() or root.parent.exists()
    return DefaultWorkspaceRead(
        path=str(root),
        is_custom=bool(ext.default_workspace_path),
        accessible=accessible,
        cloud_sync_warning=is_cloud_synced_folder(root),
        files_limit_bytes=ext.files_limit_bytes,
        allowed_limits=sorted(ALLOWED_FILES_LIMIT_BYTES),
        files_bytes=report.files_bytes_after,
        downloads_bytes=report.downloads_bytes,
        protected_over_limit=report.files_bytes_after > ext.files_limit_bytes and bool(protected),
    )


@router.put("/workspaces/default", response_model=DefaultWorkspaceRead)
async def update_default_workspace(
    body: DefaultWorkspaceUpdate, user: CurrentUser, db: DBWriteSession
) -> Any:
    ext = await read_extension_settings(db, user.id)
    old_root = default_workspace_root(ext.default_workspace_path)
    new_path_str = ext.default_workspace_path

    if body.path is not None:
        from app.services.protected_runtime.live_input import has_active_runs

        if has_active_runs(user.id):
            raise BadRequestError(
                message="실행 중인 대화가 끝난 뒤 기본 워크스페이스를 변경해 주세요."
            )
        candidate = validate_workspace_choice(
            Path(body.path), default_root=old_root, is_default_root_target=True
        )
        if is_cloud_synced_folder(candidate) and not body.confirm_cloud_sync:
            raise BadRequestError(
                message="동기화되는 폴더입니다",
                code="CLOUD_SYNC_CONFIRM_REQUIRED",
            )
        move_default_workspace_root(old_root, candidate)
        # Update default-workspace conversation paths that moved (path-boundary safe).
        convs = await db.execute(
            select(Conversation).where(
                Conversation.user_id == user.id,
                Conversation.workspace_is_custom.is_(False),
                Conversation.workspace_path.is_not(None),
            )
        )
        old_resolved = old_root.resolve()
        for conv in convs.scalars().all():
            if not conv.workspace_path:
                continue
            conv_path = Path(conv.workspace_path).resolve()
            if conv_path.is_relative_to(old_resolved):
                rel = conv_path.relative_to(old_resolved)
                conv.workspace_path = str(candidate / rel)
        new_path_str = str(candidate)
        root_changed = candidate.resolve() != old_root.resolve()
    else:
        root_changed = False

    updated_ext = await update_extension_settings(
        db,
        user.id,
        ExtensionSettingsUpdate(
            default_workspace_path=new_path_str,
            files_limit_bytes=body.files_limit_bytes,
        ),
    )
    if root_changed:
        track("workspace_folder_chosen", target="default_root")
    new_root = default_workspace_root(updated_ext.default_workspace_path)
    roots = await _user_workspace_paths(db, user.id, new_root)
    protected = await _protected_artifact_paths(db, user.id)
    report = enforce_files_lru_limit(
        roots,
        limit_bytes=updated_ext.files_limit_bytes,
        protected_paths=protected,
    )
    await _mark_evicted_artifact_versions(db, user.id, report.evicted_paths)
    return DefaultWorkspaceRead(
        path=str(new_root),
        is_custom=bool(updated_ext.default_workspace_path),
        accessible=new_root.exists() or new_root.parent.exists(),
        cloud_sync_warning=is_cloud_synced_folder(new_root),
        files_limit_bytes=updated_ext.files_limit_bytes,
        allowed_limits=sorted(ALLOWED_FILES_LIMIT_BYTES),
        files_bytes=report.files_bytes_after,
        downloads_bytes=report.downloads_bytes,
        protected_over_limit=report.protected_over_limit,
    )


@router.get("/workspaces/recent", response_model=RecentWorkspacesRead)
async def list_recent_workspaces(user: CurrentUser, db: DBSession) -> Any:
    rows = await db.execute(
        select(
            Conversation.workspace_path,
            func.count(Conversation.id).label("cnt"),
            func.max(Conversation.updated_at).label("last_used"),
        )
        .where(
            Conversation.user_id == user.id,
            Conversation.workspace_is_custom.is_(True),
            Conversation.workspace_path.is_not(None),
        )
        .group_by(Conversation.workspace_path)
        .order_by(func.max(Conversation.updated_at).desc())
        .limit(10)
    )
    items = [
        RecentWorkspaceItem(
            path=path,
            name=Path(path).name or path,
            chat_count=int(cnt),
            is_default=False,
        )
        for path, cnt, _ in rows.all()
        if path
    ]
    return RecentWorkspacesRead(items=items)


async def _load_owned_conversation(
    room: UUID, user: CurrentUser, conversations: ConversationSvc
) -> Conversation:
    conv = await conversations.get_conversation(room, user_id=user.id)
    if conv.user_id != user.id:
        raise NotFoundError(message="Conversation not found")
    return conv


async def _count_shared(db: Any, user_id: UUID, ws_path: str) -> int:
    res = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.user_id == user_id,
            Conversation.workspace_path == ws_path,
        )
    )
    return int(res.scalar() or 1)


@router.get("/conversations/{room}/chat-workspace", response_model=ChatWorkspaceRead)
async def get_chat_workspace(
    room: UUID, user: CurrentUser, db: DBWriteSession, conversations: ConversationSvc
) -> Any:
    conv = await _load_owned_conversation(room, user, conversations)
    ext = await read_extension_settings(db, user.id)
    def_root = default_workspace_root(ext.default_workspace_path)
    ws_path, fell_back = await asyncio.to_thread(
        ensure_chat_workspace,
        room=room,
        title=conv.title,
        configured_workspace=conv.workspace_path,
        is_custom=conv.workspace_is_custom,
        default_root=def_root,
        started_at=conv.created_at,
    )
    if conv.workspace_path != str(ws_path) or (fell_back and conv.workspace_is_custom):
        conv.workspace_path = str(ws_path)
        if fell_back:
            conv.workspace_is_custom = False
        await db.flush()
    shared_count = await _count_shared(db, user.id, str(ws_path))
    sections = list_workspace_sections(ws_path)
    return ChatWorkspaceRead(
        room_id=room,
        path=str(ws_path),
        name=ws_path.name,
        is_custom=conv.workspace_is_custom,
        is_shared=shared_count >= 2,
        shared_chat_count=shared_count,
        fell_back_to_default=fell_back,
        cloud_sync_warning=is_cloud_synced_folder(ws_path),
        files=[WorkspaceFileEntry(**item) for item in sections["files"]],
        downloads=[WorkspaceFileEntry(**item) for item in sections["downloads"]],
        backups=[WorkspaceFileEntry(**item) for item in sections["backups"]],
    )


@router.put("/conversations/{room}/chat-workspace", response_model=ChatWorkspaceSwitchResult)
async def change_chat_workspace(
    room: UUID,
    body: ChatWorkspaceUpdate,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> Any:
    conv = await _load_owned_conversation(room, user, conversations)
    ext = await read_extension_settings(db, user.id)
    def_root = default_workspace_root(ext.default_workspace_path)

    previous_path = conv.workspace_path
    previous_is_custom = conv.workspace_is_custom
    old_ws = Path(previous_path) if previous_path else None

    if body.use_default or not body.path:
        target, _ = await asyncio.to_thread(
            ensure_chat_workspace,
            room=room,
            title=conv.title,
            configured_workspace=None,
            is_custom=False,
            default_root=def_root,
            started_at=conv.created_at,
        )
        new_is_custom = False
    else:
        target = validate_workspace_choice(Path(body.path), default_root=def_root)
        if is_cloud_synced_folder(target) and not body.confirm_cloud_sync:
            raise BadRequestError(
                message="동기화되는 폴더입니다",
                code="CLOUD_SYNC_CONFIRM_REQUIRED",
            )
        new_is_custom = True

    resolved, was_shared = await asyncio.to_thread(
        switch_chat_workspace,
        room=room,
        title=conv.title,
        old_workspace=old_ws,
        old_is_custom=previous_is_custom,
        new_workspace=target,
        new_is_custom=new_is_custom,
        started_at=conv.created_at,
    )
    conv.workspace_path = str(resolved)
    conv.workspace_is_custom = new_is_custom
    await db.flush()
    if previous_path is None or Path(previous_path).resolve() != Path(resolved).resolve():
        track(
            "workspace_folder_chosen",
            target="chat_custom" if new_is_custom else "chat_default",
        )

    shared_count = await _count_shared(db, user.id, str(resolved))
    sections = list_workspace_sections(resolved)
    return ChatWorkspaceSwitchResult(
        workspace=ChatWorkspaceRead(
            room_id=room,
            path=str(resolved),
            name=resolved.name,
            is_custom=new_is_custom,
            is_shared=shared_count >= 2,
            shared_chat_count=shared_count,
            fell_back_to_default=False,
            cloud_sync_warning=is_cloud_synced_folder(resolved),
            files=[WorkspaceFileEntry(**item) for item in sections["files"]],
            downloads=[WorkspaceFileEntry(**item) for item in sections["downloads"]],
            backups=[WorkspaceFileEntry(**item) for item in sections["backups"]],
        ),
        previous_path=previous_path,
        previous_is_custom=previous_is_custom,
        was_shared=was_shared,
    )


@router.post("/conversations/{room}/chat-workspace/backups/restore")
async def restore_workspace_backup(
    room: UUID,
    body: RestoreBackupRequest,
    user: CurrentUser,
    db: DBWriteSession,
    conversations: ConversationSvc,
) -> dict[str, str]:
    conv = await _load_owned_conversation(room, user, conversations)
    if not conv.workspace_path:
        raise NotFoundError(message="워크스페이스를 찾을 수 없습니다.")
    restored = await asyncio.to_thread(
        restore_backup_file, Path(conv.workspace_path), body.backup_name, body.target_path
    )
    return {"restored": str(restored)}
