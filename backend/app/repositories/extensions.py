"""Repository functions for room chat pseudonym vaults and user extension settings."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.extensions import RoomChatPseudonymVault, UserExtensionSettings
from app.db.models.installed_extensions import InstalledExtension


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
    discovery_failures: str | None = None,
    workspace_notice: str | None = None,
    clear_workspace_notice: bool = False,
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
            discovery_failures=discovery_failures if discovery_failures is not None else "{}",
            workspace_notice=None if clear_workspace_notice else workspace_notice,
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
    if discovery_failures is not None:
        existing.discovery_failures = discovery_failures
    if clear_workspace_notice:
        existing.workspace_notice = None
    elif workspace_notice is not None:
        existing.workspace_notice = workspace_notice
    await db.flush()
    await db.refresh(existing)
    return existing


async def get_installed_extension(
    db: AsyncSession, *, extension_id: UUID
) -> InstalledExtension | None:
    return await db.get(InstalledExtension, extension_id)


async def list_connector_names(
    db: AsyncSession, *, user_id: UUID, exclude_id: UUID | None = None
) -> list[str]:
    query = select(InstalledExtension.name).where(
        InstalledExtension.user_id == user_id, InstalledExtension.kind == "connector"
    )
    if exclude_id is not None:
        query = query.where(InstalledExtension.id != exclude_id)
    return list((await db.execute(query)).scalars().all())


async def list_default_workspace_paths(db: AsyncSession) -> dict[UUID, str | None]:
    rows = await db.execute(
        select(UserExtensionSettings.user_id, UserExtensionSettings.default_workspace_path)
    )
    return {row[0]: row[1] for row in rows.all()}
