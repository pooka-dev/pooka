"""Settings routes: document tool status and the on-device masking playground."""

import logging
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.main import app
from app.services import document_tools
from app.services.protected_runtime import masking_preview

PREVIEW = f"{settings.API_V1_STR}/runtime/masking-preview"
TOOLS = f"{settings.API_V1_STR}/runtime/document-tools"
SAMPLE = "담당 연락처 010-1234-5678, 메일 hong@example.com 으로 보내 주세요."


@pytest.fixture
def signed_in():
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    yield
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def rules_only(monkeypatch):
    monkeypatch.setattr(masking_preview, "ner_spans", lambda text: [])
    monkeypatch.setattr(masking_preview, "active_profile", lambda: (None, ""))


@pytest.mark.anyio
async def test_masking_preview_masks_phone_and_email(
    client: AsyncClient, signed_in, rules_only
) -> None:
    response = await client.post(PREVIEW, json={"text": SAMPLE})

    assert response.status_code == 200
    body = response.json()
    assert "010-1234-5678" not in body["masked"]
    assert "hong@example.com" not in body["masked"]
    kinds = {row["kind"]: row for row in body["replacements"]}
    assert kinds["TEL"]["original"] == "010-1234-5678"
    assert kinds["EMAIL"]["original"] == "hong@example.com"
    for row in body["replacements"]:
        assert row["token"] in body["masked"]
        assert SAMPLE[row["start"] : row["end"]] == row["original"]
    assert body["ner_enabled"] is False
    assert body["limit"] == 4000


@pytest.mark.anyio
async def test_masking_preview_uses_ner_spans_when_a_profile_is_active(
    client: AsyncClient, signed_in, monkeypatch
) -> None:
    text = "홍길동 과장에게 전달"
    monkeypatch.setattr(masking_preview, "ner_spans", lambda value: [(0, 3, "PER")])
    monkeypatch.setattr(masking_preview, "active_profile", lambda: (Path("manifest.json"), "x"))

    body = (await client.post(PREVIEW, json={"text": text})).json()

    assert "홍길동" not in body["masked"]
    assert body["replacements"][0]["kind"] == "PER"
    assert body["ner_enabled"] is True


@pytest.mark.anyio
async def test_masking_preview_stores_and_logs_nothing(
    client: AsyncClient, signed_in, rules_only, mock_db_session, monkeypatch, caplog
) -> None:
    remember = MagicMock(side_effect=AssertionError("preview store must not be used"))
    monkeypatch.setattr("app.services.protected_runtime.preview.remember", remember)
    caplog.set_level(logging.DEBUG)

    first = (await client.post(PREVIEW, json={"text": SAMPLE})).json()
    second = (await client.post(PREVIEW, json={"text": SAMPLE})).json()

    assert remember.call_count == 0
    assert mock_db_session.execute.await_count == 0
    assert mock_db_session.commit.await_count == 0
    assert mock_db_session.add.call_count == 0
    # Each call has its own throwaway vault, so the stand-ins do not repeat across calls.
    assert first["masked"] != second["masked"]
    assert "010-1234-5678" not in caplog.text
    assert "hong@example.com" not in caplog.text


@pytest.mark.anyio
async def test_masking_preview_rejects_text_over_the_limit(
    client: AsyncClient, signed_in, rules_only
) -> None:
    response = await client.post(PREVIEW, json={"text": "가" * 4001})
    assert response.status_code == 422


@pytest.mark.anyio
async def test_masking_preview_requires_sign_in(client: AsyncClient) -> None:
    response = await client.post(PREVIEW, json={"text": SAMPLE})
    assert response.status_code == 401


@pytest.mark.anyio
async def test_document_tools_requires_sign_in(client: AsyncClient) -> None:
    response = await client.get(TOOLS)
    assert response.status_code == 401


@pytest.mark.anyio
async def test_document_tools_reports_enabled_found_and_disabled(
    client: AsyncClient, signed_in, monkeypatch, tmp_path: Path
) -> None:
    binary = tmp_path / "officecli"
    binary.write_text("")
    monkeypatch.setattr(settings, "OFFICE_TOOLS_ENABLED", True)
    monkeypatch.setattr(settings, "KORDOC_ENABLED", True)
    monkeypatch.setattr(settings, "ARCHIFY_ENABLED", False)
    monkeypatch.setattr(document_tools, "resolve_binary", lambda configured: str(binary))
    monkeypatch.setattr(document_tools, "officecli_version", AsyncMock(return_value="1.0.163"))
    monkeypatch.setattr(document_tools, "kordoc_status", lambda: (False, None))
    monkeypatch.setattr(document_tools, "resolve_archify", lambda directory, node: None)

    response = await client.get(TOOLS)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    tools = {row["id"]: row for row in body["items"]}
    assert tools["officecli"] | {"state": "ready", "version": "1.0.163"} == tools["officecli"]
    assert tools["kordoc"]["state"] == "missing"
    assert tools["archify"]["state"] == "disabled"
    assert tools["archify"]["setting"] == "ARCHIFY_ENABLED"


@pytest.mark.anyio
async def test_masking_preview_does_not_wait_for_a_busy_worker(
    client: AsyncClient, signed_in, rules_only, monkeypatch
) -> None:
    from app.services.protected_runtime import engines

    busy = MagicMock()
    busy.acquire = MagicMock(return_value=False)
    monkeypatch.setattr(engines, "_WORKERS", busy)

    response = await client.post(PREVIEW, json={"text": SAMPLE})

    assert response.status_code == 422
    assert "잠시 후 다시 확인하세요" in response.text
    busy.acquire.assert_called_once_with(blocking=False)


@pytest.mark.anyio
async def test_office_version_retries_a_failed_read_but_keeps_a_success(
    monkeypatch, tmp_path: Path
) -> None:
    binary = tmp_path / "officecli"
    binary.write_text("")
    monkeypatch.setattr(document_tools, "_OFFICE_VERSIONS", {})
    monkeypatch.setattr(document_tools, "_OFFICE_FAILURES", {})
    read = AsyncMock(side_effect=[None, "1.0.163"])
    monkeypatch.setattr(document_tools, "officecli_version", read)
    clock = iter([100.0, 110.0, 200.0])
    monkeypatch.setattr(document_tools, "_now", lambda: next(clock))
    service = document_tools.DocumentToolService()

    assert await service._office_version(str(binary)) is None
    assert await service._office_version(str(binary)) is None
    assert read.await_count == 1
    assert await service._office_version(str(binary)) == "1.0.163"
    assert await service._office_version(str(binary)) == "1.0.163"
    assert read.await_count == 2
