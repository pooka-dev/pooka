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
    return sent


async def flushed(sent: list[dict], count: int) -> None:
    async with asyncio.timeout(3):
        while sum(len(batch["body"]["events"]) for batch in sent) < count:
            await asyncio.sleep(0.02)


@pytest.mark.anyio
async def test_nothing_is_sent_before_the_device_opts_in(device: list[dict]) -> None:
    service = AnalyticsService()
    assert service.status().model_dump() == {"available": True, "consent": None}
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
