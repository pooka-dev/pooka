import asyncio
import json
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ExternalServiceError, ValidationError
from app.repositories import extensions as ext_repo
from app.schemas.runtime import (
    ALLOWED_FILES_LIMIT_BYTES,
    AliasChoice,
    ChatEngine,
    CliPreferencesRead,
    CliPreferencesUpdate,
    DefaultModelChoice,
    ExtensionSettingsRead,
    ExtensionSettingsUpdate,
    WorkspaceNoticeRead,
)
from app.services.protected_runtime.connection import LocalModelConfig, loopback
from app.services.protected_runtime.engines import read_json
from app.services.protected_runtime.models import (
    RoomAlias,
    RoomCliPreferences,
    RuntimeDefaultModel,
    RuntimeLocalModel,
    RuntimePriority,
)
from app.services.protected_runtime.privacy import DocumentVault

Engine = Literal[
    "local", "codex", "claude", "agy", "managed", "claude-local", "claude-managed", "company"
]
Task = Literal["document", "web", "chat"]
DEFAULT_ORDER = (
    "local",
    "claude-local",
    "codex",
    "claude",
    "managed",
    "claude-managed",
    "company",
)


class PriorityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Task
    order: list[Engine] = Field(min_length=1, max_length=len(DEFAULT_ORDER))

    @field_validator("order")
    @classmethod
    def unique(cls, value: list[Engine]) -> list[Engine]:
        if len(set(value)) != len(value):
            raise ValueError("An engine can appear only once.")
        return value


async def read_priorities(db: AsyncSession, user_id: UUID) -> dict[str, list[str]]:
    result = {
        "document": list(DEFAULT_ORDER),
        "web": list(DEFAULT_ORDER),
        "chat": ["claude", "codex", "agy"],
    }
    rows = await db.scalars(select(RuntimePriority).where(RuntimePriority.user_id == user_id))
    for row in rows:
        defaults = result.get(row.task)
        if defaults is not None:
            saved = [engine for engine in row.engines if engine in defaults]
            if row.task == "chat":
                saved += [engine for engine in defaults if engine not in saved]
            result[row.task] = saved or defaults
    return result


async def update_priority(
    db: AsyncSession, user_id: UUID, change: PriorityUpdate
) -> dict[str, list[str]]:
    if change.task == "chat" and any(
        engine not in {"claude", "codex", "agy"} for engine in change.order
    ):
        raise ValidationError(
            message="일반 채팅은 Claude Code, Codex, Antigravity CLI를 지원합니다."
        )
    stmt = insert(RuntimePriority).values(user_id=user_id, task=change.task, engines=change.order)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "task"], set_={"engines": change.order}
        )
    )
    return await read_priorities(db, user_id)


async def read_cli_preferences(db: AsyncSession, room: UUID) -> CliPreferencesRead | None:
    row = await db.get(RoomCliPreferences, room)
    return CliPreferencesRead.model_validate(row, from_attributes=True) if row else None


async def save_cli_preferences(
    db: AsyncSession, room: UUID, choice: CliPreferencesUpdate
) -> CliPreferencesRead:
    values = {
        **choice.model_dump(exclude_none=False),
        "model": choice.model,
        "permission_level": choice.permission_level,
    }
    stmt = insert(RoomCliPreferences).values(conversation_id=room, **values)
    await db.execute(stmt.on_conflict_do_update(index_elements=["conversation_id"], set_=values))
    return CliPreferencesRead.model_validate(values)


def _parse_str_list(raw: str | None) -> list[str]:
    try:
        parsed = json.loads(raw or "[]")
        return [str(item) for item in parsed if isinstance(item, str)]
    except (ValueError, TypeError):
        return []


def _parse_str_dict(raw: str | None) -> dict[str, str]:
    try:
        parsed = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v) for k, v in parsed.items() if isinstance(v, str)}


def _parse_notice(raw: str | None) -> WorkspaceNoticeRead | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    notice = WorkspaceNoticeRead(
        cleaned=max(0, int(parsed.get("cleaned") or 0)),
        failed=max(0, int(parsed.get("failed") or 0)),
    )
    return notice if notice.cleaned or notice.failed else None


async def read_extension_settings(db: AsyncSession, user_id: UUID) -> ExtensionSettingsRead:
    row = await ext_repo.get_user_extension_settings(db, user_id=user_id)
    if row is None:
        return ExtensionSettingsRead()
    return ExtensionSettingsRead(
        default_permission_level=row.default_permission_level,
        pseudonym_preview_enabled=row.pseudonym_preview_enabled,
        trusted_connectors=_parse_str_list(row.trusted_connectors),
        disabled_extensions=_parse_str_list(row.disabled_extensions),
        dismissed_discoveries=_parse_str_list(row.dismissed_discoveries),
        default_workspace_path=row.default_workspace_path,
        files_limit_bytes=row.files_limit_bytes,
        discovery_failures=_parse_str_dict(row.discovery_failures),
        workspace_notice=_parse_notice(row.workspace_notice),
    )


async def save_discovery_failures(
    db: AsyncSession, user_id: UUID, failures: dict[str, str]
) -> None:
    """Replace the per-slug discovery failure reasons shown in Settings → Extensions (PD-41)."""
    await ext_repo.upsert_user_extension_settings(
        db, user_id=user_id, discovery_failures=json.dumps(failures, ensure_ascii=False)
    )


async def add_workspace_notice(
    db: AsyncSession, user_id: UUID, *, cleaned: int, failed: int
) -> None:
    """Accumulate the one-time legacy folder cleanup notice until the app acknowledges it."""
    if not cleaned and not failed:
        return
    current = await read_extension_settings(db, user_id)
    prior = current.workspace_notice or WorkspaceNoticeRead()
    await ext_repo.upsert_user_extension_settings(
        db,
        user_id=user_id,
        workspace_notice=json.dumps(
            {"cleaned": prior.cleaned + cleaned, "failed": failed}, ensure_ascii=False
        ),
    )


