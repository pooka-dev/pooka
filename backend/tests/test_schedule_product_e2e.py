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
from app.db.models.monitor import MonitorRule, MonitorRun, ScheduleProposal
from app.db.models.user import User
from app.main import app
from app.schemas.documents import RunApprove
from app.services.documents import DocumentService
from app.services.documents.facade import XLSX
from app.services.file_upload import FileUploadService
from app.services.monitoring import service
from app.services.monitoring.browser import Capture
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


@pytest.mark.anyio
async def test_web_rule_pins_browser_at_preview_and_passes_owner_to_worker(schedule_api):
    factory, room, client, path = schedule_api
    async with factory.begin() as db:
        owner = await db.get(User, room.user_id)
        owner.monitor_browser = "chrome"
    data = {"name": "Portal", "url": "https://example.test/news"}
    proposed = await client.post(path + "/proposals", json=data)
    assert proposed.is_success
    async with factory.begin() as db:
        (await db.get(User, room.user_id)).monitor_browser = "ego-lite"
    rule = (await client.post(path + "/proposals/" + proposed.json()["id"] + "/confirm")).json()
    assert rule["browser"] == "chrome"
    async with factory.begin() as db:
        current = await db.get(MonitorRule, UUID(rule["id"]))
        await service.act(db, current, "run")
        job = await service.claim_job(db, datetime.now(UTC))

    async def capture(*args, chrome_owner):
        assert chrome_owner == room.user_id
        return Capture("WAITING_AUTH", space=123)

    await service.run_job(job, factory.begin, capture)
    resumed = await client.post(
        path + "/" + rule["id"] + "/resume", params={"expected_run": str(job[0])}
    )
    assert resumed.is_success
    async with factory.begin() as db:
        continued = await service.claim_job(db, datetime.now(UTC))
        assert continued[0] == job[0] and continued[3] == 123
        assert (await db.get(MonitorRun, job[0])).browser == "chrome"


