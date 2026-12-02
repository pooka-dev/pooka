"""A Codex run reads a page only after the user approves it, through the same browser profile."""

import json
import sys
from contextlib import aclosing
from pathlib import Path
from textwrap import dedent
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.monitoring.browser import Capture
from app.services.protected_runtime import cli, doctor
from app.services.protected_runtime.live_input import (
    FollowupInput,
    PageDecision,
    PageLogin,
    find_input,
)
from tests import test_agent_page_tool as claude_pages

# The synthetic room and browser are shared with the Claude page tool tests.
chat_db = claude_pages.chat_db
browser = claude_pages.browser
NAME = claude_pages.NAME
MODEL = cli.CLI_MODELS["codex"]


def synthetic_codex(
    tmp_path: Path, calls: list[dict], extra: dict | None = None
) -> tuple[Path, Path]:
    """A stand-in app server that makes each tool call in turn and replies with what came back."""
    binary, wire = tmp_path / "synthetic-codex", tmp_path / "wire"
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, sys
            from pathlib import Path

            def read():
                data = json.loads(sys.stdin.readline())
                with Path({str(wire)!r}).open("a") as output:
                    output.write(json.dumps(data, ensure_ascii=False) + "\\n")
                return data

            def send(event):
                print(json.dumps(event, ensure_ascii=False), flush=True)

            hello = read()
            assert hello["params"]["capabilities"] == {{"experimentalApi": True}}
            send({{"id": hello["id"], "result": {{}}}})
            read()
            auth = read()
            send({{"id": auth["id"], "result": {{"account": {{"type": "chatgpt"}}}}}})
            catalog = read()
            send({{"id": catalog["id"], "result": {{"data": [{{"model": {MODEL!r},
                "supportedReasoningEfforts": [{{"reasoningEffort": "low"}}]}}]}}}})
            start = read()
            tools = start["params"]["dynamicTools"]
            assert [tool["name"] for tool in tools] == ["read_web_page"]
            assert "read_web_page" in start["params"]["developerInstructions"]
            send({{"id": start["id"], "result": {{"thread": {{"id": "t"}}, "model": {MODEL!r},
                "modelProvider": "openai"}}}})
            turn = read()
            send({{"id": turn["id"], "result": {{"turn": {{"id": "u"}}}}}})
            send({{"method": "item/agentMessage/delta",
                  "params": {{"threadId": "t", "turnId": "u", "itemId": "m0", "delta": "확인합니다."}}}})
            extra = {extra!r}
            if extra:
                send(extra)
                read()
            outcomes = []
            for index, call in enumerate({calls!r}):
                params = {{"threadId": "t", "turnId": "u", "callId": f"c{{index}}", "namespace": None,
                          "tool": "read_web_page", **call}}
                send({{"id": 100 + index, "method": "item/tool/call", "params": params}})
                answer = read()
                assert answer["id"] == 100 + index
                result = answer["result"]
                outcomes.append(("read: " if result["success"] else "error: ")
                                + result["contentItems"][0]["text"])
            send({{"method": "item/agentMessage/delta",
                  "params": {{"threadId": "t", "turnId": "u", "itemId": "m1", "delta": " | ".join(outcomes)}}}})
            send({{"method": "turn/completed", "params": {{"threadId": "t",
                  "turn": {{"id": "u", "status": "completed"}}}}}})
            """
        )
    )
    binary.chmod(0o700)
    return binary, wire


async def run_codex(binary: Path, room: UUID, decide, *, owner: UUID | None = None, login=None):
    owner = owner or uuid4()
    request = cli.CliRequest(
        engine="codex",
        model=MODEL,
        effort="low",
        text="ego browser로 행사 확인해줘",
        page_tool=True,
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
            if item["type"] == "page_read" and item["page"].get("waiting") and login:
                await login(find_input(owner, room, run), item["page"])
    return seen


def answer(seen: list[dict]) -> str:
    return "".join(item["text"] for item in seen if item["type"] == "text")


@pytest.mark.anyio
async def test_an_approved_codex_read_returns_masked_text_in_the_chosen_browser(
    tmp_path, chat_db, browser
) -> None:
    binary, wire = synthetic_codex(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])
    owner = uuid4()

    async def allow(live, request):
        assert request["browser"] == "ego-lite" and isinstance(request["browsers"], list)
        await live.decide_page(PageDecision(request=request["id"], allow=True, browser="chrome"))

    seen = await run_codex(binary, chat_db, allow, owner=owner)

    start = next(item for item in seen if item["type"] == "start")
    assert "followup" not in start
    assert answer(seen).startswith("확인합니다.\n\nread: Text of https://example.com/events")
    sent = [json.loads(line) for line in wire.read_text().splitlines()]
    page = next(row["result"]["contentItems"][0]["text"] for row in sent if row.get("id") == 100)
    assert NAME not in page and "참가자 [" in page
    assert "first 12,000 characters" in page
    assert browser.await_args.kwargs["chrome_owner"] == owner
    pages = [item["page"] for item in seen if item["type"] == "page_read"]
    assert [page["status"] for page in pages] == ["reading", "read"]
    assert NAME not in pages[-1]["preview"]


@pytest.mark.anyio
async def test_denied_unanswered_and_unsafe_codex_reads_never_open_the_browser(
    tmp_path, chat_db, browser, monkeypatch
) -> None:
    monkeypatch.setattr(cli, "PAGE_APPROVAL_SECONDS", 0.2)
    calls = [
        {"arguments": {"url": "https://example.com/a"}},
        {"arguments": {"url": "https://example.com/b"}},
        {"arguments": {"url": "http://127.0.0.1/admin"}},
        {"tool": "run_shell", "arguments": {"cmd": "ls"}},
    ]
    binary, _ = synthetic_codex(tmp_path, calls)
    asked = []

    async def deny_first(live, request):
        asked.append(request["url"])
        if len(asked) == 1:
            await live.decide_page(PageDecision(request=request["id"], allow=False))

    seen = await run_codex(binary, chat_db, deny_first)

    browser.assert_not_awaited()
    assert asked == ["https://example.com/a", "https://example.com/b"]
    outcomes = answer(seen).split("\n\n", 1)[1].split(" | ")
    assert outcomes[0] == "error: 사용자가 이 페이지 읽기를 거부했습니다."
    assert "시간 안에" in outcomes[1]
    assert (
        outcomes[2].startswith("error: ") and outcomes[3] == "error: 이 도구는 사용할 수 없습니다."
    )
    assert [item["id"] for item in seen if item["type"] == "page_request_closed"]
    assert seen[-1]["type"] == "done"


@pytest.mark.anyio
async def test_codex_reads_stop_at_the_run_limit(tmp_path, chat_db, browser) -> None:
    calls = [{"arguments": {"url": f"https://example.com/{index}"}} for index in range(6)]
    binary, _ = synthetic_codex(tmp_path, calls)

    async def allow(live, request):
        await live.decide_page(PageDecision(request=request["id"], allow=True))

    seen = await run_codex(binary, chat_db, allow)

    assert browser.await_count == 5
    assert answer(seen).endswith("요청 한도(5회)를 넘었습니다.")


@pytest.mark.anyio
async def test_a_codex_run_takes_no_follow_up_and_fails_on_other_server_requests(
    tmp_path, chat_db, browser
) -> None:
    other = {"id": 7, "method": "item/commandExecution/requestApproval", "params": {}}
    binary, _ = synthetic_codex(tmp_path, [], extra=other)

    async def never(live, request):
        raise AssertionError("no page was requested")

    seen = await run_codex(binary, chat_db, never)
    assert seen[-1]["type"] == "error"

    second = tmp_path / "second"
    second.mkdir()
    binary, _ = synthetic_codex(second, [{"arguments": {"url": "https://example.com/events"}}])

    async def try_follow_up(live, request):
        with pytest.raises(BadRequestError):
            await live.append(FollowupInput(attempt=uuid4(), text="추가"))
        await live.decide_page(PageDecision(request=request["id"], allow=False))

    seen = await run_codex(binary, chat_db, try_follow_up)
    assert seen[-1]["type"] == "done"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "version", "allowed"),
    [("codex", "0.172.0", True), ("codex", "0.171.9", False), ("claude", "2.1.332", False)],
)
async def test_only_a_measured_codex_gets_the_page_tool(
    monkeypatch, engine, version, allowed
) -> None:
    state = doctor.RuntimeInfo(
        id=engine,
        label=engine,
        installed=True,
        auth="configured",
        protocol="ready",
        available=True,
        location="external",
        detail="",
        version=version,
        page_tool=engine == "codex" and version >= "0.172.0",
    )
    monkeypatch.setattr(doctor, "resolve_cli", lambda name: "/usr/bin/true")
    monkeypatch.setattr(doctor, "_cli", AsyncMock(return_value=state))
    request = cli.CliRequest.model_validate(
        {
            "engine": engine,
            "text": "q",
            "page_tool": True,
            "allow_external": True,
            "protected": False,
        }
    )
    if allowed:
        assert await doctor.check_cli(request)
    else:
        with pytest.raises(ExternalServiceError):
            await doctor.check_cli(request)


@pytest.mark.anyio
async def test_the_doctor_turns_on_the_codex_page_tool_from_0_172(monkeypatch) -> None:
    monkeypatch.setattr(doctor, "resolve_cli", lambda command: "/tmp/" + command)
    for version, expected in (("codex-cli 0.172.0", True), ("codex-cli 0.171.3", False)):
        monkeypatch.setattr(
            doctor,
            "_probe",
            AsyncMock(side_effect=[(0, version), (0, "stdio://"), (1, "Not logged in")]),
        )
        assert (await doctor._cli("codex")).page_tool is expected


async def allow(live, request):
    await live.decide_page(PageDecision(request=request["id"], allow=True))


@pytest.mark.anyio
async def test_a_page_that_needs_a_sign_in_waits_for_the_user_and_is_read_again(
    tmp_path, chat_db, browser
) -> None:
    browser.side_effect = [
        Capture("WAITING_AUTH", space=3),
        Capture("COLLECTED", f"회원 {NAME} 전용 공지", final_url="https://example.com/events"),
    ]
    binary, wire = synthetic_codex(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])
    waits = []

    async def signed_in(live, page):
        waits.append(page)
        with pytest.raises(BadRequestError):
            live.resolve_login(PageLogin(request="another", retry=True))
        live.resolve_login(PageLogin(request=page["id"], retry=True))

    seen = await run_codex(binary, chat_db, allow, login=signed_in)

    assert [(page["status"], page["need"], page["seconds"]) for page in waits] == [
        ("login", "login", cli.PAGE_LOGIN_SECONDS)
    ]
    assert browser.await_count == 2
    first, again = browser.await_args_list
    # The read after the sign-in reuses the handed-over tab.
    assert again.args[0] == first.args[0] and again.args[3] == 3 and first.args[3] is None
    statuses = [item["page"]["status"] for item in seen if item["type"] == "page_read"]
    assert statuses == ["reading", "login", "reading", "read"]
    sent = [json.loads(line) for line in wire.read_text().splitlines()]
    page = next(row["result"] for row in sent if row.get("id") == 100)
    assert page["success"] and NAME not in page["contentItems"][0]["text"]


@pytest.mark.anyio
async def test_an_unanswered_sign_in_tells_the_runner_and_the_run_finishes(
    tmp_path, chat_db, browser, monkeypatch
) -> None:
    monkeypatch.setattr(cli, "PAGE_LOGIN_SECONDS", 0.2)
    browser.return_value = Capture("WAITING_AUTH", space=3)
    binary, _ = synthetic_codex(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    seen = await run_codex(binary, chat_db, allow)

    assert browser.await_count == 1
    final = [item["page"] for item in seen if item["type"] == "page_read"][-1]
    assert final["status"] == "login" and "waiting" not in final
    assert "error: 이 페이지는 로그인이 필요한데" in answer(seen)
    assert seen[-1]["type"] == "done"


@pytest.mark.anyio
async def test_no_sign_in_wait_when_the_run_vault_is_about_to_expire(
    tmp_path, chat_db, browser, monkeypatch
) -> None:
    monkeypatch.setattr(cli, "RUN_VAULT_LIMIT", 80.0)
    browser.return_value = Capture("WAITING_AUTH", space=3)
    binary, _ = synthetic_codex(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    seen = await run_codex(binary, chat_db, allow)

    assert not [
        item for item in seen if item["type"] == "page_read" and item["page"].get("waiting")
    ]
    assert "error: 이 페이지는 로그인이 필요한데" in answer(seen)
