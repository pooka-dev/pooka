"""Whole-draft redaction and one-use selection of long CLI chat input."""

import hashlib
import json
import secrets
import unicodedata
from bisect import bisect_right
from collections.abc import Callable, Iterable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.runtime import ChatEngine, CliEffort, CliModelId
from app.services.protected_runtime.engines import _prepare_projection
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.preview import PreviewExpiredError, consume, remember
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError
from pipeline.privacy.normalization import is_ignorable_gap

CLI_TEXT_LIMIT = 12_000
FULL_DRAFT_LIMIT = 32_000
HISTORY_PREAMBLE = "Answer the final user message in this conversation.\n"


class CliDestination(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    engine: ChatEngine
    model: CliModelId | None = None
    effort: CliEffort = "medium"
    fast: bool = False
    include_recent: bool = False
    recent_limit: int = Field(default=3, ge=1, le=3)


class CliInputPlanRequest(CliDestination):
    text: str = Field(min_length=CLI_TEXT_LIMIT + 1, max_length=FULL_DRAFT_LIMIT)
    allow_schedule_text: bool = False


class CliInputSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    fragment: int = Field(ge=0, le=31)


class CliInputFragment(BaseModel):
    start: int
    end: int
    preview: str


class CliInputPlanRead(BaseModel):
    id: str
    length: int
    fragments: list[CliInputFragment]


def _scope(owner: UUID, room: UUID) -> str:
    return f"{owner}:{room}:cli-input"


def _binding(destination: CliDestination, terms: dict[str, str], aliases: dict[str, str]) -> bytes:
    options = destination.model_dump(include=set(CliDestination.model_fields))
    profile = [str(part) for part in active_profile()]
    return hashlib.sha256(
        json.dumps([options, terms, aliases, profile], sort_keys=True).encode()
    ).digest()


def _safe_boundary(text: str, end: int) -> bool:
    if end >= len(text):
        return True
    before, after = text[end - 1], text[end]
    if before == "\r" and after == "\n":
        return False
    if unicodedata.category(after)[0] == "M" or is_ignorable_gap(before) or is_ignorable_gap(after):
        return False
    if "\U0001f3fb" <= after <= "\U0001f3ff":
        return False
    if all("\U0001f1e6" <= char <= "\U0001f1ff" for char in (before, after)):
        # Break regional indicators only between pairs, keeping composed flags intact.
        start = end - 1
        while start > 0 and "\U0001f1e6" <= text[start - 1] <= "\U0001f1ff":
            start -= 1
        return (end - start) % 2 == 0
    return unicodedata.normalize("NFC", before + after) == before + after


def chat_prompt(
    vault: DocumentVault,
    text: str,
    history: list[tuple[str, str]],
    *,
    detect: Callable[[str], Iterable[tuple[int, int, str]]] = ner_spans,
) -> str:
    messages = _history(vault, history, detect)
    return _with_history(vault.mask(text, entities=detect(text), include_known=True), messages)


def _history(
    vault: DocumentVault,
    history: list[tuple[str, str]],
    detect: Callable[[str], Iterable[tuple[int, int, str]]],
) -> list[dict[str, str]]:
    return [
        {"role": role, "content": vault.mask(value, entities=detect(value), include_known=True)}
        for turn in history
        for role, value in zip(("user", "assistant"), turn, strict=True)
    ]


def _with_history(masked_text: str, messages: list[dict[str, str]]) -> str:
    if not messages:
        return masked_text
    return HISTORY_PREAMBLE + json.dumps(
        [*messages, {"role": "user", "content": masked_text}], ensure_ascii=False
    )


def draft_parts(
    vault: DocumentVault,
    text: str,
    history: list[tuple[str, str]],
    *,
    entities: Iterable[tuple[int, int, str]] | None = None,
    include_known: bool = False,
) -> list[dict[str, Any]]:
    replacements: list[tuple[int, int, str]] = []

    def record(start: int, end: int, token: str) -> None:
        replacements.append((start, end, token))

    vault.mask(
        text,
        entities=ner_spans(text) if entities is None else entities,
        on_replacement=record,
        include_known=include_known,
    )
    starts = [start for start, _, _ in replacements]
    messages = _history(vault, history, ner_spans)

    def can_split(end: int) -> bool:
        index = bisect_right(starts, end) - 1
        if index >= 0:
            left, right, _ = replacements[index]
            if left < end < right:
                return False
        return _safe_boundary(text, end)

    def protected_range(start: int, end: int) -> str:
        pieces = []
        for left, right, token in replacements:
            if right <= start:
                continue
            if left >= end:
                break
            pieces.extend((text[start:left], token))
            start = right
        pieces.append(text[start:end])
        return "".join(pieces)

    chunks: list[dict[str, Any]] = []
    start = 0
    while start < len(text):
        limit = min(len(text), start + CLI_TEXT_LIMIT)
        end = limit
        while end > start and not can_split(end):
            end -= 1
        if end == start:
            raise ProtectionError(message="보호 구간이 너무 길어 안전하게 나눌 수 없습니다.")
        if end < len(text):
            # Near the maximum, prefer a complete line or word over an arbitrary cut.
            lower = max(start + 1, end - 320)
            choices = [
                point
                for point in range(end, lower - 1, -1)
                if text[point - 1].isspace() and can_split(point)
            ]
            preferred = next(
                (point for point in choices if text[point - 1] in "\r\n"),
                choices[0] if choices else end,
            )
            if text[start:preferred].strip():
                end = preferred
        raw_part = text[start:end]
        if raw_part.strip():
            preview = protected_range(start, end)
            # The vault may grow short stand-ins. Fence the actual UTF-8 transport size
            # independently of the original characters exposed at the composer boundary.
            prompt = _with_history(preview, messages)
            if len(prompt.encode()) > 128 * 1024:
                raise ProtectionError(
                    message="가명 본문이 너무 큽니다. 내용을 줄여 다시 확인하세요."
                )
            chunks.append(
                {
                    "start": start,
                    "end": end,
                    "preview": preview,
                    "digest": hashlib.sha256(raw_part.encode()).hexdigest(),
                    "prompt": prompt,
                }
            )
        start = end
    if not chunks or len(chunks) > 32:
        raise ProtectionError(message="보낼 텍스트 범위를 확인할 수 없습니다.")
    return chunks


async def make_input_plan(
    owner: UUID,
    room: UUID,
    request: CliInputPlanRequest,
    terms: dict[str, str],
    aliases: dict[str, str],
    recent: list[tuple[str, str]],
) -> CliInputPlanRead:
    binding = _binding(request, terms, aliases)
    try:
        request.text.encode()
    except UnicodeEncodeError as exc:
        raise ProtectionError(message="입력에 지원하지 않는 문자가 있습니다.") from exc
    vault, parts = await _prepare_projection(
        lambda local_vault: draft_parts(local_vault, request.text, recent),
        terms,
        aliases,
    )
    return remember_input_plan(
        _scope(owner, room), binding, vault, request.text, parts, request.engine
    )


def remember_input_plan(
    scope: str,
    binding: bytes,
    vault: DocumentVault,
    text: str,
    parts: list[dict[str, Any]],
    engine: ChatEngine,
) -> CliInputPlanRead:
    try:
        response = remember(
            scope,
            binding,
            vault,
            json.dumps({"parts": parts}, ensure_ascii=False).encode(),
            engine,
        )
    except BaseException:
        vault.close()
        raise
    return CliInputPlanRead(
        id=response["preview_id"],
        length=len(text),
        fragments=[
            CliInputFragment(start=p["start"], end=p["end"], preview=p["preview"]) for p in parts
        ],
    )


def consume_input_plan(
    owner: UUID,
    room: UUID,
    destination: CliDestination,
    selection: CliInputSelection,
    text: str,
    terms: dict[str, str],
    aliases: dict[str, str],
) -> tuple[DocumentVault, str]:
    return take_input_plan(
        _scope(owner, room), _binding(destination, terms, aliases), selection, text
    )


def take_input_plan(
    scope: str, binding: bytes, selection: CliInputSelection, text: str
) -> tuple[DocumentVault, str]:
    plan = consume(scope, selection.id, binding)
    try:
        part = plan.payload["parts"][selection.fragment]
        digest = hashlib.sha256(text.encode()).hexdigest()
        if not secrets.compare_digest(part["digest"], digest):
            raise PreviewExpiredError()
        return plan.vault, part["prompt"]
    except (IndexError, UnicodeEncodeError) as exc:
        plan.vault.close()
        raise PreviewExpiredError() from exc
    except BaseException:
        plan.vault.close()
        raise
