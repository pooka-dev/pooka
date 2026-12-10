"""Resolve chat context, room sources, and supported runners for a prompt schedule draft."""

import asyncio
from typing import cast
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule
from app.db.models.protected_runtime import CliTurn
from app.repositories.document import file_owned_by_other_room
from app.schemas.monitor import (
    PromptEngine,
    PromptRunnerModel,
    PromptRunnerOption,
    PromptSourceCandidate,
    ScheduleDraftContextInput,
    ScheduleDraftContextRead,
)
from app.schemas.runtime import API_ENGINES, CliEffort
from app.services.monitoring import consent
from app.services.protected_runtime import doctor
from app.services.protected_runtime.connection import LocalModelConfig
from app.services.protected_runtime.preferences import (
    read_cli_preferences,
    read_default_models,
    read_local_model,
    read_priorities,
)
from pipeline.schedule_intent import _REFERENTIAL_CORE, extract_prompt_body

PROMPT_FILE_TYPES = frozenset(
    {"text", "hwp", "hwpx", "docx", "xlsx", "pptx", "csv", "pdf", "markdown"}
)
_ATTACHMENT_OPEN = '<첨부 이름="'
_ATTACHMENT_CLOSE = "</첨부>"
_PROMPT_CLI_ENGINES: tuple[PromptEngine, ...] = ("claude", "codex", "agy")


def strip_attachment_blocks(text: str) -> str:
    """Remove composer-inlined attachment XML blocks to recover the plain chat prompt."""
    # Strip trailing attachment blocks emitted by composer in O(N) time without regex backtracking.
    cleaned = text.rstrip()
    while cleaned.endswith(_ATTACHMENT_CLOSE):
        close_start = len(cleaned) - len(_ATTACHMENT_CLOSE)
        if close_start == 0 or cleaned[close_start - 1] != "\n":
            break
        open_idx = cleaned.rfind(_ATTACHMENT_OPEN, 0, close_start)
        if open_idx < 0 or (open_idx > 0 and cleaned[open_idx - 1] != "\n"):
            break
        header_end = cleaned.find("\n", open_idx, close_start)
        if header_end < 0:
            break
        header = cleaned[open_idx:header_end].rstrip("\r")
        if len(header) < len(_ATTACHMENT_OPEN) + 2 or not header.endswith('">'):
            break
        name_part = header[len(_ATTACHMENT_OPEN) : -2]
        if '"' in name_part or "\r" in name_part:
            break
        cleaned = cleaned[:open_idx].rstrip()
    return cleaned.strip()


async def discover_prompt_runners(
    local_model: LocalModelConfig, default_models: dict[str, str]
) -> list[doctor.RuntimeInfo]:
    """Probe only the four prompt-schedule runners (claude, codex, agy, local)."""
    local, *clis = await asyncio.gather(
        doctor._local(local_model),
        *(doctor._cli(engine) for engine in _PROMPT_CLI_ENGINES),
    )
    doctor._apply_default_models(clis, default_models)
    return [*clis, local]


def _runner_option(info: doctor.RuntimeInfo) -> PromptRunnerOption:
    engine = cast(PromptEngine, info.id)
    if engine == "local":
        models = [PromptRunnerModel(id=info.model, label=info.model)] if info.model else []
        chosen_id: str | None = info.model
        default_effort: CliEffort | None = None
    else:
        models = [
            PromptRunnerModel(
                id=item.id,
                label=item.label,
                efforts=[cast(CliEffort, level) for level in item.efforts],
                default_effort=cast(CliEffort | None, item.default_effort),
            )
            for item in info.models
        ]
        chosen_model = next(
            (m for m in models if m.id == info.model), models[0] if models else None
        )
        chosen_id = chosen_model.id if chosen_model else info.model
        default_effort = (
            chosen_model.default_effort
            or (chosen_model.efforts[0] if chosen_model.efforts else None)
            if chosen_model
            else None
        )
    return PromptRunnerOption(
        engine=engine,
        label=info.label,
        location=info.location,
        available=info.available,
        detail=info.detail,
        destination=consent.destination(engine),
        model=chosen_id,
        models=models,
        default_effort=default_effort,
    )