def reminder():
    return {
        "name": "팀 준비",
        "url": "",
        "interval_minutes": 5,
        "task": {"kind": "reminder", "instruction": "문서를 확인하세요."},
    }


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["sequential", "parallel"])
async def test_missed_batch_queues_only_confirmed_owned_schedules(schedule_api, monkeypatch, mode):
    from app.schemas.monitor import MonitorInput

    factory, room, client, _ = schedule_api
    now = datetime.now(UTC).replace(microsecond=0)
    async with factory.begin() as db:
        other_user = User(email="other@example.test")
        db.add(other_user)
        await db.flush()
        other_room = Conversation(user_id=other_user.id)
        db.add(other_room)
        await db.flush()
        rule = MonitorInput(name="점검", url="https://example.test/notices", interval_minutes=5)
        older = await service.create(db, room.id, rule, first_due=now - timedelta(minutes=9))
        newer = await service.create(db, room.id, rule, first_due=now - timedelta(minutes=3))
        foreign = await service.create(db, other_room.id, rule, first_due=older.next_due)
    monkeypatch.setattr(service, "_started_at", now)
    path = settings.API_V1_STR + "/schedules/missed"
    rows = (await client.get(path)).json()
    assert [(row["rule_id"], row["missed_count"], row["can_run"]) for row in rows] == [
        (str(older.id), 2, True),
        (str(newer.id), 1, True),
    ]
    assert datetime.fromisoformat(rows[0]["first_due"]) == older.next_due
    async with factory.begin() as db:
        assert await service.claim_job(db, now) is None

    selection_keys = ("rule_id", "missed_count", "first_due", "definition_revision")
    selected = [{key: row[key] for key in selection_keys} for row in reversed(rows)]
    foreign_selection = {**selected[1], "rule_id": str(foreign.id)}
    forbidden = await client.post(
        path + "/run", json={"mode": mode, "schedules": [selected[0], foreign_selection]}
    )
    assert forbidden.status_code == 404
    assert (await client.get(path)).json() == rows

    async with factory.begin() as db:
        saved = await db.get(MonitorRule, older.id)
        saved.selector = "#changed-scope"
    stale = await client.post(path + "/run", json={"mode": mode, "schedules": [selected[1]]})
    assert stale.json() == {"queued": 0, "skipped": 1}
    rows = (await client.get(path)).json()
    selected = [{key: row[key] for key in selection_keys} for row in reversed(rows)]

    body = {"mode": mode, "schedules": selected}
    results = await asyncio.gather(*(client.post(path + "/run", json=body) for _ in range(2)))
    assert [response.status_code for response in results] == [200, 200]
    assert sorted(response.json()["queued"] for response in results) == [0, 2]
    assert sorted(response.json()["skipped"] for response in results) == [0, 2]
    assert (await client.get(path)).json() == []
    async with factory.begin() as db:
        runs = list(await db.scalars(select(MonitorRun).order_by(MonitorRun.queue_position)))
        assert [(run.rule_id, run.scheduled_for, run.allow_parallel) for run in runs] == [
            (older.id, older.next_due, mode == "parallel"),
            (newer.id, newer.next_due, mode == "parallel"),
        ]
        runs[0].created_at = now + timedelta(seconds=1)
        runs[1].created_at = now - timedelta(seconds=1)
        await db.flush()
        first = await service.claim_job(db, now)
        assert first and first[0] == runs[0].id
        second = await service._claim_next_job(db, now, require_parallel=True)
        if mode == "parallel":
            assert second and second[0][0] == runs[1].id
        else:
            assert second is None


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
    assert history[0]["checklist"] == []
    response = await client.patch(
        path + f"/{rule_id}/runs/{history[0]['id']}/checklist/0", json={"checked": True}
    )
    assert response.status_code == 404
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
    assert datetime.fromisoformat(missed[0]["first_due"]) == datetime.fromisoformat(
        "2026-11-27T09:00:00+09:00"
    )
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
    resume_url = path + f"/{rule_id}/resume"
    selected_run = {"expected_run": str(original[0])}
    resumed = await client.post(resume_url, params=selected_run)
    assert resumed.status_code == 200 and resumed.json()["last_status"] == "QUEUED"
    monkeypatch.setattr(service, "_started_at", datetime.now(UTC))
    missed = await client.get(settings.API_V1_STR + "/schedules/missed")
    assert missed.status_code == 200 and missed.json() == []
    history = (await client.get(path + f"/{rule_id}/history")).json()
    assert len(history) == 1 and history[0]["status"] == "WAITING_AUTH"
    assert history[0]["id"] == str(original[0]) and history[0]["checkpoint"] == "browser-login"
    async with factory.begin() as db:
        assert await service.claim_job(db, datetime.now(UTC)) is None
    assert (await client.post(resume_url, params=selected_run)).status_code == 200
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


