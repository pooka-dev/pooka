"""Masks personal data in everything sent to the model; restores it in tool arguments.

One choke point covers the user's message, attachments, conversation history,
earlier replies and every tool result (e.g. a document read back with
officecli): `before_model_request` replaces known personal data with tokens on
a request-only copy, so stored history keeps the real values. Tool arguments
are restored in `before_tool_execute`, so documents get the real values.
"""

import dataclasses
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.tools import ToolDefinition

from app.services.pii import PiiGuard

IMAGE_WITHHELD = "[image withheld: personal-data protection is on]"


class PiiCapability(AbstractCapability[Any]):
    async def before_model_request(
        self, ctx: RunContext[Any], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        guard: PiiGuard | None = getattr(ctx.deps, "pii", None)
        if guard is None:
            return request_context
        if guard.local is not None:
            # New tool output (e.g. a document read back) may hold names the
            # rules cannot see; the local model scans each text once.
            await guard.prepare(_tool_texts(request_context.messages))
        messages = [_mask_message(guard, m) for m in request_context.messages]
        return dataclasses.replace(request_context, messages=messages)

    async def before_tool_execute(
        self,
        ctx: RunContext[Any],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
    ) -> dict[str, Any]:
        guard: PiiGuard | None = getattr(ctx.deps, "pii", None)
        return guard.unmask_obj(args) if guard is not None else args


def _tool_texts(messages: list[ModelMessage]) -> list[str]:
    texts = []
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, ToolReturnPart) and isinstance(part.content, str):
                    texts.append(part.content)
    return texts


def _mask_user_content(guard: PiiGuard, content: Any) -> Any:
    if isinstance(content, str):
        return guard.mask(content)
    items = []
    for item in content:
        if isinstance(item, str):
            items.append(guard.mask(item))
        elif isinstance(item, BinaryContent) and item.is_image and guard.block_images:
            items.append(IMAGE_WITHHELD)
        else:
            items.append(item)
    return items


def _mask_message(guard: PiiGuard, message: ModelMessage) -> ModelMessage:
    if isinstance(message, ModelRequest):
        parts = []
        for part in message.parts:
            if isinstance(part, UserPromptPart):
                part = dataclasses.replace(part, content=_mask_user_content(guard, part.content))
            elif isinstance(part, (ToolReturnPart, RetryPromptPart)):
                part = dataclasses.replace(part, content=guard.mask_obj(part.content))
            parts.append(part)
        return dataclasses.replace(message, parts=parts)
    if isinstance(message, ModelResponse):
        parts = []
        for part in message.parts:
            if isinstance(part, (TextPart, ThinkingPart)):
                part = dataclasses.replace(part, content=guard.mask(part.content))
            elif isinstance(part, ToolCallPart):
                part = dataclasses.replace(part, args=guard.mask_obj(part.args))
            parts.append(part)
        return dataclasses.replace(message, parts=parts)
    return message
