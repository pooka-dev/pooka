"""Account scope, external-summary consent and the worker step of the room monitor."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.schemas.monitor import MonitorEdit, MonitorInput
from app.services.file_upload import FileUploadService
from app.services.monitoring import scope, service, summary
from app.services.monitoring.browser import Capture
from app.services.protected_runtime.privacy import ProtectionError
from tests.test_monitoring import database as database


async def claim(factory, rule_id):
    async with factory.begin() as db:
        rule = await db.get(MonitorRule, rule_id)
        await service.act(db, rule, "run")
        job = await service.claim_job(db, datetime.now(UTC))
    assert job is not None
    return job


async def publish(factory, rule_id, text, summary_text=None):
    job = await claim(factory, rule_id)
    async with factory.begin() as db:
        await service.publish(db, job[0], Capture("COLLECTED", text), summary_text)
        return await db.get(MonitorRun, job[0])


async def counts(factory):
    async with factory.begin() as db:
        files = await db.scalar(select(func.count()).select_from(ChatFile))
        messages = await db.scalar(select(func.count()).select_from(Message))
    return files, messages


@pytest.mark.parametrize("label", ["", "x" * 121])
def test_account_label_is_bounded(label):
    with pytest.raises(ValidationError):
        MonitorInput(name="공지", url="https://vendor.example/notices", account=label)


@pytest.mark.anyio
async def test_baseline_records_the_run_scope_and_account(database):
    factory, room, rule = database
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.account = "acct-a"
    run = await publish(factory, rule.id, "공통 제목\n12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert run.status == "BASELINE_SAVED" and run.account == "acct-a"
        assert current.baseline_scope == {
            "browser": "ego-lite",
            "room": str(room.id),
            "account": "acct-a",
            "url": "https://vendor.example/notices",
            "selector": "main",
            "response_scope": None,
        }
        assert scope.of_baseline(current) == current.baseline_scope


@pytest.mark.anyio
async def test_unconfirmed_account_never_diffs_or_replaces_the_baseline(database):
    factory, _room, rule = database
    first = await publish(factory, rule.id, "공통 제목\n12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        # Injected state: the account differs, but no confirmed change cleared the baseline.
        current.account = "acct-b"
    before = await counts(factory)
    second = await publish(factory, rule.id, "공통 제목\n90000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert second.status == current.last_status == "SCOPE_MISMATCH"
        assert current.baseline_id == first.source_file_id and second.source_file_id is None
    assert await counts(factory) == before


@pytest.mark.anyio
async def test_confirmed_account_change_starts_a_new_baseline(database):
    factory, _room, rule = database
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.account = "acct-a"
    await publish(factory, rule.id, "공통 제목\n12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        edited = await service.edit(db, current, MonitorEdit(account="acct-b"))
        assert edited.baseline_id is None and edited.baseline_scope is None
        # Editing to the same label keeps the scope.
        same = await service.edit(db, edited, MonitorEdit(account="acct-b"))
        assert same.account == "acct-b"
    run = await publish(factory, rule.id, "공통 제목\n90000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert run.status == "BASELINE_SAVED"
        assert current.baseline_scope["account"] == "acct-b"


@pytest.mark.anyio
async def test_legacy_baseline_without_scope(database):
    """Baselines saved before scope tracking belong to the rule's room, URL and selector."""
    factory, room, rule = database
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        legacy = await FileUploadService(db).upload(
            user_id=room.user_id, file_data=b"old", filename="old.txt", content_type="text/plain"
        )
        current.baseline_id = legacy.id
    assert (await publish(factory, rule.id, "new")).status == "CHANGED"
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.baseline_scope = None
        current.account = "acct-a"
    # An account-scoped run is never compared with an unattributed snapshot.
    assert (await publish(factory, rule.id, "newer")).status == "SCOPE_MISMATCH"


@pytest.mark.anyio
async def test_summary_is_not_prepared_across_scopes(database, monkeypatch):
    factory, _room, rule = database
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.summary_engine = "local"
    await publish(factory, rule.id, "12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.baseline_scope = current.baseline_scope | {"account": "acct-a"}
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        assert await summary.prepare(db, job[0], "15000") is None
        run = await db.get(MonitorRun, job[0])
        assert run.status == "RUNNING"


@pytest.mark.anyio
@pytest.mark.parametrize("engine", ["managed", "claude-managed", "company"])
async def test_external_summary_without_consent_is_refused_before_connection(engine, monkeypatch):
    connection = AsyncMock()
    monkeypatch.setattr(summary, "connection", connection)
    send = AsyncMock()
    monkeypatch.setattr(summary, "complete_request", send)
    request = summary.SummaryRequest(engine, False, "12000", "15000", {}, {}, None)
    with pytest.raises(ProtectionError) as refused:
        await summary.summarize(request)
    assert refused.value.code == "EXTERNAL_CONSENT_REQUIRED"
    connection.assert_not_called()
    send.assert_not_awaited()


@pytest.mark.anyio
async def test_worker_step_records_refused_consent_and_keeps_the_baseline(database, monkeypatch):
    factory, _room, rule = database
    first = await publish(factory, rule.id, "공통 제목\n12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.summary_engine, current.allow_external = "managed", False
    send = AsyncMock()
    monkeypatch.setattr(summary, "complete_request", send)
    job = await claim(factory, rule.id)
    before = await counts(factory)

    async def changed(*_job):
        return Capture("COLLECTED", "공통 제목\n15000")

    await service.run_job(job, factory.begin, capture=changed)
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        run = await db.get(MonitorRun, job[0])
        assert run.status == current.last_status == "EXTERNAL_CONSENT_REQUIRED"
        assert current.baseline_id == first.source_file_id and current.active_id is None
    assert await counts(factory) == before
    send.assert_not_awaited()


@pytest.mark.anyio
async def test_worker_step_redacts_a_canvas_locally(database, monkeypatch):
    factory, _room, rule = database
    seen = []

    async def redactor(image, terms, aliases):
        seen.append(image)
        return type("Redacted", (), {"text": "Quote 15000\n[가림]"})()

    monkeypatch.setattr(service, "process_image", redactor)
    job = await claim(factory, rule.id)

    async def canvas(*_job):
        return Capture("CANVAS_READY", image=b"\x89PNG\r\n\x1a\nfixture")

    await service.run_job(job, factory.begin, capture=canvas)
    async with factory.begin() as db:
        run = await db.get(MonitorRun, job[0])
        source = await db.get(ChatFile, run.source_file_id)
        assert run.status == "BASELINE_SAVED" and source.parsed_content == "Quote 15000\n[가림]"
    assert seen == [b"\x89PNG\r\n\x1a\nfixture"]


@pytest.mark.anyio
async def test_read_canvas_maps_a_refused_redaction_to_its_code():
    async def refuse(image, terms, aliases):
        raise BadRequestError(message="uncertain", code="OCR_UNCERTAIN")

    assert await service.read_canvas(b"png", {}, {}, refuse) == Capture("OCR_UNCERTAIN")