@pytest.mark.anyio
async def test_weekly_checklist_occurrences_are_local_independent_and_room_owned(
    schedule_api, monkeypatch
):
    factory, room, client, path = schedule_api
    detection = await client.post(
        path + "/schedule-detection",
        json={
            "text": "매주 금요일 4시에 이 방에 마감 체크리스트를 올려 줘.",
            "timezone": "Asia/Seoul",
        },
    )
    recurrence = detection.json()["recurrence"]
    assert detection.json()["status"] == "proposal"
    assert (recurrence["weekday"], recurrence["at_time"]) == (4, "04:00")
    labels = ["자료 확인", "담당자 서명", "마감 공유"]
    body = {
        "name": "주간 마감",
        "url": "",
        **recurrence,
        "task": {
            "kind": "checklist",
            "instruction": "마감 체크리스트",
            "items": ["  자료 확인  ", *labels[1:]],
        },
    }
    old_rule = (await client.get(path)).json()[0]["id"]
    proposed = await client.post(path + "/proposals", json=body)
    assert proposed.status_code == 201, proposed.text
    assert len((await client.get(path)).json()) == 1
    async with factory.begin() as db:
        assert await db.scalar(select(func.count()).select_from(Message)) == 0
        (await db.get(MonitorRule, UUID(old_rule))).enabled = False
    confirmed = await client.post(path + "/proposals/" + proposed.json()["id"] + "/confirm")
    assert confirmed.status_code == 200, confirmed.text
    rule = confirmed.json()
    assert rule["next_due"] == proposed.json()["next_due"]
    assert rule["task"]["items"] == labels
    rule_path = path + "/" + rule["id"]

    async def unexpected_capture(*_args):
        pytest.fail("The local checklist launched a browser")

    async def run_at_due():
        async with factory.begin() as db:
            stored = await service.get_rule(db, room.id, UUID(rule["id"]))
            assert await service.advance_due(db, stored.next_due) == 1
            job = await service.claim_job(db, datetime.now(UTC))
            assert job
        await service.run_job(job, factory.begin, unexpected_capture)
        await service.run_job(job, factory.begin, unexpected_capture)
        return (await client.get(rule_path + "/history")).json()[0]

    first = await run_at_due()
    unchecked = [{"label": label, "checked": False} for label in labels]
    assert first["status"] == "CHECKLIST_POSTED" and first["checklist"] == unchecked
    async with factory.begin() as db:
        posted = (await db.scalars(select(Message).where(Message.conversation_id == room.id))).one()
        assert posted.model_name == "local-schedule" and all(
            label in posted.content for label in labels
        )
    suffix = "/runs/" + first["id"] + "/checklist/"
    item_path = rule_path + suffix
    checks = await asyncio.gather(
        *(client.patch(item_path + str(index), json={"checked": True}) for index in (0, 1, 1))
    )
    assert [response.status_code for response in checks] == [204] * 3
    second = await run_at_due()
    assert second["id"] != first["id"] and second["checklist"] == unchecked
    assert (await client.patch(item_path + "0", json={"checked": False})).status_code == 204
    assert (await client.patch(item_path + "1", json={"checked": "false"})).status_code == 422
    for index, status in ((-1, 422), (3, 404), (20, 422)):
        assert (
            await client.patch(item_path + str(index), json={"checked": False})
        ).status_code == status
    assert (
        await client.patch(path + "/" + old_rule + suffix + "1", json={"checked": False})
    ).status_code == 404
    other_room = uuid4()
    async with factory.begin() as db:
        db.add(Conversation(id=other_room, user_id=room.user_id))
    wrong_room_path = item_path.replace(str(room.id), str(other_room))
    assert (await client.patch(wrong_room_path + "1", json={"checked": False})).status_code == 404
    with monkeypatch.context() as context:
        context.setitem(
            app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=uuid4())
        )
        assert (await client.patch(item_path + "1", json={"checked": False})).status_code == 404
    latest, saved = (await client.get(rule_path + "/history")).json()
    assert latest["checklist"] == unchecked
    assert [item["checked"] for item in saved["checklist"]] == [False, True, False]
    async with factory.begin() as db:
        assert await db.scalar(select(func.count()).select_from(Message)) == 2


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("kind", "items"),
    [
        ("checklist", []),
        ("checklist", [" "]),
        ("checklist", ["a\nb"]),
        ("checklist", ["a" * 161]),
        ("checklist", ["a"] * 21),
        ("reminder", ["a"]),
    ],
)
async def test_proposal_rejects_invalid_checklist_items(schedule_api, kind, items):
    _, _, client, path = schedule_api
    task = {"kind": kind, "instruction": "자료 확인", "items": items}
    assert (
        await client.post(path + "/proposals", json={**reminder(), "task": task})
    ).status_code == 422


@pytest.mark.anyio
async def test_desktop_intent_contract_matches_cli_guard(schedule_api):
    import json
    from pathlib import Path

    from pipeline.schedule_intent import looks_like_schedule

    _, _, client, path = schedule_api
    examples = Path(__file__).parent / "fixtures/schedule/desktop-inputs.json"
    for case in json.loads(examples.read_text(encoding="utf-8")):
        text, status = case["text"], case["status"]
        response = await client.post(path + "/schedule-detection", json={"text": text})
        assert response.json()["status"] == status, text
        assert looks_like_schedule(text) == (status != "ordinary"), text


