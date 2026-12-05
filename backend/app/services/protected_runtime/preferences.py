import asyncio
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ExternalServiceError, ValidationError
from app.schemas.runtime import (
    AliasChoice,
    ChatEngine,
    CliPreferencesRead,
    CliPreferencesUpdate,
    DefaultModelChoice,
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
    values = {**choice.model_dump(), "model": choice.model}
    stmt = insert(RoomCliPreferences).values(conversation_id=room, **values)
    await db.execute(stmt.on_conflict_do_update(index_elements=["conversation_id"], set_=values))
    return CliPreferencesRead.model_validate(values)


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
