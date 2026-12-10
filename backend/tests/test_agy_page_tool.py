"""An Antigravity CLI run reads a page only after the user approves it, over `agy acp`."""

import asyncio
import json
import sys
from contextlib import aclosing
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.protected_runtime import cli, doctor
from app.services.protected_runtime.live_input import FollowupInput, PageDecision, find_input
from pipeline.runtime import agy_acp
from pipeline.runtime.agy_acp import acp_supported
from tests import test_agent_page_tool as claude_pages

chat_db = claude_pages.chat_db
browser = claude_pages.browser
NAME = claude_pages.NAME
MODEL = cli.CLI_MODELS["agy"]
HELLO = {
    "protocolVersion": 1,
    "agentCapabilities": {"_meta": {"antigravity": {"systemPrompt": {"append": True}}}},
}


def synthetic_agy(
    tmp_path: Path, calls: list[dict], *, switch: str | None = None
) -> tuple[Path, Path]:
    """A stand-in `agy acp` that starts the relayed MCP server and makes each call in turn."""
    binary, wire = tmp_path / "synthetic-agy", tmp_path / "wire"
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, subprocess, sys
            from pathlib import Path

            def log(kind, data):
                with Path({str(wire)!r}).open("a") as output:
                    output.write(json.dumps([kind, data], ensure_ascii=False) + "\\n")

            def read():
                line = sys.stdin.readline()
                if not line:
                    sys.exit(0)
                data = json.loads(line)
                log("acp", data)
                return data

            def send(frame):
                print(json.dumps({{"jsonrpc": "2.0", **frame}}, ensure_ascii=False), flush=True)

            def update(kind, **data):
                send({{"method": "session/update",
                      "params": {{"sessionId": "s", "update": {{"sessionUpdate": kind, **data}}}}}})

            def config(model, effort):
                return [{{"id": "model", "currentValue": model}},
                        {{"id": "thought_level", "currentValue": effort}},
                        {{"id": "mode", "currentValue": "default"}}]

            log("argv", sys.argv[1:])
            hello = read()
            send({{"id": hello["id"], "result": {HELLO!r}}})
            new = read()
            server, = new["params"]["mcpServers"]
            log("system", new["params"]["_meta"]["antigravity"]["systemPrompt"]["append"])
            env = {{row["name"]: row["value"] for row in server["env"]}}
            relay = subprocess.Popen([server["command"], *server["args"]], env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

            def mcp(message):
                relay.stdin.write(json.dumps({{"jsonrpc": "2.0", **message}}) + "\\n")
                relay.stdin.flush()
                if "id" not in message:
                    return None
                answer = json.loads(relay.stdout.readline())
                log("mcp", answer)
                return answer

            assert "error" in mcp({{"id": 1, "method": "server/discover", "params": {{}}}})
            assert mcp({{"id": 2, "method": "initialize", "params": {{"protocolVersion": "2025-11-25"}}}}
                       )["result"]["serverInfo"]["name"] == "pooka"
            mcp({{"method": "notifications/initialized"}})
            tools = mcp({{"id": 3, "method": "tools/list"}})["result"]["tools"]
            assert [tool["name"] for tool in tools] == ["read_web_page"]
            models = [{{"modelId": f"{MODEL}-{{effort}}"}} for effort in ("low", "medium", "high")]
            send({{"id": new["id"], "result": {{"sessionId": "s",
                  "models": {{"availableModels": models, "currentModelId": "{MODEL}-high"}},
                  "modes": {{"currentModeId": "default"}},
                  "configOptions": config({MODEL!r}, "high")}}}})
            chosen = read()
            model, _, effort = chosen["params"]["modelId"].rpartition("-")
            send({{"id": chosen["id"], "result": {{}}}})
            update("config_option_update", configOptions=config(model, effort))
            prompt = read()
            update("agent_thought_chunk", content={{"type": "text", "text": "생각"}})
            update("agent_message_chunk", content={{"type": "text", "text": "확인합니다."}},
                   messageId="step-1")
            switch = {switch!r}
            if switch:
                update("config_option_update", configOptions=config(switch, effort))
            outcomes = []
            for index, call in enumerate({calls!r}):
                if call.get("builtin"):
                    update("tool_call", toolCallId=f"b{{index}}", name=call["builtin"],
                           args={{"Path": "/etc/hosts"}}, status="in_progress")
                    assert read()["method"] == "session/cancel"
                    send({{"id": prompt["id"], "result": {{"stopReason": "cancelled"}}}})
                    break
                name = call.get("name", "call_mcp_tool")
                args = {{"ServerName": call.get("server", server["name"]),
                         "ToolName": call.get("tool", "read_web_page"),
                         "Arguments": call.get("arguments", {{}})}}
                tool = {{"toolCallId": call.get("id", f"c{{index}}"), "name": name, "args": args,
                         "rawInput": args}}
                if not call.get("silent"):
                    update("tool_call", status="in_progress", **tool)
                send({{"id": 100 + index, "method": "session/request_permission", "params": {{
                    "sessionId": "s", "toolCall": tool, "options": [
                        {{"optionId": "allow", "kind": "allow_once"}},
                        {{"optionId": "deny", "kind": "reject_once"}}]}}}})
                answer = read()
                assert answer["id"] == 100 + index
                outcome = answer["result"]["outcome"]
                if outcome["outcome"] != "selected" or outcome["optionId"] != "allow":
                    assert read()["method"] == "session/cancel"
                    send({{"id": prompt["id"], "result": {{"stopReason": "cancelled"}}}})
                    break
                if call.get("abandon"):
                    update("tool_call_update", toolCallId=f"c{{index}}", status="failed")
                    outcomes.append("abandoned")
                    continue
                result = mcp({{"id": 10 + index, "method": "tools/call", "params": {{
                    "_meta": {{"antigravity.google/conversation_id": "s"}},
                    "name": call.get("tool", "read_web_page"),
                    "arguments": call.get("arguments", {{}})}}}})["result"]
                update("tool_call_update", toolCallId=f"c{{index}}", status="completed")
                outcomes.append(("error: " if result["isError"] else "read: ")
                                + result["content"][0]["text"])
            else:
                update("agent_message_chunk", content={{"type": "text", "text": " | ".join(outcomes)}},
                       messageId="step-2")
                send({{"id": prompt["id"], "result": {{"stopReason": "end_turn"}}}})
            for line in sys.stdin:
                pass
            """
        )
    )
    binary.chmod(0o700)
    return binary, wire


def received(wire: Path, kind: str) -> list:
    return [row[1] for row in map(json.loads, wire.read_text().splitlines()) if row[0] == kind]


@pytest.fixture
def state_root(tmp_path, monkeypatch) -> Path:
    data = tmp_path / "app-data"
    monkeypatch.setattr(cli, "settings", SimpleNamespace(sqlite_db_path=data / "pooka.db"))
    return data / "agy-runs"


async def run_agy(binary: Path, room: UUID, decide, *, effort: str = "low") -> list[dict]:
    owner = uuid4()
    request = cli.CliRequest(
        engine="agy",
        model=MODEL,
        effort=effort,
        text="이 행사 페이지 확인해줘",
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
    return seen


def answer(seen: list[dict]) -> str:
    return "".join(item["text"] for item in seen if item["type"] == "text")


async def allow(live, request):
    await live.decide_page(PageDecision(request=request["id"], allow=True))


@pytest.mark.anyio
async def test_an_approved_read_goes_through_the_relay_with_masked_text(
    tmp_path, chat_db, browser, state_root
) -> None:
    binary, wire = synthetic_agy(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    async def allow_in_chrome(live, request):
        with pytest.raises(BadRequestError):
            await live.append(FollowupInput(attempt=uuid4(), text="추가"))
        await live.decide_page(PageDecision(request=request["id"], allow=True, browser="chrome"))

    seen = await run_agy(binary, chat_db, allow_in_chrome)

    assert seen[-1]["type"] == "done"
    assert "followup" not in next(item for item in seen if item["type"] == "start")
    assert answer(seen).startswith("확인합니다.\n\nread: Text of https://example.com/events")
    result = next(row for row in received(wire, "mcp") if row.get("id") == 10)["result"]
    assert NAME not in result["content"][0]["text"] and not result["isError"]
    pages = [item["page"] for item in seen if item["type"] == "page_read"]
    assert [page["status"] for page in pages] == ["reading", "read"]
    argv = received(wire, "argv")[0]
    assert argv[:1] == ["acp"] and argv[3:5] == ["--agent", agy_acp.AGY_AGENT]
    assert "--disable-telemetry" in argv and "--sandbox" in argv
    assert "read_web_page" in received(wire, "system")[0]
    chosen = next(row for row in received(wire, "acp") if row.get("method") == "session/set_model")
    assert chosen["params"]["modelId"] == f"{MODEL}-low"
    # The per-run state folder, with the run's conversation, is gone after the run.
    assert Path(argv[2]).parent == state_root and not Path(argv[2]).exists()


@pytest.mark.anyio
async def test_denied_unanswered_unsafe_and_unknown_calls_never_open_the_browser(
    tmp_path, chat_db, browser, state_root, monkeypatch
) -> None:
    monkeypatch.setattr(cli, "PAGE_APPROVAL_SECONDS", 0.2)
    calls = [
        {"arguments": {"url": "https://example.com/a"}},
        {"arguments": {"url": "https://example.com/b"}},
        {"arguments": {"url": "http://127.0.0.1/admin"}},
        {"tool": "run_shell", "arguments": {"cmd": "ls"}},
    ]
    binary, _ = synthetic_agy(tmp_path, calls)
    asked = []

    async def deny_first(live, request):
        asked.append(request["url"])
        if len(asked) == 1:
            await live.decide_page(PageDecision(request=request["id"], allow=False))

    seen = await run_agy(binary, chat_db, deny_first)

    browser.assert_not_awaited()
    assert asked == ["https://example.com/a", "https://example.com/b"]
    outcomes = answer(seen).split("\n\n", 1)[1].split(" | ")
    assert outcomes[0] == "error: 사용자가 이 페이지 읽기를 거부했습니다."
    assert "시간 안에" in outcomes[1]
    assert outcomes[2].startswith("error: ")
    assert outcomes[3] == "error: 이 도구는 사용할 수 없습니다."
    assert seen[-1]["type"] == "done"


@pytest.mark.anyio
async def test_reads_stop_at_the_run_limit(tmp_path, chat_db, browser, state_root) -> None:
    calls = [{"arguments": {"url": f"https://example.com/{index}"}} for index in range(6)]
    binary, _ = synthetic_agy(tmp_path, calls)

    seen = await run_agy(binary, chat_db, allow)

    assert browser.await_count == 5
    assert answer(seen).endswith("요청 한도(5회)를 넘었습니다.")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "call",
    [
        {"builtin": "read_file"},
        {"name": "run_command", "arguments": {"CommandLine": "ls"}},
        {"name": "run_command", "arguments": {"CommandLine": "ls"}, "silent": True},
        {"server": "chrome-devtools", "tool": "navigate_page", "silent": True},
        # A server named plainly `pooka` (from a workspace config, say) is not POOKA's.
        {"server": "pooka", "arguments": {"url": "https://example.com"}, "silent": True},
        {"id": None, "arguments": {"url": "https://example.com"}},
        {"id": "", "arguments": {"url": "https://example.com"}, "silent": True},
    ],
)
async def test_any_other_tool_cancels_the_turn_and_fails_the_run(
    tmp_path, chat_db, browser, state_root, call
) -> None:
    binary, wire = synthetic_agy(tmp_path, [call])

    async def never(live, request):
        raise AssertionError("no page was requested")

    seen = await run_agy(binary, chat_db, never)

    assert seen[-1]["type"] == "error" and "POOKA 밖의 도구" in seen[-1]["text"]
    sent = received(wire, "acp")
    assert sent[-1] == {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s"}}
    if call.get("silent"):
        assert {"outcome": "cancelled"} in [row.get("result", {}).get("outcome") for row in sent]
    browser.assert_not_awaited()


@pytest.mark.anyio
async def test_a_read_that_outlasts_the_tool_limit_is_answered_in_time(
    tmp_path, chat_db, browser, state_root, monkeypatch
) -> None:
    monkeypatch.setattr(agy_acp, "TOOL_SECONDS", 0.3)
    page = browser.return_value

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.8)
        return page

    browser.side_effect = slow
    binary, wire = synthetic_agy(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    seen = await run_agy(binary, chat_db, allow)

    assert seen[-1]["type"] == "done"
    assert "도구 시간 제한" in answer(seen)
    assert [row["id"] for row in received(wire, "mcp") if row.get("id") == 10] == [10]


@pytest.mark.anyio
async def test_another_model_ends_the_run(tmp_path, chat_db, browser, state_root) -> None:
    binary, _ = synthetic_agy(tmp_path, [], switch="gemini-4-carbon")

    seen = await run_agy(binary, chat_db, allow)

    assert seen[-1]["type"] == "error" and "모델" in seen[-1]["text"]


@pytest.mark.anyio
async def test_an_unlisted_effort_is_refused_before_the_prompt(
    tmp_path, chat_db, browser, state_root
) -> None:
    binary, wire = synthetic_agy(tmp_path, [])

    seen = await run_agy(binary, chat_db, allow, effort="max")

    assert seen[-1]["type"] == "error"
    assert not [row for row in received(wire, "acp") if row.get("method") == "session/prompt"]


def test_the_initialize_result_must_offer_the_system_text_field() -> None:
    assert acp_supported(HELLO)
    assert not acp_supported({**HELLO, "protocolVersion": 2})
    assert not acp_supported({"protocolVersion": 1, "agentCapabilities": {}})


def agy_state(page_tool: bool) -> doctor.RuntimeInfo:
    return doctor.RuntimeInfo(
        id="agy",
        label="Antigravity CLI",
        installed=True,
        auth="configured",
        protocol="ready",
        available=True,
        location="external",
        detail="",
        page_tool=page_tool,
        models=[doctor.RuntimeModel(id=MODEL, label="Gemini", efforts=["low"])],
    )


@pytest.mark.anyio
@pytest.mark.parametrize("page_tool", [True, False])
async def test_the_page_tool_request_follows_the_doctor(monkeypatch, page_tool) -> None:
    monkeypatch.setattr(doctor, "resolve_cli", lambda name: "/usr/bin/true")
    monkeypatch.setattr(doctor, "_cli", AsyncMock(return_value=agy_state(page_tool)))
    request = cli.CliRequest.model_validate(
        {
            "engine": "agy",
            "effort": "low",
            "text": "q",
            "page_tool": True,
            "allow_external": True,
            "protected": False,
        }
    )
    if page_tool:
        assert await doctor.check_cli(request)
    else:
        with pytest.raises(ExternalServiceError):
            await doctor.check_cli(request)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("acp_help", "ready", "expected"),
    [
        ("--gemini-dir --agent --disable-telemetry --sandbox", True, True),
        ("--gemini-dir --agent --disable-telemetry --sandbox", False, False),
        ("--gemini-dir --disable-telemetry", True, False),
    ],
)
async def test_the_doctor_turns_on_the_agy_page_tool_from_the_acp_check(
    monkeypatch, acp_help, ready, expected
) -> None:
    help_text = "--output-format --settings --effort --disable-slash-commands --print-timeout"
    probes = {("--version",): "1.5.28", ("--help",): help_text, ("acp", "--help"): acp_help}

    async def probe(path, *args, **kwargs):
        return 0, probes[args]

    monkeypatch.setattr(doctor, "resolve_cli", lambda command: "/tmp/" + command)
    monkeypatch.setattr(doctor, "_probe", probe)
    monkeypatch.setattr(doctor, "_agy_acp", set())
    monkeypatch.setattr(doctor, "agy_acp_ready", AsyncMock(return_value=ready))
    monkeypatch.setattr(doctor, "_model_catalog", AsyncMock(return_value=[]))

    assert (await doctor._cli("agy")).page_tool is expected


@pytest.mark.anyio
async def test_the_acp_check_runs_initialize_only(tmp_path) -> None:
    binary = tmp_path / "agy"
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, sys
            assert sys.argv[1:3] == ["acp", "--gemini-dir"]
            hello = json.loads(sys.stdin.readline())
            assert hello["method"] == "initialize"
            print(json.dumps({{"jsonrpc": "2.0", "id": hello["id"], "result": {HELLO!r}}}), flush=True)
            sys.stdin.readline()
            """
        )
    )
    binary.chmod(0o700)
    assert await agy_acp.agy_acp_ready(str(binary))
    binary.write_text("#!/bin/sh\nexit 1\n")
    assert not await agy_acp.agy_acp_ready(str(binary))


