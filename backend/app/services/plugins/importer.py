"""Plugin & standalone skill importer for ZIP, .mcpb/.dxt, and local folders (Phase 4, F6, PD-03).

Supports 4 plugin formats + standalone SKILL.md folders:
1. Claude plugin (`.claude-plugin/plugin.json`)
2. Agent Plugins 1.0 (root `plugin.json`)
3. Antigravity plugin (`.antigravity-plugin/plugin.json`)
4. MCP bundle (`.mcpb` / `.dxt`)

Strictly enforces 50 MB / 500 files limits and strips hooks & `bin/` executables (PD-03).
"""

import io
import json
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.core.exceptions import BadRequestError
from app.services.mcp.validator import (
    ParsedConnectorCandidate,
    ParsedSkillCandidate,
    make_slug,
    validate_remote_mcp_url,
)

MAX_PLUGIN_BYTES = 50 * 1024 * 1024
MAX_PLUGIN_FILES = 500

PluginFormat = Literal["claude", "codex", "agent", "antigravity", "mcpb", "standalone_skill"]
# Build and dependency folders POOKA never uses: it takes only skills and connector configs.
_SKIPPED_FOLDERS = frozenset({"node_modules", ".git", "__pycache__", ".venv"})


@dataclass(frozen=True)
class PluginImportPreview:
    slug: str
    name: str
    description: str
    format: PluginFormat
    skills: tuple[ParsedSkillCandidate, ...]
    connectors: tuple[ParsedConnectorCandidate, ...]
    skipped_hooks: int
    skipped_executables: int
    source_label: str


def _parse_mcp_servers_dict(raw: dict[str, Any]) -> list[ParsedConnectorCandidate]:
    out: list[ParsedConnectorCandidate] = []
    for name, cfg in raw.items():
        if not isinstance(cfg, dict):
            continue
        url = cfg.get("url") or cfg.get("endpoint") or cfg.get("httpUrl")
        cmd = cfg.get("command")
        env = cfg.get("env")
        env_keys = tuple(sorted(str(k) for k in env)) if isinstance(env, dict) else ()
        if isinstance(url, str) and url.strip():
            clean_url, host = validate_remote_mcp_url(url)
            out.append(
                ParsedConnectorCandidate(
                    slug=make_slug(name, "mcp"),
                    name=str(name),
                    transport="http",
                    endpoint_url=clean_url,
                    remote_host=host,
                    env_keys=env_keys,
                )
            )
        elif isinstance(cmd, str) and cmd.strip():
            args = cfg.get("args")
            arg_list = [str(a) for a in args] if isinstance(args, list) else []
            out.append(
                ParsedConnectorCandidate(
                    slug=make_slug(name, "mcp"),
                    name=str(name),
                    transport="stdio",
                    command=(cmd.strip(), *arg_list),
                    env_keys=env_keys,
                )
            )
    return out


def _parse_skill_md_text(slug_hint: str, text: str) -> ParsedSkillCandidate:
    name = slug_hint
    desc = ""
    if text.startswith("---\n") or text.startswith("---\r\n"):
        for line in text.splitlines()[1:40]:
            if line.strip() == "---":
                break
            if ":" in line:
                k, _, v = line.partition(":")
                if k.strip().lower() == "name" and v.strip():
                    name = v.strip().strip("'\"")
                elif k.strip().lower() == "description" and v.strip():
                    desc = v.strip().strip("'\"")
    return ParsedSkillCandidate(
        slug=make_slug(name or slug_hint, "skill"),
        name=name,
        description=desc,
        body=text,
    )


