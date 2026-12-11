"""Lightweight stdio & Streamable HTTP MCP client for POOKA ToolGateway (Phase 3)."""

import asyncio
import json
import logging
import os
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
        return McpProbeResult(auth_state="ready", tools=clean)
    except Exception as exc:
        logger.warning("HTTP MCP probe failed for %s: %s", url, type(exc).__name__)
        return McpProbeResult(auth_state="offline", tools=[], error=str(exc))


async def call_http_mcp_tool(
    url: str,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    auth_headers: dict[str, str] | None = None,
) -> str:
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
        return McpProbeResult(auth_state="ready", tools=clean)
    except Exception as exc:
        logger.warning("stdio MCP probe failed: %s", type(exc).__name__)
        return McpProbeResult(auth_state="offline", tools=[], error=str(exc))


async def call_stdio_mcp_tool(
    command: list[str],
    tool_name: str,
    arguments: dict[str, Any],
    *,
    extra_secrets: dict[str, str] | None = None,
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
    return _extract_tool_text(res.get("result"))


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
) -> list[ToolDefinition]:
    """Wrap one enabled MCP connector's tools as ToolGateway definitions (`kind="external_mcp"`)."""
    remote_host = urlparse(endpoint_url).hostname if endpoint_url else None
    bearer = (
        ((secrets.get("BEARER_TOKEN") or secrets.get("API_KEY")) or "").strip() if secrets else ""
    )
    auth_headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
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
                if transport == "http" and endpoint_url:
                    return await call_http_mcp_tool(
                        endpoint_url, t_name, args, auth_headers=auth_headers
                    )
                if transport == "stdio" and command:
                    return await call_stdio_mcp_tool(command, t_name, args, extra_secrets=secrets)
                raise RuntimeError("연결 설정이 올바르지 않습니다.")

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
                handler=_make_handler(raw_name),
            )
        )
    return defs
