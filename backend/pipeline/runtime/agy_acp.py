"""Antigravity CLI turns over the Agent Client Protocol (`agy acp`) with POOKA's page tool.

Print mode cannot carry a per-run MCP server, so a run that may read pages starts `agy acp` with a
state folder of its own, a custom agent without built-in tools, and one stdio MCP server: a fixed
relay that forwards every MCP line to a loopback listener of this run. The backend answers them.
"""

import asyncio
import json
import secrets
import shutil
import sys
import tempfile
import time
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from pipeline.runtime.cli import (
    _PAGE_SERVER,
    MAX_OUTPUT,
    PAGE_REQUEST_LIMIT,
    PAGE_TOOL,
    CliStatus,
    CodexEvent,
    GatewayToolCall,
    LocalCliError,
    PageRead,
    PageRequest,
    _mapping,
    _read,
    _send,
    _sequence,
    open_cli_process,
)

AGY_AGENT = "pooka-reader"
# `tools: []` leaves the agent without file, command, browser and web search tools; measured on
# 1.5.28, the model then saw only call_mcp_tool, list_resources, read_resource and manage_task.
_AGENT_FILE = f"""---
name: {AGY_AGENT}
description: Answers in text and reads a web page only through POOKA's read_web_page tool.
mainAgent: true
subagent: false
inheritMcp: true
tools: []
---
# {AGY_AGENT}

Answer the user in text.
"""
_RULES = (
    "Answer in text. Do not use files, commands, a browser, web search or any other action. When "
    "the user asks about a specific web page, you may call the read_web_page tool of the {server} "
    "MCP server with its full address; the user approves each read."
)
# Workspace customizations (agents, MCP servers, skills) that `agy` loads from its working folder
# and from folders above it up to a repository root. A workspace agent outranks the one in
# `--gemini-dir`, so every ancestor is checked, whatever marks the repository.
_WORKSPACE_FOLDERS = (".agents", ".agent", "_agents", "_agent")
# The same refusals as print mode, kept in case a later release gives the agent tools again.
_SETTINGS = {
    "permissions": {
        "deny": [
            "read_file(*)",
            "read_file(/)",
            "write_file(*)",
            "command(*)",
            "read_url(*)",
        ]
    },
    "enableTerminalSandbox": True,
}
ACP_FLAGS = ("--gemini-dir", "--agent", "--disable-telemetry", "--sandbox")
_RELAY = Path(__file__).with_name("agy_mcp_relay.py")
# Antigravity CLI ends an MCP tool call three minutes after the permission is granted.
TOOL_SECONDS = 165.0
_HANDSHAKE_SECONDS = 30.0
_HANDSHAKE_FRAMES = 256
_CONNECTION_LIMIT = 8
# A read with less time left than this would only be cut off by Antigravity CLI.
_READ_MIN_SECONDS = 5.0
_EVENT_LIMIT = 32768
_STALE_SECONDS = 24 * 3600
_HELLO = {
    "protocolVersion": 1,
    "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False},
        "terminal": False,
    },
}
_PROMPT_ID = 4
_IGNORED_UPDATES = {
    "agent_thought_chunk",
    "usage_update",
    "session_info_update",
    "available_commands_update",
    "user_message_chunk",
}
_OTHER_TOOL = "Antigravity CLI가 POOKA 밖의 도구를 쓰려 해 실행을 중단했습니다."
_MODEL_CHANGED = "Antigravity CLI가 선택한 모델을 확인할 수 없습니다."
_MODE_CHANGED = "Antigravity CLI가 실행 모드를 바꿔 실행을 중단했습니다."


def acp_supported(result: object) -> bool:
    """Whether an `initialize` result has the measured protocol version and system text field."""
    if not isinstance(result, dict) or result.get("protocolVersion") != 1:
        return False
    capabilities = result.get("agentCapabilities")
    if not isinstance(capabilities, dict):
        return False
    meta = capabilities.get("_meta")
    antigravity = meta.get("antigravity") if isinstance(meta, dict) else None
    system = antigravity.get("systemPrompt") if isinstance(antigravity, dict) else None
    return isinstance(system, dict) and system.get("append") is True


