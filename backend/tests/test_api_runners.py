import json
import logging
import re
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from httpx import AsyncClient
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.db.base import Base
from app.db.models import Conversation
from app.db.session import create_sqlite_engine
from app.services.protected_runtime import api_runners, cli, doctor
from pipeline.runtime import cli_environment

KEY = "sk-ant-api03-SyntheticTestKey-0000-a1F3"


@pytest.fixture(autouse=True)
def _no_keys():
    api_runners._connections.clear()
    yield
    api_runners._connections.clear()


class _Rejected(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code} for key {KEY}")
        self.status_code = status_code


def _listing(monkeypatch, result):
    async def list_models(engine, key):
        assert key == KEY
        if isinstance(result, Exception):
            raise result
        return [(model_id, None) for model_id in result]

    monkeypatch.setattr(api_runners, "_list_models", list_models)


@pytest.mark.anyio
async def test_a_checked_key_is_kept_and_shown_only_by_its_last_four_characters(monkeypatch):
    _listing(monkeypatch, ["claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5", "other"])
    status = await api_runners.connect("anthropic", KEY, verify=True)
    assert status.hint == "a1F3"
    assert KEY not in status.model_dump_json()
    # Without release dates the release's candidate leads; other families are left out.
    assert status.models == ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    assert api_runners.disconnect("anthropic").connected is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "reason"), [(401, "invalid"), (403, "forbidden"), (429, "rate_limited")]
)
async def test_a_refused_key_is_not_kept_and_the_reason_does_not_repeat_it(
    monkeypatch, caplog, status_code, reason
):
    _listing(monkeypatch, _Rejected(status_code))
    caplog.set_level(logging.DEBUG)
    with pytest.raises(api_runners.ApiKeyRejected) as raised:
        await api_runners.connect("anthropic", KEY, verify=True)
    assert raised.value.details["reason"] == reason
    assert KEY not in raised.value.message and raised.value.__cause__ is None
    assert not api_runners.connected("anthropic")
    assert KEY not in caplog.text


@pytest.mark.anyio
async def test_a_key_that_is_not_a_key_is_refused_before_any_request(monkeypatch):
    _listing(monkeypatch, AssertionError("must not be called"))
    with pytest.raises(api_runners.ApiKeyRejected):
        await api_runners.connect("openai", "short", verify=True)
    with pytest.raises(api_runners.ApiKeyRejected):
        await api_runners.connect("openai", "sk-has a space-0000000000000", verify=True)


@pytest.mark.anyio
async def test_a_saved_key_loads_at_start_without_a_request_and_lists_models_later(monkeypatch):
    _listing(monkeypatch, ["gemini-4-argon", "gemini-embedding-2", "gemini-3.8-flash"])
    status = await api_runners.connect("google", KEY, verify=False)
    assert status.connected and status.models is None
    assert await api_runners.available_models("google") == ["gemini-4-argon", "gemini-3.8-flash"]


@pytest.mark.anyio
async def test_the_key_never_reaches_a_cli_child_environment(monkeypatch):
    _listing(monkeypatch, ["gpt-5.6-sol"])
    await api_runners.connect("openai", KEY, verify=True)
    assert KEY not in json.dumps(cli_environment())


@pytest.mark.anyio
async def test_provider_clients_ignore_endpoint_and_proxy_variables(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "https://elsewhere.example/v1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://elsewhere.example/")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    async with api_runners._client("anthropic", KEY, 5) as anthropic:
        assert str(anthropic.base_url).startswith("https://api.anthropic.com")
        assert anthropic._client._trust_env is False
    async with api_runners._client("openai", KEY, 5) as openai:
        assert str(openai.base_url).startswith("https://api.openai.com/v1")
        assert openai._client._trust_env is False
    async with api_runners._client("google", KEY, 5) as google:
        assert google.vertexai is False
        assert (
            google._api_client._http_options.base_url
            == "https://generativelanguage.googleapis.com/"
        )


@pytest.mark.anyio
async def test_a_saved_key_the_provider_refuses_is_marked_and_not_retried_at_once(monkeypatch):
    calls = []

    async def list_models(engine, key):
        calls.append(engine)
        raise _Rejected(401)

    monkeypatch.setattr(api_runners, "_list_models", list_models)
    await api_runners.connect("anthropic", KEY, verify=False)
    assert await api_runners.available_models("anthropic") == ["claude-opus-5-5"]
    assert await api_runners.available_models("anthropic") == ["claude-opus-5-5"]
    assert calls == ["anthropic"]
    assert not api_runners.connected("anthropic")
    row = await doctor._api("anthropic")
    assert not row.available and "거부" in row.detail and KEY not in row.model_dump_json()


