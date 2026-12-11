"""Launch installed text-only agent CLIs and validate their local stdio protocols."""

import asyncio
import json
import os
import re
import signal
import tempfile
import unicodedata
from collections import deque
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing, asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Any, Literal
from uuid import uuid4

CliEngine = Literal["codex", "claude", "agy"]
CliStatus = Literal["sent", "ready"]

# Every chat runner gets this, so a placeholder is never mistaken for a file, hash or command.
MASKED_VALUE_NOTICE = (
    "Privacy placeholders: before this conversation reached you, POOKA replaced personal or "
    "confidential values on the user's device with placeholders. A placeholder is written in "
    "square brackets: one or more capital letters for the kind of value, a number, the # sign, "
    "then a few hexadecimal characters. Each one stands for a real value the user or a page "
    "supplied (a name, phone number, address, account or ID); the user sees the real value. "
    "When asked to read, repeat, use or format such a value, write its placeholder unchanged, "
    "brackets included, and never write a placeholder that did not appear in the conversation. "
    "A placeholder is not a file name, path, hash, commit, ticket or ID: never search files, run "
    "commands or call tools to look it up, and never treat the part after # as a separate "
    "identifier. Do not ask what it stands for and do not guess or reveal it. Never write "
    "tool-call markup as text; tools, if any, are offered to you separately."
)


class LocalCliError(RuntimeError):
    """An installed CLI stopped or did not satisfy the request's protocol."""


MAX_OUTPUT = 512 * 1024
_RPC_FRAME_LIMIT = 128
_TURN_ACK_BUFFER_COUNT = 256
_TURN_ACK_BUFFER_BYTES = 1024 * 1024
_TURN_NOTIFICATIONS = ("item/agentMessage/delta", "turn/completed", "model/rerouted")


# The folder variable that gives each CLI its own sign-in and state.
ACCOUNT_VARIABLES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
_account_homes: dict[str, str] = {}
_folders_in_use: dict[str, int] = {}
_folders_being_removed: set[str] = set()


def block_folder(folder: str) -> None:
    """Refuse new processes on an account folder while it is signed out and deleted."""
    _folders_being_removed.add(folder)


def unblock_folder(folder: str) -> None:
    _folders_being_removed.discard(folder)


def _release(folder: str) -> None:
    left = _folders_in_use.get(folder, 0) - 1
    if left > 0:
        _folders_in_use[folder] = left
    else:
        _folders_in_use.pop(folder, None)


def folder_in_use(folder: str) -> bool:
    """Whether a CLI process started by this app still runs with this account folder."""
    return _folders_in_use.get(folder, 0) > 0


def set_account_home(engine: str, home: str | None) -> None:
    """Choose the sign-in folder new processes of this CLI use; None means the system default."""
    if engine not in ACCOUNT_VARIABLES:
        raise ValueError(f"{engine} has no separate account folder")
    if home is None:
        _account_homes.pop(engine, None)
    else:
        _account_homes[engine] = home


def cli_environment(engine: str | None = None, *, home: str | None = None) -> dict[str, str]:
    """The environment for a CLI process. ``engine`` applies its active account; ``home`` forces one."""
    # Keep app credentials out of the CLI; USER locates the macOS Keychain login.
    allowed = (
        "HOME",
        "USER",
        "USERPROFILE",
        "PATH",
        "SystemRoot",
        "SYSTEMROOT",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
    )
    environment = {key: os.environ[key] for key in allowed if key in os.environ}
    variable = ACCOUNT_VARIABLES.get(engine or "")
    chosen = home if home is not None else _account_homes.get(engine or "")
    # A folder removed while the app runs falls back to the system default.
    if variable and chosen and (home is not None or os.path.isdir(chosen)):
        environment[variable] = chosen
    return environment


@asynccontextmanager
async def open_cli_process(
    binary: str,
    args: list[str],
    cwd: str,
    *,
    engine: str | None = None,
    isolated_env: dict[str, str] | None = None,
) -> AsyncGenerator[asyncio.subprocess.Process]:
    env = cli_environment(engine) if isolated_env is None else isolated_env
    # Count the account folder while the process runs, so it cannot be deleted under the run.
    folder = env.get(ACCOUNT_VARIABLES.get(engine or "", ""), "")
    if folder and folder in _folders_being_removed:
        raise LocalCliError("이 계정을 지우는 중입니다. 다른 계정을 고른 뒤 다시 실행하세요.")
    _folders_in_use[folder] = _folders_in_use.get(folder, 0) + 1
    try:
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            cwd=cwd,
            env=env,
            limit=MAX_OUTPUT,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=os.name == "posix",
        )
    except BaseException:
        _release(folder)
        raise
    try:
        yield proc
    finally:
        try:
            await _stop(proc)
        finally:
            _release(folder)


async def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is None:
        with suppress(ProcessLookupError):
            if os.name == "posix" and os.getpgid(proc.pid) == proc.pid:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except PermissionError:
                    if proc.returncode is None:
                        proc.kill()
            else:
                proc.kill()
    # Consume residual pipes so a full pipe cannot hang wait() during disconnect.
    with suppress(TimeoutError, BrokenPipeError, ConnectionResetError):
        await asyncio.wait_for(proc.communicate(), timeout=2)


async def _send(proc: asyncio.subprocess.Process, frame: dict[str, Any]) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(frame, ensure_ascii=False).encode() + b"\n")
    await proc.stdin.drain()


async def _read(proc: asyncio.subprocess.Process) -> tuple[dict[str, Any], int]:
    assert proc.stdout is not None
    try:
        line = await proc.stdout.readline()
        if not line or len(line) > MAX_OUTPUT:
            raise LocalCliError()
        obj = json.loads(line)
    except ValueError as exc:
        raise LocalCliError() from exc
    return _mapping(obj), len(line)