@pytest.mark.anyio
async def test_one_time_reminders_and_incomplete_recurring_requests_stay_local(schedule_api):
    from pipeline.schedule_intent import looks_like_schedule

    _, _, client, path = schedule_api
    for text, status in (
        ("내일 아침 9시에 알려줘", "unsupported_once"),
        ("내일 아침 9시에 알림 예약해줘", "unsupported_once"),
        ("내일 9시에 한 번만 알려줘", "unsupported_once"),
        ("내일 오전 9시에 딱 한 번 알림 예약해줘", "unsupported_once"),
        ("내일 9시에 회의 알림을 예약해줘", "unsupported_once"),
        ("내일 9시에 회의 시작을 알려줘", "unsupported_once"),
        ("내일 9시에 비가 올지 알려줘", "ordinary"),
        ("내일 9시에 회의가 있는지 알려줘", "ordinary"),
        ("내일 9시에 현재 가격을 알려줘", "ordinary"),
        ("\u2018내일 9시에 한 번만 알려줘\u2019의 뜻을 알려줘", "ordinary"),
        ("내일 9시에 회의 알림을 예약하지 마", "ordinary"),
        ("내일 회의 내용을 매일 알려줘", "needs_time"),
        ("매일 오전 9시에 알려줘", "proposal"),
        ("'내일 아침 9시에 알려줘'라는 요청의 기록을 보여줘", "ordinary"),
        ("어제 아침 9시에 보낸 알림을 알려줘", "ordinary"),
        ("과거 요청: 내일 아침 9시에 알림 예약해줘", "ordinary"),
        ("내일 아침 9시에 알림 예약해줘?", "ordinary"),
        ("내일 아침 9시에 알림 예약하지 마", "ordinary"),
        ("내일 아침 9시에 예약된 알림을 취소해줘", "ordinary"),
    ):
        result = await client.post(path + "/schedule-detection", json={"text": text})
        assert result.json()["status"] == status, text
        assert (result.json()["recurrence"] is None) == (status != "proposal")
        # The CLI preflight, first turn and follow-up routes use this guard before dispatch.
        assert looks_like_schedule(text) == (status != "ordinary"), text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "text",
    [
        "내일 아침 9시에 알림 예약해줘",
        "내일 9시에 한 번만 알려줘",
        "내일 오전 9시에 딱 한 번 알림 예약해줘",
        "내일 9시에 회의 알림을 예약해줘",
        "내일 오전 9시에 알림을 한 번만 보내줘",
        "매일 오전 9시에 알람 설정해줘",
        "내일 오전 9시에 알람을 한 번만 울려줘",
        "내일 한 번만 오전 9시에 알려줘",
        "내일 아침 9시에 한 번만 알려줘.\n내용은 '마감 확인'이야.",
    ],
)
async def test_schedule_request_cannot_reach_first_turn_or_live_cli_inputs(schedule_api, text):
    from app.services.protected_runtime.input_plan import CLI_TEXT_LIMIT

    _, room, client, _ = schedule_api
    base = f"{settings.API_V1_STR}/runtime/rooms/{room.id}"
    run_path = f"{base}/cli-runs/{uuid4()}"
    long_text = "가" * CLI_TEXT_LIMIT + "\n" + text
    for url, body in (
        (
            base + "/cli-chat",
            {"engine": "claude", "text": text, "allow_external": True, "protected": False},
        ),
        (base + "/cli-input-plan", {"engine": "claude", "text": long_text}),
        (run_path + "/input", {"attempt": str(uuid4()), "text": text}),
        (run_path + "/input-plan", {"text": long_text}),
        (run_path + "/answer", {"question": "q", "answers": [{"text": text}]}),
    ):
        response = await client.post(url, json=body)
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_ERROR" and "예약" in error["message"]


@pytest.mark.anyio
async def test_posts_returns_latest_thirty_only_from_room_in_chronological_order(
    schedule_api, monkeypatch
):
    factory, room, client, path = schedule_api
    timestamp = datetime.now(UTC)
    other = uuid4()
    ids = [UUID(int=n + 1) for n in range(33)]
    async with factory.begin() as db:
        db.add(Conversation(id=other, user_id=room.user_id))
        await db.flush()
        for n in reversed(range(len(ids))):
            db.add(
                Message(
                    id=ids[n],
                    conversation_id=room.id,
                    role="assistant",
                    model_name="local-schedule",
                    content=str(n),
                    created_at=timestamp + timedelta(seconds=n // 3),
                )
            )
        db.add_all(
            [
                Message(
                    conversation_id=room.id,
                    role="user",
                    content="사용자 글",
                    model_name="local-schedule",
                ),
                Message(
                    conversation_id=room.id,
                    role="assistant",
                    content="CLI 답변",
                    model_name="claude",
                ),
                Message(
                    conversation_id=other,
                    role="assistant",
                    content="다른 방",
                    model_name="local-schedule",
                ),
            ]
        )
    response = await client.get(path + "/posts")
    assert response.status_code == 200, response.text
    posts = response.json()
    assert [post["id"] for post in posts] == [str(item) for item in ids[-30:]]
    assert all(post["conversation_id"] == str(room.id) for post in posts)
    assert set(posts[0]) == {"id", "conversation_id", "role", "content", "created_at", "model_name"}
    assert (await client.get(path + "/posts")).json() == posts
    elsewhere = (await client.get(path.replace(str(room.id), str(other)) + "/posts")).json()
    assert [post["content"] for post in elsewhere] == ["다른 방"]
    monkeypatch.setitem(
        app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=uuid4())
    )
    assert (await client.get(path + "/posts")).status_code == 404