async def update_extension_settings(
    db: AsyncSession, user_id: UUID, change: ExtensionSettingsUpdate
) -> ExtensionSettingsRead:
    if (
        change.files_limit_bytes is not None
        and change.files_limit_bytes not in ALLOWED_FILES_LIMIT_BYTES
    ):
        raise ValidationError(
            message="files 저장 상한은 2 GB, 5 GB, 10 GB, 20 GB, 50 GB 중에서 선택하세요."
        )

    def _encode_list(items: list[str] | None) -> str | None:
        if items is None:
            return None
        cleaned = sorted({item.strip() for item in items if item.strip()})
        return json.dumps(cleaned, ensure_ascii=False)

    await ext_repo.upsert_user_extension_settings(
        db,
        user_id=user_id,
        default_permission_level=change.default_permission_level,
        pseudonym_preview_enabled=change.pseudonym_preview_enabled,
        trusted_connectors=_encode_list(change.trusted_connectors),
        disabled_extensions=_encode_list(change.disabled_extensions),
        dismissed_discoveries=_encode_list(change.dismissed_discoveries),
        default_workspace_path=change.default_workspace_path,
        clear_default_workspace_path=change.reset_default_workspace_path,
        files_limit_bytes=change.files_limit_bytes,
        clear_workspace_notice=change.ack_workspace_notice,
    )
    return await read_extension_settings(db, user_id)


async def read_default_models(db: AsyncSession, user_id: UUID) -> dict[str, str]:
    rows = await db.scalars(
        select(RuntimeDefaultModel).where(RuntimeDefaultModel.user_id == user_id)
    )
    return {row.engine: row.model for row in rows}


async def save_default_model(
    db: AsyncSession, user_id: UUID, engine: ChatEngine, choice: DefaultModelChoice
) -> None:
    """Keep the chosen model even when the runner stops listing it; Doctor then falls back."""
    if choice.model is None:
        await db.execute(
            delete(RuntimeDefaultModel).where(
                RuntimeDefaultModel.user_id == user_id, RuntimeDefaultModel.engine == engine
            )
        )
        return
    stmt = insert(RuntimeDefaultModel).values(user_id=user_id, engine=engine, model=choice.model)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "engine"], set_={"model": choice.model}
        )
    )


async def read_aliases(db: AsyncSession, conversation_id: UUID) -> list[AliasChoice]:
    rows = await db.scalars(
        select(RoomAlias)
        .where(RoomAlias.conversation_id == conversation_id)
        .order_by(RoomAlias.alias)
    )
    return [AliasChoice.model_validate(r, from_attributes=True) for r in rows]


async def room_dictionary(
    db: AsyncSession, conversation_id: UUID
) -> tuple[dict[str, str], dict[str, str]]:
    rows = await read_aliases(db, conversation_id)
    return {r.alias: r.kind for r in rows}, {r.alias: r.canonical for r in rows}


async def save_alias(db: AsyncSession, conversation_id: UUID, choice: AliasChoice) -> None:
    stmt = insert(RoomAlias).values(conversation_id=conversation_id, **choice.model_dump())
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["conversation_id", "alias"],
            set_={"canonical": choice.canonical, "kind": choice.kind},
        )
    )
    # Validate the complete dictionary inside the same transaction. A failed edit rolls back.
    terms, aliases = await room_dictionary(db, conversation_id)
    with DocumentVault(terms, aliases):
        pass


async def forget_alias(db: AsyncSession, conversation_id: UUID, alias: str) -> None:
    await db.execute(
        delete(RoomAlias).where(
            RoomAlias.conversation_id == conversation_id, RoomAlias.alias == alias
        )
    )


async def read_local_model(db: AsyncSession, user_id: UUID) -> LocalModelConfig:
    row = await db.get(RuntimeLocalModel, user_id)
    if row:
        return LocalModelConfig.model_validate(row, from_attributes=True)
    return LocalModelConfig(
        base_url=settings.DOCUMENT_LOCAL_BASE_URL, model=settings.DOCUMENT_LOCAL_MODEL
    )


async def probe_models(endpoint: str) -> dict:
    url = loopback(endpoint)
    if httpx.URL(url).path != "/v1":
        raise ValidationError(message="로컬 모델 주소의 경로는 /v1을 사용하세요.")
    try:
        async with (
            asyncio.timeout(3),
            httpx.AsyncClient(timeout=2, trust_env=False, follow_redirects=False) as client,
        ):
            result = await read_json(client, "GET", url + "/models")
        models = [
            m["id"]
            for m in result["data"]
            if isinstance(m, dict) and isinstance(m.get("id"), str) and 0 < len(m["id"]) <= 256
        ]
        return {"base_url": url, "models": sorted(set(models))[:512]}
    except (httpx.HTTPError, ValueError, TimeoutError, TypeError, KeyError) as exc:
        raise ExternalServiceError(message="로컬 모델 목록을 읽을 수 없습니다.") from exc


async def save_local_model(
    db: AsyncSession, user_id: UUID, choice: LocalModelConfig
) -> LocalModelConfig:
    available = await probe_models(choice.base_url)
    if choice.model not in available["models"]:
        raise ValidationError(message="서버에 설치된 모델을 선택하세요.")
    values = {"base_url": available["base_url"], "model": choice.model}
    stmt = insert(RuntimeLocalModel).values(user_id=user_id, **values)
    await db.execute(stmt.on_conflict_do_update(index_elements=["user_id"], set_=values))
    return LocalModelConfig.model_validate(values)
