"""Verify the standalone Archify MCP command over its actual stdio transport."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import settings
from app.services.diagram import get_diagram_service

mcp = pytest.importorskip("mcp", reason="The archify-mcp optional dependency is not installed")
BACKEND_DIR = Path(__file__).resolve().parents[1]


def command_args(workspace: Path) -> list[str]:
    return ["-m", "cli.commands", "cmd", "archify-mcp", "--workspace", str(workspace)]


@pytest.fixture
def archify_env(tmp_path: Path) -> dict[str, str]:
    return {
        "ENVIRONMENT": "local",
        "DEBUG": "false",
        "ARCHIFY_ENABLED": "true",
        "ARCHIFY_DIR": settings.ARCHIFY_DIR,
        "NODE_BIN": settings.NODE_BIN,
        "OFFICE_WORKSPACE_DIR": str(tmp_path / "renderer-state"),
        "PII_MODE": "off",
        "SECRET_KEY": "test-only-archify-mcp-secret-key",
        "API_KEY": "test-only-archify-mcp",
    }


@pytest.mark.anyio
async def test_archify_mcp_renders_and_reads_diagram_in_fixed_workspace(
    tmp_path: Path, archify_env: dict[str, str]
) -> None:
    if not get_diagram_service().available:
        pytest.skip("Archify is not installed (make archify)")

    workspace = tmp_path / "diagrams"
    workspace.mkdir()
    params = mcp.StdioServerParameters(
        command=sys.executable, args=command_args(workspace), env=archify_env, cwd=BACKEND_DIR
    )
    diagram_args = {
        "diagram_type": "architecture",
        "spec": {
            "schema_version": 1,
            "diagram_type": "architecture",
            "meta": {"title": "Example", "output": "../../escaped.html"},
            "layout": {"mode": "auto"},
            "components": [
                {"id": "client", "type": "frontend", "label": "Client", "href": "outside.html"},
                {"id": "service", "type": "backend", "label": "Service"},
            ],
            "connections": [{"from": "client", "to": "service", "label": "Calls"}],
        },
        "name": "example",
        "title": "Local example",
    }

    async with mcp.Client(params, mode="legacy", read_timeout_seconds=20) as client:
        tools = await client.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "diagram_reference",
            "diagram",
            "diagram_source",
        }
        skill = await client.read_resource("archify://skill")
        assert "diagram_reference" in skill.contents[0].text

        reference = await client.call_tool("diagram_reference", {"diagram_type": "architecture"})
        assert not reference.is_error
        assert "schema_version" in reference.content[0].text

        rendered = await client.call_tool("diagram", diagram_args)
        assert not rendered.is_error
        assert rendered.structured_content is not None
        assert rendered.structured_content["html"] == "example.html"
        assert rendered.structured_content["svg"] == "example.svg"
        assert (workspace / "example.html").is_file()
        assert (workspace / "example.svg").is_file()
        assert not (tmp_path / "escaped.html").exists()

        source = await client.call_tool("diagram_source", {"name": "example"})
        assert not source.is_error
        stored_spec = json.loads(source.content[0].text)
        assert stored_spec["meta"]["title"] == "Local example"
        assert stored_spec["meta"]["output"] == "example.html"
        assert "href" not in stored_spec["components"][0]

        invalid = await client.call_tool("diagram", {**diagram_args, "name": "../outside"})
        assert invalid.is_error
        assert not (tmp_path / "outside.html").exists()

        outside_spec = tmp_path / "outside.archify.json"
        outside_spec.write_text('{"title": "Outside workspace"}', encoding="utf-8")
        blocked = await client.call_tool("diagram_source", {"name": "../outside"})
        assert blocked.is_error
        assert "Outside workspace" not in blocked.content[0].text


@pytest.mark.parametrize(
    ("setting", "value", "expected"),
    [
        ("ENVIRONMENT", "production", "local"),
        ("ARCHIFY_ENABLED", "false", "archify"),
        ("PII_MODE", "rules", "pii"),
    ],
)
def test_archify_mcp_refuses_unavailable_runtime(
    tmp_path: Path, archify_env: dict[str, str], setting: str, value: str, expected: str
) -> None:
    result = subprocess.run(
        [sys.executable, *command_args(tmp_path)],
        cwd=BACKEND_DIR,
        env={**archify_env, setting: value},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode != 0
    assert not result.stdout
    assert expected in result.stderr.lower()
