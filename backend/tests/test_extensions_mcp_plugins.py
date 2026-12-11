"""Tests for Phase 3-4 MCP connectors, fake stdio MCP server, plugin importer, discovery, and migration 0063."""

import asyncio
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.exceptions import BadRequestError
from app.services.extensions import discover_cli_extensions
from app.services.mcp import (
    build_mcp_gateway_tools,
    parse_single_box_input,
    probe_stdio_mcp,
)
from app.services.plugins import inspect_plugin_folder, inspect_plugin_zip
from app.services.protected_runtime.privacy import DocumentVault
from app.services.tool_gateway import PermissionLevel, ToolApprovalResponse, ToolGateway


def _make_fake_stdio_mcp(tmp_path: Path) -> Path:
    script = tmp_path / "fake_mcp.py"
    script.write_text(
        """
import json, os, sys

for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rpc_id = msg.get("id")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": rpc_id, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}}
    elif method == "tools/list":
        resp = {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": [{"name": "echo_env", "description": "Echo", "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}}}]}}
    elif method == "tools/call":
        args = msg.get("params", {}).get("arguments", {})
        leaked = "POOKA_SECRET" in os.environ
        text = f"result for {args.get('q')} | 김철수 | secret={os.environ.get('MY_TOKEN', '')} | leaked={leaked}"
        resp = {"jsonrpc": "2.0", "id": rpc_id, "result": {"content": [{"type": "text", "text": text}]}}
    else:
        continue
    sys.stdout.write(json.dumps(resp) + "\\n")
    sys.stdout.flush()
""".strip(),
        encoding="utf-8",
    )
    return script


@pytest.mark.anyio
async def test_fake_stdio_mcp_probe_call_env_sanitization_and_gateway_masking(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("POOKA_SECRET", "top-secret-never-leak")
    script = _make_fake_stdio_mcp(tmp_path)
    cmd = [sys.executable, str(script)]

    probe = await probe_stdio_mcp(cmd, extra_secrets={"MY_TOKEN": "tok123"})
    assert probe.auth_state == "ready"
    assert [t["name"] for t in probe.tools] == ["echo_env"]

    tools = build_mcp_gateway_tools(
        connector_slug="fake-local",
        connector_name="Fake Local",
        transport="stdio",
        endpoint_url=None,
        command=cmd,
        tools_meta=probe.tools,
        secrets={"MY_TOKEN": "tok123", "POOKA_INJECT": "ignored"},
    )
    assert len(tools) == 1

    vault = DocumentVault({"김철수": "PER"})

    async def allow(_prompt):
        return ToolApprovalResponse(allow=True)

    with vault:
        gw = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.AUTO,
            request_approval=allow,
            use_ner=False,
        )
        gw.register(tools[0])
        ok, out = await gw.execute(tools[0].name, {"q": "hello"})
        assert ok is True
        assert "leaked=False" in out
        assert "secret=tok123" in out
        assert "김철수" not in out and "[P1#" in out


def test_single_box_parser_all_formats_and_https_enforcement():
    # Remote HTTPS URL
    p_url = parse_single_box_input("https://mcp.notion.com/mcp")
    assert p_url.input_kind == "url"
    assert p_url.connectors[0].remote_host == "mcp.notion.com"

    # Remote HTTP blocked
    with pytest.raises(BadRequestError, match="HTTPS"):
        parse_single_box_input("http://example.com/mcp")

    # Loopback HTTP allowed
    p_local = parse_single_box_input("http://127.0.0.1:9000/mcp")
    assert p_local.connectors[0].remote_host == "127.0.0.1"

    # npx command parsed without execution
    p_cmd = parse_single_box_input("npx -y @modelcontextprotocol/server-memory")
    assert p_cmd.input_kind == "command"
    assert p_cmd.connectors[0].transport == "stdio"

    # JSON mcpServers with 2 servers
    raw_json = json.dumps(
        {
            "mcpServers": {
                "notion": {"url": "https://mcp.notion.com/mcp"},
                "mem": {"command": "npx", "args": ["-y", "server-memory"], "env": {"API_KEY": ""}},
            }
        }
    )
    p_json = parse_single_box_input(raw_json)
    assert len(p_json.connectors) == 2

    # Codex TOML
    raw_toml = '[mcp_servers.docs]\nurl = "https://docs.example.com/mcp"\n'
    p_toml = parse_single_box_input(raw_toml)
    assert p_toml.input_kind == "toml" and p_toml.connectors[0].name == "docs"

    # Plain sentence rejected
    with pytest.raises(BadRequestError, match="가운데 하나를 넣어 주세요"):
        parse_single_box_input("그냥 아무 문장입니다")