@pytest.mark.anyio
async def test_an_unexpected_failure_ends_the_turn_with_a_fixed_message(monkeypatch):
    async def broken(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        raise RuntimeError(f"internal detail {KEY}")
        yield ""

    _listing(monkeypatch, ["claude-opus-5-5"])
    await api_runners.connect("anthropic", KEY, verify=True)
    monkeypatch.setattr(
        api_runners,
        "_model",
        lambda engine, model_id, client: FunctionModel(stream_function=broken),
    )
    with pytest.raises(ExternalServiceError) as raised:
        async for _ in api_runners.stream_api("anthropic", "", "", "hi", "medium"):
            pass
    assert KEY not in raised.value.message and raised.value.__cause__ is None


def _request(**extra):
    return cli.CliRequest(
        engine="anthropic", text="담당자 김가람 확인", allow_external=True, protected=False, **extra
    )


@pytest.mark.anyio
async def test_api_runner_checks_allow_tools_and_reject_fast_and_live_input(monkeypatch):
    with pytest.raises(ExternalServiceError, match="먼저 연결"):
        await doctor.check_cli(_request())
    _listing(monkeypatch, ["claude-opus-5-5"])
    await api_runners.connect("anthropic", KEY, verify=True)
    assert await doctor.check_cli(_request()) == "anthropic"
    assert await doctor.check_cli(_request(page_tool=True)) == "anthropic"
    for extra in ({"fast": True}, {"live_input": True}):
        with pytest.raises(ExternalServiceError, match="Fast 속도"):
            await doctor.check_cli(_request(**extra))
    for extra in ({"effort": "xhigh"}, {"model": "claude-unknown"}):
        with pytest.raises(ExternalServiceError, match="다시 선택"):
            await doctor.check_cli(_request(**extra))


@pytest.mark.anyio
async def test_api_turn_sends_only_placeholders_and_shows_the_restored_answer(
    tmp_path, monkeypatch
):
    seen: list[str] = []

    async def provider(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        sent = ModelMessagesTypeAdapter.dump_json(messages).decode()
        seen.append(sent)
        token = re.search(r"\[P1#[0-9a-f]+\]", sent)[0]
        yield "담당자는 "
        yield token
        yield "입니다."

    _listing(monkeypatch, ["claude-opus-5-5"])
    await api_runners.connect("anthropic", KEY, verify=True)
    monkeypatch.setattr(
        api_runners, "_model", lambda engine, model_id, key: FunctionModel(stream_function=provider)
    )
    settings_seen = []
    real_agent = api_runners.Agent

    def agent(*args, **kwargs):
        settings_seen.append(kwargs["model_settings"])
        return real_agent(*args, **kwargs)

    monkeypatch.setattr(api_runners, "Agent", agent)
    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "api.sqlite3"))
    )
    sessions = async_sessionmaker(dbengine, expire_on_commit=False)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    room = uuid4()
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Conversation(id=room, title="합성 방"))
        events = [
            json.loads(line)
            async for line in cli.stream_cli(
                room, _request(), "anthropic", {"김가람": "PER"}, {}, []
            )
        ]
        assert events[0]["type"] == "start" and events[0]["engine"] == "anthropic"
        assert events[-1]["type"] == "done"
        shown = "".join(event["text"] for event in events if event["type"] == "text")
        assert shown == "담당자는 김가람입니다."
        assert seen and all("김가람" not in sent and KEY not in sent for sent in seen)
        # No fixed max_tokens: PydanticAI sizes it above each model's thinking budget.
        assert settings_seen == [{"thinking": "medium"}]
        async with sessions() as db:
            assert await cli.recent_cli_turns(db, room) == [
                ("담당자 김가람 확인", "담당자는 김가람입니다.")
            ]
    finally:
        await dbengine.dispose()


@pytest.mark.anyio
async def test_only_the_desktop_main_process_can_hand_over_a_key(client: AsyncClient, monkeypatch):
    _listing(monkeypatch, ["claude-opus-5-5"])
    url = f"{settings.API_V1_STR}/runtime/api-keys/anthropic"
    refused = await client.put(url, json={"key": KEY})
    assert refused.status_code == 401 and not api_runners.connected("anthropic")
    response = await client.put(
        url, json={"key": KEY}, headers={settings.API_KEY_HEADER: settings.API_KEY}
    )
    assert response.status_code == 200
    assert response.json()["hint"] == "a1F3" and KEY not in response.text
    invalid = await client.put(
        url, json={"key": KEY * 20}, headers={settings.API_KEY_HEADER: settings.API_KEY}
    )
    assert invalid.status_code == 422 and KEY not in invalid.text
    removed = await client.delete(url, headers={settings.API_KEY_HEADER: settings.API_KEY})
    assert removed.json()["connected"] is False
