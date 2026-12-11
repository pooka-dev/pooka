"""Repository functions for room chat pseudonym vaults and user extension settings."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.extensions import RoomChatPseudonymVault, UserExtensionSettings


async def get_room_vault(
    db: AsyncSession, *, conversation_id: UUID
) -> RoomChatPseudonymVault | None:
    result = await db.execute(
        select(RoomChatPseudonymVault).where(
            RoomChatPseudonymVault.conversation_id == conversation_id
        )
    )
    return result.scalar_one_or_none()


async def upsert_room_vault(
    db: AsyncSession, *, conversation_id: UUID, revision: int, ciphertext: str
) -> RoomChatPseudonymVault:
    existing = await get_room_vault(db, conversation_id=conversation_id)
    if existing is None:
        vault = RoomChatPseudonymVault(
            conversation_id=conversation_id,
            revision=revision,
            ciphertext=ciphertext,
        )
        db.add(vault)
        await db.flush()
        await db.refresh(vault)
        return vault
    existing.revision = revision
    existing.ciphertext = ciphertext
    await db.flush()
    await db.refresh(existing)
    return existing


async def delete_room_vault(db: AsyncSession, *, conversation_id: UUID) -> None:
    existing = await get_room_vault(db, conversation_id=conversation_id)
    if existing is not None:
        await db.delete(existing)
        await db.flush()


async def get_user_extension_settings(
    db: AsyncSession, *, user_id: UUID
) -> UserExtensionSettings | None:
    result = await db.execute(
        select(UserExtensionSettings).where(UserExtensionSettings.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def upsert_user_extension_settings(
    db: AsyncSession,
    *,
    user_id: UUID,
    default_permission_level: int | None = None,
    pseudonym_preview_enabled: bool | None = None,
    trusted_connectors: str | None = None,
    disabled_extensions: str | None = None,
    dismissed_discoveries: str | None = None,
    default_workspace_path: str | None = None,
    clear_default_workspace_path: bool = False,
    files_limit_bytes: int | None = None,
) -> UserExtensionSettings:
    existing = await get_user_extension_settings(db, user_id=user_id)
    if existing is None:
        existing = UserExtensionSettings(
            user_id=user_id,
            default_permission_level=(
                default_permission_level if default_permission_level is not None else 3
            ),
            pseudonym_preview_enabled=(
                pseudonym_preview_enabled if pseudonym_preview_enabled is not None else True
            ),
            trusted_connectors=trusted_connectors if trusted_connectors is not None else "[]",
            disabled_extensions=disabled_extensions if disabled_extensions is not None else "[]",
            dismissed_discoveries=(
                dismissed_discoveries if dismissed_discoveries is not None else "[]"
            ),
            default_workspace_path=(
                None if clear_default_workspace_path else default_workspace_path
            ),
            files_limit_bytes=(
                files_limit_bytes if files_limit_bytes is not None else 10_000_000_000
            ),
        )
        db.add(existing)
        await db.flush()
        await db.refresh(existing)
        return existing

    if default_permission_level is not None:
        existing.default_permission_level = default_permission_level
    if pseudonym_preview_enabled is not None:
        existing.pseudonym_preview_enabled = pseudonym_preview_enabled
    if trusted_connectors is not None:
        existing.trusted_connectors = trusted_connectors
    if disabled_extensions is not None:
        existing.disabled_extensions = disabled_extensions
    if dismissed_discoveries is not None:
        existing.dismissed_discoveries = dismissed_discoveries
    if clear_default_workspace_path:
        existing.default_workspace_path = None
    elif default_workspace_path is not None:
        existing.default_workspace_path = default_workspace_path
    if files_limit_bytes is not None:
        existing.files_limit_bytes = files_limit_bytes
    await db.flush()
    await db.refresh(existing)
    return existing
