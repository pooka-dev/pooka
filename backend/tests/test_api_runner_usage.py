"""Token usage and key readiness of API key runners against mocked provider HTTP APIs.

Each provider is answered at the HTTP layer with the response shapes its API reference documents,
so the real SDK, PydanticAI's usage normalization and the app's error mapping all run. No test
reaches a provider.
"""

import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import httpx2
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db_session
from app.api.routes.v1 import runtime
from app.core.exceptions import ExternalServiceError
from app.core.security import create_access_token
from app.db.base import Base
from app.db.models import ApiTurnUsage, Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.repositories import conversation as conversation_repo
from app.services.protected_runtime import api_runners, cli, token_usage_totals

KEY = "sk-synthetic-usage-test-key-0000-Zz99"
MODELS = {"anthropic": "claude-opus-5-5", "openai": "gpt-5.6-sol", "google": "gemini-4-argon"}

Responder = Callable[[Any, Any], Any]


@pytest.fixture(autouse=True)
def _no_keys():
    api_runners._connections.clear()
    yield
    api_runners._connections.clear()


def _mock_provider(monkeypatch, engine: str, respond: Responder) -> list[Any]:
    """Serve `engine` from `respond(module, request)`; returns the requests the SDK sent."""
    seen: list[Any] = []
    module = httpx if engine == "google" else httpx2
    real = api_runners._client

    def handler(request):
        seen.append(request)
        return respond(module, request)

    @asynccontextmanager
    async def client(name, key, timeout):
        async with real(name, key, timeout, transport=module.MockTransport(handler)) as sdk:
            yield sdk

    monkeypatch.setattr(api_runners, "_client", client)
    return seen


def _stream(body: str):
    def respond(module, request):
        return module.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    return respond


def _error(status: int, body: dict[str, Any]):
    def respond(module, request):
        return module.Response(status, json=body)

    return respond


def _anthropic_sse(usage_start: dict[str, int], output_tokens: int | None) -> str:
    # https://platform.claude.com/docs/en/build-with-claude/streaming: `message_start` carries
    # the input usage and `message_delta` the cumulative output tokens.
    delta: dict[str, Any] = {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
    }
    if output_tokens is not None:
        delta["usage"] = {"output_tokens": output_tokens}
    events = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_synthetic",
                "type": "message",
                "role": "assistant",
                "model": MODELS["anthropic"],
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": usage_start,
            },
        },
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "답"}},
        {"type": "content_block_stop", "index": 0},
        delta,
        {"type": "message_stop"},
    ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def _openai_sse(usage: dict[str, Any] | None) -> str:
    # https://platform.openai.com/docs/api-reference/chat-streaming: with
    # `stream_options.include_usage`, a last chunk with empty `choices` carries `usage`.
    base = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": MODELS["openai"]}
    chunks = [
        {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "답"}}]},
        {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
    ]
    if usage is not None:
        chunks.append({**base, "choices": [], "usage": usage})
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def _google_sse(usage: dict[str, int] | None) -> str:
    # https://ai.google.dev/api/generate-content#UsageMetadata: each streamed chunk carries the
    # cumulative `usageMetadata`.
    chunk: dict[str, Any] = {
        "candidates": [
            {"content": {"role": "model", "parts": [{"text": "답"}]}, "finishReason": "STOP"}
        ],
        "modelVersion": MODELS["google"],
    }
    if usage is not None:
        chunk["usageMetadata"] = usage
    return f"data: {json.dumps(chunk)}\r\n\r\n"