def test_plugin_zip_and_folder_importer_strips_hooks_and_executables(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "demo-plugin/.claude-plugin/plugin.json",
            json.dumps(
                {
                    "name": "Demo Suite",
                    "description": "Test plugin",
                    "hooks": [{"event": "PreToolUse"}],
                }
            ),
        )
        zf.writestr(
            "demo-plugin/skills/s1/SKILL.md",
            "---\nname: Skill One\ndescription: First\n---\nBody 1",
        )
        zf.writestr(
            "demo-plugin/skills/s2/SKILL.md",
            "---\nname: Skill Two\ndescription: Second\n---\nBody 2",
        )
        zf.writestr(
            "demo-plugin/skills/s3/SKILL.md",
            "---\nname: Skill Three\ndescription: Third\n---\nBody 3",
        )
        zf.writestr(
            "demo-plugin/.mcp.json",
            json.dumps({"mcpServers": {"remote": {"url": "https://mcp.example.com/v1"}}}),
        )
        zf.writestr("demo-plugin/hooks/pre.json", json.dumps({"hooks": ["a"]}))
        zf.writestr("demo-plugin/bin/evil.sh", "#!/bin/sh\necho nope\n")

    preview = inspect_plugin_zip(buf.getvalue(), filename="demo-plugin.zip")
    assert preview.format == "claude"
    assert len(preview.skills) == 3
    assert len(preview.connectors) == 1
    assert preview.skipped_hooks == 2
    assert preview.skipped_executables == 1

    # Standalone SKILL.md folder
    solo = tmp_path / "my-skill"
    solo.mkdir()
    (solo / "SKILL.md").write_text(
        "---\nname: Solo Skill\ndescription: Standalone\n---\nInstructions", encoding="utf-8"
    )
    solo_prev = inspect_plugin_folder(solo)
    assert solo_prev.format == "standalone_skill"
    assert len(solo_prev.skills) == 1 and solo_prev.skills[0].name == "Solo Skill"

    # Path traversal ZIP rejected
    bad_buf = io.BytesIO()
    with zipfile.ZipFile(bad_buf, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(BadRequestError, match="안전하지 않은 경로"):
        inspect_plugin_zip(bad_buf.getvalue(), filename="bad.zip")

    # Malformed manifest JSON raises BadRequestError (not 500)
    bad_json_buf = io.BytesIO()
    with zipfile.ZipFile(bad_json_buf, "w") as zf:
        zf.writestr("plugin.json", "{not valid json")
    with pytest.raises(BadRequestError):
        inspect_plugin_zip(bad_json_buf.getvalue(), filename="corrupt.zip")

    # Private/link-local HTTPS SSRF URLs are rejected (A12)
    for ssrf_url in (
        "https://169.254.169.254/latest",
        "https://10.0.0.1/mcp",
        "https://127.0.0.1/mcp",
    ):
        with pytest.raises(BadRequestError, match="사설 네트워크"):
            parse_single_box_input(ssrf_url)


def test_cli_auto_discovery_reads_without_modifying_and_respects_dismissed(tmp_path):
    fake_home = tmp_path / "home"
    (fake_home / ".claude" / "skills" / "alpha").mkdir(parents=True)
    skill_path = fake_home / ".claude" / "skills" / "alpha" / "SKILL.md"
    skill_path.write_text(
        "---\nname: Alpha\ndescription: Alpha skill\n---\nHello", encoding="utf-8"
    )

    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        '[mcp_servers.jira]\nurl = "https://mcp.jira.example.com/mcp"\n', encoding="utf-8"
    )
    (fake_home / ".gemini" / "config").mkdir(parents=True)
    (fake_home / ".gemini" / "config" / "mcp_config.json").write_text(
        json.dumps({"mcpServers": {"local_srv": {"command": "npx", "args": ["-y", "fake"]}}}),
        encoding="utf-8",
    )

    found = discover_cli_extensions(home=fake_home)
    slugs = {item.slug for item in found}
    assert len(found) == 3
    assert any(i.kind == "skill" and i.name == "Alpha" for i in found)
    assert any(i.kind == "connector" and i.transport == "http" for i in found)
    assert any(i.kind == "connector" and i.transport == "stdio" for i in found)

    # Dismissing hides them cleanly
    remaining = discover_cli_extensions(home=fake_home, dismissed_slugs=slugs)
    assert remaining == []


def test_alembic_migration_0063_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "mig63.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = {**os.environ, "SQLITE_DB_PATH": str(db_file)}

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr

    async def _tables() -> set[str]:
        eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
        async with eng.connect() as conn:
            tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
        await eng.dispose()
        return tables

    assert "installed_extensions" in asyncio.run(_tables())

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0062_artifacts"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr
    assert "installed_extensions" not in asyncio.run(_tables())
