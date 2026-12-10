"""A runner's browser actions run only as approved, with real values the user saw on the card."""

import json
import shutil
import subprocess
import sys
from contextlib import aclosing
from pathlib import Path
from textwrap import dedent
from uuid import UUID, uuid4

import pytest

from app.services.monitoring import browser as browser_module
from app.services.monitoring.browser import Capture
from app.services.protected_runtime import agent_pages, cli
from app.services.protected_runtime.live_input import PageDecision, find_input
from pipeline.runtime import PAGE_ACTION_LIMIT, ClaudeContinuation, page_actions
from tests import test_agent_page_tool as claude_pages
from tests import test_codex_page_tool as codex_pages

chat_db = claude_pages.chat_db
browser = claude_pages.browser
NAME = claude_pages.NAME
SEARCH = [
    {"type": "type", "selector": "#q", "text": "{token} 일정"},
    {"type": "press", "key": "Enter"},
]


def acting_claude(tmp_path: Path, calls: list[tuple[str, list[dict]]]) -> tuple[Path, Path]:
    """A stand-in CLI that asks for each page with actions; `{token}` becomes the prompt's token."""
    binary, wire = tmp_path / "acting-claude", tmp_path / "wire"
    model = cli.CLI_MODELS["claude"]
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, re, sys
            from pathlib import Path

            def emit(kind, **data):
                print(json.dumps({{"type": kind, "session_id": "act-run", **data}}), flush=True)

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
            prompt = take()["message"]["content"][0]["text"]
            found = re.search(r"\\[[A-Z]+[0-9]+#[0-9a-f]+\\]", prompt)
            token = found[0] if found else "none"
            emit("system", subtype="init", model={model!r}, tools=["AskUserQuestion", "mcp__pooka__read_web_page"])
            mcp(0, "initialize", protocolVersion="2025-06-18")
            schema = mcp(1, "tools/list")["result"]["tools"][0]["inputSchema"]
            assert "actions" in schema["properties"]
            outcomes = []
            for index, (url, actions) in enumerate({calls!r}):
                steps = json.loads(json.dumps(actions).replace("{{token}}", token))
                emit("control_request", request_id=f"ask-{{index}}", request={{
                    "subtype": "can_use_tool", "tool_name": "mcp__pooka__read_web_page",
                    "input": {{"url": url, "actions": steps}}}})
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
def named(monkeypatch):
    def spans(text: str) -> list[tuple[int, int, str]]:
        return [(text.index(NAME), text.index(NAME) + len(NAME), "PER")] if NAME in text else []

    monkeypatch.setattr(cli, "ner_spans", spans)


