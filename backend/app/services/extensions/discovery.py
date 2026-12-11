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
    # Set when the item cannot be enabled as found; such items are not counted (PD-41).
    failure_reason: Literal["folder_missing"] | None = None


def _plugin_description(folder: Path) -> str:
    for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "plugin.json"):
        manifest = folder / rel
        if manifest.is_file() and not manifest.is_symlink():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return ""
            return str(data.get("description") or "") if isinstance(data, dict) else ""
    return ""


def _plugin_item(key: str, folder: Path | None, fallback_source: Path) -> DiscoveredItem:
    usable = folder is not None and folder.is_dir() and not folder.is_symlink()
    return DiscoveredItem(
        slug=make_slug(key, "plugin"),
        kind="plugin",
        name=key,
        description=_plugin_description(folder) if usable and folder is not None else "",
        source_path=str(folder if usable else fallback_source),
        failure_reason=None if usable else "folder_missing",
    )


def _scan_claude_plugins(root: Path, found: dict[str, "DiscoveredItem"]) -> None:
    """Installed Claude Code plugins, one per `installed_plugins.json` entry (not cache folders)."""
    listing = root / ".claude" / "plugins" / "installed_plugins.json"
    if not listing.is_file() or listing.is_symlink():
        return
    try:
        data = json.loads(listing.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, dict):
        return
    for key, installs in plugins.items():
        records = installs if isinstance(installs, list) else [installs]
        paths = [
            (str(r.get("lastUpdated") or r.get("installedAt") or ""), r.get("installPath"))
            for r in records
            if isinstance(r, dict) and isinstance(r.get("installPath"), str)
        ]
        folder = Path(max(paths)[1]).expanduser() if paths else None
        item = _plugin_item(str(key), folder, listing)
        found.setdefault(item.slug, item)


def _codex_plugin_folder(root: Path, key: str) -> Path | None:
    name, _, market = key.partition("@")
    if (
        not name
        or not market
        or "/" in key
        or "\\" in key
        or "\x00" in key
        or ".." in key
        or name in (".", "..")
        or market in (".", "..")
    ):
        return None
    base = root / ".codex" / "plugins" / "cache" / market / name
    if not base.is_dir() or base.is_symlink():
        return None
    try:
        candidates = [
            child
            for child in base.iterdir()
            if child.is_dir() and not child.is_symlink() and not child.name.startswith(".")
        ]
    except OSError:
        return None
    scored: list[tuple[float, Path]] = []
    for child in candidates:
        try:
            scored.append((child.stat().st_mtime, child))
        except OSError:
            continue
    if not scored:
        return None
    return max(scored, key=lambda pair: pair[0])[1]


def _scan_skills_dir(base: Path, found: dict[str, DiscoveredItem]) -> None:
    if not base.is_dir():
        return
    try:
        entries = sorted(base.iterdir(), key=lambda p: p.name)
    except OSError:
        return
    for child in entries:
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
                    if not isinstance(pcfg, dict) or pcfg.get("enabled") is False:
                        continue
                    key = str(raw_name)
                    item = _plugin_item(key, _codex_plugin_folder(root, key), codex_toml)
                    found.setdefault(item.slug, item)
        except (OSError, tomllib.TOMLDecodeError):
            pass

    _scan_claude_plugins(root, found)

    return [
        item
        for slug, item in found.items()
        if slug not in installed_slugs and slug not in dismissed_slugs
    ]