async def agy_acp_ready(binary: str) -> bool:
    """Run `initialize` only (no session, no model call) in a throwaway state folder."""
    with tempfile.TemporaryDirectory(prefix="pooka-agy-acp-") as folder:
        try:
            async with asyncio.timeout(5):
                args = ["acp", "--gemini-dir", folder, "--disable-telemetry"]
                async with open_cli_process(binary, args, folder, engine="agy") as proc:
                    await _send(
                        proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": _HELLO}
                    )
                    for _ in range(16):
                        frame, _ = await _read(proc)
                        if frame.get("id") == 1 and "method" not in frame:
                            return acp_supported(frame.get("result"))
        except (LocalCliError, OSError, TimeoutError, ValueError):
            return False
    return False


def workspace_customizations(folder: Path) -> list[Path]:
    """Customization folders in `folder` or any folder above it that `agy` might load."""
    return [
        item / name
        for item in [folder, *folder.parents]
        for name in _WORKSPACE_FOLDERS
        if (item / name).exists()
    ]


@contextmanager
def _workspace() -> Generator[str]:
    """An empty working folder outside the room and repositories, checked before `agy` starts."""
    folder = Path(tempfile.mkdtemp(prefix="pooka-agy-work-")).resolve()
    try:
        if workspace_customizations(folder):
            raise LocalCliError(
                "Antigravity CLI 작업 폴더 경로에 사용자 설정 폴더(.agents 등)가 있어 "
                "페이지 읽기 실행을 시작하지 않았습니다."
            )
        yield str(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _remove_stale(root: Path) -> None:
    cutoff = time.time() - _STALE_SECONDS
    for entry in root.glob("run-*"):
        with suppress(OSError):
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)


@contextmanager
def _state_folder(root: str) -> Generator[str]:
    """A private `--gemini-dir` for one run, removed with the run's conversation afterwards.

    The user's own settings, permission grants, hooks and MCP servers live in `~/.gemini` and
    do not apply here; the sign-in is read from the OS keychain.
    """
    base = Path(root)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    _remove_stale(base)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    try:
        agents = folder / "config" / "agents"
        agents.mkdir(parents=True)
        (agents / f"{AGY_AGENT}.md").write_text(_AGENT_FILE, encoding="utf-8")
        state = folder / "antigravity-cli"
        state.mkdir()
        (state / "settings.json").write_text(json.dumps(_SETTINGS), encoding="utf-8")
        yield str(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


Inbox = asyncio.Queue[tuple[str, dict[str, Any] | LocalCliError | None]]


async def _pump(source: str, reader: asyncio.StreamReader, inbox: Inbox) -> None:
    try:
        while line := await reader.readline():
            if len(line) > MAX_OUTPUT:
                raise ValueError
            await inbox.put((source, _mapping(json.loads(line))))
    except (ValueError, LocalCliError, OSError):
        await inbox.put((source, LocalCliError()))
        return
    await inbox.put((source, None))


class _Listener:
    """The run's loopback listener: one relay connection that presents the run secret."""

    def __init__(self, inbox: Inbox) -> None:
        self.secret = secrets.token_hex(32)
        self.inbox = inbox
        self.writer: asyncio.StreamWriter | None = None
        self._server: asyncio.Server | None = None
        self._attempts = 0

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0, limit=MAX_OUTPUT)
        return int(self._server.sockets[0].getsockname()[1])

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._attempts += 1
        try:
            if self.writer is not None or self._attempts > _CONNECTION_LIMIT:
                return
            try:
                async with asyncio.timeout(10):
                    line = await reader.readline()
            except (TimeoutError, ValueError, OSError):
                return
            if self.writer is not None or not secrets.compare_digest(
                line.rstrip(b"\n"), self.secret.encode()
            ):
                return
            self.writer = writer
            # The relay is connected; nothing else may connect for the rest of the run.
            if self._server is not None:
                self._server.close()
            await _pump("mcp", reader, self.inbox)
        finally:
            if self.writer is not writer:
                writer.close()

    async def send(self, message: dict[str, Any]) -> None:
        writer = self.writer
        if writer is None:
            raise LocalCliError("페이지 도구 연결을 확인하지 못했습니다.")
        try:
            writer.write(
                json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode() + b"\n"
            )
            await writer.drain()
        except (OSError, RuntimeError) as exc:
            raise LocalCliError("도구 응답의 전달을 확인하지 못했습니다.") from exc

    async def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
        if self._server is not None:
            self._server.close()
            with suppress(TimeoutError):
                await asyncio.wait_for(self._server.wait_closed(), timeout=2)