async def _turn(engine: str) -> tuple[str, api_runners.TurnUsage | None]:
    await api_runners.connect(engine, KEY, verify=False)
    text, usage = "", None
    async for chunk in api_runners.stream_api(
        engine, "", "", "질문", "medium", model=MODELS[engine]
    ):
        if isinstance(chunk, api_runners.TurnUsage):
            usage = chunk
        else:
            text += chunk
    return text, usage


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "body", "path", "expected"),
    [
        pytest.param(
            "anthropic",
            _anthropic_sse(
                {
                    "input_tokens": 12,
                    "output_tokens": 1,
                    "cache_creation_input_tokens": 30,
                    "cache_read_input_tokens": 100,
                },
                42,
            ),
            "/v1/messages",
            # input_tokens excludes cache reads and writes; the normalized input adds them.
            {"input": 142, "output": 42, "total": 184, "read": 100, "write": 30},
            id="anthropic",
        ),
        pytest.param(
            "openai",
            _openai_sse(
                {
                    "prompt_tokens": 50,
                    "completion_tokens": 20,
                    "total_tokens": 70,
                    "prompt_tokens_details": {"cached_tokens": 32},
                    "completion_tokens_details": {"reasoning_tokens": 8},
                }
            ),
            "/v1/chat/completions",
            {"input": 50, "output": 20, "total": 70, "read": 32, "write": 0},
            id="openai",
        ),
        pytest.param(
            "google",
            _google_sse(
                {
                    "promptTokenCount": 40,
                    "candidatesTokenCount": 9,
                    "thoughtsTokenCount": 6,
                    "cachedContentTokenCount": 16,
                    "totalTokenCount": 55,
                }
            ),
            "/v1beta/models/gemini-4-argon:streamGenerateContent",
            # Thoughts count as output, so the total matches totalTokenCount.
            {"input": 40, "output": 15, "total": 55, "read": 16, "write": 0},
            id="google",
        ),
    ],
)
async def test_each_provider_reports_its_documented_usage_fields(
    monkeypatch, engine, body, path, expected
):
    seen = _mock_provider(monkeypatch, engine, _stream(body))
    text, usage = await _turn(engine)
    assert text == "답"
    assert usage is not None
    assert (
        usage.input_tokens,
        usage.output_tokens,
        usage.total_tokens,
        usage.cache_read_tokens,
        usage.cache_write_tokens,
    ) == (
        expected["input"],
        expected["output"],
        expected["total"],
        expected["read"],
        expected["write"],
    )
    assert usage.engine == engine and usage.model == MODELS[engine]
    (request,) = seen
    assert request.url.host == api_runners.PROVIDERS[engine].host
    assert request.url.path == path
    if engine == "openai":
        assert json.loads(request.content)["stream_options"]["include_usage"] is True


@pytest.mark.anyio
async def test_anthropic_usage_without_cache_fields_counts_no_cached_tokens(monkeypatch):
    _mock_provider(
        monkeypatch,
        "anthropic",
        _stream(_anthropic_sse({"input_tokens": 9, "output_tokens": 1}, 4)),
    )
    _, usage = await _turn("anthropic")
    assert usage is not None
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (9, 4, 0)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "body"),
    [
        pytest.param("openai", _openai_sse(None), id="openai-no-usage-chunk"),
        pytest.param("google", _google_sse(None), id="google-no-usage-metadata"),
    ],
)
async def test_a_reply_without_usage_fields_still_streams_and_reports_none(
    monkeypatch, engine, body
):
    _mock_provider(monkeypatch, engine, _stream(body))
    text, usage = await _turn(engine)
    assert text == "답" and usage is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "path", "key_header", "body"),
    [
        (
            "anthropic",
            "/v1/models",
            "x-api-key",
            {
                "data": [
                    {
                        "type": "model",
                        "id": "claude-opus-5-5",
                        "display_name": "Claude Opus 5.5",
                        "created_at": "2026-11-01T00:00:00Z",
                    }
                ],
                "has_more": False,
                "first_id": "claude-opus-5-5",
                "last_id": "claude-opus-5-5",
            },
        ),
        (
            "openai",
            "/v1/models",
            "authorization",
            {
                "object": "list",
                "data": [
                    {"id": "gpt-5.6-sol", "object": "model", "created": 1, "owned_by": "openai"}
                ],
            },
        ),
        (
            "google",
            "/v1beta/models",
            "x-goog-api-key",
            {
                "models": [
                    {
                        "name": "models/gemini-4-argon",
                        "supportedGenerationMethods": ["generateContent", "countTokens"],
                    },
                    {
                        "name": "models/gemini-embedding-2",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            },
        ),
    ],
)
async def test_a_key_is_checked_with_the_documented_model_list(
    monkeypatch, engine, path, key_header, body
):
    def respond(module, request):
        return module.Response(200, json=body)

    seen = _mock_provider(monkeypatch, engine, respond)
    status = await api_runners.connect(engine, KEY, verify=True)
    assert status.models == [MODELS[engine]]
    (request,) = seen
    assert request.method == "GET" and request.url.path == path
    # Each SDK sends the key in a header, never in the URL.
    assert KEY in request.headers.get(key_header, request.headers.get("authorization", ""))
    assert KEY not in str(request.url)
    if engine == "anthropic":
        assert request.headers["anthropic-version"]


def _anthropic_error(kind: str) -> dict[str, Any]:
    return {"type": "error", "error": {"type": kind, "message": f"synthetic {KEY}"}}


def _openai_error(code: str | None, kind: str) -> dict[str, Any]:
    return {"error": {"message": f"synthetic {KEY}", "type": kind, "param": None, "code": code}}


def _google_error(
    code: int, status: str, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": f"synthetic {KEY}",
            "status": status,
            "details": details or [],
        }
    }


_API_KEY_INVALID = [
    {
        "@type": "type.googleapis.com/google.rpc.ErrorInfo",
        "reason": "API_KEY_INVALID",
        "domain": "googleapis.com",
    }
]
_DAILY_QUOTA = [
    {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
    }
]

