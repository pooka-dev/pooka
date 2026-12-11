"""Read-only auto-discovery of user CLI skills, connectors, and plugins (Phase 3-4, F3, PD-13).

Scans ~/.claude, ~/.agents, ~/.gemini, ~/.codex without modifying originals or spawning commands.
"""

import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.services.mcp.validator import make_slug, validate_remote_mcp_url
from app.services.skills.loader import parse_skill_file


@dataclass(frozen=True)
class DiscoveredItem:
    slug: str
    kind: Literal["skill", "connector", "plugin"]
    name: str
    description: str
    source_path: str
    transport: Literal["stdio", "http"] | None = None
    endpoint_url: str | None = None
    command: tuple[str, ...] = ()
    env_keys: tuple[str, ...] = ()
    body_path: Path | None = None


def _scan_skills_dir(base: Path, found: dict[str, DiscoveredItem]) -> None:
    if not base.is_dir():
        return
    for child in sorted(base.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or child.is_symlink():
            continue
        skill_file = child / "SKILL.md"
        parsed = parse_skill_file(child.name, skill_file)
        if parsed is None:
            continue
        slug = make_slug(f"disc-skill-{parsed.id}", "skill")
        found.setdefault(
            slug,
            DiscoveredItem(
                slug=slug,
                kind="skill",
                name=parsed.name,
                description=parsed.description,
                source_path=str(skill_file),
                body_path=skill_file,
            ),
        )


def _scan_mcp_dict(
    servers: dict[str, object], source_path: str, found: dict[str, DiscoveredItem]
) -> None:
    for raw_name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        name = str(raw_name).strip()
        if not name:
            continue
        url = cfg.get("url") or cfg.get("endpoint") or cfg.get("httpUrl")
        cmd = cfg.get("command")
        env = cfg.get("env")
        env_keys = tuple(sorted(str(k) for k in env)) if isinstance(env, dict) else ()
        slug = make_slug(f"disc-mcp-{name}", "mcp")
        if isinstance(url, str) and url.strip():
            try:
                clean_url, _ = validate_remote_mcp_url(url)
            except Exception:
                continue
            found.setdefault(
                slug,
                DiscoveredItem(
                    slug=slug,
                    kind="connector",
                    name=name,
                    description=clean_url,
                    source_path=source_path,
                    transport="http",
                    endpoint_url=clean_url,
                    env_keys=env_keys,
                ),
            )
        elif isinstance(cmd, str) and cmd.strip():
            args = cfg.get("args")
            arg_list = [str(a) for a in args] if isinstance(args, list) else []
            found.setdefault(
                slug,
                DiscoveredItem(
                    slug=slug,
                    kind="connector",
                    name=name,
                    description=" ".join([cmd.strip(), *arg_list])[:160],
                    source_path=source_path,
                    transport="stdio",
                    command=(cmd.strip(), *arg_list),
                    env_keys=env_keys,
                ),
            )


def discover_cli_extensions(
    *,
    home: Path | None = None,
    installed_slugs: set[str] | frozenset[str] = frozenset(),
    dismissed_slugs: set[str] | frozenset[str] = frozenset(),
) -> list[DiscoveredItem]:
    """Read-only scan of standard local CLI config folders. Never spawns commands."""
    root = (home or Path.home()).expanduser().resolve()
    found: dict[str, DiscoveredItem] = {}

    for skill_dir in (
        root / ".claude" / "skills",
        root / ".agents" / "skills",
        root / ".gemini" / "skills",
        root / ".gemini" / "antigravity-cli" / "skills",
    ):
        _scan_skills_dir(skill_dir, found)

    for json_path in (
        root / ".claude.json",
        root / ".claude" / "settings.json",
        root / ".gemini" / "config" / "mcp_config.json",
    ):
        if not json_path.is_file() or json_path.is_symlink():
            continue
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            srv = data.get("mcpServers") or data.get("servers")
            if isinstance(srv, dict):
                _scan_mcp_dict(srv, str(json_path), found)

    codex_toml = root / ".codex" / "config.toml"
    if codex_toml.is_file() and not codex_toml.is_symlink():
        try:
            tdata = tomllib.loads(codex_toml.read_text(encoding="utf-8"))
            srv = tdata.get("mcp_servers")
            if isinstance(srv, dict):
                _scan_mcp_dict(srv, str(codex_toml), found)
            plugins = tdata.get("plugins")
            if isinstance(plugins, dict):
                for raw_name, pcfg in plugins.items():
                    if not isinstance(pcfg, dict):
                        continue
                    slug = make_slug(str(raw_name), "plugin")
                    if slug in found:
                        continue
                    found[slug] = DiscoveredItem(
                        slug=slug,
                        kind="plugin",
                        name=str(raw_name),
                        description=str(pcfg.get("description") or ""),
                        source_path=str(codex_toml),
                    )
        except (OSError, tomllib.TOMLDecodeError):
            pass

    claude_plugins = root / ".claude" / "plugins"
    if claude_plugins.is_dir() and not claude_plugins.is_symlink():
        for entry in sorted(claude_plugins.iterdir(), key=lambda p: p.name):
            if not entry.is_dir() or entry.is_symlink() or entry.name.startswith("."):
                continue
            slug = make_slug(entry.name, "plugin")
            if slug in found:
                continue
            found[slug] = DiscoveredItem(
                slug=slug,
                kind="plugin",
                name=entry.name,
                description="",
                source_path=str(entry),
            )

    return [
        item
        for slug, item in found.items()
        if slug not in installed_slugs and slug not in dismissed_slugs
    ]
