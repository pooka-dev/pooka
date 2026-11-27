"""Opt-in, authenticated loopback adapter for text-only inference clients."""

import json
import secrets
import time
from typing import Annotated, Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.protected_runtime.connection import until_disconnect
from app.services.protected_runtime.engines import (
    completion,
    connection,
    encode_body,
    protected_projection,
)
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

Text = Annotated[str, Field(max_length=32000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Block(_Strict):
    type: Literal["text"]
    text: Text


class _Message(_Strict):
    role: Literal["system", "user", "assistant"]
    content: Text | Annotated[list[_Block], Field(max_length=16)]


class _InferenceRequest(_Strict):
    model: str = Field(min_length=1, max_length=256)
    messages: list[_Message] = Field(min_length=1, max_length=64)
    stream: bool = False


class _Chat(_InferenceRequest):
    max_tokens: int | None = Field(default=None, gt=0, le=16384)
    max_completion_tokens: int | None = Field(default=None, gt=0, le=16384)


class _Messages(_InferenceRequest):
    system: Text | Annotated[list[_Block], Field(max_length=16)] | None = None
    max_tokens: int = Field(gt=0, le=16384)


def _render(value: str | list[_Block]) -> str:
    return value if isinstance(value, str) else "\n".join(b.text for b in value)


def _response(
    model: str, output: str, native: bool, stream: bool, usage: dict[str, int]
) -> Response:
    identifier = ("msg_" if native else "chatcmpl_") + secrets.token_hex(8)
    if native:
        if not {"prompt_tokens", "completion_tokens"} <= usage.keys():
            raise HTTPException(
                502, detail="The upstream must report token usage for an Anthropic response."
            )
        block = {"type": "text", "text": output}
        final = {
            "id": identifier,
            "type": "message",
            "model": model,
            "role": "assistant",
            "content": [block],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {
                "input_tokens": usage["prompt_tokens"],
                "output_tokens": usage["completion_tokens"],
            },
        }
        if not stream:
            return JSONResponse(final)
        records = [
            ("message_start", {"message": {**final, "content": [], "stop_reason": None}}),
            ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": output}}),
            ("content_block_stop", {"index": 0}),
            (
                "message_delta",
                {
                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                    "usage": {"output_tokens": usage["completion_tokens"]},
                },
            ),
            ("message_stop", {}),
        ]
        payload = "".join(
            "event: "
            + kind
            + "\ndata: "
            + json.dumps({"type": kind, **data}, ensure_ascii=False)
            + "\n\n"
            for kind, data in records
        )
    else:
        base = {"id": identifier, "model": model, "created": int(time.time())}
        message = {"role": "assistant", "content": output}
        if not stream:
            return JSONResponse(
                {
                    **base,
                    "object": "chat.completion",
                    "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                }
            )
        chunks = [
            {"index": 0, "delta": message, "finish_reason": None},
            {"index": 0, "delta": {}, "finish_reason": "stop"},
        ]
        payload = (
            "".join(
                "data: "
                + json.dumps(
                    {**base, "object": "chat.completion.chunk", "choices": [c]}, ensure_ascii=False
                )
                + "\n\n"
                for c in chunks
            )
            + "data: [DONE]\n\n"
        )
    return Response(payload, media_type="text/event-stream", headers={"Cache-Control": "no-store"})


def create_proxy(*, engine: str, key: str, allow_external: bool = False) -> FastAPI:
    if len(key) < 32:
        raise ProtectionError(message="프록시 접근 토큰은 32자 이상이어야 합니다.")
    url, model, headers = connection(engine, allow_external)
    application = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    async def authorize(request: Request) -> None:
        auth = request.headers.get("authorization", "")
        value = auth[7:] if auth.startswith("Bearer ") else request.headers.get("x-api-key", "")
        if request.headers.get("origin") or not secrets.compare_digest(
            value.encode(), key.encode()
        ):
            raise HTTPException(403, detail="Local proxy authorization required")

    @application.get("/v1/models")
    async def models(request: Request) -> dict:
        await authorize(request)
        return {
            "object": "list",
            "data": [{"id": "pooka", "object": "model", "owned_by": "local"}],
        }

    async def serve(request: Request, native: bool) -> Response:
        await authorize(request)
        try:
            raw = bytearray()
            async for part in request.stream():
                if len(raw) + len(part) > 262144:
                    raise HTTPException(413, detail="Text request too large")
                raw.extend(part)
            spec = (_Messages if native else _Chat).model_validate_json(raw)
            if spec.model not in {"pooka", "agent-kit", model}:
                raise ValueError
            sequence = [{"role": m.role, "content": _render(m.content)} for m in spec.messages]
            if isinstance(spec, _Messages) and spec.system:
                sequence.insert(0, {"role": "system", "content": _render(spec.system)})
            if (
                not any(m["role"] == "user" for m in sequence)
                or sum(len(m["content"]) for m in sequence) > 96000
            ):
                raise ValueError

            def mask(vault: DocumentVault) -> list[dict[str, str]]:
                return [
                    {
                        "role": m["role"],
                        "content": vault.mask(m["content"], entities=ner_spans(m["content"])),
                    }
                    for m in sequence
                ]

            async with protected_projection(mask) as (vault, messages):
                data: dict[str, Any] = {
                    "model": model,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Copy every placeholder token verbatim: square brackets around a "
                                "capital-letter code, a number, a number sign and lowercase hex."
                            ),
                        },
                        *messages,
                    ],
                    "stream": False,
                }
                completion_limit = spec.max_completion_tokens if isinstance(spec, _Chat) else None
                if spec.max_tokens and completion_limit:
                    raise ValueError
                if completion_limit:
                    data["max_completion_tokens"] = completion_limit
                elif spec.max_tokens:
                    data["max_tokens"] = spec.max_tokens
                answer, usage = await until_disconnect(
                    request, completion(url, headers, encode_body(data))
                )
                output = vault.restore(answer)
            return _response(spec.model, output, native, spec.stream, usage)
        except (ValidationError, ValueError, ProtectionError, KeyError, IndexError, TypeError):
            raise HTTPException(
                422, detail="Text-only request or protected result could not be verified"
            ) from None
        except (httpx.HTTPError, TimeoutError):
            raise HTTPException(503, detail="Selected inference service failed") from None

    @application.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        return await serve(request, False)

    @application.post("/v1/messages")
    async def messages(request: Request) -> Response:
        return await serve(request, True)

    return application