KEY_ERRORS = [
    ("anthropic", 401, _anthropic_error("authentication_error"), "invalid"),
    ("anthropic", 402, _anthropic_error("billing_error"), "quota"),
    ("anthropic", 403, _anthropic_error("permission_error"), "forbidden"),
    ("anthropic", 429, _anthropic_error("rate_limit_error"), "rate_limited"),
    ("anthropic", 529, _anthropic_error("overloaded_error"), "unavailable"),
    ("openai", 401, _openai_error("invalid_api_key", "invalid_request_error"), "invalid"),
    (
        "openai",
        403,
        _openai_error("unsupported_country_region_territory", "request_forbidden"),
        "forbidden",
    ),
    ("openai", 429, _openai_error("rate_limit_exceeded", "requests"), "rate_limited"),
    ("openai", 429, _openai_error("insufficient_quota", "insufficient_quota"), "quota"),
    ("openai", 503, _openai_error("server_is_overloaded", "server_error"), "unavailable"),
    ("google", 400, _google_error(400, "INVALID_ARGUMENT", _API_KEY_INVALID), "invalid"),
    ("google", 400, _google_error(400, "FAILED_PRECONDITION"), "precondition"),
    ("google", 403, _google_error(403, "PERMISSION_DENIED"), "forbidden"),
    ("google", 429, _google_error(429, "RESOURCE_EXHAUSTED"), "rate_limited"),
    ("google", 429, _google_error(429, "RESOURCE_EXHAUSTED", _DAILY_QUOTA), "quota"),
]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "status", "body", "reason"),
    [pytest.param(*case, id=f"{case[0]}-{case[1]}-{case[3]}") for case in KEY_ERRORS],
)
async def test_documented_key_errors_map_to_a_reason_without_repeating_the_provider(
    monkeypatch, engine, status, body, reason
):
    _mock_provider(monkeypatch, engine, _error(status, body))
    with pytest.raises(api_runners.ApiKeyRejected) as raised:
        await api_runners.connect(engine, KEY, verify=True)
    assert raised.value.details["reason"] == reason
    assert KEY not in raised.value.message and "synthetic" not in raised.value.message
    assert not api_runners.connected(engine)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "status", "body", "words", "rejected"),
    [
        ("anthropic", 401, _anthropic_error("authentication_error"), "거부", True),
        ("anthropic", 403, _anthropic_error("permission_error"), "권한", False),
        ("anthropic", 402, _anthropic_error("billing_error"), "결제", False),
        ("anthropic", 529, _anthropic_error("overloaded_error"), "혼잡", False),
        ("openai", 429, _openai_error("insufficient_quota", "insufficient_quota"), "결제", False),
        ("openai", 429, _openai_error("rate_limit_exceeded", "requests"), "요청 한도", False),
        ("google", 400, _google_error(400, "INVALID_ARGUMENT", _API_KEY_INVALID), "거부", True),
        ("google", 429, _google_error(429, "RESOURCE_EXHAUSTED"), "요청 한도", False),
    ],
)
async def test_documented_run_errors_end_the_turn_with_a_fixed_message(
    monkeypatch, engine, status, body, words, rejected
):
    _mock_provider(monkeypatch, engine, _error(status, body))
    with pytest.raises(ExternalServiceError) as raised:
        await _turn(engine)
    assert words in raised.value.message
    assert KEY not in raised.value.message and "synthetic" not in raised.value.message
    # A refused key shows the runner as not ready until a new key is connected.
    assert api_runners.connected(engine) is not rejected


