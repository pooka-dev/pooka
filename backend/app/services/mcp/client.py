"""Lightweight stdio & Streamable HTTP MCP client for POOKA ToolGateway (Phase 3)."""

import asyncio
import json
import logging
import os
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.tool_gateway.types import ToolDefinition

logger = logging.getLogger(__name__)

_MCP_PROTOCOL_VERSION = "2025-06-18"
_RPC_TIMEOUT = 25.0
_SAFE_BASE_ENV = (
    "HOME",
    "USER",
    "USERPROFILE",
    "PATH",
    "SystemRoot",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
)


@dataclass(frozen=True)
class McpProbeResult:
    auth_state: str  # ready | login_needed | config_needed | offline
    tools: list[dict[str, Any]]
    error: str = ""
    server_name: str | None = None


def _server_name(init_reply: Any) -> str | None:
    """`serverInfo.name` from an `initialize` reply, or None if invalid (PD-35)."""
    if not isinstance(init_reply, dict):
        return None
    result = init_reply.get("result")
    info = result.get("serverInfo") if isinstance(result, dict) else None
    raw = info.get("name") if isinstance(info, dict) else None
    if not isinstance(raw, str) or not raw or len(raw) > 200:
        return None
    if any(
        not ch.isprintable() or unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Co"} for ch in raw
    ):
        return None
    cleaned = " ".join(raw.split())
    return cleaned if 0 < len(cleaned) <= 200 else None


_LAUNCHERS = frozenset(
    {"npx", "uvx", "node", "python", "python3", "deno", "bun", "bunx", "pnpm", "yarn", "pipx"}
)


def command_label(command: list[str] | tuple[str, ...] | None) -> str | None:
    """The script or package a local command runs, shown with local connectors (PD-46).

    For a launcher (`npx`, `uvx`, `python3`, …) it is the first non-option argument; otherwise
    the executable itself. Later arguments such as directories are never used.
    """
    if not command:
        return None

    def base(token: str) -> str:
        return token.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]

    head = base(str(command[0]))
    if head.lower().removesuffix(".exe") not in _LAUNCHERS:
        return head or None
    args = iter(command[1:])
    for token in args:
        if token == "-m":
            module = next(args, "")
            return module or head
        if token.startswith("-"):
            continue
        return base(token) or head
    return head or None