@pytest.mark.anyio
async def test_weekly_first_occurrence_must_still_be_in_the_future_at_confirmation(
    schedule_api, monkeypatch
):
    from zoneinfo import ZoneInfo

    from app.services.monitoring import proposals

    _, _, client, path = schedule_api
    seoul = ZoneInfo("Asia/Seoul")
    # Friday 03:59 KST. A weekly rule previewed here should say 04:00 that same day.
    now = datetime(2026, 11, 27, 3, 59, tzinfo=seoul).astimezone(UTC)
    monkeypatch.setattr(proposals, "utc_now", lambda: now)
    body = {**reminder(), "at_time": "04:00", "weekday": 4, "timezone": "Asia/Seoul"}
    view = (await client.post(path + "/proposals", json=body)).json()
    expected = now + timedelta(minutes=1)
    assert datetime.fromisoformat(view["next_due"]) == expected

    now += timedelta(minutes=2)
    confirm = path + "/proposals/" + view["id"] + "/confirm"
    rejected = await client.post(confirm)
    assert (
        rejected.status_code == 409
        and rejected.json()["error"]["code"] == "SCHEDULE_REVIEW_REQUIRED"
    )
    assert len((await client.get(path)).json()) == 1
    assert (await client.delete(path + "/proposals/" + view["id"])).status_code == 204
    assert (await client.post(confirm)).status_code == 409

    fresh = (await client.post(path + "/proposals", json=body)).json()
    assert datetime.fromisoformat(fresh["next_due"]) == expected + timedelta(weeks=1)
    confirmed = await client.post(path + "/proposals/" + fresh["id"] + "/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["next_due"] == fresh["next_due"]


@pytest.mark.anyio
async def test_interval_rule_pins_preview_and_confirmed_retries_survive_expiration(
    schedule_api, monkeypatch
):
    from app.services.monitoring import proposals

    _, _, client, path = schedule_api
    now = datetime(2026, 11, 27, 1, 2, 3, tzinfo=UTC)
    monkeypatch.setattr(proposals, "utc_now", lambda: now)
    first, stale = [
        (await client.post(path + "/proposals", json=reminder())).json() for _ in range(2)
    ]
    assert datetime.fromisoformat(first["next_due"]) == now + timedelta(minutes=5)
    now += timedelta(minutes=4)
    confirm = path + "/proposals/" + first["id"] + "/confirm"
    saved = await client.post(confirm)
    assert saved.status_code == 200 and saved.json()["next_due"] == first["next_due"]
    now += timedelta(minutes=1)  # Exactly at the reviewed occurrence is already due.
    rejected = await client.post(path + "/proposals/" + stale["id"] + "/confirm")
    assert (
        rejected.status_code == 409
        and rejected.json()["error"]["code"] == "SCHEDULE_REVIEW_REQUIRED"
    )
    now += timedelta(hours=1)
    retry = await client.post(confirm)
    assert retry.status_code == 200 and retry.json() == saved.json()
    assert len((await client.get(path)).json()) == 2


@pytest.mark.anyio
async def test_unconfirmed_legacy_proposal_requires_review_of_its_first_occurrence(schedule_api):
    factory, room, client, path = schedule_api
    async with factory.begin() as db:
        old = ScheduleProposal(
            conversation_id=room.id,
            owner_id=room.user_id,
            data=reminder(),
            deadline=datetime.now(UTC) + timedelta(minutes=10),
        )
        db.add(old)
        await db.flush()
        proposal_id = old.id
    rejected = await client.post(path + f"/proposals/{proposal_id}/confirm")
    assert (
        rejected.status_code == 409
        and rejected.json()["error"]["code"] == "SCHEDULE_REVIEW_REQUIRED"
    )
    assert len((await client.get(path)).json()) == 1