async def run_chat(binary: Path, room: UUID, decide) -> list[dict]:
    owner = uuid4()
    request = cli.CliRequest(
        engine="claude",
        text=f"{NAME} 일정을 사이트에서 검색해줘",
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


def answer(seen: list[dict]) -> str:
    return "".join(item.get("text", "") for item in seen if item["type"] == "text")


@pytest.mark.anyio
async def test_the_card_shows_real_typed_values_and_the_browser_gets_them_after_approval(
    tmp_path, chat_db, browser, named
) -> None:
    browser.return_value = Capture(
        "COLLECTED",
        f"{NAME} 일정 결과",
        final_url="https://example.com/search?q=x",
        actions={"done": 2},
    )
    binary, wire = acting_claude(tmp_path, [("https://example.com/", SEARCH)])
    cards = []

    async def allow(live, request):
        cards.append(request["actions"])
        browser.assert_not_awaited()
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    seen = await run_chat(binary, chat_db, allow)

    assert cards == [
        [
            {"type": "type", "selector": "#q", "text": f"{NAME} 일정"},
            {"type": "press", "key": "Enter"},
        ]
    ]
    assert browser.await_args.kwargs["actions"] == cards[0]
    assert browser.await_args.kwargs["site"] == {
        "host": "example.com",
        "subdomains": True,
        "secure": True,
    }
    assert "read: Text of https://example.com/ after 2 of 2 requested actions" in answer(seen)
    assert NAME not in wire.read_text()
    read = [item["page"] for item in seen if item["type"] == "page_read"][-1]
    assert read["status"] == "read" and read["actions"] == {"done": 2, "total": 2}


@pytest.mark.anyio
async def test_a_denied_action_call_never_types_the_real_value(
    tmp_path, chat_db, browser, named
) -> None:
    binary, wire = acting_claude(tmp_path, [("https://example.com/", SEARCH)])

    async def deny(live, request):
        assert request["actions"][0]["text"] == f"{NAME} 일정"
        await live.decide_page(PageDecision(request=request["id"], allow=False))

    seen = await run_chat(binary, chat_db, deny)

    browser.assert_not_awaited()
    assert "denied:" in answer(seen)
    assert NAME not in wire.read_text()


@pytest.mark.anyio
async def test_unsafe_or_malformed_actions_are_refused_without_asking(
    tmp_path, chat_db, browser, named
) -> None:
    calls = [
        ("https://example.com/", [{"type": "click", "selector": "a[title='{token}']"}]),
        ("https://example.com/", [{"type": "type", "selector": "#q", "text": "[PER9#ffff]"}]),
        ("https://example.com/", [{"type": "eval", "script": "alert(1)"}]),
        ("https://example.com/", [{"type": "wait", "ms": 5_000}] * 3),
        ("https://example.com/", [{"type": "press", "key": "Meta+Q"}]),
    ]
    binary, _ = acting_claude(tmp_path, calls)

    async def never(live, request):
        raise AssertionError("the user should not be asked")

    seen = await run_chat(binary, chat_db, never)

    browser.assert_not_awaited()
    refused = [item["page"] for item in seen if item["type"] == "page_read"]
    assert [page["status"] for page in refused] == ["refused", "refused"]
    assert "선택자" in refused[0]["message"]
    outcomes = answer(seen).split(" | ")
    assert len(outcomes) == 5 and all(item.startswith("denied: ") for item in outcomes)
    assert "형식" in outcomes[2] and "10초" in outcomes[3] and "형식" in outcomes[4]


@pytest.mark.anyio
async def test_actions_that_end_on_a_local_address_return_no_text(
    tmp_path, chat_db, browser, named
) -> None:
    browser.return_value = Capture(
        "COLLECTED", "router admin", final_url="http://192.168.0.1/admin", actions={"done": 1}
    )
    binary, _ = acting_claude(
        tmp_path, [("https://example.com/", [{"type": "click", "text": "관리자"}])]
    )

    async def allow(live, request):
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    seen = await run_chat(binary, chat_db, allow)

    assert "router admin" not in answer(seen)
    assert [item["page"]["status"] for item in seen if item["type"] == "page_read"][-1] == "error"


@pytest.mark.anyio
async def test_a_stopped_action_is_reported_without_the_typed_value(
    tmp_path, chat_db, browser, named
) -> None:
    browser.return_value = Capture(
        "COLLECTED",
        "검색 페이지",
        final_url="https://example.com/",
        actions={"done": 0, "failed": 0, "reason": "not_done"},
    )
    binary, wire = acting_claude(tmp_path, [("https://example.com/", SEARCH)])

    async def allow(live, request):
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    seen = await run_chat(binary, chat_db, allow)

    assert "after 0 of 2 requested actions; action 1 (type) stopped" in answer(seen)
    assert NAME not in wire.read_text()


@pytest.mark.anyio
async def test_codex_gets_the_same_actions_after_approval(tmp_path, chat_db, browser) -> None:
    steps = [{"type": "click", "text": "다음 페이지"}, {"type": "wait", "ms": 500}]
    binary, _ = codex_pages.synthetic_codex(
        tmp_path, [{"arguments": {"url": "https://example.com/list", "actions": steps}}]
    )
    cards = []

    async def allow(live, request):
        cards.append(request["actions"])
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    seen = await codex_pages.run_codex(binary, chat_db, allow)

    assert cards == [steps]
    assert browser.await_args.kwargs["actions"] == steps
    assert seen[-1]["type"] == "done"


def test_actions_are_bounded_and_normalized() -> None:
    assert page_actions(None) == ()
    assert page_actions([{"type": "click", "text": "로그인"}]) == (
        {"type": "click", "text": "로그인"},
    )
    too_many = [{"type": "press", "key": "Tab"}] * (PAGE_ACTION_LIMIT + 1)
    assert isinstance(page_actions(too_many), str)
    for bad in [
        {"type": "click", "selector": "a", "text": "b"},
        {"type": "type", "selector": "#q", "text": "x" * 501},
        {"type": "type", "selector": "#q\x00", "text": "x"},
        {"type": "wait", "ms": True},
        {"type": "wait", "ms": 0},
        {"type": "press", "key": "ControlOrMeta+W"},
        "click",
    ]:
        assert isinstance(page_actions([bad]), str), bad
    assert page_actions([{"type": "type", "selector": "#memo", "text": "줄1\n줄2"}]) != ()


def test_real_actions_restore_text_but_refuse_tokens_in_selectors() -> None:
    values = {"[PER1#ab12]": NAME}

    def restore(text: str) -> str:
        for token, value in values.items():
            text = text.replace(token, value)
        return text

    steps = ({"type": "type", "selector": "#q", "text": "[PER1#ab12]"},)
    assert agent_pages.real_actions(steps, restore, lambda _: False) == [
        {"type": "type", "selector": "#q", "text": NAME}
    ]
    assert steps[0]["text"] == "[PER1#ab12]"
    clicked = ({"type": "click", "selector": "[data-id='PER1#ab12']"},)
    assert isinstance(
        agent_pages.real_actions(clicked, restore, lambda text: "PER1#ab12" in text), str
    )


@pytest.mark.anyio
async def test_a_tool_call_must_carry_the_approved_actions() -> None:
    channel = ClaudeContinuation(page_tool=True)
    process = claude_pages._Process()
    channel.attach(process)  # type: ignore[arg-type]
    asked = channel.ask_page(
        {
            "request_id": "ask-0",
            "request": {
                "subtype": "can_use_tool",
                "input": {"url": "https://example.com/", "actions": [{"type": "wait", "ms": 10}]},
            },
        }
    )
    assert not isinstance(asked, str)
    await channel.decide(asked, True)
    allowed = process.stdin.frames[-1]["response"]["response"]
    assert allowed["updatedInput"]["actions"] == [{"type": "wait", "ms": 10}]
    call = {
        "request_id": "mcp-9",
        "request": {
            "subtype": "mcp_message",
            "server_name": "pooka",
            "message": {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {
                    "name": "read_web_page",
                    "arguments": {
                        "url": "https://example.com/",
                        "actions": [{"type": "wait", "ms": 10}, {"type": "press", "key": "Enter"}],
                    },
                },
            },
        },
    }
    assert await channel.mcp(call) is None
    reply = process.stdin.frames[-1]["response"]["response"]["mcp_response"]
    assert reply["result"]["isError"] is True


def test_the_browser_child_reports_only_bounded_action_outcomes() -> None:
    outcome = browser_module._action_outcome
    assert outcome({"done": 2}) == {"done": 2}
    assert outcome({"done": 1, "failed": 1, "reason": "moved"}) == {
        "done": 1,
        "failed": 1,
        "reason": "moved",
    }
    assert outcome({"done": 1, "failed": 1, "reason": "secret value"}) == {"done": 1}
    assert outcome({"done": "2"}) is None and outcome(None) is None


@pytest.mark.parametrize(
    "selector",
    [
        "div >> internal:control=enter-frame >> #q",
        "xpath=//input",
        "internal:role=button",
        "//input",
        "@21",
        "text=로그인",
        "a:has-text('로그인')",
    ],
)
def test_selectors_outside_the_css_engine_are_refused(selector: str) -> None:
    assert isinstance(page_actions([{"type": "click", "selector": selector}]), str)
    assert isinstance(page_actions([{"type": "type", "selector": selector, "text": "x"}]), str)


def test_plain_css_selectors_and_exact_text_are_accepted() -> None:
    for selector in ["input[name=q]", "#search > button.primary", "li:nth-child(2) a"]:
        assert not isinstance(page_actions([{"type": "click", "selector": selector}]), str)
    for text in ['저장 "초안"', "a >> b", "back\\slash"]:
        assert isinstance(page_actions([{"type": "click", "text": text}]), str)


@pytest.mark.parametrize(
    "mark", ["\u202e", "\u2066", "\u200b", "\u200f", "\ufeff", "\u00ad", "\u3164", "\u2800"]
)
def test_invisible_characters_are_refused(mark: str) -> None:
    assert isinstance(page_actions([{"type": "type", "selector": "#q", "text": f"a{mark}b"}]), str)
    assert isinstance(page_actions([{"type": "click", "text": f"저장{mark}"}]), str)
    assert isinstance(page_actions([{"type": "click", "selector": f"#q{mark}"}]), str)


def test_a_restored_value_with_invisible_characters_is_refused() -> None:
    steps = ({"type": "type", "selector": "#q", "text": "[PER1#ab12]"},)
    restored = agent_pages.real_actions(steps, lambda _: "김‮해온", lambda _: False)
    assert isinstance(restored, str)


async def _signed_in_read(tmp_path, chat_db, browser, first: Capture) -> tuple[list[dict], str]:
    from app.services.protected_runtime.live_input import PageLogin

    browser.side_effect = [
        first,
        Capture("COLLECTED", "검색 결과", final_url="https://example.com/search"),
    ]
    steps = [{"type": "click", "text": "검색"}, {"type": "press", "key": "Enter"}]
    binary, _ = codex_pages.synthetic_codex(
        tmp_path, [{"arguments": {"url": "https://example.com/", "actions": steps}}]
    )

    async def allow(live, request):
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    async def signed_in(live, page):
        live.resolve_login(PageLogin(request=page["id"], retry=True))

    seen = await codex_pages.run_codex(binary, chat_db, allow, login=signed_in)
    return [call.kwargs.get("actions") for call in browser.await_args_list], codex_pages.answer(
        seen
    )


@pytest.mark.anyio
async def test_actions_that_ran_before_a_sign_in_are_not_repeated(
    tmp_path, chat_db, browser
) -> None:
    first = Capture("WAITING_AUTH", space=3, actions={"done": 1, "failed": 1, "reason": "not_done"})

    sent, text = await _signed_in_read(tmp_path, chat_db, browser, first)

    assert sent[0] is not None and sent[1] is None
    assert "1 of 2 requested actions were done before the sign-in and were not repeated" in text


@pytest.mark.anyio
async def test_unreported_actions_before_a_sign_in_are_not_repeated(
    tmp_path, chat_db, browser
) -> None:
    sent, text = await _signed_in_read(tmp_path, chat_db, browser, Capture("WAITING_AUTH", space=3))

    assert sent[1] is None and "some of the 2 requested actions" in text


@pytest.mark.anyio
async def test_actions_that_never_started_run_after_the_sign_in(tmp_path, chat_db, browser) -> None:
    first = Capture("WAITING_AUTH", space=3, actions={"done": 0, "failed": 0, "reason": "moved"})

    sent, _ = await _signed_in_read(tmp_path, chat_db, browser, first)

    assert sent[1] == sent[0] and len(sent[0]) == 2


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_run_actions_in_the_browser_scripts() -> None:
    script = Path(__file__).parent / "js" / "run-actions.test.mjs"
    done = subprocess.run(
        ["node", "--test", str(script)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stdout + done.stderr