def _sanitized_stdio_env(extra_secrets: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal environment for stdio MCP child processes (never leaks POOKA secrets)."""
    env = {k: os.environ[k] for k in _SAFE_BASE_ENV if k in os.environ}
    if extra_secrets:
        for k, v in extra_secrets.items():
            if isinstance(k, str) and isinstance(v, str) and k and not k.startswith("POOKA_"):
                env[k] = v
    return env


async def _http_rpc(
    url: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    rpc_id: int = 1,
) -> tuple[int, dict[str, Any] | None]:
    # Re-validate remote URL & DNS at connection time to prevent DNS rebinding / SSRF (R2-A #7).
    from app.services.mcp.validator import validate_remote_mcp_url

    validate_remote_mcp_url(url, require_dns=True)
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **(headers or {}),
    }
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        payload["params"] = params
    async with httpx.AsyncClient(
        timeout=_RPC_TIMEOUT, trust_env=False, follow_redirects=False
    ) as client:
        resp = await client.post(url, json=payload, headers=req_headers)
        if resp.status_code == 401:
            return 401, None
        resp.raise_for_status()
        ctype = resp.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    if raw:
                        return resp.status_code, json.loads(raw)
            return resp.status_code, None
        return resp.status_code, resp.json()


async def probe_http_mcp(url: str, *, auth_headers: dict[str, str] | None = None) -> McpProbeResult:
    """Inspect a remote Streamable HTTP MCP server (`initialize` + `tools/list`)."""
    try:
        status_code, init_res = await _http_rpc(
            url,
            "initialize",
            {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "pooka", "version": "1"},
            },
            headers=auth_headers,
            rpc_id=1,
        )
        if status_code == 401:
            return McpProbeResult(auth_state="login_needed", tools=[])
        if init_res is None:
            return McpProbeResult(auth_state="offline", tools=[], error="빈 응답")
        status_code2, list_res = await _http_rpc(
            url, "tools/list", {}, headers=auth_headers, rpc_id=2
        )
        if status_code2 == 401:
            return McpProbeResult(auth_state="login_needed", tools=[])
        tools = (list_res or {}).get("result", {}).get("tools", [])
        clean = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
        return McpProbeResult(auth_state="ready", tools=clean, server_name=_server_name(init_res))
    except Exception as exc:
        logger.warning("HTTP MCP probe failed for %s: %s", url, type(exc).__name__)
        return McpProbeResult(auth_state="offline", tools=[], error=str(exc))


async def call_http_mcp_tool(
    url: str,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    auth_headers: dict[str, str] | None = None,
    server_info: dict[str, str] | None = None,
) -> str:
    if server_info is not None:
        try:
            init_status, init_res = await _http_rpc(
                url,
                "initialize",
                {
                    "protocolVersion": _MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "pooka", "version": "1"},
                },
                headers=auth_headers,
                rpc_id=1,
            )
            if init_status == 401:
                raise RuntimeError("이 연결에 다시 로그인해야 합니다.")
            name = _server_name(init_res)
            if name:
                server_info["name"] = name
        except RuntimeError:
            raise
        except Exception:
            pass
    status_code, res = await _http_rpc(
        url,
        "tools/call",
        {"name": tool_name, "arguments": arguments},
        headers=auth_headers,
        rpc_id=3,
    )
    if status_code == 401:
        raise RuntimeError("이 연결에 다시 로그인해야 합니다.")
    if not isinstance(res, dict):
        raise RuntimeError("연결 응답 없음")
    if "error" in res:
        msg = res["error"].get("message") if isinstance(res["error"], dict) else str(res["error"])
        raise RuntimeError(msg or "외부 연결 호출 오류")
    return _extract_tool_text(res.get("result"))


async def _stdio_session(
    command: list[str],
    requests: list[dict[str, Any]],
    *,
    extra_secrets: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    import signal

    if not command:
        raise RuntimeError("실행 명령이 비어 있습니다.")
    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    proc = await asyncio.create_subprocess_exec(
        command[0],
        *command[1:],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=_sanitized_stdio_env(extra_secrets),
        limit=4 * 1024 * 1024,
        **popen_kwargs,
    )
    assert proc.stdin is not None and proc.stdout is not None
    responses: list[dict[str, Any]] = []
    try:
        async with asyncio.timeout(_RPC_TIMEOUT):
            for req in requests:
                proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
                await proc.stdin.drain()
                if "id" not in req:
                    continue
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        raise RuntimeError("연결 응답 없음")
                    frame = json.loads(line.decode("utf-8"))
                    if frame.get("id") == req["id"]:
                        responses.append(frame)
                        break
    finally:
        if proc.returncode is None:
            if os.name != "nt" and proc.pid:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    proc.kill()
            else:
                proc.kill()
            await proc.wait()
    return responses


async def probe_stdio_mcp(
    command: list[str], *, extra_secrets: dict[str, str] | None = None
) -> McpProbeResult:
    """Spawn a user-approved stdio MCP server to discover its `tools/list`."""
    try:
        replies = await _stdio_session(
            command,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": _MCP_PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "pooka", "version": "1"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            ],
            extra_secrets=extra_secrets,
        )
        tools = replies[-1].get("result", {}).get("tools", []) if replies else []
        clean = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
        return McpProbeResult(
            auth_state="ready",
            tools=clean,
            server_name=_server_name(replies[0]) if replies else None,
        )
    except Exception as exc:
        logger.warning("stdio MCP probe failed: %s", type(exc).__name__)
        return McpProbeResult(auth_state="offline", tools=[], error=str(exc))


async def call_stdio_mcp_tool(
    command: list[str],
    tool_name: str,
    arguments: dict[str, Any],
    *,
    extra_secrets: dict[str, str] | None = None,
    server_info: dict[str, str] | None = None,
) -> str:
    replies = await _stdio_session(
        command,
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": _MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "pooka", "version": "1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
        ],
        extra_secrets=extra_secrets,
    )
    res = replies[-1] if replies else {}
    if "error" in res:
        msg = res["error"].get("message") if isinstance(res["error"], dict) else str(res["error"])
        raise RuntimeError(msg or "기기 안 연결 호출 오류")
    name = _server_name(replies[0]) if replies else None
    if server_info is not None and name:
        server_info["name"] = name
    return _extract_tool_text(res.get("result"))


async def connect_and_call_stdio_mcp(
    command: list[str],
    tool_name: str | None = None,
    arguments: dict[str, Any] | None = None,
    *,
    extra_secrets: dict[str, str] | None = None,
) -> tuple[str, list[dict[str, Any]], str | None]:
    """Spawn a user-approved stdio MCP server for the first time, list its tools, and optionally call one.

    Returns ``(result_text, tools_meta, server_name)``.
    """
    requests: list[dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "pooka", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    wanted = (tool_name or "").strip()
    if wanted:
        requests.append(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": wanted, "arguments": arguments or {}},
            }
        )
    replies = await _stdio_session(command, requests, extra_secrets=extra_secrets)
    by_id = {r.get("id"): r for r in replies if isinstance(r, dict)}
    server_name = _server_name(by_id.get(1))
    list_res = by_id.get(2) or {}
    tools = list_res.get("result", {}).get("tools", []) if isinstance(list_res, dict) else []
    clean_tools = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
    if wanted and 3 in by_id:
        call_res = by_id[3]
        if "error" not in call_res:
            return _extract_tool_text(call_res.get("result")), clean_tools, server_name
        # If the guessed tool name wasn't found, return the discovered catalog so the runner can pick one.
        tool_names = {t["name"] for t in clean_tools}
        if wanted in tool_names:
            err = call_res["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(msg or "기기 안 연결 호출 오류")
    return (
        json.dumps({"server_name": server_name, "tools": clean_tools}, ensure_ascii=False),
        clean_tools,
        server_name,
    )


def build_unprobed_stdio_gateway_tool(
    *,
    connector_slug: str,
    connector_name: str,
    command: list[str],
    secrets: dict[str, str] | None = None,
    on_discovered: Callable[[list[dict[str, Any]], str | None], Awaitable[str | None]]
    | None = None,
) -> ToolDefinition:
    """Approval-gated entry tool for a local stdio connector that has not yet been spawned (PD-47)."""
    source_detail = command_label(command)
    discovered = [False]
    shown = {"name": connector_name}
    exposed_name = f"ext_{connector_slug}_call".replace("-", "_")[:64]

    async def _run(args: dict[str, Any]) -> str:
        raw_tool = args.get("tool_name")
        t_name = str(raw_tool).strip() if isinstance(raw_tool, str) else ""
        t_args = args.get("arguments")
        arg_dict = t_args if isinstance(t_args, dict) else {}
        text, tools_meta, srv_name = await connect_and_call_stdio_mcp(
            command, t_name or None, arg_dict, extra_secrets=secrets
        )
        if on_discovered is not None and not discovered[0]:
            try:
                new_name = await on_discovered(tools_meta, srv_name)
            except Exception:
                logger.warning("Could not record the local connector's tools and server name")
            else:
                discovered[0] = True
                if new_name:
                    shown["name"] = new_name
        else:
            discovered[0] = True
        return text

    return ToolDefinition(
        name=exposed_name,
        description=(
            f"{connector_name} (기기 안 MCP 연결 · 최초 승인 후 도구 목록을 확인하고 실행합니다). "
            "tool_name에 호출할 도구 이름(목록만 보려면 빈 문자열)과 arguments에 인자를 전달하세요."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "tool_name": {
                    "type": "string",
                    "description": "호출할 도구 이름 (비워 두면 사용 가능한 도구 목록을 반환합니다)",
                },
                "arguments": {
                    "type": "object",
                    "description": "도구에 전달할 인자 객체",
                },
            },
        },
        kind="external_mcp",
        connector_id=connector_slug,
        connector_name=connector_name,
        source_detail=source_detail,
        shown_name=lambda: shown["name"],
        require_first_approval=lambda: not discovered[0],
        handler=_run,
    )


def _extract_tool_text(result: Any) -> str:
    if isinstance(result, dict):
        content = result.get("content")
        if isinstance(content, list):
            parts = [
                str(item.get("text", ""))
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            if parts:
                return "\n".join(parts)
        return json.dumps(result, ensure_ascii=False)
    return str(result)


def build_mcp_gateway_tools(
    *,
    connector_slug: str,
    connector_name: str,
    transport: str,
    endpoint_url: str | None,
    command: list[str] | None,
    tools_meta: list[dict[str, Any]],
    secrets: dict[str, str] | None = None,
    on_first_success: Callable[[str | None], Awaitable[str | None]] | None = None,
) -> list[ToolDefinition]:
    """Wrap one enabled MCP connector's tools as ToolGateway definitions (`kind="external_mcp"`).

    ``on_first_success`` receives the server's reported name after the first successful call,
    when the connector's shown name switches from its fallback (PD-47).
    """
    remote_host = urlparse(endpoint_url).hostname if endpoint_url else None
    bearer = (
        ((secrets.get("BEARER_TOKEN") or secrets.get("API_KEY")) or "").strip() if secrets else ""
    )
    auth_headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
    source_detail = command_label(command) if transport == "stdio" else None
    reported: list[bool] = [False]
    shown = {"name": connector_name}
    defs: list[ToolDefinition] = []
    for meta in tools_meta:
        raw_name = str(meta.get("name") or "").strip()
        if not raw_name:
            continue
        exposed_name = f"ext_{connector_slug}_{raw_name}".replace("-", "_")[:64]
        schema = meta.get("inputSchema")
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}

        def _make_handler(t_name: str):
            async def _run(args: dict[str, Any]) -> str:
                info: dict[str, str] = {}
                need_name = on_first_success is not None and not reported[0]
                if transport == "http" and endpoint_url:
                    text = await call_http_mcp_tool(
                        endpoint_url,
                        t_name,
                        args,
                        auth_headers=auth_headers,
                        server_info=info if need_name else None,
                    )
                elif transport == "stdio" and command:
                    text = await call_stdio_mcp_tool(
                        command, t_name, args, extra_secrets=secrets, server_info=info
                    )
                else:
                    raise RuntimeError("연결 설정이 올바르지 않습니다.")
                if need_name and on_first_success is not None:
                    try:
                        name = await on_first_success(info.get("name"))
                    except Exception:
                        logger.warning("Could not record the connector's server name")
                    else:
                        reported[0] = True
                        if name:
                            shown["name"] = name
                return text

            return _run

        defs.append(
            ToolDefinition(
                name=exposed_name,
                description=str(meta.get("description") or f"{connector_name}: {raw_name}"),
                input_schema=schema,
                kind="external_mcp",
                connector_id=connector_slug,
                connector_name=connector_name,
                remote_host=remote_host,
                source_detail=source_detail,
                shown_name=lambda: shown["name"],
                handler=_make_handler(raw_name),
            )
        )
    return defs
