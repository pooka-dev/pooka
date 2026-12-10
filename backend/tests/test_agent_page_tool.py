"""A live Claude run reads a page only after the user approves it, and gets masked text back."""

import asyncio
import json
import re
import sys
import tempfile
from contextlib import aclosing
from pathlib import Path
from textwrap import dedent
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.exceptions import BadRequestError
from app.db.base import Base
from app.db.models import Conversation
from app.db.session import create_sqlite_engine
from app.services import web_reading
from app.services.monitoring.browser import Capture
from app.services.protected_runtime import agent_pages, cli, live_input
from app.services.protected_runtime.live_input import PageDecision, find_input
from pipeline.runtime import PAGE_REQUEST_LIMIT, ClaudeContinuation, LocalCliError

NAME = "김해온"


def synthetic_claude(tmp_path: Path, urls: list[str]) -> tuple[Path, Path]:
    """A stand-in CLI that asks to read each URL in turn and reports what the tool returned."""
    binary, wire = tmp_path / "synthetic-claude", tmp_path / "wire"
    model = cli.CLI_MODELS["claude"]
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, sys
            from pathlib import Path

            def emit(kind, **data):
                print(json.dumps({{"type": kind, "session_id": "page-run", **data}}), flush=True)

            def take():
                data = json.loads(sys.stdin.readline())
                with Path({str(wire)!r}).open("a") as output:
                    output.write(json.dumps(data, ensure_ascii=False) + "\\n")
                return data

            def mcp(number, method, **params):
                emit("control_request", request_id=f"mcp-{{number}}", request={{
                    "subtype": "mcp_message", "server_name": "pooka",
                    "message": {{"jsonrpc": "2.0", "id": number, "method": method, "params": params}}}})
                return take()["response"]["response"]["mcp_response"]

            init = take()
            emit("control_response", response={{"subtype": "success", "request_id": init["request_id"]}})
            take()  # the user's message
            emit("system", subtype="init", model={model!r}, tools=["AskUserQuestion", "mcp__pooka__read_web_page"])
            assert mcp(0, "initialize", protocolVersion="2025-06-18")["result"]["serverInfo"]["name"] == "pooka"
            tools = mcp(1, "tools/list")["result"]["tools"]
            assert [tool["name"] for tool in tools] == ["read_web_page"]
            outcomes = []
            for index, url in enumerate({urls!r}):
                emit("control_request", request_id=f"ask-{{index}}", request={{
                    "subtype": "can_use_tool", "tool_name": "mcp__pooka__read_web_page",
                    "input": {{"url": url}}}})
                decision = take()["response"]["response"]
                if decision["behavior"] != "allow":
                    outcomes.append("denied: " + decision["message"])
                    continue
                result = mcp(10 + index, "tools/call", name="read_web_page", arguments=decision["updatedInput"])
                outcomes.append(("error: " if result["result"]["isError"] else "read: ")
                                + result["result"]["content"][0]["text"])
            emit("assistant", message={{"model": {model!r}}})
            emit("result", subtype="success", result=" | ".join(outcomes))
            """
        )
    )
    binary.chmod(0o700)
    return binary, wire


@pytest.fixture
async def chat_db(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    db = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(tmp_path / "db")))
    sessions = async_sessionmaker(db, expire_on_commit=False)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(agent_pages, "get_db_context", sessions.begin)
    async with db.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    room = uuid4()
    async with sessions.begin() as session:
        session.add(Conversation(id=room, title="합성 방"))
    yield room
    await db.dispose()


@pytest.fixture
def browser(monkeypatch):
    capture = AsyncMock(
        return_value=Capture(
            "COLLECTED",
            f"행사 참가자 {NAME} 확정 " + "x" * 13_000,
            final_url="https://example.com/events",
        )
    )
    monkeypatch.setattr(web_reading, "capture_page", capture)
    monkeypatch.setattr(web_reading, "resolves_publicly", AsyncMock(return_value=True))
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))
    monkeypatch.setattr(cli, "ner_spans", lambda text: [])
    monkeypatch.setattr(
        live_input,
        "ner_spans",
        lambda text: (
            [(text.index(NAME), text.index(NAME) + len(NAME), "PER")] if NAME in text else []
        ),
    )
    return capture


async def run_chat(binary: Path, room: UUID, decide):
    owner = uuid4()
    request = cli.CliRequest(
        engine="claude",
        text="ego browser로 행사 확인해줘",
        live_input=True,
        allow_external=True,
        protected=False,
    )
    seen = []
    async with aclosing(
        cli.stream_cli(room, request, str(binary), {}, {}, [], owner=owner)
    ) as events:
        run = None
        async for line in events:
            item = json.loads(line)
            seen.append(item)
            if item["type"] == "start":
                run = UUID(item["run"])
            if item["type"] == "page_request":
                await decide(find_input(owner, room, run), item["request"])
    return seen


@pytest.mark.anyio
async def test_an_approved_read_returns_masked_capped_text(tmp_path, chat_db, browser) -> None:
    binary, wire = synthetic_claude(tmp_path, ["https://example.com/events"])

    async def allow(live, request):
        assert request["url"] == "https://example.com/events"
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    events = await run_chat(binary, chat_db, allow)

    assert events[-1]["type"] == "done"
    pages = [item["page"] for item in events if item["type"] == "page_read"]
    assert [page["status"] for page in pages] == ["reading", "read"]
    assert pages[-1]["truncated"] is True and NAME not in pages[-1]["preview"]
    sent = wire.read_text()
    assert NAME not in sent
    reply = json.loads(sent.splitlines()[-1])["response"]["response"]["mcp_response"]
    tool_text = reply["result"]["content"][0]["text"]
    assert re.search(r"\[[A-Z]+\d*#[0-9a-f]+\]", tool_text)
    assert "first 12,000 characters" in tool_text and len(tool_text) < 12_300
    assert browser.await_args.kwargs["chat"] is True


@pytest.mark.anyio
async def test_a_denied_or_unanswered_read_never_opens_the_browser(
    tmp_path, chat_db, browser, monkeypatch
) -> None:
    monkeypatch.setattr(agent_pages, "PAGE_APPROVAL_SECONDS", 0.2)
    monkeypatch.setattr(cli, "PAGE_APPROVAL_SECONDS", 0.2)
    binary, _ = synthetic_claude(tmp_path, ["https://example.com/a", "https://example.com/b"])
    asked = []

    async def deny_first(live, request):
        asked.append(request["url"])
        if len(asked) == 1:
            await live.decide_page(PageDecision(request=request["id"], allow=False))

    events = await run_chat(binary, chat_db, deny_first)

    answer = "".join(item.get("text", "") for item in events if item["type"] == "text")
    assert answer.count("denied:") == 2
    assert "시간 안에 응답하지 않아" in answer
    requests = [item["request"]["id"] for item in events if item["type"] == "page_request"]
    closed = [item["id"] for item in events if item["type"] == "page_request_closed"]
    assert closed == requests[1:]
    browser.assert_not_awaited()


@pytest.mark.anyio
async def test_unsafe_addresses_are_refused_without_asking(tmp_path, chat_db, browser) -> None:
    binary, _ = synthetic_claude(
        tmp_path, ["https://example.com/?q=[PER1#4f2a]", "http://127.0.0.1:8000/api/v1/health"]
    )

    async def never(live, request):
        raise AssertionError("the user should not be asked")

    events = await run_chat(binary, chat_db, never)

    refused = [item["page"] for item in events if item["type"] == "page_read"]
    assert [page["status"] for page in refused] == ["refused", "refused"]
    assert "가명처리된 값" in refused[0]["message"]
    browser.assert_not_awaited()


class _Pipe:
    def __init__(self) -> None:
        self.frames: list[dict] = []

    def write(self, data: bytes) -> None:
        self.frames.append(json.loads(data))

    async def drain(self) -> None:
        return None


class _Process:
    def __init__(self) -> None:
        self.stdin = _Pipe()


def ask(number: int, url: str = "https://example.com/") -> dict:
    return {
        "request_id": f"ask-{number}",
        "request": {"subtype": "can_use_tool", "input": {"url": url}},
    }


@pytest.mark.anyio
async def test_one_read_at_a_time_and_a_per_run_limit_counting_refusals() -> None:
    channel = ClaudeContinuation(page_tool=True)
    process = _Process()
    channel.attach(process)  # type: ignore[arg-type]

    first = channel.ask_page(ask(0))
    assert not isinstance(first, str)
    assert "한 번에 한 페이지만" in str(channel.ask_page(ask(1)))
    await channel.decide(first, False)
    for number in range(2, PAGE_REQUEST_LIMIT + 1):
        request = channel.ask_page(ask(number))
        assert not isinstance(request, str)
        await channel.decide(request, False)
    assert "한도" in str(channel.ask_page(ask(99)))
    with pytest.raises(LocalCliError):
        await channel.decide(first, True)


@pytest.mark.anyio
async def test_a_tool_call_without_matching_approval_gets_an_error() -> None:
    channel = ClaudeContinuation(page_tool=True)
    process = _Process()
    channel.attach(process)  # type: ignore[arg-type]
    call = {
        "request_id": "mcp-9",
        "request": {
            "subtype": "mcp_message",
            "server_name": "pooka",
            "message": {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "read_web_page", "arguments": {"url": "https://example.com/"}},
            },
        },
    }
    assert await channel.mcp(call) is None
    reply = process.stdin.frames[-1]["response"]["response"]["mcp_response"]
    assert reply["result"]["isError"] is True

    approved = channel.ask_page(ask(0, "https://example.com/a"))
    assert not isinstance(approved, str)
    await channel.decide(approved, True)
    assert await channel.mcp(call) is None  # a different address than the one approved
    assert process.stdin.frames[-1]["response"]["response"]["mcp_response"]["result"]["isError"]


@pytest.mark.anyio
async def test_a_page_decision_must_match_the_open_request(tmp_path, chat_db, browser) -> None:
    binary, _ = synthetic_claude(tmp_path, ["https://example.com/events"])

    async def wrong_then_right(live, request):
        with pytest.raises(BadRequestError):
            await live.decide_page(PageDecision(request="other", allow=True))
        await live.decide_page(PageDecision(request=request["id"], allow=True))
        with pytest.raises(BadRequestError):
            await live.decide_page(PageDecision(request=request["id"], allow=True))

    events = await run_chat(binary, chat_db, wrong_then_right)
    assert events[-1]["type"] == "done"
    await asyncio.sleep(0)


@pytest.mark.anyio
async def test_half_an_emoji_or_a_www_move_still_returns_the_page(
    tmp_path, chat_db, browser
) -> None:
    browser.return_value = Capture(
        "COLLECTED", f"참가자 {NAME} \ud83d 확정", final_url="https://www.example.com/events"
    )
    binary, wire = synthetic_claude(tmp_path, ["https://example.com/events"])

    async def allow(live, request):
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    events = await run_chat(binary, chat_db, allow)

    assert events[-1]["type"] == "done"
    assert [item["page"]["status"] for item in events if item["type"] == "page_read"][-1] == "read"
    assert "\ufffd" in wire.read_text() or "\\ufffd" in wire.read_text()


@pytest.mark.anyio
async def test_an_address_holding_an_issued_token_is_refused(
    tmp_path, chat_db, browser, monkeypatch
) -> None:
    monkeypatch.setattr(
        cli, "ner_spans", lambda text: [(0, 3, "PER")] if text.startswith(NAME) else []
    )
    binary, _ = synthetic_claude(tmp_path, ["https://example.com/?q=%5BPER1%23ab%5D"])
    owner, room = uuid4(), chat_db
    request = cli.CliRequest(
        engine="claude", text=f"{NAME} 확인", live_input=True, allow_external=True, protected=False
    )
    async with aclosing(
        cli.stream_cli(room, request, str(binary), {}, {}, [], owner=owner)
    ) as events:
        items = [json.loads(line) async for line in events]
    assert [item["page"]["status"] for item in items if item["type"] == "page_read"] == ["refused"]
    assert agent_pages.address_problem("https://example.com/docs/A1#ab12") is None
    assert agent_pages.address_problem("https://x.test/P7#ab", lambda text: "P7#ab" in text)


def test_a_withdrawn_or_unused_approval_frees_the_slot() -> None:
    channel = ClaudeContinuation(page_tool=True)
    channel.attach(_Process())  # type: ignore[arg-type]

    async def scenario():
        first = channel.ask_page(ask(0))
        await channel.decide(first, True)
        assert channel.page_busy
        assert channel.cancel_page("ask-0") is None and not channel.page_busy
        second = channel.ask_page(ask(1))
        await channel.decide(second, True)
        channel.finished_turn()
        assert not channel.page_busy

    asyncio.run(scenario())