@pytest.mark.anyio
async def test_a_grant_agy_ends_without_calling_frees_the_slot(
    tmp_path, chat_db, browser, state_root
) -> None:
    calls = [
        {"arguments": {"url": "https://example.com/a"}, "abandon": True},
        {"arguments": {"url": "https://example.com/b"}},
    ]
    binary, _ = synthetic_agy(tmp_path, calls)

    seen = await run_agy(binary, chat_db, allow)

    assert browser.await_count == 1
    assert (
        answer(seen)
        .split("\n\n", 1)[1]
        .startswith("abandoned | read: Text of https://example.com/b")
    )


@pytest.mark.anyio
async def test_a_grant_past_the_tool_limit_no_longer_counts_as_busy() -> None:
    channel = agy_acp.AgyPageChannel()
    now = asyncio.get_running_loop().time()
    channel._granted.append(
        agy_acp._Granted(
            "c0", "read_web_page", "https://a", None, "", now - agy_acp.TOOL_SECONDS - 10
        )
    )
    channel.settle()
    assert not channel._granted


@pytest.mark.anyio
async def test_no_browser_read_when_too_little_tool_time_is_left(
    tmp_path, chat_db, browser, state_root, monkeypatch
) -> None:
    monkeypatch.setattr(agy_acp, "TOOL_SECONDS", 3.0)
    binary, _ = synthetic_agy(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    seen = await run_agy(binary, chat_db, allow)

    browser.assert_not_awaited()
    assert "도구 시간 제한" in answer(seen) and seen[-1]["type"] == "done"


@pytest.mark.anyio
async def test_workspace_customizations_above_the_run_folder_stop_the_run(
    tmp_path, chat_db, browser, state_root
) -> None:
    (tmp_path / ".agents" / "agents").mkdir(parents=True)
    binary, wire = synthetic_agy(tmp_path, [{"arguments": {"url": "https://example.com/events"}}])

    seen = await run_agy(binary, chat_db, allow)

    assert seen[-1]["type"] == "error" and ".agents" in seen[-1]["text"]
    assert not wire.exists()
    browser.assert_not_awaited()


def test_workspace_customizations_are_checked_in_every_ancestor(tmp_path) -> None:
    work = tmp_path / "outer" / "work"
    work.mkdir(parents=True)
    assert agy_acp.workspace_customizations(work) == []
    # No repository marker is needed: a folder above still counts.
    (tmp_path / "_agent").mkdir()
    (work / ".agent").mkdir()
    assert agy_acp.workspace_customizations(work) == [work / ".agent", tmp_path / "_agent"]


@pytest.mark.anyio
async def test_the_doctor_keeps_only_a_confirmed_acp_check(monkeypatch) -> None:
    help_text = "--gemini-dir --agent --disable-telemetry --sandbox"
    monkeypatch.setattr(doctor, "_probe", AsyncMock(return_value=(0, help_text)))
    monkeypatch.setattr(doctor, "_agy_acp", set())
    ready = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(doctor, "agy_acp_ready", ready)

    assert await doctor._agy_page_tool("/tmp/agy", "1.5.28") is False
    assert await doctor._agy_page_tool("/tmp/agy", "1.5.28") is True
    assert await doctor._agy_page_tool("/tmp/agy", "1.5.28") is True
    assert ready.await_count == 2


def test_agy_is_offered_the_page_tool_without_browser_actions() -> None:
    schema = agy_acp._AGY_PAGE_TOOL_SPEC["inputSchema"]
    assert set(schema["properties"]) == {"url"} and schema["additionalProperties"] is False


@pytest.mark.anyio
async def test_a_call_with_browser_actions_is_refused_without_opening_the_browser(
    tmp_path, chat_db, browser, state_root
) -> None:
    actions = [{"type": "type", "selector": "#q", "text": "x"}]
    binary, _ = synthetic_agy(
        tmp_path, [{"arguments": {"url": "https://example.com/events", "actions": actions}}]
    )

    seen = await run_agy(binary, chat_db, allow)

    browser.assert_not_awaited()
    assert "읽기만" in answer(seen) and seen[-1]["type"] == "done"
