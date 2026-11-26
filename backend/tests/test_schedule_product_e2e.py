"""Local schedule registration, missed-run confirmation and protected document draft."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRule, ScheduleProposal
from app.main import app
from app.schemas.documents import RunApprove
from app.services.documents import DocumentService
from app.services.documents.facade import XLSX
from app.services.file_upload import FileUploadService
from app.services.monitoring import service
from tests.test_monitoring import database  # noqa: F401


@pytest.fixture
async def schedule_api(database, monkeypatch):  # noqa: F811
    factory, room, _rule = database

    async def session():
        async with factory.begin() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db_session, session)
    monkeypatch.setitem(
        app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=room.user_id)
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield factory, room, client, f"{settings.API_V1_STR}/conversations/{room.id}/monitors"


def reminder():
    return {
        "name": "팀 준비",
        "url": "",
        "interval_minutes": 5,
        "task": {"kind": "reminder", "instruction": "문서를 확인하세요."},
    }


@pytest.mark.anyio
async def test_local_proposal_confirmation_and_recovery_are_idempotent(schedule_api, monkeypatch):
    factory, room, client, path = schedule_api
    detect = await client.post(
        path + "/schedule-detection", json={"text": "매주 월요일에 이걸 예약해줘"}
    )
    assert detect.json() == {"status": "needs_time", "recurrence": None}
    assert (
        await client.post(path + "/schedule-detection", json={"text": "예약 방법 알려줘"})
    ).json()["status"] == "ordinary"
    start = await client.post(path + "/proposals", json=reminder())
    assert start.status_code == 201, start.text
    proposal_id = start.json()["id"]
    legacy_local = await client.post(path, json=reminder())
    assert legacy_local.status_code == 422  # only legacy web rules may bypass the proposal
    assert len((await client.get(path)).json()) == 1  # the fixture's preexisting web rule
    other_id = uuid4()
    async with factory.begin() as db:
        db.add(Conversation(id=other_id, user_id=room.user_id))
    missing = await client.post(
        f"{settings.API_V1_STR}/conversations/{other_id}/monitors/proposals/{proposal_id}/confirm"
    )
    assert missing.status_code == 404

    results = await asyncio.gather(
        client.post(path + f"/proposals/{proposal_id}/confirm"),
        client.post(path + f"/proposals/{proposal_id}/confirm"),
    )
    assert [item.status_code for item in results] == [200, 200], [item.text for item in results]
    assert results[0].json()["id"] == results[1].json()["id"]
    rule_id = UUID(results[0].json()["id"])
    bad_edit = await client.patch(path + f"/{rule_id}", json={"task": reminder()["task"]})
    assert bad_edit.status_code == 422
    scope_edit = await client.patch(path + f"/{rule_id}", json={"interval_minutes": 2})
    assert scope_edit.status_code == 400
    now = datetime.now(UTC).replace(microsecond=0)
    async with factory.begin() as db:
        (await db.get(MonitorRule, rule_id)).next_due = now - timedelta(minutes=8)
    monkeypatch.setattr(service, "_started_at", now)
    missed = await client.get(settings.API_V1_STR + "/schedules/missed")
    assert missed.json()[0]["rule_id"] == str(rule_id)
    assert missed.json()[0]["missed_count"] == 2
    async with factory.begin() as db:
        assert await service.claim_job(db, datetime.now(UTC)) is None
    first, retry = await asyncio.gather(
        client.post(path + f"/{rule_id}/confirm"),
        client.post(path + f"/{rule_id}/confirm"),
    )
    assert sorted([first.status_code, retry.status_code]) == [200, 409]
    async with factory.begin() as db:
        job = await service.claim_job(db, datetime.now(UTC))
        assert job
    await service.run_job(job, factory.begin)
    await service.run_job(job, factory.begin)
    history = (await client.get(path + f"/{rule_id}/history")).json()
    assert len(history) == 1
    assert history[0]["status"] == "REMINDER_POSTED"
    assert history[0]["checkpoint"] == "room-task"
    async with factory.begin() as db:
        assert await db.scalar(select(func.count()).select_from(Message)) == 1
    assert (await client.get(settings.API_V1_STR + "/schedules/missed")).json() == []


@pytest.mark.anyio
async def test_schedulable_document_change_uses_room_owned_sources_and_manual_approval(
    schedule_api,
):
    factory, room, client, path = schedule_api
    async with factory.begin() as db:
        message = Message(conversation_id=room.id, role="user", content="업무 자료")
        db.add(message)
        await db.flush()
        files = FileUploadService(db)
        source = await files.upload(
            user_id=room.user_id,
            file_data="15000\n다음 공지".encode(),
            filename="notice.txt",
            content_type="text/plain",
        )
        source.message_id = message.id
        book = await files.upload(
            user_id=room.user_id,
            file_data=(Path(__file__).parent / "fixtures/documents/master.xlsx").read_bytes(),
            filename="book.xlsx",
            content_type=XLSX,
        )
        book.message_id = message.id
    task = {
        "kind": "modify",
        "instruction": "승인할 변경 초안 만들기",
        "source_id": str(source.id),
        "change": {"workbook_id": str(book.id), "sheet": "Sheet1", "cell": "B4", "value": 15000},
    }
    listing = (await client.get(path + "/task-sources")).json()
    assert {entry["format"] for entry in listing} == {"workbook", "text"}
    response = await client.post(path + "/proposals", json={**reminder(), "task": task})
    assert response.status_code == 201, response.text
    result = await client.post(path + "/proposals/" + response.json()["id"] + "/confirm")
    assert result.status_code == 200, result.text
    rule_id = result.json()["id"]
    assert (await client.post(path + f"/{rule_id}/run")).status_code == 200
    async with factory.begin() as db:
        job = await service.claim_job(db, datetime.now(UTC))
        assert job
    await service.run_job(job, factory.begin)
    run = (await client.get(path + f"/{rule_id}/history")).json()[0]
    assert run["status"] == "DOCUMENT_DRAFT_READY", run
    assert "Sheet1!B4" in run["summary"]
    async with factory.begin() as db:
        docs = DocumentService(db, room.id, room.user_id)
        draft = await docs.get(UUID(run["document_run_id"]))
        assert draft.status == "DRAFT_READY" and not draft.is_current
        assert draft.base_version_id == book.id
        assert draft.targets[0].expected_value == 12000
        assert draft.changes[0].value == 15000
        approved = await docs.approve(draft.id, RunApprove(base_version_id=book.id))
        assert approved.status == "APPROVED" and approved.is_current


@pytest.mark.anyio
async def test_cancelled_proposal_cannot_be_registered(schedule_api):
    _, _, client, path = schedule_api
    proposal = await client.post(path + "/proposals", json=reminder())
    proposal_id = proposal.json()["id"]
    assert (await client.delete(path + "/proposals/" + proposal_id)).status_code == 204
    assert (await client.post(path + "/proposals/" + proposal_id + "/confirm")).status_code == 409


@pytest.mark.anyio
async def test_restart_keeps_last_started_checkpoint_and_reprompts_unstarted_run(
    schedule_api, monkeypatch
):
    factory, room, client, path = schedule_api
    rule_ids = []
    for name in ("시작함", "시작 전"):
        proposal = await client.post(path + "/proposals", json={**reminder(), "name": name})
        rule = await client.post(path + "/proposals/" + proposal.json()["id"] + "/confirm")
        rule_ids.append(UUID(rule.json()["id"]))
    first, second = rule_ids
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, first)
        await service.enqueue(db, rule, "2026-11-27T09:00:00+09:00")
        started = await service.claim_job(db, datetime.now(UTC))
        rule = await service.get_rule(db, room.id, second)
        await service.enqueue(db, rule, "2026-11-27T09:00:00+09:00")
    assert started
    monkeypatch.setattr(service, "_started_at", datetime.now(UTC))
    missed = (await client.get(settings.API_V1_STR + "/schedules/missed")).json()
    assert [(row["rule_id"], row["missed_count"]) for row in missed] == [(str(second), 1)]
    for rule, checkpoint in ((first, "running"), (second, "queued")):
        history = (await client.get(path + f"/{rule}/history")).json()
        assert history[0]["status"] == "INTERRUPTED"
        assert history[0]["checkpoint"] == checkpoint
    async with factory.begin() as db:
        assert await service.claim_job(db, datetime.now(UTC)) is None


@pytest.mark.anyio
async def test_unverified_or_old_consent_cannot_authorize_web_summary(schedule_api, monkeypatch):
    from app.services.monitoring import consent
    from app.services.protected_runtime import engines

    factory, room, client, path = schedule_api
    monkeypatch.setattr(engines, "managed_model_ready", lambda: True)
    target = (await client.get(path + "/external-destinations")).json()["managed"]
    submitted = {
        "name": "일일 요약",
        "url": "https://example.test/notices",
        "selector": "main",
        "timezone": "Asia/Seoul",
        "summary_engine": "managed",
        "allow_external": True,
    }
    old_client = await client.post(path, json=submitted)
    assert old_client.status_code == 201
    rejected = await client.post(
        path, json={**submitted, "external_consent_destination": "https://elsewhere.test"}
    )
    assert rejected.status_code == 400
    registered = await client.post(path, json={**submitted, "external_consent_destination": target})
    assert registered.status_code == 201
    new_id = UUID(registered.json()["id"])
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, new_id)
        assert consent.current(rule, datetime.now(UTC))
        assert not consent.current(rule, datetime.now(UTC) + timedelta(days=1))
        legacy = await service.get_rule(db, room.id, UUID(old_client.json()["id"]))
        assert not consent.current(legacy, datetime.now(UTC))
    edited = await client.patch(path + f"/{new_id}", json={"selector": "article"})
    assert edited.status_code == 200
    async with factory.begin() as db:
        other_scope = await service.get_rule(db, room.id, new_id)
        assert not consent.current(other_scope, datetime.now(UTC))


@pytest.mark.parametrize(
    ("prompt", "decision"),
    [
        ("호텔 예약", False),
        ("예약 방법 알려줘", False),
        ("> 매주 월요일에 예약해줘", False),
        ("기록\n아래 작업을 다음 주에 예약해줘", True),
        ("매일 이 방의 보고서를 요약해줘", True),
        ("격주 월요일 공지를 확인해줘", True),
        ("매주 월요일에 문서를 수정해줘", True),
    ],
)
def test_active_reservation_detection_stays_local(prompt: str, decision: bool) -> None:
    from pipeline.schedule_intent import looks_like_schedule

    assert looks_like_schedule(prompt) == decision


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("kind", "status", "size"),
    [("review", "ROOM_REVIEW_READY", 6), ("summary", "ROOM_SUMMARY_READY", 3)],
)
async def test_room_material_schedules_publish_only_selected_local_excerpts(
    schedule_api, kind, status, size
):
    factory, room, client, path = schedule_api
    async with factory.begin() as db:
        message = Message(conversation_id=room.id, role="user", content="방 자료")
        db.add(message)
        await db.flush()
        source = await FileUploadService(db).upload(
            user_id=room.user_id,
            file_data="\n".join(f"합성 근거 {index}" for index in range(9)).encode(),
            filename="fixture.txt",
            content_type="text/plain",
        )
        source.message_id = message.id
    task = {
        "kind": kind,
        "instruction": "자료 확인",
        "source_id": str(source.id),
        "operation": "leading_lines",
    }
    unknown = await client.post(
        path + "/proposals", json={**reminder(), "task": {**task, "operation": "arbitrary_prompt"}}
    )
    assert unknown.status_code == 422
    proposed = await client.post(path + "/proposals", json={**reminder(), "task": task})
    assert proposed.status_code == 201, proposed.text
    reserved = await client.post(path + "/proposals/" + proposed.json()["id"] + "/confirm")
    assert reserved.status_code == 200, reserved.text
    rule_id = reserved.json()["id"]
    started = await client.post(path + f"/{rule_id}/run")
    assert started.status_code == 200, started.text
    async with factory.begin() as db:
        job = await service.claim_job(db, datetime.now(UTC))
        assert job

    async def unexpected_capture(*_args):
        pytest.fail("Room material processing launched browser capture")

    await service.run_job(job, factory.begin, unexpected_capture)
    report = (await client.get(path + f"/{rule_id}/history")).json()[0]
    assert report["status"] == status
    assert report["source_file_id"] == str(source.id)
    assert f"합성 근거 {size - 1}" in report["summary"]
    assert f"합성 근거 {size}" not in report["summary"]
    async with factory.begin() as db:
        posted = await db.scalar(
            select(Message.content).where(
                Message.conversation_id == room.id, Message.model_name == "local-schedule"
            )
        )
    assert report["summary"] in posted


@pytest.mark.anyio
async def test_proposal_does_not_acknowledge_a_failed_commit(schedule_api, monkeypatch):
    factory, _, _, path = schedule_api

    async def fail_before_commit():
        async with factory.begin() as db:
            yield db
            raise RuntimeError("injected commit failure")

    monkeypatch.setitem(app.dependency_overrides, get_db_session, fail_before_commit)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.post(path + "/proposals", json=reminder())
    assert response.status_code == 500
    async with factory.begin() as db:
        assert await db.scalar(select(func.count()).select_from(ScheduleProposal)) == 0


@pytest.mark.anyio
async def test_restart_after_login_resume_does_not_replay_an_already_started_occurrence(
    schedule_api, monkeypatch
):
    from app.services.monitoring.browser import Capture
    from app.services.monitoring.publication import publish

    factory, room, client, path = schedule_api
    created = await client.post(
        path, json={"name": "portal", "url": "https://example.test/notices"}
    )
    assert created.status_code == 201
    rule_id = UUID(created.json()["id"])
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, rule_id)
        await service.enqueue(db, rule, "2026-11-27T09:00:00+09:00")
        original = await service.claim_job(db, datetime.now(UTC))
        assert original
        await publish(db, original[0], Capture("WAITING_AUTH", space=17))
    resumed = await client.post(path + f"/{rule_id}/resume")
    assert resumed.status_code == 200 and resumed.json()["last_status"] == "QUEUED"
    monkeypatch.setattr(service, "_started_at", datetime.now(UTC))
    missed = await client.get(settings.API_V1_STR + "/schedules/missed")
    assert missed.status_code == 200 and missed.json() == []
    history = (await client.get(path + f"/{rule_id}/history")).json()
    assert len(history) == 1 and history[0]["status"] == "WAITING_AUTH"
    assert history[0]["id"] == str(original[0]) and history[0]["checkpoint"] == "browser-login"
    async with factory.begin() as db:
        assert await service.claim_job(db, datetime.now(UTC)) is None
    assert (await client.post(path + f"/{rule_id}/resume")).status_code == 200
    async with factory.begin() as db:
        job = await service.claim_job(db, datetime.now(UTC))
        assert job and job[0] == original[0] and job[3] == 17


@pytest.mark.anyio
async def test_a_room_task_with_expired_lease_cannot_publish_a_message(schedule_api, monkeypatch):
    from sqlalchemy import select

    from app.db.models.conversation import Message
    from app.services.monitoring import tasks

    factory, room, client, path = schedule_api
    result = await client.post(path + "/proposals", json=reminder())
    rule = await client.post(path + "/proposals/" + result.json()["id"] + "/confirm")
    assert rule.status_code == 200
    async with factory.begin() as db:
        await service.act(db, await service.get_rule(db, room.id, UUID(rule.json()["id"])), "run")
        job = await service.claim_job(db, datetime.now(UTC))
    assert job
    validate = tasks.validate_task

    class Clock(datetime):
        moved = False

        @classmethod
        def now(cls, tz=None):
            current = datetime.now(tz)
            return current + timedelta(days=1) if cls.moved else current

    async def slow_validation(*args):
        await validate(*args)
        Clock.moved = True

    monkeypatch.setattr(tasks, "datetime", Clock)
    monkeypatch.setattr(tasks, "validate_task", slow_validation)
    await service.run_job(job, sessions=factory.begin)
    records = (await client.get(path + "/" + rule.json()["id"] + "/history")).json()
    assert records[0]["status"] == "EXPIRED"
    async with factory.begin() as db:
        assert not list(await db.scalars(select(Message).where(Message.conversation_id == room.id)))


@pytest.mark.anyio
async def test_short_desktop_resume_requires_confirmation(schedule_api, monkeypatch, tmp_path):
    from app.services.monitoring.power import read_power_state

    factory, room, client, path = schedule_api
    proposal = await client.post(path + "/proposals", json=reminder())
    saved = await client.post(path + "/proposals/" + proposal.json()["id"] + "/confirm")
    assert saved.status_code == 200
    rule_id = UUID(saved.json()["id"])
    wake = datetime.now(UTC).replace(microsecond=0)
    due = wake - timedelta(seconds=10)
    state = tmp_path / "monitor-power"
    monkeypatch.setenv("POOKA_MONITOR_POWER_STATE", str(state))
    state.write_text("suspended")
    assert read_power_state() == (True, None)
    state.write_text(str(int(wake.timestamp() * 1000)))
    paused, cutoff = read_power_state()
    assert not paused and cutoff == wake
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, rule_id)
        rule.next_due = due
        await db.flush()
        await service.advance_due(db, wake, recovered_at=cutoff)
        await db.refresh(rule)
        assert rule.missed_count == 1 and rule.active_id is None


@pytest.mark.anyio
async def test_decision_folds_due_occurrence_and_recovers_entire_unclaimed_bundle(
    schedule_api, monkeypatch
):
    factory, room, client, path = schedule_api
    proposal = await client.post(path + "/proposals", json=reminder())
    saved = await client.post(path + "/proposals/" + proposal.json()["id"] + "/confirm")
    assert saved.status_code == 200
    rule_id = UUID(saved.json()["id"])
    now = datetime.now(UTC).replace(microsecond=0)
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, rule_id)
        rule.next_due, rule.missed_count = now - timedelta(seconds=1), 3

    response = await client.post(path + f"/{rule_id}/confirm")
    assert response.status_code == 200
    async with factory.begin() as db:
        assert await service.advance_due(db, now) == 0

    monkeypatch.setattr(service, "_started_at", datetime.now(UTC))
    missed = await client.get(settings.API_V1_STR + "/schedules/missed")
    assert missed.status_code == 200
    assert missed.json()[0]["missed_count"] == 4
    skipped = await client.post(path + f"/{rule_id}/skip")
    assert skipped.status_code == 200
    history = (await client.get(path + f"/{rule_id}/history")).json()
    assert [row["status"] for row in history] == ["SKIPPED_MISSED", "INTERRUPTED"]
    assert history[0]["summary"] == "지난 4회 건너뜀"


@pytest.mark.anyio
async def test_manual_run_cannot_bypass_an_unreconciled_wake(schedule_api, monkeypatch, tmp_path):
    factory, room, client, path = schedule_api
    proposal = await client.post(path + "/proposals", json=reminder())
    saved = await client.post(path + "/proposals/" + proposal.json()["id"] + "/confirm")
    rule_id = UUID(saved.json()["id"])
    now = datetime.now(UTC).replace(microsecond=0)
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, rule_id)
        rule.next_due = now - timedelta(seconds=1)
    state = tmp_path / "monitor-power"
    monkeypatch.setenv("POOKA_MONITOR_POWER_STATE", str(state))
    state.write_text(str(int(now.timestamp() * 1000)))
    refused = await client.post(path + f"/{rule_id}/run")
    assert refused.status_code == 409
    missed = await client.get(settings.API_V1_STR + "/schedules/missed")
    assert missed.status_code == 200 and missed.json()[0]["missed_count"] == 1
    async with factory.begin() as db:
        assert await service.claim_job(db, now) is None