def _inspect_virtual_files(
    files: dict[str, bytes], *, source_label: str, filename_hint: str
) -> PluginImportPreview:
    if len(files) > MAX_PLUGIN_FILES:
        raise BadRequestError(
            message=f"플러그인 파일 개수 한도({MAX_PLUGIN_FILES}개)를 넘었습니다."
        )
    if sum(len(b) for b in files.values()) > MAX_PLUGIN_BYTES:
        raise BadRequestError(message="플러그인 크기 한도(50 MB)를 넘었습니다.")

    # Normalize optional single top-level wrapper folder inside ZIPs
    top_dirs = {p.split("/", 1)[0] for p in files if "/" in p}
    if len(top_dirs) == 1 and all("/" in p for p in files):
        prefix = next(iter(top_dirs)) + "/"
        files = {p[len(prefix) :]: data for p, data in files.items()}

    plugin_format: PluginFormat = "standalone_skill"
    manifest: dict[str, Any] = {}

    def _parse_manifest(raw_bytes: bytes) -> dict[str, Any]:
        try:
            loaded = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        except ValueError:
            raise BadRequestError(
                message="플러그인 매니페스트 JSON 형식이 올바르지 않습니다."
            ) from None
        if not isinstance(loaded, dict):
            raise BadRequestError(message="플러그인 매니페스트 형식이 올바르지 않습니다.")
        return loaded

    if filename_hint.lower().endswith((".mcpb", ".dxt")) or "manifest.json" in files:
        plugin_format = "mcpb"
        if "manifest.json" in files:
            manifest = _parse_manifest(files["manifest.json"])
    elif ".claude-plugin/plugin.json" in files:
        plugin_format = "claude"
        manifest = _parse_manifest(files[".claude-plugin/plugin.json"])
    elif ".codex-plugin/plugin.json" in files:
        plugin_format = "codex"
        manifest = _parse_manifest(files[".codex-plugin/plugin.json"])
    elif ".antigravity-plugin/plugin.json" in files:
        plugin_format = "antigravity"
        manifest = _parse_manifest(files[".antigravity-plugin/plugin.json"])
    elif "plugin.json" in files:
        plugin_format = "agent"
        manifest = _parse_manifest(files["plugin.json"])

    skipped_hooks = 0
    skipped_executables = 0
    skills: list[ParsedSkillCandidate] = []
    connectors: list[ParsedConnectorCandidate] = []
    _exec_exts = (".sh", ".bat", ".cmd", ".ps1", ".exe", ".py", ".js", ".mjs", ".cjs", ".rb")

    # Count hooks declared in manifest or any hooks/ directory (stripped per PD-03)
    if isinstance(manifest.get("hooks"), (list, dict)):
        skipped_hooks += len(manifest["hooks"])
    for rel, raw in files.items():
        parts = rel.split("/")
        lower_parts = [p.lower() for p in parts]
        if "hooks" in lower_parts[:-1] or parts[0].lower() == "hooks" or rel.endswith("hooks.json"):
            if rel.endswith(".json"):
                try:
                    hdata = json.loads(raw.decode("utf-8", errors="replace"))
                    if isinstance(hdata, dict) and isinstance(hdata.get("hooks"), (list, dict)):
                        skipped_hooks += len(hdata["hooks"])
                    elif isinstance(hdata, list):
                        skipped_hooks += len(hdata)
                    else:
                        skipped_hooks += 1
                except ValueError:
                    skipped_hooks += 1
            else:
                skipped_hooks += 1
            continue
        if (
            "bin" in lower_parts[:-1]
            or "scripts" in lower_parts[:-1]
            or parts[0].lower() in {"bin", "scripts"}
            or rel.lower().endswith(_exec_exts)
        ):
            skipped_executables += 1
            continue
        if Path(rel).name == "SKILL.md":
            hint = parts[-2] if len(parts) >= 2 else Path(filename_hint).stem
            skills.append(_parse_skill_md_text(hint, raw.decode("utf-8", errors="replace")))
        elif rel in {".mcp.json", "mcp.json", "mcp_config.json"}:
            try:
                mdata = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(mdata, dict):
                    srv = mdata.get("mcpServers") or mdata.get("servers") or mdata
                    if isinstance(srv, dict):
                        connectors.extend(_parse_mcp_servers_dict(srv))
            except ValueError:
                pass

    # MCP servers embedded in manifest (e.g., .mcpb or plugin.json)
    if isinstance(manifest.get("mcpServers"), dict):
        connectors.extend(_parse_mcp_servers_dict(manifest["mcpServers"]))
    elif isinstance(manifest.get("server"), dict) and plugin_format == "mcpb":
        srv_name = str(manifest.get("name") or Path(filename_hint).stem)
        mcp_cfg = manifest["server"].get("mcp_config")
        if isinstance(mcp_cfg, dict):
            connectors.extend(_parse_mcp_servers_dict({srv_name: mcp_cfg}))

    if not skills and not connectors:
        raise BadRequestError(message="가져올 수 있는 스킬이나 연결이 없습니다.")

    plugin_name = str(manifest.get("name") or Path(filename_hint).stem).strip() or "plugin"
    plugin_desc = str(manifest.get("description") or "").strip()
    return PluginImportPreview(
        slug=make_slug(plugin_name, "plugin"),
        name=plugin_name,
        description=plugin_desc,
        format=plugin_format,
        skills=tuple(skills),
        connectors=tuple(connectors),
        skipped_hooks=skipped_hooks,
        skipped_executables=skipped_executables,
        source_label=source_label,
    )


