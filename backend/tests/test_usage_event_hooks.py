"""Where usage-statistics events are produced: only after the action happened, never with names."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.routes.v1 import extensions as extension_routes
from app.api.routes.v1 import runtime as runtime_routes
from app.api.routes.v1 import workspaces as workspace_routes
from app.services.protected_runtime.privacy import DocumentVault
from app.services.tool_gateway import PermissionLevel, ToolDefinition, ToolGateway
from app.services.tool_gateway import gateway as gateway_module
from app.services.tool_gateway.types import ToolApprovalResponse


@pytest.fixture
def tracked(monkeypatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_track(name: str, **params: Any) -> None:
        calls.append({"name": name, **params})

    for module in (gateway_module, extension_routes, runtime_routes, workspace_routes):
        monkeypatch.setattr(module, "track", fake_track)
    return calls


def _tool(name: str, kind: str) -> ToolDefinition:
    async def run(_args: dict[str, Any]) -> str:
        return "ok"

    return ToolDefinition(
        name=name, description=name, input_schema={"type": "object"}, kind=kind, handler=run
    )


@pytest.mark.anyio
async def test_a_tool_that_runs_is_counted_and_a_refused_one_is_not(tracked):
    with DocumentVault({}) as vault:
        allowed = ToolGateway(
            vault=vault, permission_level=PermissionLevel.AUTO, use_ner=False, usage_engine="openai"
        )
        allowed.register(_tool("workspace_write", "local_write"))
        reader = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.AUTO_ALL,
            use_ner=False,
            usage_engine="openai",
        )
        reader.register(_tool("read_web_page", "browser"))
        refused = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.READ_ONLY,
            use_ner=False,
            usage_engine="openai",
        )
        refused.register(_tool("workspace_write", "local_write"))

        assert (await allowed.execute("workspace_write", {}))[0] is True
        assert (await reader.execute("read_web_page", {}))[0] is True
        assert (await refused.execute("workspace_write", {}))[0] is False

    assert tracked == [
        {"name": "extension_used", "kind": "bundled_tool", "engine": "openai"},
        {"name": "extension_used", "kind": "browser", "engine": "openai"},
    ]


@pytest.mark.anyio
async def test_a_call_the_user_declines_on_the_approval_card_is_not_counted(tracked):
    async def decline(_prompt):
        return ToolApprovalResponse(allow=False)

    with DocumentVault({}) as vault:
        gateway = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.ALWAYS_ASK,
            request_approval=decline,
            use_ner=False,
            usage_engine="claude",
        )
        gateway.register(_tool("workspace_write", "local_write"))
        assert (await gateway.execute("workspace_write", {}))[0] is False
    assert tracked == []


@pytest.mark.anyio
async def test_a_gateway_without_a_runner_counts_nothing(tracked):
    with DocumentVault({}) as vault:
        gateway = ToolGateway(vault=vault, permission_level=PermissionLevel.AUTO, use_ner=False)
        gateway.register(_tool("workspace_write", "local_write"))
        await gateway.execute("workspace_write", {})
    assert tracked == []


@pytest.mark.anyio
async def test_enable_all_counts_only_what_was_added(monkeypatch, tracked):
    outcomes = {"skill-a": None, "conn-b": "unreadable", "skill-c": None}

    async def enable(_db, _user, item):
        return outcomes[item.slug]

    seen: list[list[str]] = []

    async def track_added(_db, _user, slugs, *, via):
        seen.append(list(slugs))

    monkeypatch.setattr(extension_routes, "_enable_discovered", enable)
    monkeypatch.setattr(extension_routes, "_track_added", track_added)
    monkeypatch.setattr(extension_routes, "save_discovery_failures", AsyncMock())
    db = SimpleNamespace(flush=AsyncMock())
    items = [SimpleNamespace(slug=s, name=s) for s in outcomes]

    await extension_routes._enable_items(db, uuid4(), items, {})
    await extension_routes._enable_items(db, uuid4(), items[1:2], {})

    assert seen == [["skill-a", "skill-c"], []]


@pytest.mark.anyio
async def test_added_rows_are_counted_once_per_kind(tracked):
    rows = [("skill", None), ("skill", None), ("connector", "http"), ("connector", "stdio")]

    class Result:
        def all(self):
            return rows

    db = SimpleNamespace(flush=AsyncMock(), execute=AsyncMock(return_value=Result()))
    await extension_routes._track_added(db, uuid4(), ["a", "b", "c", "d"], via="discovered")
    await extension_routes._track_added(db, uuid4(), [], via="discovered")

    assert tracked == [
        {"name": "extension_added", "kind": "local_connector", "via": "discovered"},
        {"name": "extension_added", "kind": "remote_connector", "via": "discovered"},
        {"name": "extension_added", "kind": "skill", "via": "discovered"},
    ]


@pytest.mark.anyio
async def test_saving_the_same_default_level_is_not_counted(monkeypatch, tracked):
    monkeypatch.setattr(
        runtime_routes,
        "read_extension_settings",
        AsyncMock(return_value=SimpleNamespace(default_permission_level=3)),
    )
    monkeypatch.setattr(runtime_routes, "update_extension_settings", AsyncMock(return_value="ok"))
    user = SimpleNamespace(id=uuid4())

    await runtime_routes.edit_extension_settings(
        SimpleNamespace(default_permission_level=3), user, AsyncMock()
    )
    await runtime_routes.edit_extension_settings(
        SimpleNamespace(default_permission_level=None), user, AsyncMock()
    )
    await runtime_routes.edit_extension_settings(
        SimpleNamespace(default_permission_level=2), user, AsyncMock()
    )

    assert tracked == [{"name": "permission_level_set", "level": "2", "scope": "default"}]


@pytest.mark.anyio
async def test_a_chat_level_is_compared_with_the_default_it_inherits(monkeypatch, tracked):
    monkeypatch.setattr(runtime_routes, "_owner", AsyncMock())
    monkeypatch.setattr(runtime_routes, "read_cli_preferences", AsyncMock(return_value=None))
    monkeypatch.setattr(
        runtime_routes,
        "read_extension_settings",
        AsyncMock(return_value=SimpleNamespace(default_permission_level=3)),
    )
    monkeypatch.setattr(runtime_routes, "save_cli_preferences", AsyncMock(return_value="ok"))
    user = SimpleNamespace(id=uuid4())

    for level in (3, 4):
        await runtime_routes.edit_cli_preferences(
            uuid4(), SimpleNamespace(permission_level=level), user, AsyncMock(), AsyncMock()
        )

    assert tracked == [{"name": "permission_level_set", "level": "4", "scope": "chat"}]


@pytest.mark.anyio
async def test_choosing_the_folder_a_chat_already_uses_is_not_counted(
    tmp_path: Path, monkeypatch, tracked
):
    folder = tmp_path / "project-a"
    folder.mkdir()
    conv = SimpleNamespace(
        workspace_path=str(folder), workspace_is_custom=True, title=None, created_at=None
    )
    monkeypatch.setattr(workspace_routes, "_load_owned_conversation", AsyncMock(return_value=conv))
    monkeypatch.setattr(
        workspace_routes,
        "read_extension_settings",
        AsyncMock(return_value=SimpleNamespace(default_workspace_path=str(tmp_path / "pooka"))),
    )
    monkeypatch.setattr(workspace_routes, "validate_workspace_choice", lambda p, **_: p)
    monkeypatch.setattr(
        workspace_routes, "switch_chat_workspace", lambda **kw: (kw["new_workspace"], False)
    )
    monkeypatch.setattr(workspace_routes, "_count_shared", AsyncMock(return_value=1))
    db = SimpleNamespace(flush=AsyncMock())
    body = SimpleNamespace(use_default=False, path=str(folder), confirm_cloud_sync=True)

    await workspace_routes.change_chat_workspace(
        uuid4(), body, SimpleNamespace(id=uuid4()), db, AsyncMock()
    )
    other = tmp_path / "project-b"
    other.mkdir()
    body.path = str(other)
    await workspace_routes.change_chat_workspace(
        uuid4(), body, SimpleNamespace(id=uuid4()), db, AsyncMock()
    )

    assert tracked == [{"name": "workspace_folder_chosen", "target": "chat_custom"}]
