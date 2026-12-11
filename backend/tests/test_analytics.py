"""Usage statistics leave the device only after opt-in, and only as listed events."""

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.main import app
from app.services import analytics
from app.services.analytics import AnalyticsService, page_template


@pytest.fixture
def device(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(analytics, "_state_file", lambda: tmp_path / "analytics.json")
    monkeypatch.setattr(analytics.settings, "ANALYTICS_MEASUREMENT_ID", "G-TEST123")
    monkeypatch.setattr(analytics.settings, "ANALYTICS_API_SECRET", "secret")
    sent: list[dict] = []

    async def post(url, params, body):
        sent.append({"url": url, "params": params, "body": body})
        return "{}"

    monkeypatch.setattr(analytics, "_post", post)
    monkeypatch.setattr(analytics, "_FLUSH_SECONDS", 0.05)
    monkeypatch.setattr(analytics, "_sender", analytics._Sender())
    monkeypatch.setattr(analytics, "_sent_once", set())
    return sent


async def flushed(sent: list[dict], count: int) -> None:
    async with asyncio.timeout(3):
        while sum(len(batch["body"]["events"]) for batch in sent) < count:
            await asyncio.sleep(0.02)


@pytest.mark.anyio
async def test_nothing_is_sent_before_the_device_opts_in(device: list[dict]) -> None:
    service = AnalyticsService()
    assert service.status().model_dump() == {
        "available": True,
        "consent": None,
        "scope_notice": False,
    }
    analytics.track("document_approved")
    service.page_view("/ko/chat")
    await asyncio.sleep(0.2)
    assert device == []


@pytest.mark.anyio
async def test_an_opted_in_device_sends_only_listed_values(device: list[dict]) -> None:
    service = AnalyticsService()
    assert service.set_consent(True).consent == "granted"
    service.page_view(f"/en/chat/{uuid4()}?q=private#x")
    analytics.track("agent_page_read", result="read")
    analytics.track("agent_page_read", result="https://mail.example.com/")
    analytics.track("document_approved", file="견적.xlsx")
    analytics.track("unknown_event")
    service.page_view("/en/admin/users")
    await flushed(device, 3)
    await asyncio.sleep(0.1)

    events = [event for batch in device for event in batch["body"]["events"]]
    assert [event["name"] for event in events] == ["app_open", "page_view", "agent_page_read"]
    assert events[1]["params"]["page"] == "/chat/:room"
    assert all(event["params"]["engagement_time_msec"] > 0 for event in events)
    assert len({event["params"]["session_id"] for event in events}) == 1
    batch = device[0]
    assert batch["params"] == {"measurement_id": "G-TEST123", "api_secret": "secret"}
    assert batch["url"] == "https://www.google-analytics.com/mp/collect"
    text = json.dumps(device, ensure_ascii=False)
    assert "private" not in text and "mail.example.com" not in text and "견적" not in text


@pytest.mark.anyio
async def test_opting_out_forgets_the_identifier(device: list[dict], tmp_path: Path) -> None:
    service = AnalyticsService()
    service.set_consent(True)
    first = json.loads((tmp_path / "analytics.json").read_text())["client_id"]
    service.set_consent(False)
    assert "client_id" not in json.loads((tmp_path / "analytics.json").read_text())
    analytics.track("document_approved")
    service.set_consent(True)
    assert json.loads((tmp_path / "analytics.json").read_text())["client_id"] != first


def test_builds_without_ids_hide_analytics(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(analytics, "_state_file", lambda: tmp_path / "analytics.json")
    monkeypatch.setattr(analytics.settings, "ANALYTICS_MEASUREMENT_ID", None)
    assert AnalyticsService().status().available is False


@pytest.mark.parametrize(
    ("path", "template"),
    [
        ("/ko/chat", "/chat"),
        ("/chat/", "/chat"),
        (f"/en/chat/{uuid4()}", "/chat/:room"),
        ("/ko/settings/runtime", "/settings/runtime"),
        ("/settings/slash-commands?x=1", "/settings/slash-commands"),
        ("/en/settings/masking", "/settings/masking"),
        ("/settings/documents", "/settings/documents"),
        ("/ko/settings/extensions", "/settings/extensions"),
        ("/chat?settings=masking", "/chat"),
        ("/ko/admin/users", None),
        ("/chat/not-a-room", None),
        ("/shared/abc", None),
    ],
)
def test_pages_are_counted_only_as_known_templates(path: str, template: str | None) -> None:
    assert page_template(path) == template


@pytest.mark.anyio
async def test_analytics_routes_store_the_device_choice(
    client: AsyncClient, device: list[dict]
) -> None:
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    try:
        assert (await client.get("/api/v1/analytics")).json() == {
            "available": True,
            "consent": None,
            "scope_notice": False,
        }
        updated = await client.put("/api/v1/analytics", json={"granted": True})
        assert updated.json()["consent"] == "granted"
        assert (
            await client.post("/api/v1/analytics/page-views", json={"path": "/ko/chat"})
        ).status_code == 204
        assert (await client.put("/api/v1/analytics", json={"granted": "yes"})).status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_schedule_kind_comes_from_the_rule_task() -> None:
    from types import SimpleNamespace

    from app.api.routes.v1.monitors import _schedule_kind

    assert _schedule_kind(SimpleNamespace(task={"kind": "web"})) == "web"
    assert _schedule_kind({"task": {"kind": "checklist"}}) == "checklist"
    assert _schedule_kind(SimpleNamespace(task={"kind": "secret"})) == "other"
    assert _schedule_kind(SimpleNamespace(task=None)) == "other"


def _names(sent: list[dict]) -> list[tuple[str, dict]]:
    return [
        (
            event["name"],
            {
                k: v
                for k, v in event["params"].items()
                if k not in ("session_id", "engagement_time_msec")
            },
        )
        for batch in sent
        for event in batch["body"]["events"]
    ]


@pytest.mark.anyio
async def test_extension_events_wait_for_the_notice_on_an_earlier_consent(
    device: list[dict], tmp_path: Path
) -> None:
    (tmp_path / "analytics.json").write_text(
        json.dumps({"consent": "granted", "client_id": "1.2", "decided_at": "2026-12-01"})
    )
    service = AnalyticsService()
    assert service.status().scope_notice is True

    analytics.track("extension_used", kind="skill", engine="claude")
    analytics.track("document_approved")
    await flushed(device, 1)
    assert [name for name, _ in _names(device)] == ["document_approved"]

    assert service.acknowledge_scope_notice().scope_notice is False
    analytics.track("extension_used", kind="skill", engine="claude")
    await flushed(device, 2)
    assert _names(device)[-1] == ("extension_used", {"kind": "skill", "engine": "claude"})
    assert json.loads((tmp_path / "analytics.json").read_text())["scope"] == 2


@pytest.mark.anyio
async def test_a_new_consent_covers_the_extension_events_at_once(device: list[dict]) -> None:
    service = AnalyticsService()
    assert service.set_consent(True).scope_notice is False

    analytics.track("artifact_exported", format="jsx")
    await flushed(device, 2)
    assert ("artifact_exported", {"format": "jsx"}) in _names(device)


@pytest.mark.anyio
async def test_use_events_go_once_per_run_and_settings_each_time(device: list[dict]) -> None:
    AnalyticsService().set_consent(True)
    for _ in range(3):
        analytics.track("extension_used", kind="local_connector", engine="claude")
    analytics.track("extension_used", kind="local_connector", engine="codex")
    analytics.track("extension_added", kind="skill", via="discovered")
    analytics.track("extension_added", kind="skill", via="discovered")
    analytics.track("workspace_folder_chosen", target="chat_custom")
    analytics.track("workspace_folder_chosen", target="chat_custom")
    analytics.track("permission_level_set", level="2", scope="chat")
    analytics.track("permission_level_set", level="2", scope="chat")
    await flushed(device, 7)
    await asyncio.sleep(0.2)

    events = [e for e in _names(device) if e[0] != "app_open"]
    assert events == [
        ("extension_used", {"kind": "local_connector", "engine": "claude"}),
        ("extension_used", {"kind": "local_connector", "engine": "codex"}),
        ("extension_added", {"kind": "skill", "via": "discovered"}),
        ("workspace_folder_chosen", {"target": "chat_custom"}),
        ("permission_level_set", {"level": "2", "scope": "chat"}),
        ("permission_level_set", {"level": "2", "scope": "chat"}),
    ]


@pytest.mark.anyio
async def test_opting_out_resets_the_once_per_run_record(device: list[dict]) -> None:
    service = AnalyticsService()
    service.set_consent(True)
    analytics.track("extension_used", kind="skill", engine="agy")
    await flushed(device, 2)
    service.set_consent(False)
    service.set_consent(True)
    analytics.track("extension_used", kind="skill", engine="agy")
    await flushed(device, 4)

    assert [e for e in _names(device) if e[0] == "extension_used"] == [
        ("extension_used", {"kind": "skill", "engine": "agy"}),
        ("extension_used", {"kind": "skill", "engine": "agy"}),
    ]


@pytest.mark.anyio
async def test_extension_events_refuse_names_and_unknown_values(device: list[dict]) -> None:
    AnalyticsService().set_consent(True)
    analytics.track("extension_used", kind="mcp", engine="claude")
    analytics.track("extension_used", kind="skill", engine="claude", connector="crm")
    analytics.track("extension_added", kind="skill", via="discovered", count="21+")
    analytics.track("artifact_exported", format="exe")
    analytics.track("permission_level_set", level=3, scope="default")
    analytics.track("workspace_folder_chosen", target="chat_custom", synced="yes")
    await flushed(device, 1)
    await asyncio.sleep(0.2)

    assert [name for name, _ in _names(device)] == ["app_open"]


@pytest.mark.anyio
async def test_the_scope_notice_route_records_the_acknowledgement(
    client: AsyncClient, device: list[dict], tmp_path: Path
) -> None:
    (tmp_path / "analytics.json").write_text(json.dumps({"consent": "granted", "client_id": "1.2"}))
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    try:
        assert (await client.get("/api/v1/analytics")).json()["scope_notice"] is True
        response = await client.post("/api/v1/analytics/scope-notice")
        assert response.json()["scope_notice"] is False
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_tool_kinds_map_to_usage_kinds() -> None:
    from app.services.tool_gateway.gateway import _usage_kind
    from app.services.tool_gateway.types import ToolDefinition

    def tool(name: str, kind: str, remote_host: str | None = None) -> ToolDefinition:
        return ToolDefinition(
            name=name, description="", input_schema={}, kind=kind, remote_host=remote_host
        )

    assert _usage_kind(tool("load_skill", "local_read")) == "skill"
    assert _usage_kind(tool("create_artifact", "local_write")) == "artifact"
    assert _usage_kind(tool("read_web_page", "browser")) == "browser"
    assert _usage_kind(tool("crm__find", "external_mcp")) == "local_connector"
    assert _usage_kind(tool("crm__find", "external_mcp", "mcp.example.com")) == "remote_connector"
    assert _usage_kind(tool("workspace_write", "local_write")) == "bundled_tool"


def test_added_extensions_map_to_usage_kinds() -> None:
    from types import SimpleNamespace

    from app.api.routes.v1 import extensions

    assert extensions._added_kind("connector", "http") == "remote_connector"
    assert extensions._added_kind("connector", "stdio") == "local_connector"
    assert extensions._added_kind("skill", None) == "skill"
    assert extensions._added_kind("plugin", None) == "plugin"

    calls: list[dict] = []
    original = extensions.track
    extensions.track = lambda name, **params: calls.append({"name": name, **params})
    try:
        extensions._track_plugin_import(
            SimpleNamespace(format="standalone_skill", skills=[object()], connectors=[])
        )
        extensions._track_plugin_import(
            SimpleNamespace(format="claude_plugin", skills=[object(), object()], connectors=[1])
        )
    finally:
        extensions.track = original
    assert calls == [
        {"name": "extension_added", "kind": "skill", "via": "plugin_import"},
        {"name": "extension_added", "kind": "plugin", "via": "plugin_import"},
    ]