def inspect_plugin_zip(zip_bytes: bytes, *, filename: str) -> PluginImportPreview:
    """Inspect a ZIP / .mcpb / .dxt archive in memory without executing anything."""
    if len(zip_bytes) > MAX_PLUGIN_BYTES:
        raise BadRequestError(message="플러그인 크기 한도(50 MB)를 넘었습니다.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise BadRequestError(
            message="주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요."
        ) from None

    files: dict[str, bytes] = {}
    total_uncompressed = 0
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_PLUGIN_FILES:
            raise BadRequestError(
                message=f"플러그인 파일 개수 한도({MAX_PLUGIN_FILES}개)를 넘었습니다."
            )
        for info in infos:
            norm = info.filename.replace("\\", "/").lstrip("/")
            if not norm or ".." in norm.split("/"):
                raise BadRequestError(message="안전하지 않은 경로가 포함된 압축 파일입니다.")
            # Stream-read actual decompressed bytes to defeat spoofed ZIP size headers (A10).
            chunks: list[bytes] = []
            with zf.open(info, "r") as stream:
                while True:
                    buf = stream.read(64 * 1024)
                    if not buf:
                        break
                    total_uncompressed += len(buf)
                    if total_uncompressed > MAX_PLUGIN_BYTES:
                        raise BadRequestError(message="플러그인 크기 한도(50 MB)를 넘었습니다.")
                    chunks.append(buf)
            files[norm] = b"".join(chunks)
    return _inspect_virtual_files(files, source_label=filename, filename_hint=filename)


def inspect_plugin_folder(folder: Path) -> PluginImportPreview:
    """Inspect a local plugin or standalone SKILL.md directory without modifying it."""
    root = folder.expanduser().resolve()
    if not root.is_dir():
        raise BadRequestError(message="폴더를 찾을 수 없습니다.")
    files: dict[str, bytes] = {}
    total = 0

    def _raise_walk_error(exc: OSError) -> None:
        raise BadRequestError(message="폴더를 읽을 수 없습니다.") from exc

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=_raise_walk_error):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIPPED_FOLDERS)
        current = Path(dirpath)
        for fname in sorted(filenames):
            item = current / fname
            if item.is_symlink() or not item.is_file():
                continue
            rel = item.relative_to(root).as_posix()
            if len(files) >= MAX_PLUGIN_FILES:
                raise BadRequestError(
                    message=f"플러그인 파일 개수 한도({MAX_PLUGIN_FILES}개)를 넘었습니다."
                )
            size = item.stat().st_size
            total += size
            if total > MAX_PLUGIN_BYTES:
                raise BadRequestError(message="플러그인 크기 한도(50 MB)를 넘었습니다.")
            files[rel] = item.read_bytes()
    return _inspect_virtual_files(files, source_label=str(root), filename_hint=root.name)