@dataclass
class _Granted:
    """A permission this run answered; the matching MCP call is read or refused with `refusal`."""

    call: str
    tool: object
    url: object
    request: PageRequest | None
    refusal: str
    at: float


class AgyPageChannel:
    """Approval-gated page reads for one Antigravity CLI turn.

    Antigravity CLI asks for permission before each MCP call and waits for the answer, so the turn
    reader waits for the user's decision. Every POOKA call is permitted at that level; a refused
    read gets an error result from POOKA's own server instead, so the model can still answer.
    """

    available = False
    has_capacity = False
    question = None

    def __init__(
        self,
        *,
        include_page_tool: bool = True,
        extra_tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self._acp: asyncio.subprocess.Process | None = None
        self._listener: _Listener | None = None
        self.include_page_tool = include_page_tool
        self.extra_tools: tuple[dict[str, Any], ...] = tuple(extra_tools or ())
        self._extra_tool_names: frozenset[str] = frozenset(
            str(spec["name"]) for spec in self.extra_tools if isinstance(spec.get("name"), str)
        )
        self.page_request: PageRequest | None = None
        self.page_reading: PageRead | None = None
        self.page_requests = 0
        self._decision: asyncio.Future[tuple[bool, str]] | None = None
        self._option = ""
        self._call = ""
        self._granted: list[_Granted] = []
        self._timer: asyncio.Task[None] | None = None
        self._expired: PageRead | None = None
        self._active_tools: dict[str, GatewayToolCall] = {}
        self._tool_timers: dict[str, asyncio.Task[None]] = {}
        self._expired_tools: set[str] = set()

    @property
    def tool_specs(self) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        if self.include_page_tool:
            specs.append(_AGY_PAGE_TOOL_SPEC)
        specs.extend(self.extra_tools)
        return specs

    @property
    def page_busy(self) -> bool:
        return self.page_request is not None or self.page_reading is not None

    def attach(self, proc: asyncio.subprocess.Process, listener: _Listener) -> None:
        self._acp = proc
        self._listener = listener

    def settle(self, call: str | None = None) -> None:
        """Drop grants Antigravity CLI ended (`call`) or can no longer use, so they hold no slot."""
        now = asyncio.get_running_loop().time()
        self._granted = [
            item
            for item in self._granted
            if item.call != call and now - item.at < TOOL_SECONDS + _READ_MIN_SECONDS
        ]

    async def _answer(self, message: dict[str, Any]) -> None:
        proc = self._acp
        if proc is None:
            raise LocalCliError("실행이 끝나 도구 응답을 보낼 수 없습니다.")
        try:
            await _send(proc, {"jsonrpc": "2.0", **message})
        except (OSError, RuntimeError) as exc:
            self.detach()
            raise LocalCliError("도구 응답의 전달을 확인하지 못했습니다.") from exc

    async def _grant(self, rpc_id: int | str, option: str, granted: _Granted) -> None:
        self._granted.append(granted)
        await self._answer(
            {"id": rpc_id, "result": {"outcome": {"outcome": "selected", "optionId": option}}}
        )

    async def ask(
        self, rpc_id: int | str, option: str, call: str, tool: object, arguments: dict[str, Any]
    ) -> PageRequest | None:
        """Start one approval, or permit the call to be refused/handled by POOKA's server and return None."""
        self.settle()
        now = asyncio.get_running_loop().time()
        if isinstance(tool, str) and tool in self._extra_tool_names:
            # POOKA's ToolGateway enforces approval policy when the relayed tools/call arrives.
            await self._grant(rpc_id, option, _Granted(call, tool, None, None, "", now))
            return None
        url = arguments.get("url")
        refusal = None
        if not self.include_page_tool or tool != PAGE_TOOL:
            refusal = "이 도구는 사용할 수 없습니다."
        elif not isinstance(url, str) or not 1 <= len(url) <= 2048:
            refusal = "읽을 주소를 확인할 수 없습니다."
        elif set(arguments) - {"url"}:
            refusal = _NO_ACTIONS
        elif self.page_busy or self._granted:
            refusal = "한 번에 한 페이지만 읽을 수 있습니다. 앞의 읽기가 끝난 뒤 다시 요청하세요."
        elif self.page_requests >= PAGE_REQUEST_LIMIT:
            refusal = f"이 실행의 페이지 읽기 요청 한도({PAGE_REQUEST_LIMIT}회)를 넘었습니다."
        if refusal is not None or not isinstance(url, str):
            await self._grant(rpc_id, option, _Granted(call, tool, url, None, refusal or "", now))
            return None
        self.page_requests += 1
        self._option = option
        self._call = call
        self._decision = asyncio.get_running_loop().create_future()
        self.page_request = PageRequest(str(uuid4()), rpc_id, url)
        return self.page_request

    async def decide(self, request: PageRequest, allow: bool, message: str = "") -> None:
        if self.page_request is not request:
            raise LocalCliError("이미 종료된 페이지 읽기 요청입니다.")
        self.page_request = None
        decision = self._decision
        if decision is not None and not decision.done():
            decision.set_result((allow, message))

    async def approved(self, request: PageRequest) -> None:
        """Wait for the user's decision, then let Antigravity CLI make the call."""
        decision = self._decision
        if decision is None:
            raise LocalCliError("이미 종료된 페이지 읽기 요청입니다.")
        allow, message = await decision
        self._decision = None
        if self._acp is None:
            return
        granted = _Granted(
            self._call,
            PAGE_TOOL,
            request.url,
            request if allow else None,
            message or "사용자가 이 페이지 읽기를 거부했습니다.",
            asyncio.get_running_loop().time(),
        )
        await self._grant(request.provider_id, self._option, granted)

    async def reply(self, rpc_id: object, text: str, *, error: bool) -> None:
        listener = self._listener
        if listener is None:
            raise LocalCliError("실행이 끝나 도구 응답을 보낼 수 없습니다.")
        await listener.send(
            {
                "id": rpc_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": error},
            }
        )

    async def call(
        self, rpc_id: int | str, name: object, arguments: dict[str, Any]
    ) -> PageRead | GatewayToolCall | None:
        """An MCP `tools/call`: only a call whose permission this run granted reaches the host."""
        if isinstance(name, str) and name in self._extra_tool_names:
            granted = next(
                (item for item in self._granted if item.tool == name and item.request is None),
                None,
            )
            if granted is None:
                await self.reply(rpc_id, "승인되지 않은 도구 호출입니다.", error=True)
                return None
            self._granted.remove(granted)
            left = TOOL_SECONDS - (asyncio.get_running_loop().time() - granted.at)
            if left < _READ_MIN_SECONDS:
                await self.reply(
                    rpc_id, "도구 호출이 실행기의 시간 제한 안에 끝나지 않았습니다.", error=True
                )
                return None
            gw_call = GatewayToolCall(
                identifier=str(uuid4()),
                provider_id=rpc_id,
                rpc_id=rpc_id,
                name=name,
                arguments=dict(arguments),
                seconds=left,
            )
            self._active_tools[gw_call.identifier] = gw_call
            self._tool_timers[gw_call.identifier] = asyncio.create_task(
                self._expire_tool(gw_call, left)
            )
            return gw_call
        url = arguments.get("url")
        granted = next(
            (item for item in self._granted if item.tool == name and item.url == url), None
        )
        if granted is None:
            await self.reply(rpc_id, "승인되지 않은 페이지 읽기입니다.", error=True)
            return None
        self._granted.remove(granted)
        if granted.request is not None and set(arguments) - {"url"}:
            await self.reply(rpc_id, _NO_ACTIONS, error=True)
            return None
        if granted.request is None or not isinstance(url, str):
            await self.reply(rpc_id, granted.refusal or "이 도구는 사용할 수 없습니다.", error=True)
            return None
        left = TOOL_SECONDS - (asyncio.get_running_loop().time() - granted.at)
        if left < _READ_MIN_SECONDS:
            await self.reply(
                rpc_id, "페이지 읽기가 실행기의 도구 시간 제한 안에 끝나지 않았습니다.", error=True
            )
            return None
        read = PageRead(granted.request.identifier, rpc_id, rpc_id, url, seconds=left)
        self.page_reading = read
        self._timer = asyncio.create_task(self._expire(read, left))
        return read

    async def _expire_tool(self, call: GatewayToolCall, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds))
        if self._active_tools.pop(call.identifier, None) is call:
            self._expired_tools.add(call.identifier)
            self._tool_timers.pop(call.identifier, None)
            with suppress(LocalCliError):
                await self.reply(
                    call.rpc_id,
                    "도구 호출이 실행기의 시간 제한 안에 끝나지 않았습니다.",
                    error=True,
                )

    async def tool_result(self, call: GatewayToolCall, text: str, *, error: bool) -> None:
        if self._active_tools.pop(call.identifier, None) is not call:
            if call.identifier in self._expired_tools:
                self._expired_tools.discard(call.identifier)
                return
            return
        timer = self._tool_timers.pop(call.identifier, None)
        if timer is not None:
            timer.cancel()
        await self.reply(call.rpc_id, text, error=error)

    async def _expire(self, read: PageRead, seconds: float) -> None:
        await asyncio.sleep(max(0.0, seconds))
        if self.page_reading is read:
            self.page_reading = None
            self._expired = read
            with suppress(LocalCliError):
                await self.reply(
                    read.rpc_id,
                    "페이지 읽기가 실행기의 도구 시간 제한 안에 끝나지 않았습니다.",
                    error=True,
                )

    def cancel_page(self, provider_id: object) -> PageRequest | None:
        return None

    async def page_result(self, read: PageRead, text: str, *, error: bool) -> None:
        if self.page_reading is not read:
            if read is self._expired:
                return
            raise LocalCliError("이미 종료된 페이지 읽기입니다.")
        self.page_reading = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        await self.reply(read.rpc_id, text, error=error)

    def detach(self) -> None:
        self._acp = None
        self._listener = None
        self.page_request = None
        self.page_reading = None
        self._granted.clear()
        self._active_tools.clear()
        for timer in self._tool_timers.values():
            timer.cancel()
        self._tool_timers.clear()
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._decision is not None and not self._decision.done():
            self._decision.set_result((False, ""))