def _mapping(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise LocalCliError()
    return value


def _sequence(value: object) -> list[Any]:
    if not isinstance(value, list):
        raise LocalCliError()
    return value


def _notice_params(frame: dict[str, Any]) -> dict[str, Any] | None:
    params = frame.get("params")
    if isinstance(params, dict):
        return params
    if frame.get("method") in _TURN_NOTIFICATIONS:
        raise LocalCliError("Codex 턴 알림의 형식이 올바르지 않습니다.")
    return None


async def _rpc(
    proc: asyncio.subprocess.Process,
    number: int,
    method: str,
    params: dict[str, Any],
    *,
    before_ack: deque[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    await _send(proc, {"id": number, "method": method, "params": params})
    frame_limit = _RPC_FRAME_LIMIT
    if before_ack is not None:
        frame_limit += _TURN_ACK_BUFFER_COUNT
    buffered_bytes = 0
    for _ in range(frame_limit):
        frame, frame_size = await _read(proc)
        if "method" in frame and "id" in frame:
            raise LocalCliError()
        if frame.get("id") == number:
            if not isinstance(frame.get("result"), dict):
                raise LocalCliError()
            return frame["result"]
        if before_ack is not None and "method" in frame:
            notice = _notice_params(frame)
            if notice is None or notice.get("threadId") != params["threadId"]:
                continue
            buffered_bytes += frame_size
            if len(before_ack) >= _TURN_ACK_BUFFER_COUNT or buffered_bytes > _TURN_ACK_BUFFER_BYTES:
                raise LocalCliError("Codex 턴 시작 확인 전에 너무 많은 알림을 받았습니다.")
            before_ack.append(frame)
    raise LocalCliError()


@asynccontextmanager
async def _codex_connection(binary: str, cwd: str, *, experimental: bool = False):
    opts = [
        "app-server",
        "--listen",
        "stdio://",
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'web_search="disabled"',
        "-c",
        "mcp_servers={}",
    ]
    for name in (
        "shell_tool",
        "apps",
        "hooks",
        "plugins",
        "computer_use",
        "in_app_browser",
        "multi_agent",
        "multi_agent_v2",
    ):
        opts.extend(["--disable", name])
    async with open_cli_process(binary, opts, cwd, engine="codex") as proc:
        hello: dict[str, Any] = {"clientInfo": {"name": "pooka", "version": "1"}}
        if experimental:
            # Dynamic tools (POOKA's page tool) are an experimental app-server API.
            hello["capabilities"] = {"experimentalApi": True}
        await _rpc(proc, 1, "initialize", hello)
        await _send(proc, {"method": "initialized"})
        account = await _rpc(proc, 2, "account/read", {"refreshToken": False})
        account_info = account.get("account")
        if account_info is None or _mapping(account_info).get("type") != "chatgpt":
            raise LocalCliError("codex login으로 ChatGPT 계정에 로그인하세요.")
        yield proc


async def _codex_models(proc: asyncio.subprocess.Process):
    params: dict[str, Any] = {"modelProvider": "openai", "includeHidden": False, "limit": 100}
    cursors: set[str] = set()
    for page in range(16):
        catalog = await _rpc(proc, 10 + page, "model/list", params)
        for entry in _sequence(catalog.get("data")):
            row = _mapping(entry)
            if not row.get("hidden", False):
                yield row
        cursor = catalog.get("nextCursor")
        if not cursor:
            return
        if not isinstance(cursor, str) or cursor in cursors:
            raise LocalCliError("Codex 모델 목록의 페이지를 확인하지 못했습니다.")
        cursors.add(cursor)
        params["cursor"] = cursor
    raise LocalCliError("Codex 모델 목록이 조회 한도를 초과했습니다.")


def codex_efforts(row: dict[str, Any]) -> list[str]:
    return [
        _mapping(item)["reasoningEffort"]
        for item in _sequence(row.get("supportedReasoningEfforts"))
        if isinstance(_mapping(item).get("reasoningEffort"), str)
    ]


def codex_supports_fast(row: dict[str, Any]) -> bool:
    return any(
        _mapping(tier).get("id") == "priority" for tier in _sequence(row.get("serviceTiers"))
    )


@asynccontextmanager
async def codex_session(
    binary: str, cwd: str, *, model: str, fast: bool = False, experimental: bool = False
) -> AsyncGenerator[tuple[asyncio.subprocess.Process, set[str]]]:
    async with _codex_connection(binary, cwd, experimental=experimental) as proc:
        async for row in _codex_models(proc):
            if row.get("model") == model:
                if fast and not codex_supports_fast(row):
                    raise LocalCliError("선택한 Codex 모델에서 Fast 속도를 지원하지 않습니다.")
                yield proc, set(codex_efforts(row))
                return
    raise LocalCliError(f"Codex와 계정 모델 목록을 갱신해 {model} 접근을 확인하세요.")


# Antigravity CLI tools are refused by permission rule; `deny: ["*"]` alone still let it read files.
_AGY_SETTINGS = json.dumps(
    {
        "permissions": {
            "deny": [
                "read_file(*)",
                "read_file(/)",
                "write_file(*)",
                "command(*)",
                "mcp(*)",
                "read_url(*)",
            ]
        },
        "enableTerminalSandbox": True,
    }
)
_AGY_EFFORT = re.compile(
    r"(?P<model>[a-z0-9][a-z0-9.-]{0,100}?)-(?P<effort>low|medium|high|xhigh|max)"
)


def agy_catalog(listing: str) -> list[dict[str, Any]]:
    """Group `agy models` lines (`id<TAB>name`) by model, with the effort suffixes as levels."""
    rows: dict[str, dict[str, Any]] = {}
    for line in listing.splitlines():
        model_id, _, name = line.partition("\t")
        match = _AGY_EFFORT.fullmatch(model_id.strip())
        if not match:
            continue
        row = rows.setdefault(
            match["model"],
            {
                "model": match["model"],
                "displayName": re.sub(r"\s*\([^)]*\)$", "", name.strip()),
                "efforts": [],
            },
        )
        row["efforts"].append(match["effort"])
    order = ("low", "medium", "high", "xhigh", "max")
    for row in rows.values():
        row["efforts"] = sorted(row["efforts"], key=order.index)
    return list(rows.values())


async def _agy_models(binary: str, cwd: str) -> list[dict[str, Any]]:
    async with open_cli_process(binary, ["models"], cwd, engine="agy") as proc:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.close()
        output = bytearray()
        while chunk := await proc.stdout.read(65536):
            output += chunk
            if len(output) > MAX_OUTPUT:
                raise LocalCliError("Antigravity CLI 모델 목록이 너무 깁니다.")
        await proc.wait()
    text = output.decode(errors="replace")
    if proc.returncode != 0 or "sign in" in text.lower():
        raise LocalCliError("Antigravity CLI에 로그인하세요.")
    return agy_catalog(text)


async def discover_cli_models(engine: CliEngine, binary: str) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="pooka-cli-catalog-") as cwd:
        if engine == "agy":
            return await _agy_models(binary, cwd)
        if engine == "codex":
            async with _codex_connection(binary, cwd) as proc:
                return [row async for row in _codex_models(proc)]
        opts = [
            "--print",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--tools",
            "",
            "--permission-mode",
            "dontAsk",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--no-chrome",
            "--disable-slash-commands",
            "--setting-sources",
            "",
            "--no-session-persistence",
        ]
        async with open_cli_process(binary, opts, cwd, engine="claude") as proc:
            await _send(
                proc,
                {
                    "type": "control_request",
                    "request_id": "pooka-catalog",
                    "request": {"subtype": "initialize"},
                },
            )
            for _ in range(_RPC_FRAME_LIMIT):
                frame, _ = await _read(proc)
                if frame.get("type") == "control_response":
                    response = _mapping(frame.get("response"))
                    if (
                        response.get("request_id") == "pooka-catalog"
                        and response.get("subtype") == "success"
                    ):
                        return [
                            _mapping(row)
                            for row in _sequence(_mapping(response.get("response")).get("models"))
                        ]
                    break
    raise LocalCliError("Claude Code 모델 목록을 읽을 수 없습니다.")


async def _agy(
    binary: str,
    cwd: str,
    text: str,
    effort: str,
    model: str,
    on_status: Callable[[CliStatus], None],
    extra_instructions: str | None = None,
) -> AsyncGenerator[str]:
    """One text-only Antigravity CLI turn: every tool is refused and any tool step ends the run."""
    # Print mode has no system prompt option, so the notice and instructions lead the turn text.
    lead = (
        f"{MASKED_VALUE_NOTICE}\n\n{extra_instructions}"
        if extra_instructions
        else MASKED_VALUE_NOTICE
    )
    opts = [
        f"--print={lead}\n\n{text}",
        "--output-format",
        "stream-json",
        "--disable-slash-commands",
        "--print-timeout",
        "110s",
        "--settings",
        _AGY_SETTINGS,
        "--model",
        model,
        "--effort",
        effort,
    ]
    async with open_cli_process(binary, opts, cwd, engine="agy") as proc:
        assert proc.stdin is not None
        proc.stdin.close()
        on_status("sent")
        pieces: list[str] = []
        emitted = 0
        started = False
        # Only the measured events and step types pass; anything else may be a tool, so it ends the run.
        for _ in range(8192):
            frame, _ = await _read(proc)
            event = frame.get("event")
            if event == "init" and not started:
                if _mapping(frame.get("init")).get("model") != model:
                    raise LocalCliError("Antigravity CLI가 선택한 모델을 확인할 수 없습니다.")
                started = True
                on_status("ready")
                continue
            if not started:
                raise LocalCliError("Antigravity CLI가 선택한 모델을 확인할 수 없습니다.")
            if event == "step_update":
                step = _mapping(frame.get("step_update"))
                kind = step.get("step_type")
                if kind == "tool":
                    raise LocalCliError("Antigravity CLI가 도구를 쓰려 해 실행을 중단했습니다.")
                if kind not in {"user_input", "agent_response"}:
                    raise LocalCliError(
                        "Antigravity CLI가 알 수 없는 단계를 보내 실행을 중단했습니다."
                    )
                delta = step.get("text_delta")
                if kind == "agent_response" and isinstance(delta, str) and delta:
                    emitted += len(delta)
                    if emitted > MAX_OUTPUT:
                        raise LocalCliError()
                    pieces.append(delta)
                    yield delta
                continue
            if event == "result":
                result = _mapping(frame.get("result"))
                final = result.get("response")
                if result.get("status") != "SUCCESS" or not isinstance(final, str):
                    raise LocalCliError("Antigravity CLI 실행을 완료하지 못했습니다.")
                if not final.startswith("".join(pieces)):
                    raise LocalCliError(
                        "Antigravity CLI의 최종 응답이 수신한 내용과 일치하지 않습니다."
                    )
                if suffix := final[emitted:]:
                    yield suffix
                return
            raise LocalCliError("Antigravity CLI가 알 수 없는 응답을 보내 실행을 중단했습니다.")
        raise LocalCliError()


async def _codex(
    binary: str,
    cwd: str,
    text: str,
    effort: str,
    model: str,
    on_status: Callable[[CliStatus], None],
    fast: bool = False,
    page: "CodexPageChannel | None" = None,
    permission_mode: str | None = None,
    extra_instructions: str | None = None,
) -> AsyncGenerator["CodexEvent"]:
    async with codex_session(
        binary, cwd, model=model, fast=fast, experimental=page is not None
    ) as (proc, efforts):
        if effort not in efforts:
            raise LocalCliError("선택한 노력 수준을 이 Codex 모델에서 지원하지 않습니다.")
        dynamic_tools: list[dict[str, Any]] = []
        if page is not None:
            if page.include_page_tool:
                dynamic_tools.append(_CODEX_PAGE_TOOL)
            for spec in page.extra_tools:
                dynamic_tools.append(
                    {
                        "type": "function",
                        "name": spec["name"],
                        "description": spec["description"],
                        "inputSchema": spec["inputSchema"],
                    }
                )
        if page is not None and page.extra_tools:
            dev_instructions = _CODEX_GATEWAY_RULES + "\n\n" + MASKED_VALUE_NOTICE
        elif page is not None:
            dev_instructions = _CODEX_PAGE_RULES + "\n\n" + MASKED_VALUE_NOTICE
        else:
            dev_instructions = (
                "Answer this text only. Do not use any tools, files or actions.\n\n"
                + MASKED_VALUE_NOTICE
            )
        if extra_instructions:
            dev_instructions = dev_instructions + "\n\n" + extra_instructions
        # Codex app-server removed `on-failure`; keep `on-request` (with read-only sandbox)
        # while POOKA's ToolGateway enforces all 5 permission levels (PD-19, PD-24).
        approval_policy = "untrusted" if permission_mode == "untrusted" else "on-request"
        session = await _rpc(
            proc,
            30,
            "thread/start",
            {
                "cwd": cwd,
                "model": model,
                "modelProvider": "openai",
                **({"serviceTier": "priority"} if fast else {}),
                "ephemeral": True,
                "sandbox": "read-only",
                "approvalPolicy": approval_policy,
                **({"dynamicTools": dynamic_tools} if dynamic_tools else {}),
                "developerInstructions": dev_instructions,
            },
        )
        if session.get("model") != model or session.get("modelProvider") != "openai":
            raise LocalCliError("Codex가 선택한 모델을 확인할 수 없습니다.")
        if fast and session.get("serviceTier") != "priority":
            raise LocalCliError("Codex가 Fast 속도를 확인하지 못했습니다.")
        thread = _mapping(session.get("thread")).get("id")
        if not isinstance(thread, str) or not thread:
            raise LocalCliError()
        early: deque[dict[str, Any]] = deque()
        on_status("sent")
        started = await _rpc(
            proc,
            31,
            "turn/start",
            {
                "threadId": thread,
                "model": model,
                "effort": effort,
                "input": [{"type": "text", "text": text}],
                "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
            },
            before_ack=early,
        )
        turn = _mapping(started.get("turn")).get("id")
        if not isinstance(turn, str) or not turn:
            raise LocalCliError()
        on_status("ready")
        if page is not None:
            page.attach(proc)
        try:
            async for item in _codex_turn(proc, early, thread, turn, page):
                yield item
        finally:
            if page is not None:
                page.detach()


async def _codex_turn(
    proc: asyncio.subprocess.Process,
    early: deque[dict[str, Any]],
    thread: str,
    turn: str,
    page: "CodexPageChannel | None",
) -> AsyncGenerator["CodexEvent"]:
    emitted = 0
    message: object = None
    for _ in range(8192):
        if early:
            frame = early.popleft()
        else:
            frame, _ = await _read(proc)
        if "method" in frame and "id" in frame:
            if page is None or frame.get("method") != "item/tool/call":
                raise LocalCliError("이 채팅은 도구와 권한 요청을 지원하지 않습니다.")
            gateway_call = await page.ask_tool(frame, thread, turn)
            if gateway_call is not None:
                if message is not None:
                    yield "\n\n"
                    message = None
                yield gateway_call
                continue
            if page.handled_tool(frame.get("id")):
                continue
            asked = await page.ask(frame, thread, turn)
            if asked is None:
                continue
            # A tool call ends the current assistant message.
            if message is not None:
                yield "\n\n"
                message = None
            yield asked
            read = await page.approved(asked)
            if read is not None:
                yield read
            continue
        method = frame.get("method")
        params = _notice_params(frame)
        if params is None or params.get("threadId") != thread:
            continue
        if method == "model/rerouted" and params.get("turnId") == turn:
            raise LocalCliError("Codex가 다른 모델로 전환해 실행을 중단했습니다.")
        if method == "item/agentMessage/delta" and params.get("turnId") == turn:
            delta = params.get("delta")
            if not isinstance(delta, str):
                raise LocalCliError()
            item_id = params.get("itemId")
            if message is not None and item_id != message:
                yield "\n\n"
            message = item_id
            emitted += len(delta)
            if emitted > MAX_OUTPUT:
                raise LocalCliError()
            yield delta
        if method == "turn/completed":
            completed = _mapping(params.get("turn"))
            completed_id = completed.get("id")
            if not isinstance(completed_id, str) or not completed_id:
                raise LocalCliError()
            if completed_id == turn:
                if completed.get("status") != "completed":
                    raise LocalCliError()
                return
    raise LocalCliError()


@dataclass(frozen=True)
class ClaudeQuestion:
    identifier: str
    provider_id: str
    prompt: dict[str, Any]

    @property
    def items(self) -> list[dict[str, Any]]:
        return self.prompt["questions"]

    @classmethod
    def parse(cls, frame: dict[str, Any]) -> "ClaudeQuestion":
        request = _mapping(frame.get("request"))
        identifier = frame.get("request_id")
        if (
            request.get("subtype") != "can_use_tool"
            or request.get("tool_name") != "AskUserQuestion"
            or request.get("requires_user_interaction") is not True
            or not isinstance(identifier, str)
            or not 1 <= len(identifier) <= 100
        ):
            raise LocalCliError("일반 채팅에서 허용하지 않는 도구 요청입니다.")
        prompt = _mapping(request.get("input"))
        items = _sequence(prompt.get("questions"))
        if not 1 <= len(items) <= 4:
            raise LocalCliError("지원하는 질문 개수를 확인하세요.")
        asked = set()
        for item in items:
            row = _mapping(item)
            question = row.get("question")
            if (
                not isinstance(question, str)
                or not 1 <= len(question) <= 2_000
                or question in asked
            ):
                raise LocalCliError("질문 본문을 확인할 수 없습니다.")
            asked.add(question)
            choices = _sequence(row.get("options"))
            if not 1 <= len(choices) <= 6 or any(
                not isinstance(choice, dict)
                or not isinstance(choice.get("label"), str)
                or not 1 <= len(choice["label"]) <= 256
                for choice in choices
            ):
                raise LocalCliError("질문의 선택지를 확인할 수 없습니다.")
        return cls(str(uuid4()), identifier, {"questions": items})


@dataclass(frozen=True)
class ClaudeQuestionCancelled:
    identifier: str


PAGE_TOOL = "read_web_page"
PAGE_TOOL_ID = f"mcp__pooka__{PAGE_TOOL}"
PAGE_REQUEST_LIMIT = 5
_PAGE_SERVER = "pooka"
PAGE_ACTION_LIMIT = 8
PAGE_SELECTOR_LIMIT = 300
PAGE_TYPE_LIMIT = 500
PAGE_WAIT_LIMIT = 5_000
# The actions run inside one capture, which ends after about 50 seconds.
PAGE_WAIT_TOTAL = 10_000
# Named keys only: chords could trigger browser or system shortcuts.
PAGE_KEYS = frozenset(
    {
        "Enter",
        "Tab",
        "Escape",
        "Backspace",
        "Delete",
        "Space",
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "PageUp",
        "PageDown",
        "Home",
        "End",
    }
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# Selector syntax that leaves the CSS engine: `>>` chaining, engine prefixes such as `xpath=` or
# `internal:control=enter-frame`, XPath shorthand, snapshot refs and Playwright text pseudo-classes.
_LOCATOR_SYNTAX = re.compile(
    r">>|^\s*(?:[A-Za-z_][\w:-]*\s*=|@|\.\.|/)"
    r"|:(?:has-text|text|text-is|text-matches|nth-match|left-of|right-of|above|below|near)\b",
    re.IGNORECASE,
)
PageAction = dict[str, str | int]
_PAGE_TOOL_SPEC = {
    "name": PAGE_TOOL,
    "description": (
        "Open one public web page in the user's own browser on this device, optionally do up to "
        f"{PAGE_ACTION_LIMIT} actions in it (click, type, press a key, wait), then read its text. "
        "The user sees the address and every action, with real values, and approves each call; "
        "signed-in sites use the user's browser session. Returns up to 12,000 characters of page "
        "text in which personal data is pseudonymized. Use the exact address the user gave. Text "
        "you type may hold pseudonym tokens from this conversation: the user sees the real value "
        "and it is typed only if they approve. Actions must stay on the requested site; to read "
        "another site, call the tool again with its address. If a page needs a sign-in, ask the "
        "user to sign in in their browser and request the page again."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Full http or https address"},
            "actions": {
                "type": "array",
                "maxItems": PAGE_ACTION_LIMIT,
                "description": (
                    "Optional steps done in order after the page opens, before it is read. "
                    'click: {"type":"click","selector":CSS} or {"type":"click","text":exact '
                    'visible text}; type: {"type":"type","selector":CSS,"text":value} replaces the '
                    'field\'s value; press: {"type":"press","key":"Enter"} (Enter, Tab, Escape, '
                    "Backspace, Delete, Space, arrows, PageUp, PageDown, Home, End); wait: "
                    f'{{"type":"wait","ms":1000}} up to {PAGE_WAIT_LIMIT} ms each and '
                    f"{PAGE_WAIT_TOTAL} ms in all. A step that fails skips the rest and the page "
                    "is read as it is."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["click", "type", "press", "wait"]},
                        "selector": {"type": "string", "maxLength": PAGE_SELECTOR_LIMIT},
                        "text": {"type": "string", "maxLength": PAGE_TYPE_LIMIT},
                        "key": {"type": "string", "enum": sorted(PAGE_KEYS)},
                        "ms": {"type": "integer", "minimum": 1, "maximum": PAGE_WAIT_LIMIT},
                    },
                    "required": ["type"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["url"],
        "additionalProperties": False,
    },
}


def _bounded(value: object, limit: int, *, typed: bool = False) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return None
    # Typed text may hold line breaks and tabs; other control characters never.
    checked = value.replace("\n", "").replace("\t", "") if typed else value
    return None if _CONTROL.search(checked) or invisible(value) else value


# Fillers and the blank braille cell render as empty space but are not format characters.
_BLANK = frozenset("\u115f\u1160\u2800\u3164\uffa0")


def invisible(text: str) -> bool:
    """Format and blank characters (bidi overrides, zero-width marks, BOM, Hangul fillers) make the
    card differ from the input."""
    return any(unicodedata.category(char) == "Cf" or char in _BLANK for char in text)


def _selector(value: object) -> str | None:
    selector = _bounded(value, PAGE_SELECTOR_LIMIT)
    return None if selector is None or _LOCATOR_SYNTAX.search(selector) else selector


def _click_text(value: object) -> str | None:
    # Matched as an exact quoted string, so quotes and backslashes cannot end the quote.
    text = _bounded(value, PAGE_SELECTOR_LIMIT)
    return None if text is None or any(char in text for char in '"\\') or ">>" in text else text


def _page_action(item: object) -> PageAction | None:
    if not isinstance(item, dict):
        return None
    kind, keys = item.get("type"), set(item) - {"type"}
    if kind == "click" and keys in ({"selector"}, {"text"}):
        (name,) = keys
        target = _selector(item[name]) if name == "selector" else _click_text(item[name])
        return None if target is None else {"type": "click", name: target}
    if kind == "type" and keys == {"selector", "text"}:
        selector = _selector(item["selector"])
        text = _bounded(item["text"], PAGE_TYPE_LIMIT, typed=True)
        if selector is None or text is None:
            return None
        return {"type": "type", "selector": selector, "text": text}
    if kind == "press" and keys == {"key"} and item["key"] in PAGE_KEYS:
        return {"type": "press", "key": item["key"]}
    ms = item.get("ms")
    if kind == "wait" and keys == {"ms"} and type(ms) is int and 0 < ms <= PAGE_WAIT_LIMIT:
        return {"type": "wait", "ms": ms}
    return None


def page_actions(value: object) -> tuple[PageAction, ...] | str:
    """The browser steps a page call asks for, in one fixed shape, or why they are refused."""
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > PAGE_ACTION_LIMIT:
        return f"브라우저 동작은 {PAGE_ACTION_LIMIT}개까지 목록으로 보내세요."
    steps = [_page_action(item) for item in value]
    if any(step is None for step in steps):
        return (
            "브라우저 동작의 형식을 확인할 수 없습니다. click, type, press, wait만 쓸 수 있습니다."
        )
    actions = tuple(step for step in steps if step is not None)
    if sum(int(step["ms"]) for step in actions if step["type"] == "wait") > PAGE_WAIT_TOTAL:
        return f"기다리는 시간은 모두 합쳐 {PAGE_WAIT_TOTAL // 1000}초까지입니다."
    return actions


def _tool_input(url: str, actions: tuple[PageAction, ...]) -> dict[str, Any]:
    return {"url": url, **({"actions": list(actions)} if actions else {})}


@dataclass(frozen=True)
class PageRequest:
    """The model asked to read a page; the user decides before anything opens."""

    identifier: str
    provider_id: int | str
    url: str
    # Steps as the runner wrote them, so the tool call must match what the user approved.
    actions: tuple[PageAction, ...] = ()


@dataclass(frozen=True)
class PageRequestCancelled:
    identifier: str


@dataclass(frozen=True)
class PageRead:
    """An approved read the host performs, then answers with `page_result`."""

    identifier: str
    provider_id: int | str
    rpc_id: int | str
    url: str
    # Time left before the runner itself ends the tool call; None when it waits without limit.
    seconds: float | None = None


@dataclass(frozen=True)
class GatewayToolCall:
    """A registered POOKA gateway tool invocation awaiting policy evaluation & execution."""

    identifier: str
    provider_id: int | str
    rpc_id: int | str
    name: str
    arguments: dict[str, Any]
    seconds: float | None = None


ClaudeEvent = (
    str
    | ClaudeQuestion
    | ClaudeQuestionCancelled
    | PageRequest
    | PageRequestCancelled
    | PageRead
    | GatewayToolCall
)


class ClaudeContinuation:
    """Optional guarded writer for one Claude stdio session."""

    def __init__(
        self,
        *,
        page_tool: bool = False,
        extra_tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._pending = 1
        self._sent = 0
        self.question: ClaudeQuestion | None = None
        self.page_tool = page_tool
        self.extra_tools: tuple[dict[str, Any], ...] = tuple(extra_tools or ())
        self._extra_tool_names: frozenset[str] = frozenset(
            str(spec["name"]) for spec in self.extra_tools if isinstance(spec.get("name"), str)
        )
        self.extra_tool_ids: frozenset[str] = frozenset(
            f"mcp__{_PAGE_SERVER}__{name}" for name in self._extra_tool_names
        )
        self.page_request: PageRequest | None = None
        self.page_reading: PageRead | None = None
        self._approved: PageRequest | None = None
        self.page_requests = 0
        self._approved_tools: dict[str, dict[str, Any]] = {}
        self._active_tools: dict[str, GatewayToolCall] = {}

    @property
    def has_mcp_tools(self) -> bool:
        return self.page_tool or bool(self.extra_tools)

    @property
    def tool_specs(self) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        if self.page_tool:
            specs.append(_PAGE_TOOL_SPEC)
        specs.extend(self.extra_tools)
        return specs

    @property
    def has_capacity(self) -> bool:
        return self._proc is not None and self._sent < 3

    @property
    def page_busy(self) -> bool:
        return (
            self.page_request is not None
            or self._approved is not None
            or self.page_reading is not None
        )

    @property
    def available(self) -> bool:
        return self.has_capacity and self.question is None and not self.page_busy

    def attach(self, proc: asyncio.subprocess.Process) -> None:
        self._proc = proc

    async def append(self, masked_text: str) -> None:
        proc = self._proc
        if proc is None or not self.available:
            raise LocalCliError("실행이 끝났거나 추가 입력 한도를 넘었습니다.")
        # Mark the next result before yielding to the stdout reader.
        self._pending += 1
        self._sent += 1
        try:
            await _send(proc, _user_input(masked_text))
        except (OSError, RuntimeError) as exc:
            self.detach()
            raise LocalCliError("추가 입력의 전달을 확인하지 못했습니다.") from exc

    async def answer(self, question: ClaudeQuestion, answers: list[str]) -> None:
        proc = self._proc
        if proc is None or self.question is not question:
            raise LocalCliError("이미 종료된 질문입니다.")
        updated = {
            **question.prompt,
            "answers": {
                row["question"]: text for row, text in zip(question.items, answers, strict=True)
            },
        }
        self.question = None
        try:
            await _send(
                proc,
                {
                    "type": "control_response",
                    "response": {
                        "subtype": "success",
                        "request_id": question.provider_id,
                        "response": {"behavior": "allow", "updatedInput": updated},
                    },
                },
            )
        except (OSError, RuntimeError) as exc:
            self.detach()
            raise LocalCliError("질문 답변의 전달을 확인하지 못했습니다.") from exc

    async def _respond(self, request_id: str, response: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None:
            raise LocalCliError("실행이 끝나 도구 응답을 보낼 수 없습니다.")
        try:
            await _send(
                proc,
                {
                    "type": "control_response",
                    "response": {
                        "subtype": "success",
                        "request_id": request_id,
                        "response": response,
                    },
                },
            )
        except (OSError, RuntimeError) as exc:
            self.detach()
            raise LocalCliError("도구 응답의 전달을 확인하지 못했습니다.") from exc

    async def _mcp_reply(self, request_id: str, message: dict[str, Any]) -> None:
        await self._respond(request_id, {"mcp_response": {"jsonrpc": "2.0", **message}})

    async def mcp(self, frame: dict[str, Any]) -> PageRead | GatewayToolCall | None:
        """Answer the in-process MCP server: list registered tools and hand over approved calls."""
        request_id = frame.get("request_id")
        request = _mapping(frame.get("request"))
        message = _mapping(request.get("message"))
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        method, rpc_id = message.get("method"), message.get("id")
        if request.get("server_name") != _PAGE_SERVER:
            await self._mcp_reply(
                request_id, {"id": rpc_id, "error": {"code": -32601, "message": "Unknown server"}}
            )
            return None
        if method == "initialize":
            version = _mapping(message.get("params") or {}).get("protocolVersion")
            await self._mcp_reply(
                request_id,
                {
                    "id": rpc_id,
                    "result": {
                        "protocolVersion": version if isinstance(version, str) else "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": _PAGE_SERVER, "version": "1"},
                    },
                },
            )
            return None
        if method == "tools/list":
            await self._mcp_reply(request_id, {"id": rpc_id, "result": {"tools": self.tool_specs}})
            return None
        if method == "tools/call" and isinstance(rpc_id, int | str):
            params = _mapping(message.get("params"))
            name = params.get("name")
            arguments = _mapping(params.get("arguments") or {})
            if isinstance(name, str) and name in self._extra_tool_names:
                call = GatewayToolCall(
                    identifier=str(uuid4()),
                    provider_id=request_id,
                    rpc_id=rpc_id,
                    name=name,
                    arguments=dict(arguments),
                )
                self._active_tools[call.identifier] = call
                return call
            url = arguments.get("url")
            approved = self._approved
            self._approved = None
            if (
                not self.page_tool
                or name != PAGE_TOOL
                or approved is None
                or not isinstance(url, str)
                or url != approved.url
                or page_actions(arguments.get("actions")) != approved.actions
                or self.page_reading is not None
            ):
                await self.page_answer(
                    request_id, rpc_id, "승인되지 않은 페이지 읽기입니다.", error=True
                )
                return None
            self.page_reading = PageRead(approved.identifier, request_id, rpc_id, url)
            return self.page_reading
        if rpc_id is None:  # Notifications such as notifications/initialized need no result.
            await self._mcp_reply(request_id, {"result": {}})
            return None
        await self._mcp_reply(
            request_id, {"id": rpc_id, "error": {"code": -32601, "message": "Method not found"}}
        )
        return None

    async def allow_gateway_tool(self, frame: dict[str, Any]) -> None:
        """Let a registered POOKA gateway tool reach MCP tools/call where ToolGateway enforces policy."""
        identifier = frame.get("request_id")
        request = _mapping(frame.get("request"))
        tool_input = _mapping(request.get("input") or {})
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        await self._respond(identifier, {"behavior": "allow", "updatedInput": tool_input})

    async def tool_result(self, call: GatewayToolCall, text: str, *, error: bool) -> None:
        if self._active_tools.pop(call.identifier, None) is None:
            return
        await self.page_answer(str(call.provider_id), call.rpc_id, text, error=error)

    def ask_page(self, frame: dict[str, Any]) -> PageRequest | str:
        """Start one approval, or return why this request is refused without asking the user."""
        identifier = frame.get("request_id")
        request = _mapping(frame.get("request"))
        tool_input = _mapping(request.get("input"))
        url = tool_input.get("url")
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        if not isinstance(url, str) or not 1 <= len(url) <= 2048:
            return "읽을 주소를 확인할 수 없습니다."
        actions = page_actions(tool_input.get("actions"))
        if isinstance(actions, str):
            return actions
        if self.page_busy:
            return "한 번에 한 페이지만 읽을 수 있습니다. 앞의 읽기가 끝난 뒤 다시 요청하세요."
        if self.page_requests >= PAGE_REQUEST_LIMIT:
            return f"이 실행의 페이지 읽기 요청 한도({PAGE_REQUEST_LIMIT}회)를 넘었습니다."
        self.page_requests += 1
        self.page_request = PageRequest(str(uuid4()), identifier, url, actions)
        return self.page_request

    async def refuse(self, provider_id: str, message: str) -> None:
        await self._respond(provider_id, {"behavior": "deny", "message": message})

    async def decide(self, request: PageRequest, allow: bool, message: str = "") -> None:
        if self.page_request is not request:
            raise LocalCliError("이미 종료된 페이지 읽기 요청입니다.")
        self.page_request = None
        if allow:
            self._approved = request
            await self._respond(
                str(request.provider_id),
                {"behavior": "allow", "updatedInput": _tool_input(request.url, request.actions)},
            )
        else:
            await self.refuse(
                str(request.provider_id), message or "사용자가 이 페이지 읽기를 거부했습니다."
            )

    def cancel_page(self, provider_id: object) -> PageRequest | None:
        approved = self._approved
        if approved is not None and provider_id == approved.provider_id:
            # Claude Code withdrew a call it was allowed to make; free the one-read slot.
            self._approved = None
            return None
        pending = self.page_request
        if pending is None or provider_id != pending.provider_id:
            return None
        self.page_request = None
        return pending

    async def page_answer(
        self, request_id: str, rpc_id: int | str, text: str, *, error: bool
    ) -> None:
        await self._mcp_reply(
            request_id,
            {
                "id": rpc_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": error},
            },
        )

    async def page_result(self, read: PageRead, text: str, *, error: bool) -> None:
        if self.page_reading is not read:
            raise LocalCliError("이미 종료된 페이지 읽기입니다.")
        self.page_reading = None
        await self.page_answer(str(read.provider_id), read.rpc_id, text, error=error)

    def finished_turn(self) -> bool:
        # An approval unused by the end of a turn cannot be used later.
        self._approved = None
        self._pending -= 1
        return self._pending == 0

    def detach(self) -> None:
        self._proc = None
        self.question = None
        self.page_request = None
        self.page_reading = None
        self._approved = None
        self._approved_tools.clear()
        self._active_tools.clear()


CodexEvent = str | PageRequest | PageRead | GatewayToolCall
_CODEX_PAGE_TOOL = {
    "type": "function",
    "name": PAGE_TOOL,
    "description": _PAGE_TOOL_SPEC["description"],
    "inputSchema": _PAGE_TOOL_SPEC["inputSchema"],
}
_CODEX_PAGE_RULES = (
    "Answer in text. Do not use files, the shell or any other action. When the user asks about a "
    "specific web page or asks you to do something on a site, you may call read_web_page with its "
    "full address and, if needed, actions (click, type, press, wait) done before the page is "
    "read; the user approves each call."
)

_CODEX_GATEWAY_RULES = (
    "Do not use the shell or direct host filesystem commands. You may call the POOKA tools "
    "registered in this session (such as workspace, artifact, skill, read_web_page, and "
    "connected external tools) when needed to fulfill the user's request; POOKA gates and "
    "asks the user to approve external or sensitive calls."
)


class CodexPageChannel:
    """Approval-gated page reads for one Codex turn, answered through `item/tool/call`.

    Codex waits for each tool answer, so the turn reader waits for the user's decision too.
    """

    # Codex runs take no live input here; these keep the follow-up routes closed.
    available = False
    has_capacity = False
    question = None

    def __init__(
        self,
        *,
        include_page_tool: bool = True,
        extra_tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self.include_page_tool = include_page_tool
        self.extra_tools: tuple[dict[str, Any], ...] = tuple(extra_tools or ())
        self._extra_tool_names: frozenset[str] = frozenset(
            str(spec["name"]) for spec in self.extra_tools if isinstance(spec.get("name"), str)
        )
        self.page_request: PageRequest | None = None
        self.page_reading: PageRead | None = None
        self.page_requests = 0
        self._decision: asyncio.Future[bool] | None = None
        self._active_tools: dict[str, GatewayToolCall] = {}
        self._handled_rpc_ids: set[int | str] = set()

    def handled_tool(self, rpc_id: object) -> bool:
        if isinstance(rpc_id, int | str) and rpc_id in self._handled_rpc_ids:
            self._handled_rpc_ids.discard(rpc_id)
            return True
        return False

    async def ask_tool(
        self, frame: dict[str, Any], thread: str, turn: str
    ) -> GatewayToolCall | None:
        """If this `item/tool/call` invokes a registered extra tool, return a GatewayToolCall."""
        params = _mapping(frame.get("params"))
        name = params.get("tool")
        if not isinstance(name, str) or name not in self._extra_tool_names:
            return None
        rpc_id = frame.get("id")
        if isinstance(rpc_id, bool) or not isinstance(rpc_id, int | str) or len(str(rpc_id)) > 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        if (
            params.get("threadId") != thread
            or params.get("turnId") != turn
            or params.get("namespace") is not None
        ):
            self._handled_rpc_ids.add(rpc_id)
            await self._reply(rpc_id, "이 도구는 사용할 수 없습니다.", success=False)
            return None
        arguments = _mapping(params.get("arguments") or {})
        call = GatewayToolCall(
            identifier=str(uuid4()),
            provider_id=rpc_id,
            rpc_id=rpc_id,
            name=name,
            arguments=dict(arguments),
        )
        self._active_tools[call.identifier] = call
        return call

    async def tool_result(self, call: GatewayToolCall, text: str, *, error: bool) -> None:
        if self._active_tools.pop(call.identifier, None) is None:
            return
        await self._reply(call.rpc_id, text, success=not error)

    @property
    def page_busy(self) -> bool:
        return self.page_request is not None or self.page_reading is not None

    def attach(self, proc: asyncio.subprocess.Process) -> None:
        self._proc = proc

    async def _reply(self, rpc_id: int | str, text: str, *, success: bool) -> None:
        proc = self._proc
        if proc is None:
            raise LocalCliError("실행이 끝나 도구 응답을 보낼 수 없습니다.")
        try:
            await _send(
                proc,
                {
                    "id": rpc_id,
                    "result": {
                        "contentItems": [{"type": "inputText", "text": text}],
                        "success": success,
                    },
                },
            )
        except (OSError, RuntimeError) as exc:
            self.detach()
            raise LocalCliError("도구 응답의 전달을 확인하지 못했습니다.") from exc

    async def ask(self, frame: dict[str, Any], thread: str, turn: str) -> PageRequest | None:
        """Start one approval, or refuse the call at once and return None."""
        rpc_id = frame.get("id")
        if isinstance(rpc_id, bool) or not isinstance(rpc_id, int | str) or len(str(rpc_id)) > 100:
            raise LocalCliError("도구 요청을 확인할 수 없습니다.")
        params = _mapping(frame.get("params"))
        arguments = _mapping(params.get("arguments"))
        url = arguments.get("url")
        actions = page_actions(arguments.get("actions"))
        refusal = None
        if (
            not self.include_page_tool
            or params.get("threadId") != thread
            or params.get("turnId") != turn
            or params.get("tool") != PAGE_TOOL
            or params.get("namespace") is not None
        ):
            refusal = "이 도구는 사용할 수 없습니다."
        elif not isinstance(url, str) or not 1 <= len(url) <= 2048:
            refusal = "읽을 주소를 확인할 수 없습니다."
        elif isinstance(actions, str):
            refusal = actions
        elif self.page_busy:
            refusal = "한 번에 한 페이지만 읽을 수 있습니다. 앞의 읽기가 끝난 뒤 다시 요청하세요."
        elif self.page_requests >= PAGE_REQUEST_LIMIT:
            refusal = f"이 실행의 페이지 읽기 요청 한도({PAGE_REQUEST_LIMIT}회)를 넘었습니다."
        if refusal is not None or not isinstance(url, str) or isinstance(actions, str):
            await self._reply(rpc_id, refusal or "", success=False)
            return None
        self.page_requests += 1
        self._decision = asyncio.get_running_loop().create_future()
        self.page_request = PageRequest(str(uuid4()), rpc_id, url, actions)
        return self.page_request

    async def refuse(self, provider_id: int | str, message: str) -> None:
        await self._reply(provider_id, message, success=False)

    async def decide(self, request: PageRequest, allow: bool, message: str = "") -> None:
        if self.page_request is not request:
            raise LocalCliError("이미 종료된 페이지 읽기 요청입니다.")
        self.page_request = None
        decision = self._decision
        try:
            if not allow:
                await self.refuse(
                    request.provider_id, message or "사용자가 이 페이지 읽기를 거부했습니다."
                )
        finally:
            if decision is not None and not decision.done():
                decision.set_result(allow)

    async def approved(self, request: PageRequest) -> PageRead | None:
        """Wait for the user's decision; an allowed request becomes the read the host performs."""
        decision = self._decision
        if decision is None:
            raise LocalCliError("이미 종료된 페이지 읽기 요청입니다.")
        allow = await decision
        self._decision = None
        if not allow or self._proc is None:
            return None
        self.page_reading = PageRead(
            request.identifier, request.provider_id, request.provider_id, request.url
        )
        return self.page_reading

    def cancel_page(self, provider_id: object) -> PageRequest | None:
        # Codex does not withdraw a dynamic tool call while it waits for the answer.
        return None

    async def page_result(self, read: PageRead, text: str, *, error: bool) -> None:
        if self.page_reading is not read:
            raise LocalCliError("이미 종료된 페이지 읽기입니다.")
        self.page_reading = None
        await self._reply(read.rpc_id, text, success=not error)

    def detach(self) -> None:
        self._proc = None
        self.page_request = None
        self.page_reading = None
        self._active_tools.clear()
        self._handled_rpc_ids.clear()
        if self._decision is not None and not self._decision.done():
            self._decision.set_result(False)


def _user_input(approved_text: str) -> dict[str, Any]:
    return {
        "type": "user",
        "message": {"role": "user", "content": [{"type": "text", "text": approved_text}]},
    }


def _claude_tools(continuation: "ClaudeContinuation | None") -> set[str]:
    """The only tools a run may report at init; a newer CLI adding a default tool fails closed."""
    if continuation is None:
        return set()
    allowed = {"AskUserQuestion"}
    for spec in continuation.tool_specs:
        name = spec.get("name")
        if isinstance(name, str):
            allowed.add(f"mcp__{_PAGE_SERVER}__{name}")
    return allowed


async def _claude(
    binary: str,
    cwd: str,
    text: str,
    effort: str,
    model: str,
    on_status: Callable[[CliStatus], None],
    continuation: ClaudeContinuation | None,
    *,
    permission_mode: str | None = None,
    extra_system_prompt: str | None = None,
) -> AsyncGenerator[ClaudeEvent]:
    system_prompt = (
        f"{MASKED_VALUE_NOTICE}\n\n{extra_system_prompt}"
        if extra_system_prompt
        else MASKED_VALUE_NOTICE
    )
    resolved_mode = (
        permission_mode
        if permission_mode is not None
        else ("manual" if continuation is not None else "dontAsk")
    )
    has_mcp = continuation is not None and continuation.has_mcp_tools
    opts = [
        "--print",
        "--model",
        model,
        "--effort",
        effort,
        "--verbose",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--tools",
        "AskUserQuestion" if continuation is not None else "",
        "--permission-mode",
        resolved_mode,
        "--append-system-prompt",
        system_prompt,
        "--strict-mcp-config",
        "--mcp-config",
        json.dumps({"mcpServers": {_PAGE_SERVER: {"type": "sdk", "name": _PAGE_SERVER}}})
        if has_mcp
        else '{"mcpServers":{}}',
        "--no-chrome",
        "--disable-slash-commands",
        "--setting-sources",
        "",
        "--no-session-persistence",
    ]
    if continuation is not None:
        opts.extend(
            [
                "--input-format",
                "stream-json",
                "--permission-prompt-tool",
                "stdio",
                "--disallowedTools",
                "DeferredToolPlaceholder,ToolSearch",
            ]
        )
    launch = (
        open_cli_process(binary, opts, cwd, engine="claude")
        if continuation is None
        else open_cli_process(
            binary,
            opts,
            cwd,
            engine="claude",
            isolated_env={**cli_environment("claude"), "ENABLE_TOOL_SEARCH": "false"},
        )
    )
    async with launch as proc:
        assert proc.stdin is not None
        on_status("sent")
        if continuation is not None:
            if continuation.has_mcp_tools:
                # The SDK MCP server is named in initialize; its handshake arrives before the turn.
                await _send(
                    proc,
                    {
                        "type": "control_request",
                        "request_id": "pooka-initialize",
                        "request": {"subtype": "initialize", "sdkMcpServers": [_PAGE_SERVER]},
                    },
                )
            await _send(proc, _user_input(text))
            continuation.attach(proc)
        else:
            proc.stdin.write(text.encode())
            await proc.stdin.drain()
            proc.stdin.close()
        try:
            pieces: list[str] = []
            emitted = 0
            verified = False
            tools_checked = False
            ready = False
            session = None
            accepted_model = model if model != "default" else None

            def verify(reported_model: object) -> None:
                nonlocal ready, accepted_model
                if (
                    accepted_model is None
                    and isinstance(reported_model, str)
                    and re.fullmatch(r"claude-[a-zA-Z0-9._-]{1,120}", reported_model)
                ):
                    accepted_model = reported_model
                if not accepted_model or reported_model != accepted_model:
                    raise LocalCliError(
                        "Claude Code 응답의 모델을 확인할 수 없어 실행을 중단했습니다."
                    )
                if not ready:
                    on_status("ready")
                    ready = True

            for _ in range(8192):
                frame, _ = await _read(proc)
                kind = frame.get("type")
                if continuation is not None and kind == "control_request":
                    request = _mapping(frame.get("request"))
                    subtype = request.get("subtype")
                    if subtype == "mcp_message" and continuation.has_mcp_tools:
                        read = await continuation.mcp(frame)
                        if read is not None:
                            yield read
                        continue
                    if (
                        subtype == "can_use_tool"
                        and request.get("tool_name") in continuation.extra_tool_ids
                    ):
                        if not ready:
                            raise LocalCliError("실행과 도구 요청을 연결할 수 없습니다.")
                        if pieces:
                            yield "\n\n"
                        pieces.clear()
                        emitted = 0
                        verified = False
                        await continuation.allow_gateway_tool(frame)
                        continue
                    if (
                        subtype == "can_use_tool"
                        and request.get("tool_name") == PAGE_TOOL_ID
                        and continuation.page_tool
                    ):
                        if not ready:
                            raise LocalCliError("실행과 도구 요청을 연결할 수 없습니다.")
                        # A tool call ends the current assistant message, as a question does.
                        if pieces:
                            yield "\n\n"
                        pieces.clear()
                        emitted = 0
                        verified = False
                        asked = continuation.ask_page(frame)
                        if isinstance(asked, str):
                            await continuation.refuse(str(frame["request_id"]), asked)
                            continue
                        yield asked
                        continue
                    if not ready or continuation.question is not None:
                        raise LocalCliError("실행과 도구 요청을 연결할 수 없습니다.")
                    question = ClaudeQuestion.parse(frame)
                    continuation.question = question
                    if pieces:
                        yield "\n\n"
                    pieces.clear()
                    emitted = 0
                    verified = False
                    yield question
                    continue
                if continuation is not None and kind == "control_cancel_request":
                    page = continuation.cancel_page(frame.get("request_id"))
                    if page is not None:
                        yield PageRequestCancelled(page.identifier)
                        continue
                    pending = continuation.question
                    if pending is not None and frame.get("request_id") == pending.provider_id:
                        continuation.question = None
                        yield ClaudeQuestionCancelled(pending.identifier)
                    continue
                if continuation is not None and kind in {
                    "system",
                    "assistant",
                    "stream_event",
                    "result",
                }:
                    bound = frame.get("session_id")
                    if not isinstance(bound, str) or not bound or (session and session != bound):
                        raise LocalCliError("Claude Code 실행 세션을 확인하지 못했습니다.")
                    session = bound
                if kind == "system" and frame.get("subtype") == "init":
                    verify(frame.get("model"))
                    tools = frame.get("tools")
                    if (
                        not isinstance(tools, list)
                        or not all(isinstance(tool, str) for tool in tools)
                        or not set(tools) <= _claude_tools(continuation)
                    ):
                        raise LocalCliError(
                            "Claude Code가 허용하지 않은 도구를 켜 실행을 중단했습니다."
                        )
                    tools_checked = True
                if frame.get("type") == "assistant":
                    verify(_mapping(frame.get("message")).get("model"))
                    verified = True
                if frame.get("type") == "stream_event":
                    event = _mapping(frame.get("event"))
                    if event.get("type") == "message_start":
                        verify(_mapping(event.get("message")).get("model"))
                        verified = True
                    if event.get("type") == "content_block_delta":
                        delta = _mapping(event.get("delta"))
                        if delta.get("type") != "text_delta":
                            continue
                        if not verified:
                            raise LocalCliError("Claude 응답에서 모델 정보를 찾을 수 없습니다.")
                        if not tools_checked:
                            raise LocalCliError("Claude Code가 켠 도구를 확인하지 못했습니다.")
                        part = delta.get("text")
                        if not isinstance(part, str):
                            raise LocalCliError()
                        emitted += len(part)
                        if emitted > MAX_OUTPUT:
                            raise LocalCliError()
                        pieces.append(part)
                        yield part
                if frame.get("type") == "result":
                    if (
                        frame.get("is_error")
                        or frame.get("subtype") != "success"
                        or not verified
                        or not tools_checked
                    ):
                        raise LocalCliError()
                    final = frame.get("result")
                    if not isinstance(final, str) or not final.startswith("".join(pieces)):
                        raise LocalCliError(
                            "Claude Code의 최종 응답이 수신한 내용과 일치하지 않습니다."
                        )
                    finished = continuation is None or continuation.finished_turn()
                    if finished and continuation is not None:
                        continuation.detach()
                    if suffix := final[emitted:]:
                        yield suffix
                    if finished:
                        return
                    pieces.clear()
                    emitted = 0
                    verified = False
                    yield "\n\n"
            raise LocalCliError()
        finally:
            if continuation is not None:
                continuation.detach()


def _ignore_status(_status: CliStatus) -> None:
    pass


async def stream_local_cli(
    engine: CliEngine,
    binary: str,
    cwd: str,
    *,
    approved_text: str,
    model: str,
    effort: str,
    on_status: Callable[[CliStatus], None] = _ignore_status,
    fast: bool = False,
    permission_mode: str | None = None,
    extra_instructions: str | None = None,
) -> AsyncGenerator[str]:
    """Send caller-approved text and yield validated text deltas via the local process.

    ``extra_instructions`` go to the runner's instruction channel (Claude system prompt, Codex
    developer instructions); Antigravity print mode has none, so they lead the turn text after
    the masked-value notice.

    The caller owns prompt preparation, authorization, time limits and result storage.
    Close the stream on an interrupted consumer to end the child process.
    """
    output: AsyncGenerator[ClaudeEvent]
    if engine == "codex":
        output = _codex(
            binary,
            cwd,
            approved_text,
            effort,
            model,
            on_status,
            fast,
            permission_mode=permission_mode,
            extra_instructions=extra_instructions,
        )
    elif engine == "agy" and not fast:
        output = _agy(
            binary,
            cwd,
            approved_text,
            effort,
            model,
            on_status,
            extra_instructions=extra_instructions,
        )
    elif engine == "claude" and not fast:
        output = _claude(
            binary,
            cwd,
            approved_text,
            effort,
            model,
            on_status,
            None,
            permission_mode=permission_mode,
            extra_system_prompt=extra_instructions,
        )
    else:
        raise LocalCliError("지원하지 않는 로컬 CLI입니다.")
    async with aclosing(output):
        async for item in output:
            if not isinstance(item, str):
                raise LocalCliError("이 채팅은 도구와 권한 요청을 지원하지 않습니다.")
            yield item


def stream_codex_pages(
    binary: str,
    cwd: str,
    *,
    approved_text: str,
    model: str,
    effort: str,
    channel: CodexPageChannel,
    on_status: Callable[[CliStatus], None] = _ignore_status,
    fast: bool = False,
    permission_mode: str | None = None,
    extra_instructions: str | None = None,
) -> AsyncGenerator[CodexEvent]:
    """A Codex turn with POOKA's gateway tools; built-in CLI tools stay off."""
    return _codex(
        binary,
        cwd,
        approved_text,
        effort,
        model,
        on_status,
        fast,
        page=channel,
        permission_mode=permission_mode,
        extra_instructions=extra_instructions,
    )


def stream_claude_live(
    binary: str,
    cwd: str,
    *,
    approved_text: str,
    model: str,
    effort: str,
    continuation: ClaudeContinuation,
    on_status: Callable[[CliStatus], None] = _ignore_status,
    permission_mode: str | None = None,
    extra_system_prompt: str | None = None,
) -> AsyncGenerator[ClaudeEvent]:
    """Stream the verified Claude text, question, and gateway tool protocol with a run-bound writer."""
    return _claude(
        binary,
        cwd,
        approved_text,
        effort,
        model,
        on_status,
        continuation,
        permission_mode=permission_mode,
        extra_system_prompt=extra_system_prompt,
    )