async def _room_candidates(
    db: AsyncSession, room: UUID, owner: UUID, attachment_ids: list[UUID]
) -> list[PromptSourceCandidate]:
    candidates: list[PromptSourceCandidate] = []
    seen_files: set[UUID] = set()

    if attachment_ids:
        room_messages = select(Message.id).where(Message.conversation_id == room)
        uploaded = list(
            await db.scalars(
                select(ChatFile).where(
                    ChatFile.id.in_(attachment_ids),
                    ChatFile.user_id == owner,
                    ChatFile.file_type.in_(PROMPT_FILE_TYPES),
                    ChatFile.parsed_content.is_not(None),
                    ChatFile.parsed_content != "",
                    or_(ChatFile.message_id.is_(None), ChatFile.message_id.in_(room_messages)),
                )
            )
        )
        by_id = {file.id: file for file in uploaded}
        for file_id in attachment_ids:
            file = by_id.get(file_id)
            if file is None or file.id in seen_files:
                continue
            if file.message_id is None and await file_owned_by_other_room(db, room, file.id):
                continue
            seen_files.add(file.id)
            candidates.append(
                PromptSourceCandidate(
                    id=file.id,
                    kind="file",
                    label=file.filename,
                    detail="현재 입력창 첨부",
                    preselected=True,
                )
            )

    room_files = await db.scalars(
        select(ChatFile)
        .join(Message, ChatFile.message_id == Message.id)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Conversation.id == room,
            ChatFile.user_id == owner,
            ChatFile.file_type.in_(PROMPT_FILE_TYPES),
            ChatFile.parsed_content.is_not(None),
            ChatFile.parsed_content != "",
        )
        .order_by(ChatFile.created_at.desc())
        .limit(50)
    )
    for file in room_files:
        if file.id in seen_files:
            continue
        seen_files.add(file.id)
        candidates.append(
            PromptSourceCandidate(
                id=file.id,
                kind="file",
                label=file.filename,
                detail="이 방의 파일",
                preselected=False,
            )
        )

    web_rules = await db.scalars(
        select(MonitorRule)
        .where(MonitorRule.conversation_id == room, MonitorRule.url != "")
        .order_by(MonitorRule.name)
        .limit(50)
    )
    for rule in web_rules:
        candidates.append(
            PromptSourceCandidate(
                id=rule.id,
                kind="web_rule",
                label=rule.name,
                detail=rule.url,
                preselected=False,
                has_baseline=rule.baseline_id is not None,
            )
        )
    return candidates


async def build_draft_context(
    db: AsyncSession, room: UUID, owner: UUID, body: ScheduleDraftContextInput
) -> ScheduleDraftContextRead:
    """Inspect the latest chat turn, room sources, and runner readiness for a prompt draft."""
    last_turn = await db.scalar(
        select(CliTurn.prompt)
        .where(CliTurn.conversation_id == room)
        .order_by(CliTurn.id.desc())
        .limit(1)
    )
    previous_prompt = strip_attachment_blocks(last_turn) if last_turn else ""
    previous_available = bool(previous_prompt)

    raw_text = body.text.strip()
    if not raw_text:
        suggested_prompt = ""
        from_previous = False
    else:
        extracted = extract_prompt_body(raw_text)
        referential = not extracted or bool(_REFERENTIAL_CORE.fullmatch(extracted))
        if referential:
            suggested_prompt = previous_prompt[:8000] if previous_available else ""
            from_previous = previous_available
        else:
            suggested_prompt = extracted.strip()[:8000]
            from_previous = False

    sources = await _room_candidates(db, room, owner, body.attachment_ids)

    prefs = await read_cli_preferences(db, room)
    priorities = await read_priorities(db, owner)
    default_models = await read_default_models(db, owner)
    local_model = await read_local_model(db, owner)
    runtimes = await discover_prompt_runners(local_model, default_models)
    options = [_runner_option(info) for info in runtimes]
    by_engine = {opt.engine: opt for opt in options}

    runner_notice = (
        "API_RUNNER_SCHEDULE_UNSUPPORTED"
        if prefs is not None and prefs.engine in API_ENGINES
        else None
    )

    preferred_order: list[PromptEngine] = []
    if prefs is not None and prefs.engine in _PROMPT_CLI_ENGINES:
        preferred_order.append(cast(PromptEngine, prefs.engine))
    for item in priorities.get("chat", list(_PROMPT_CLI_ENGINES)):
        if item in _PROMPT_CLI_ENGINES and item not in preferred_order:
            preferred_order.append(item)
    for fallback in (*_PROMPT_CLI_ENGINES, "local"):
        if fallback not in preferred_order:
            preferred_order.append(fallback)

    chosen = next(
        (
            by_engine[eng]
            for eng in preferred_order
            if eng in by_engine and by_engine[eng].available
        ),
        None,
    )
    if chosen is None:
        chosen = next((by_engine[eng] for eng in preferred_order if eng in by_engine), None)

    default_engine: PromptEngine | None = chosen.engine if chosen else None
    default_model: str | None = chosen.model if chosen else None
    default_effort: CliEffort | None = chosen.default_effort if chosen else None

    if chosen is not None and prefs is not None and prefs.engine == chosen.engine:
        if prefs.model and any(m.id == prefs.model for m in chosen.models):
            default_model = prefs.model
        model_info = next(
            (m for m in chosen.models if m.id == default_model),
            chosen.models[0] if chosen.models else None,
        )
        if model_info is not None:
            if prefs.effort in model_info.efforts:
                default_effort = prefs.effort
            else:
                default_effort = model_info.default_effort or (
                    model_info.efforts[0] if model_info.efforts else None
                )

    return ScheduleDraftContextRead(
        suggested_prompt=suggested_prompt,
        prompt_from_previous_turn=from_previous,
        previous_turn_available=previous_available,
        sources=sources,
        runners=options,
        default_engine=default_engine,
        default_model=default_model,
        default_effort=default_effort,
        runner_notice=runner_notice,
    )