# Antigravity CLI reads pages only: browser actions need the approval card that lists each step,
# which this ACP path does not build, so agy is offered the tool without `actions`.
_AGY_PAGE_TOOL_SPEC = {
    "name": PAGE_TOOL,
    "description": (
        "Open one public web page in the user's own browser on this device and read its text. "
        "The user sees the address and approves each call; signed-in sites use the user's browser "
        "session. Returns up to 12,000 characters of page text in which personal data is "
        "pseudonymized. Use the exact address the user gave. This tool cannot click or type. If a "
        "page needs a sign-in, ask the user to sign in in their browser and request the page again."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "Full http or https address"}},
        "required": ["url"],
        "additionalProperties": False,
    },
}
_NO_ACTIONS = (
    "Antigravity CLI에서는 페이지를 읽기만 할 수 있습니다. 클릭이나 입력 없이 다시 요청하세요."
)


def _call_id(tool: dict[str, Any]) -> str | None:
    call = tool.get("toolCallId")
    return call if isinstance(call, str) and 1 <= len(call) <= 200 else None


def _options(values: object) -> dict[str, object]:
    return {
        row["id"]: row.get("currentValue")
        for row in _sequence(values)
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }


class _Turn:
    def __init__(
        self,
        proc: asyncio.subprocess.Process,
        inbox: Inbox,
        listener: _Listener,
        channel: AgyPageChannel,
        model: str,
        effort: str,
        extra_rules: str | None = None,
    ) -> None:
        self.proc = proc
        self.inbox = inbox
        self.listener = listener
        self.channel = channel
        self.model = model
        self.effort = effort
        self.extra_rules = extra_rules
        self.session: str | None = None
        self.settings: dict[str, object] = {}
        self.confirmed = False
        self.prompted = False
        self.calls: set[str] = set()
        # A per-run name, so a server named `pooka` from any other source is not taken for POOKA's.
        self.server = f"{_PAGE_SERVER}-{secrets.token_hex(6)}"

    async def send(self, frame: dict[str, Any]) -> None:
        await _send(self.proc, {"jsonrpc": "2.0", **frame})

    async def stop(self, frame: dict[str, Any], message: str) -> LocalCliError:
        """Refuse the request, cancel the turn and return the error that ends the run."""
        with suppress(OSError, RuntimeError):
            if frame.get("method") == "session/request_permission":
                await self.send(
                    {"id": frame["id"], "result": {"outcome": {"outcome": "cancelled"}}}
                )
            elif "id" in frame:
                await self.send(
                    {"id": frame["id"], "error": {"code": -32601, "message": "Not supported"}}
                )
            if self.session is not None:
                await self.send({"method": "session/cancel", "params": {"sessionId": self.session}})
        if self.prompted:
            # Let the turn end as cancelled before the process is stopped.
            with suppress(TimeoutError, LocalCliError):
                async with asyncio.timeout(2):
                    while True:
                        reply = await self.next()
                        if (
                            isinstance(reply, dict)
                            and reply.get("id") == _PROMPT_ID
                            and "method" not in reply
                        ):
                            break
        return LocalCliError(message)

    async def mcp(self, message: dict[str, Any]) -> PageRead | GatewayToolCall | None:
        """Answer the relayed MCP server: list registered tools and handle granted calls."""
        method, rpc_id = message.get("method"), message.get("id")
        if not isinstance(method, str):
            return None
        if rpc_id is None:
            return None
        if isinstance(rpc_id, bool) or not isinstance(rpc_id, int | str) or len(str(rpc_id)) > 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        if method == "initialize":
            version = _mapping(message.get("params") or {}).get("protocolVersion")
            result: dict[str, Any] = {
                "protocolVersion": version if isinstance(version, str) else "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": _PAGE_SERVER, "version": "1"},
            }
            await self.listener.send({"id": rpc_id, "result": result})
            return None
        if method == "tools/list":
            await self.listener.send({"id": rpc_id, "result": {"tools": self.channel.tool_specs}})
            return None
        if method == "ping":
            await self.listener.send({"id": rpc_id, "result": {}})
            return None
        if method == "tools/call":
            params = _mapping(message.get("params"))
            meta = params.get("_meta")
            conversation = (
                meta.get("antigravity.google/conversation_id") if isinstance(meta, dict) else None
            )
            if conversation is not None and conversation != self.session:
                await self.channel.reply(rpc_id, "이 실행의 도구 호출이 아닙니다.", error=True)
                return None
            arguments = params.get("arguments")
            return await self.channel.call(
                rpc_id, params.get("name"), arguments if isinstance(arguments, dict) else {}
            )
        await self.listener.send(
            {"id": rpc_id, "error": {"code": -32601, "message": "Method not found"}}
        )
        return None

    async def next(self) -> dict[str, Any] | PageRead | GatewayToolCall:
        """The next Antigravity CLI frame, answering relayed MCP messages on the way."""
        while True:
            source, frame = await self.inbox.get()
            if isinstance(frame, LocalCliError):
                raise frame
            if frame is None:
                if source == "acp":
                    raise LocalCliError("Antigravity CLI 실행이 응답 없이 끝났습니다.")
                continue
            if source == "acp":
                return frame
            read = await self.mcp(frame)
            if read is not None:
                return read

    def _pooka(self, tool: dict[str, Any]) -> tuple[object, dict[str, Any]] | None:
        """The POOKA tool name and arguments of an Antigravity tool call, or None for any other."""
        if tool.get("name") != "call_mcp_tool":
            return None
        inputs = [value for value in (tool.get("args"), tool.get("rawInput")) if value is not None]
        if not inputs or any(value != inputs[0] for value in inputs):
            return None
        call = inputs[0]
        if not isinstance(call, dict) or call.get("ServerName") != self.server:
            return None
        arguments = call.get("Arguments")
        return call.get("ToolName"), arguments if isinstance(arguments, dict) else {}

    def configure(self, options: object) -> None:
        self.settings.update(_options(options))
        if self.settings.get("mode", "default") != "default":
            raise LocalCliError(_MODE_CHANGED)
        if self.settings.get("model") == self.model and self.settings.get("thought_level") == (
            self.effort
        ):
            self.confirmed = True
        elif self.confirmed:
            raise LocalCliError(_MODEL_CHANGED)

    async def update(self, frame: dict[str, Any]) -> tuple[object, str] | None:
        """A session update: the message id and text of an answer chunk, or None."""
        params = _mapping(frame.get("params"))
        if params.get("sessionId") != self.session:
            raise LocalCliError("Antigravity CLI 실행 세션을 확인하지 못했습니다.")
        update = _mapping(params.get("update"))
        kind = update.get("sessionUpdate")
        if kind in _IGNORED_UPDATES:
            return None
        if kind == "config_option_update":
            self.configure(update.get("configOptions"))
            return None
        if kind == "current_mode_update":
            if update.get("currentModeId") != "default":
                raise await self.stop(frame, _MODE_CHANGED)
            return None
        if kind in {"tool_call", "tool_call_update"}:
            # Built-in tools may run without asking, so anything but POOKA's call ends the run.
            call = _call_id(update)
            if call is None or (
                self._pooka(update) is None
                and not (kind == "tool_call_update" and call in self.calls)
            ):
                raise await self.stop(frame, _OTHER_TOOL)
            self.calls.add(call)
            if kind == "tool_call_update" and update.get("status") in {"completed", "failed"}:
                self.channel.settle(call)
            return None
        if kind == "agent_message_chunk" and self.confirmed:
            content = _mapping(update.get("content"))
            text = content.get("text")
            if content.get("type") != "text" or not isinstance(text, str):
                raise LocalCliError(
                    "Antigravity CLI가 텍스트가 아닌 응답을 보내 실행을 중단했습니다."
                )
            return update.get("messageId"), text
        raise LocalCliError("Antigravity CLI가 알 수 없는 응답을 보내 실행을 중단했습니다.")

    async def request(self, number: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
        await self.send({"id": number, "method": method, "params": params})
        for _ in range(_HANDSHAKE_FRAMES):
            frame = await self.next()
            if isinstance(frame, (PageRead, GatewayToolCall)) or (
                "method" in frame and "id" in frame
            ):
                raise await self.stop(
                    frame if isinstance(frame, dict) else {},
                    "실행과 도구 요청을 연결할 수 없습니다.",
                )
            if frame.get("method") == "session/update":
                if await self.update(frame) is not None:
                    raise LocalCliError(_MODEL_CHANGED)
                continue
            if frame.get("id") == number and "method" not in frame:
                result = frame.get("result")
                if not isinstance(result, dict):
                    raise LocalCliError("Antigravity CLI ACP 요청이 실패했습니다.")
                return result
        raise LocalCliError()

    async def open(self, cwd: str, port: int) -> None:
        hello = await self.request(1, "initialize", _HELLO)
        if not acp_supported(hello):
            raise LocalCliError(
                "CLI 프로토콜이 호환되지 않습니다. 공식 CLI를 최신 버전으로 업데이트하세요."
            )
        relay = {
            "name": self.server,
            "command": sys.executable,
            "args": ["-I", "-B", str(_RELAY)],
            "env": [
                {"name": "POOKA_AGY_RELAY_PORT", "value": str(port)},
                {"name": "POOKA_AGY_RELAY_SECRET", "value": self.listener.secret},
            ],
        }
        rules = _RULES.format(server=self.server)
        if self.extra_rules:
            rules = f"{rules}\n\n{self.extra_rules}"
        session = await self.request(
            2,
            "session/new",
            {
                "cwd": cwd,
                "mcpServers": [relay],
                "_meta": {"antigravity": {"systemPrompt": {"append": rules}}},
            },
        )
        identifier = session.get("sessionId")
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 200:
            raise LocalCliError()
        self.session = identifier
        if _mapping(session.get("modes")).get("currentModeId") != "default":
            raise LocalCliError(_MODE_CHANGED)
        self.configure(session.get("configOptions") or [])
        self.confirmed = False
        target = f"{self.model}-{self.effort}"
        listed = {
            _mapping(row).get("modelId")
            for row in _sequence(_mapping(session.get("models")).get("availableModels"))
        }
        if target not in listed:
            raise LocalCliError(_MODEL_CHANGED)
        await self.request(3, "session/set_model", {"sessionId": identifier, "modelId": target})
        # The model and effort are confirmed by the update that follows the change.
        for _ in range(_HANDSHAKE_FRAMES):
            if self.confirmed:
                return
            frame = await self.next()
            if (
                isinstance(frame, (PageRead, GatewayToolCall))
                or frame.get("method") != "session/update"
            ):
                raise LocalCliError(_MODEL_CHANGED)
            if await self.update(frame) is not None:
                raise LocalCliError(_MODEL_CHANGED)
        raise LocalCliError(_MODEL_CHANGED)

    async def permission(self, frame: dict[str, Any]) -> PageRequest | None:
        params = _mapping(frame.get("params"))
        if (
            frame.get("method") != "session/request_permission"
            or params.get("sessionId") != self.session
        ):
            raise await self.stop(frame, "이 채팅은 도구와 권한 요청을 지원하지 않습니다.")
        tool = _mapping(params.get("toolCall"))
        pooka = self._pooka(tool)
        option = next(
            (
                row["optionId"]
                for row in _sequence(params.get("options"))
                if isinstance(row, dict)
                and row.get("kind") == "allow_once"
                and isinstance(row.get("optionId"), str)
            ),
            None,
        )
        rpc_id = frame.get("id")
        call = _call_id(tool)
        if (
            pooka is None
            or call is None
            or option is None
            or isinstance(rpc_id, bool)
            or not isinstance(rpc_id, int | str)
            or len(str(rpc_id)) > 100
        ):
            raise await self.stop(frame, _OTHER_TOOL)
        self.calls.add(call)
        return await self.channel.ask(rpc_id, option, call, *pooka)

    async def turn(self, text: str) -> AsyncGenerator[CodexEvent]:
        assert self.session is not None
        self.prompted = True
        await self.send(
            {
                "id": _PROMPT_ID,
                "method": "session/prompt",
                "params": {"sessionId": self.session, "prompt": [{"type": "text", "text": text}]},
            }
        )
        message: object = None
        emitted = 0
        for _ in range(_EVENT_LIMIT):
            frame = await self.next()
            if isinstance(frame, (PageRead, GatewayToolCall)):
                yield frame
                continue
            if "method" in frame and "id" in frame:
                asked = await self.permission(frame)
                if asked is None:
                    continue
                # A tool call ends the current assistant message.
                if message is not None:
                    yield "\n\n"
                    message = None
                yield asked
                await self.channel.approved(asked)
                continue
            if frame.get("method") == "session/update":
                chunk = await self.update(frame)
                if chunk is None:
                    continue
                item, part = chunk
                if message is not None and item != message:
                    yield "\n\n"
                message = item
                emitted += len(part)
                if emitted > MAX_OUTPUT:
                    raise LocalCliError()
                if part:
                    yield part
                continue
            if "method" in frame:
                raise LocalCliError("Antigravity CLI가 알 수 없는 응답을 보내 실행을 중단했습니다.")
            if frame.get("id") == _PROMPT_ID:
                result = frame.get("result")
                if not isinstance(result, dict) or result.get("stopReason") != "end_turn":
                    raise LocalCliError("Antigravity CLI 실행을 완료하지 못했습니다.")
                return
        raise LocalCliError()


async def _agy_pages(
    binary: str,
    text: str,
    effort: str,
    model: str,
    on_status: Callable[[CliStatus], None],
    channel: AgyPageChannel,
    state_root: str,
    extra_rules: str | None = None,
) -> AsyncGenerator[CodexEvent]:
    inbox: Inbox = asyncio.Queue()
    listener = _Listener(inbox)
    with _state_folder(state_root) as folder, _workspace() as cwd:
        try:
            port = await listener.start()
            args = [
                "acp",
                "--gemini-dir",
                folder,
                "--agent",
                AGY_AGENT,
                "--disable-telemetry",
                "--sandbox",
            ]
            async with open_cli_process(binary, args, cwd, engine="agy") as proc:
                assert proc.stdout is not None
                reader = asyncio.create_task(_pump("acp", proc.stdout, inbox))
                turn = _Turn(proc, inbox, listener, channel, model, effort, extra_rules=extra_rules)
                channel.attach(proc, listener)
                try:
                    async with asyncio.timeout(_HANDSHAKE_SECONDS):
                        await turn.open(cwd, port)
                    on_status("sent")
                    on_status("ready")
                    async for item in turn.turn(text):
                        yield item
                finally:
                    channel.detach()
                    reader.cancel()
                    with suppress(asyncio.CancelledError):
                        await reader
        finally:
            await listener.close()


def stream_agy_pages(
    binary: str,
    *,
    approved_text: str,
    model: str,
    effort: str,
    channel: AgyPageChannel,
    state_root: str,
    on_status: Callable[[CliStatus], None] = lambda _status: None,
    extra_rules: str | None = None,
) -> AsyncGenerator[CodexEvent]:
    """An Antigravity CLI turn with POOKA's gateway tools; built-in tools stay off.

    `state_root` holds the per-run `--gemini-dir` folders; each is removed when its run ends.
    The run works in an empty temporary folder, not the room folder: the gateway owns file access.
    """
    return _agy_pages(
        binary,
        approved_text,
        effort,
        model,
        on_status,
        channel,
        state_root,
        extra_rules=extra_rules,
    )