@pytest.mark.anyio
async def test_a_turn_saves_and_shows_its_usage_and_totals_without_text_or_key(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "usage.sqlite3"
    database = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(database_path)))
    sessions = async_sessionmaker(database, expire_on_commit=False)

    async def db_session():
        async with sessions.begin() as db:
            yield db

    responses = iter(
        [
            _anthropic_sse(
                {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 100}, 42
            ),
            _anthropic_sse({"input_tokens": 8, "output_tokens": 1}, 2),
        ]
    )

    def respond(module, request):
        return module.Response(
            200, headers={"content-type": "text/event-stream"}, content=next(responses)
        )

    _mock_provider(monkeypatch, "anthropic", respond)
    await api_runners.connect("anthropic", KEY, verify=False)
    monkeypatch.setattr(runtime, "check_cli", AsyncMock(return_value="anthropic"))
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    monkeypatch.setitem(app.dependency_overrides, get_db_session, db_session)
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            owner, visitor = User(email="owner@example.test"), User(email="visitor@example.test")
            db.add_all([owner, visitor])
            await db.flush()
            room = await conversation_repo.create_conversation(db, user_id=owner.id)
            other = await conversation_repo.create_conversation(db, user_id=owner.id)

        def headers(user):
            return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}

        turn = {
            "engine": "anthropic",
            "model": MODELS["anthropic"],
            "allow_external": True,
            "protected": False,
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            for target, text in ((room, "담당자 김가람 확인"), (other, "두 번째 질문")):
                response = await http.post(
                    f"/api/v1/runtime/rooms/{target.id}/cli-chat",
                    json={**turn, "text": text},
                    headers=headers(owner),
                )
                events = [json.loads(line) for line in response.text.splitlines()]
                assert events[-1]["type"] == "done", events
            done = events[-1]
            assert done["usage"] == {
                "engine": "anthropic",
                "model": MODELS["anthropic"],
                "input_tokens": 8,
                "output_tokens": 2,
                "total_tokens": 10,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
            }

            history = await http.get(
                f"/api/v1/runtime/rooms/{room.id}/cli-chat", headers=headers(owner)
            )
            user_message, reply = history.json()["messages"]
            assert "usage" not in user_message
            assert reply["usage"]["input_tokens"] == 112
            assert reply["usage"]["cache_read_tokens"] == 100
            assert reply["usage"]["total_tokens"] == 154

            totals = await http.get("/api/v1/runtime/token-usage", headers=headers(owner))
            assert totals.json() == {
                "items": [
                    {
                        "engine": "anthropic",
                        "turns": 2,
                        "input_tokens": 120,
                        "output_tokens": 44,
                        "total_tokens": 164,
                        "cache_read_tokens": 100,
                        "cache_write_tokens": 0,
                    }
                ],
                "total": 1,
            }
            in_room = await http.get(
                f"/api/v1/runtime/rooms/{other.id}/token-usage", headers=headers(owner)
            )
            assert in_room.json()["items"][0]["total_tokens"] == 10
            assert (
                await http.get(
                    f"/api/v1/runtime/rooms/{room.id}/token-usage", headers=headers(visitor)
                )
            ).status_code == 404
            nothing = await http.get("/api/v1/runtime/token-usage", headers=headers(visitor))
            assert nothing.json() == {"items": [], "total": 0}

        async with sessions() as db:
            rows = list(await db.scalars(select(ApiTurnUsage)))
            assert {row.model for row in rows} == {MODELS["anthropic"]}
            # Deleting a room takes its counts with it.
            await db.delete(await db.get(Conversation, other.id))
            await db.commit()
            left = await token_usage_totals(db, user_id=owner.id)
            assert [item["turns"] for item in left] == [1]
        await database.dispose()
        stored = database_path.read_bytes()
        assert KEY.encode() not in stored
    finally:
        await database.dispose()


@pytest.mark.anyio
async def test_a_turn_without_reported_usage_saves_no_usage_row(tmp_path, monkeypatch):
    database = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(tmp_path / "db")))
    sessions = async_sessionmaker(database, expire_on_commit=False)
    _mock_provider(monkeypatch, "openai", _stream(_openai_sse(None)))
    await api_runners.connect("openai", KEY, verify=False)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    room = uuid4()
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Conversation(id=room, title="합성 방"))
        request = cli.CliRequest(
            engine="openai",
            model=MODELS["openai"],
            text="질문",
            allow_external=True,
            protected=False,
        )
        events = [
            json.loads(line) async for line in cli.stream_cli(room, request, "openai", {}, {}, [])
        ]
        assert events[-1] == {"type": "done", "text": ""}
        async with sessions() as db:
            assert list(await db.scalars(select(ApiTurnUsage))) == []
            history = await cli.cli_history(db, room)
        assert all("usage" not in message for message in history["messages"])
    finally:
        await database.dispose()


@pytest.mark.anyio
async def test_a_cli_runner_cannot_report_api_usage(monkeypatch, tmp_path):
    """Only the runner of the request can hand over usage; a CLI never yields it."""
    database = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(tmp_path / "db")))
    sessions = async_sessionmaker(database, expire_on_commit=False)

    async def fake_cli(binary, cwd, text, effort, **kwargs):
        yield "답"
        yield api_runners.TurnUsage(engine="anthropic", model="x", input_tokens=1, output_tokens=1)

    monkeypatch.setattr(cli, "_runner", lambda engine: fake_cli)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    room = uuid4()
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Conversation(id=room, title="합성 방"))
        request = cli.CliRequest(engine="codex", text="질문", allow_external=True, protected=False)
        events = [
            json.loads(line) async for line in cli.stream_cli(room, request, "codex", {}, {}, [])
        ]
        assert events[-1]["type"] == "error"
        async with sessions() as db:
            assert list(await db.scalars(select(ApiTurnUsage))) == []
    finally:
        await database.dispose()
