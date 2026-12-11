"""Single-box extension input parser and remote URL validator (Phase 3-4, F4/F6).

Never executes local commands during parsing or preview (PD-02, PD-13).
"""

import ipaddress
import json
import re
import shlex
import socket
import tomllib
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlparse

from app.core.exceptions import BadRequestError

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SLUG_CLEAN = re.compile(r"[^a-z0-9-]+")
_ALLOWED_LOCAL_CMDS = frozenset(
    {
        "npx",
        "uvx",
        "node",
        "python",
        "python3",
        "uv",
        "bunx",
        "deno",
        "docker",
    }
)


def make_slug(name: str, prefix: str = "ext") -> str:
    base = _SLUG_CLEAN.sub("-", name.strip().lower()).strip("-")[:80]
    return base or f"{prefix}-item"


def _is_disallowed_remote_ip(raw_ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False
    # `not addr.is_global` catches RFC1918, loopback, link-local, CGNAT (100.64.0.0/10),
    # multicast, reserved, and unspecified addresses (R2-A #7).
    return (
        not addr.is_global
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_remote_mcp_url(raw_url: str, *, require_dns: bool = False) -> tuple[str, str]:
    """Validate an MCP endpoint URL. Remote hosts MUST use public HTTPS; loopback HTTP is allowed."""
    url = raw_url.strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise BadRequestError(
            message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
        )
    if parsed.scheme == "http":
        if host not in _LOOPBACK_HOSTS:
            raise BadRequestError(message="원격 연결은 HTTPS 주소만 지원합니다.")
        return url, host
    if parsed.scheme != "https":
        raise BadRequestError(message="원격 연결은 HTTPS 주소만 지원합니다.")
    if (
        host in _LOOPBACK_HOSTS
        or host.endswith((".local", ".internal", ".localhost"))
        or _is_disallowed_remote_ip(host)
    ):
        raise BadRequestError(
            message="사설 네트워크나 내부 주소에는 원격 HTTPS 연결을 허용하지 않습니다."
        )
    # Catch shorthand numeric IPv4 such as `127.1` or `0x7f000001`.
    try:
        packed = socket.inet_aton(host)
        if _is_disallowed_remote_ip(socket.inet_ntoa(packed)):
            raise BadRequestError(
                message="사설 네트워크나 내부 주소에는 원격 HTTPS 연결을 허용하지 않습니다."
            )
    except OSError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        if require_dns:
            raise BadRequestError(
                message="원격 연결 주소를 확인할 수 없습니다. 네트워크나 주소를 확인하세요."
            ) from None
        infos = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and _is_disallowed_remote_ip(str(sockaddr[0])):
            raise BadRequestError(
                message="사설 네트워크나 내부 주소에는 원격 HTTPS 연결을 허용하지 않습니다."
            )
    return url, host


@dataclass(frozen=True)
class ParsedConnectorCandidate:
    slug: str
    name: str
    transport: Literal["stdio", "http"]
    endpoint_url: str | None = None
    remote_host: str | None = None
    command: tuple[str, ...] = ()
    env_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParsedSkillCandidate:
    slug: str
    name: str
    description: str
    body: str


@dataclass(frozen=True)
class SingleBoxPreview:
    input_kind: Literal["url", "command", "json", "toml", "skill_md"]
    connectors: tuple[ParsedConnectorCandidate, ...] = ()
    skills: tuple[ParsedSkillCandidate, ...] = ()
    skipped_notes: tuple[str, ...] = field(default_factory=tuple)


def _connectors_from_mapping(servers: dict[str, Any]) -> list[ParsedConnectorCandidate]:
    found: list[ParsedConnectorCandidate] = []
    for raw_name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        name = str(raw_name).strip() or "connector"
        url = cfg.get("url") or cfg.get("endpoint") or cfg.get("httpUrl")
        cmd = cfg.get("command")
        env = cfg.get("env")
        env_keys = tuple(sorted(str(k) for k in env)) if isinstance(env, dict) else ()
        if isinstance(url, str) and url.strip():
            clean_url, host = validate_remote_mcp_url(url)
            found.append(
                ParsedConnectorCandidate(
                    slug=make_slug(name, "mcp"),
                    name=name,
                    transport="http",
                    endpoint_url=clean_url,
                    remote_host=host,
                    env_keys=env_keys,
                )
            )
        elif isinstance(cmd, str) and cmd.strip():
            args = cfg.get("args")
            arg_list = [str(a) for a in args] if isinstance(args, list) else []
            found.append(
                ParsedConnectorCandidate(
                    slug=make_slug(name, "mcp"),
                    name=name,
                    transport="stdio",
                    command=(cmd.strip(), *arg_list),
                    env_keys=env_keys,
                )
            )
    return found


def parse_single_box_input(raw_text: str) -> SingleBoxPreview:
    """Inspect pasted text (URL, command, JSON, TOML, or SKILL.md) without executing anything."""
    text = raw_text.strip()
    if not text:
        raise BadRequestError(
            message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
        )

    # 1. URL (https:// or http://)
    if text.startswith(("https://", "http://")) and "\n" not in text and " " not in text:
        clean_url, host = validate_remote_mcp_url(text)
        name = host.split(".")[0].capitalize() or host
        return SingleBoxPreview(
            input_kind="url",
            connectors=(
                ParsedConnectorCandidate(
                    slug=make_slug(host, "remote"),
                    name=name,
                    transport="http",
                    endpoint_url=clean_url,
                    remote_host=host,
                ),
            ),
        )

    # 2. JSON config (`mcpServers` or `servers`)
    if text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError:
            raise BadRequestError(
                message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
            ) from None
        if isinstance(obj, dict):
            servers = obj.get("mcpServers") or obj.get("servers") or obj.get("mcp_servers")
            if isinstance(servers, dict):
                connectors = _connectors_from_mapping(servers)
                if connectors:
                    return SingleBoxPreview(input_kind="json", connectors=tuple(connectors))
        raise BadRequestError(message="가져올 수 있는 스킬이나 연결이 없습니다.")

    # 3. SKILL.md frontmatter
    if text.startswith("---\n") or text.startswith("---\r\n"):
        lines = text.splitlines()
        name = "custom-skill"
        desc = ""
        for line in lines[1:30]:
            if line.strip() == "---":
                break
            if ":" in line:
                k, _, v = line.partition(":")
                if k.strip().lower() == "name" and v.strip():
                    name = v.strip().strip("'\"")
                elif k.strip().lower() == "description" and v.strip():
                    desc = v.strip().strip("'\"")
        return SingleBoxPreview(
            input_kind="skill_md",
            skills=(
                ParsedSkillCandidate(
                    slug=make_slug(name, "skill"),
                    name=name,
                    description=desc,
                    body=text,
                ),
            ),
        )

    # 4. TOML config (`[mcp_servers.*]`)
    if "[mcp_servers" in text or "[servers" in text:
        try:
            parsed_toml = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            raise BadRequestError(
                message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
            ) from None
        servers = parsed_toml.get("mcp_servers") or parsed_toml.get("servers")
        if isinstance(servers, dict):
            connectors = _connectors_from_mapping(servers)
            if connectors:
                return SingleBoxPreview(input_kind="toml", connectors=tuple(connectors))
        raise BadRequestError(message="가져올 수 있는 스킬이나 연결이 없습니다.")

    # 5. Local command string (`npx ...`, `uvx ...`, `python ...`, etc.)
    if "\n" not in text:
        try:
            tokens = shlex.split(text)
        except ValueError:
            tokens = []
        if tokens and (
            tokens[0] in _ALLOWED_LOCAL_CMDS
            or tokens[0].startswith("/")
            or tokens[0].endswith((".py", ".js", ".mjs", ".cjs"))
        ):
            label = tokens[-1].split("/")[-1].lstrip("@") if len(tokens) > 1 else tokens[0]
            return SingleBoxPreview(
                input_kind="command",
                connectors=(
                    ParsedConnectorCandidate(
                        slug=make_slug(label, "local"),
                        name=label,
                        transport="stdio",
                        command=tuple(tokens),
                    ),
                ),
            )

    raise BadRequestError(
        message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
    )
