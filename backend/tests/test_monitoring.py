import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.db.base import Base
from app.db.models.conversation import Conversation, Message
from app.db.models.monitor import MonitorRun
from app.db.models.user import User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.monitor import MissedScheduleBatch, MonitorEdit, MonitorInput
from app.services.monitoring import consent, service
from app.services.monitoring.attention import pending_attention
from app.services.monitoring.browser import Capture
from app.services.storage_budget import StorageFull, reserve_bytes, set_limit, usage


@pytest.mark.parametrize("schema", [MonitorInput, MonitorEdit])
def test_monitor_consent_rejects_a_string(schema: type[MonitorInput | MonitorEdit]) -> None:
    body = {
        "name": "구매 공지",
        "url": "https://vendor.example/notices",
        "summary_engine": "managed",
        "allow_external": "yes",
    }
    with pytest.raises(ValidationError) as error:
        schema.model_validate(body)
    assert [item["loc"] for item in error.value.errors()] == [("allow_external",)]


@pytest.fixture
async def database(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    engine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "db.sqlite3"))
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory.begin() as db:
        user = User(email="test@example.test")
        db.add(user)
        await db.flush()
        room = Conversation(user_id=user.id)
        db.add(room)
        await db.flush()
        rule = await service.create(
            db, room.id, MonitorInput(name="구매 공지", url="https://vendor.example/notices")
        )
    yield factory, room, rule
    await engine.dispose()


@pytest.mark.anyio
async def test_capture_checkpoints_approval_and_delta(database):
    factory, room, rule = database
    now = datetime.now(UTC)
    for step in ["login", "first", "same", "changed", "cancelled", "storage"]:
        async with factory.begin() as db:
            current = await service.get_rule(db, room.id, rule.id)
            await service.act(db, current, "resume" if step == "first" else "run")
            run_id = current.active_id
            await service.act(db, current, "run")
            assert run_id == current.active_id
        async with factory.begin() as db:
            job = await service.claim_job(db, now)
            assert job[0] == run_id
            assert job[3] == (42 if step == "first" else None)
            assert await service.claim_job(db, now) is None
        async with factory.begin() as db:
            if step == "cancelled":
                await service.act(db, await service.get_rule(db, room.id, rule.id), "cancel")
            if step == "storage":
                set_limit(1)
            result = (
                Capture("WAITING_AUTH", space=42)
                if step == "login"
                else Capture("COLLECTED", "공지 A" if step in {"first", "same"} else "공지 " + step)
            )
            await service.publish(db, run_id, result)
            await service.publish(db, run_id, result)
            expected = {
                "login": "WAITING_AUTH",
                "first": "BASELINE_SAVED",
                "same": "SKIPPED_NO_CHANGE",
                "changed": "CHANGED",
                "cancelled": "CANCELLED",
                "storage": "STORAGE_FULL",
            }
            assert (await db.get(MonitorRun, run_id)).status == expected[step]
            if step == "login":
                items = await pending_attention(db, room.user_id)
                assert [(item.kind, item.run_id) for item in items] == [("login", run_id)]
                assert await pending_attention(db, uuid4()) == []
                for action in ("resume", "cancel"):
                    with pytest.raises(AlreadyExistsError):
                        await service.act(
                            db,
                            await service.get_rule(db, room.id, rule.id),
                            action,
                            expected_run=uuid4(),
                        )
                assert (await db.get(MonitorRun, run_id)).status == "WAITING_AUTH"
            if step == "first":
                assert await pending_attention(db, room.user_id) == []
    async with factory.begin() as db:
        assert await db.scalar(select(func.count()).select_from(Message)) == 2
        with pytest.raises(NotFoundError):
            await service.check_room(db, room.id, uuid4())


@pytest.mark.anyio
@pytest.mark.parametrize("skip", [False, True])
async def test_captcha_policy_applies_to_one_occurrence(database, skip):
    factory, room, rule = database
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        assert not current.skip_captcha
        if skip:
            await service.edit(db, current, MonitorEdit(skip_captcha=True))
        due = current.next_due
        await service.act(db, current, "run")
        job = await service.claim_job(db, datetime.now(UTC))

    async def challenged(*args, skip_captcha=False):
        assert args == job and skip_captcha is skip
        return Capture("SKIPPED_CAPTCHA") if skip_captcha else Capture("WAITING_CAPTCHA", space=45)

    await service.run_job(job, factory.begin, challenged)
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        run = await db.get(MonitorRun, job[0])
        assert current.baseline_id is run.source_file_id is None
        assert current.next_due == due and current.enabled
        items = await pending_attention(db, room.user_id)
        if skip:
            assert current.active_id is None and not items
            assert current.last_status == run.status == "SKIPPED_CAPTCHA"
        else:
            assert [(item.kind, item.run_id) for item in items] == [("captcha", run.id)]
            assert run.checkpoint == "browser-captcha"
            await service.act(db, current, "resume", expected_run=run.id)
            await db.flush()
            await service.recover_interrupted(db, datetime.now(UTC))
            assert run.status == "WAITING_CAPTCHA"
            await service.act(db, current, "resume", expected_run=run.id)
            restored = await service.claim_job(db, datetime.now(UTC))
            assert restored[0] == run.id and restored[3] == 45
            await service.publish(db, run.id, Capture("COLLECTED", "New notice"))
            assert current.last_status == "BASELINE_SAVED"


@pytest.mark.anyio
async def test_attention_hides_consent_after_a_grant(database, monkeypatch):
    factory, room, rule = database
    monkeypatch.setattr(consent, "destination", lambda _: "https://fixture.invalid/api")
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        current.summary_engine = "managed"
        current.last_status = "EXTERNAL_CONSENT_REQUIRED"
        previous = None
        now = datetime.now(UTC)
        for offset in (1, 0):
            previous = MonitorRun(
                rule_id=rule.id,
                occurrence=f"synthetic-{offset}",
                status="EXTERNAL_CONSENT_REQUIRED",
                source_url=current.url,
                created_at=now - timedelta(minutes=offset),
            )
            db.add(previous)
        await db.flush()
        items = await pending_attention(db, room.user_id)
        assert [(item.kind, item.run_id) for item in items] == [("consent", previous.id)]
        assert previous is not None
        with pytest.raises(AlreadyExistsError):
            await service.grant_blocked_run_consent(
                db, current, uuid4(), "https://fixture.invalid/api", "managed", current.timezone
            )
        assert not current.allow_external
        await service.grant_blocked_run_consent(
            db, current, previous.id, "https://fixture.invalid/api", "managed", current.timezone
        )
        assert current.active_id is None and current.last_status == "EXTERNAL_CONSENT_REQUIRED"
        assert await pending_attention(db, room.user_id) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("decision", "interval_minutes", "minutes_asleep", "next_minute"),
    [
        pytest.param("confirm", 5, 12, 15, id="confirm"),
        pytest.param("skip", 5, 12, 15, id="skip"),
        pytest.param("confirm", None, 2880, 4320, id="two-days-asleep"),
    ],
)
async def test_recovery_coalesces_and_requires_a_decision(
    database, decision, interval_minutes, minutes_asleep, next_minute
):
    factory, room, rule = database
    first_due = datetime(2026, 11, 25, tzinfo=UTC)
    now = first_due + timedelta(minutes=minutes_asleep)
    following = first_due + timedelta(minutes=next_minute)
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        if interval_minutes is not None:
            current.interval_minutes = interval_minutes
        current.next_due = first_due
        await db.flush()
        await service.advance_due(db, first_due - timedelta(microseconds=1))
        await db.refresh(current)
        assert current.missed_count == 0 and current.next_due == first_due
        assert not current.active_id
        await service.advance_due(db, now, recovered_at=now)
        await db.refresh(current)
        assert current.missed_count == 3 and current.next_due == following
        assert not current.active_id
        await service.advance_due(db, now)
        assert await service.claim_job(db, now) is None
        assert await db.scalar(select(func.count()).select_from(MonitorRun)) == 0
        await service.act(db, current, decision, clock=lambda: now)
        assert current.missed_count == 0 and current.next_due == following
        run = (await db.scalars(select(MonitorRun))).one()
        if decision == "confirm":
            job = await service.claim_job(db, now)
            assert job and job[:2] == (run.id, current.url)
            assert run.id == current.active_id
        else:
            assert run.status == "SKIPPED_MISSED" and current.active_id is None
        assert await service.claim_job(db, now) is None


@pytest.mark.anyio
async def test_batch_preserves_legacy_notice_misses_without_a_due_time(database):
    factory, room, rule = database
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        current.task = {"notice_scope": {"workbook_id": "legacy"}}
        current.missed_count = 2
    async with factory.begin() as db:
        rows = await service.missed_schedules(db, room.user_id)
        batch = MissedScheduleBatch(mode="sequential", schedules=rows)
        result = await service.queue_missed_batch(db, room.user_id, batch)
        assert result.queued == 0 and result.skipped == 1
    async with factory.begin() as db:
        current = await service.get_rule(db, room.id, rule.id)
        assert current.missed_count == 2 and current.active_id is None


@pytest.mark.anyio
async def test_capture_worker_gates_new_runs_by_available_memory(database, monkeypatch):
    factory, room, rule = database
    async with factory.begin() as db:
        rules = [await service.get_rule(db, room.id, rule.id)]
        for name in ("second", "third", "fourth"):
            rules.append(await service.create(db, room.id, MonitorInput(name=name, url=rule.url)))
        for current in rules:
            await service.enqueue(db, current, "synthetic", allow_parallel=True)
    starts = asyncio.Queue()
    attempts = asyncio.Queue()
    release = asyncio.Event()
    per_capture = service.AVAILABLE_MEMORY_PER_CAPTURE
    available = per_capture - 1
    claim = service._claim_next_job

    def virtual_memory():
        return SimpleNamespace(available=available)

    async def check_claim(db, now, **options):
        result = await claim(db, now, **options)
        attempts.put_nowait((options["can_start"], result is not None))
        return result

    async def run_job(job):
        starts.put_nowait(job[0])
        await release.wait()

    monkeypatch.setattr(service.psutil, "virtual_memory", virtual_memory)
    monkeypatch.setattr(service, "get_worker_db_context", factory.begin)
    monkeypatch.setattr(service, "_claim_next_job", check_claim)
    monkeypatch.setattr(service, "run_job", run_job)
    worker = asyncio.create_task(service.capture_loop())
    try:
        assert await asyncio.wait_for(attempts.get(), timeout=5) == (False, False)
        available = per_capture
        assert await asyncio.wait_for(attempts.get(), timeout=5) == (True, True)
        first = await asyncio.wait_for(starts.get(), timeout=5)
        assert first == rules[0].active_id
        assert await asyncio.wait_for(attempts.get(), timeout=5) == (False, False)
        available = 3 * per_capture
        for current in rules[1:3]:
            assert await asyncio.wait_for(attempts.get(), timeout=5) == (True, True)
            assert await asyncio.wait_for(starts.get(), timeout=5) == current.active_id
        assert await asyncio.wait_for(attempts.get(), timeout=5) == (False, False)
        release.set()
        assert await asyncio.wait_for(starts.get(), timeout=5) == rules[3].active_id
    finally:
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker


def test_concurrent_reservations_and_existing_files(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    (tmp_path / "source.txt").write_bytes(b"a" * 50)
    base = set_limit(1000)["used_bytes"]
    with reserve_bytes(900 - base), pytest.raises(StorageFull), reserve_bytes(150):
        pass
    set_limit(1)
    assert (tmp_path / "source.txt").stat().st_size == 50 and usage()["free_bytes"] > 0


@pytest.mark.anyio
async def test_public_search_blocks_sensitive_query_before_request():
    from app.core.exceptions import BadRequestError
    from app.services.monitoring.search import SearchRequest, parse_results, public_search

    with pytest.raises(BadRequestError):
        await public_search(SearchRequest(query="010-1234-5678", allow_external=True), {}, {})
    with pytest.raises(BadRequestError):
        await public_search(SearchRequest(query="공개 자료"), {}, {})
    result = parse_results(
        b'<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fnotice">Notice</a><a class="result__a" href="javascript:foo">Invalid</a>'
    )
    assert [r.url for r in result] == ["https://example.org/notice"]


def test_yaml_preview_validates_refs_without_registering():
    from app.core.exceptions import BadRequestError
    from app.services.monitoring.definition import preview

    definition = """
Task: {name: notices, url: 'https://example.org/news', selector: main, skill: ego-browser}
Skill: {name: ego-browser}
Trigger: {task: notices, interval_minutes: 5, timezone: UTC}
"""
    assert preview(definition).interval_minutes == 5
    for invalid in [
        definition.replace("task: notices", "task: other"),
        definition.replace("ego-browser", "other"),
        "Task: &a [*a]",
    ]:
        with pytest.raises(BadRequestError):
            preview(invalid)


@pytest.mark.anyio
async def test_schedule_intent_requires_owned_room_and_explicit_registration(database, monkeypatch):
    factory, room, _rule = database

    async def session():
        async with factory.begin() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db_session, session)
    monkeypatch.setitem(
        app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=room.user_id)
    )
    path = f"{settings.API_V1_STR}/conversations/{room.id}/monitors"
    body = {"text": "이걸 매주 월요일 오전 9시에 예약해줘", "timezone": "Asia/Seoul"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(f"{path}/schedule-intent", json=body)
        assert response.status_code == 200
        recurrence = response.json()
        assert recurrence == {
            "interval_minutes": 1440,
            "timezone": "Asia/Seoul",
            "at_time": "09:00",
            "weekday": 0,
        }
        unsupported = await client.post(f"{path}/schedule-intent", json={"text": "공지 알려줘"})
        assert unsupported.status_code == 200 and unsupported.json() is None
        for invalid_timezone in ("Mars", "a/" * 1050 + "UTC"):
            bad_zone = await client.post(
                f"{path}/schedule-intent", json={**body, "timezone": invalid_timezone}
            )
            assert bad_zone.status_code == 422
        assert len((await client.get(path)).json()) == 1
        created = await client.post(
            path,
            json={**recurrence, "name": "납품 공지", "url": "https://vendor.example/delivery"},
        )
        assert created.status_code == 201
        assert all(created.json()[field] == value for field, value in recurrence.items())
        assert len((await client.get(path)).json()) == 2

        monkeypatch.setitem(
            app.dependency_overrides, get_current_user, lambda: SimpleNamespace(id=uuid4())
        )
        assert (await client.post(f"{path}/schedule-intent", json=body)).status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize("ignored", ["", "\ufe0f"], ids=["plain", "variation-selector"])
async def test_portal_handoff_delta_to_approved_workbook(database, monkeypatch, ignored: str):
    from app.schemas.documents import (
        CellAddress,
        CellChange,
        Proposal,
        RunApprove,
        RunCreate,
        WorkbookEdit,
    )
    from app.services.documents import DocumentService
    from app.services.documents.editor import save as save_editor
    from app.services.documents.facade import XLSX
    from app.services.file_upload import FileUploadService
    from app.services.monitoring import summary
    from app.services.monitoring.summary import prepare, summarize

    factory, room, rule = database
    calls = []

    async def model(url, headers, data):
        calls.append(data["messages"][1]["content"])
        return "공지가 15000원으로 갱신됐습니다."

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    monkeypatch.setattr(summary, "complete_request", model)

    async def capture(step, result):
        async with factory.begin() as db:
            current = await service.get_rule(db, room.id, rule.id)
            current.summary_engine = "local"
            await service.act(db, current, step)
            job = await service.claim_job(db, datetime.now(UTC))
        report = None
        if result.status == "COLLECTED":
            async with factory.begin() as db:
                request = await prepare(db, job[0], result.text)
            if request:
                report = await summarize(request)
        async with factory.begin() as db:
            await service.publish(db, job[0], result, report)
            return await db.get(MonitorRun, job[0])

    await capture("run", Capture("WAITING_AUTH", space=77))
    first = await capture("resume", Capture("COLLECTED", "공통 제목\n12000"))
    assert first.status == "BASELINE_SAVED" and not calls
    same = await capture("run", Capture("COLLECTED", "공통 제목\n12000"))
    assert same.status == "SKIPPED_NO_CHANGE" and not calls
    phone = f"010-12{ignored}34-5678"
    changed = await capture("run", Capture("COLLECTED", f"공통 제목\n15000\n{phone}"))
    assert changed.status == "CHANGED" and len(calls) == 1
    assert "공통 제목" not in calls[0]
    assert phone not in calls[0] and "010-1234-5678" not in calls[0]
    assert "[T1#" in calls[0]

    async def prepare_draft(docs, workbook_id, source_id, values, *, edit_id=None, fixed=False):
        primary, *additional = values
        run = await docs.start(
            RunCreate(
                workbook_id=workbook_id,
                source_id=source_id,
                sheet="Sheet1",
                cell=primary,
                additional_targets=[CellAddress(sheet="Sheet1", cell=cell) for cell in additional],
                edit_id=edit_id,
            ),
            check_web_freshness=not fixed,
        )
        proposal = Proposal(
            schema_version=1,
            changes=[
                CellChange(
                    op="set_cell_value",
                    target_ref=target.target_ref,
                    value=values[target.cell],
                    evidence_refs=[
                        next(
                            item.evidence_ref
                            for item in run.evidence
                            if item.text == str(values[target.cell])
                        )
                    ],
                )
                for target in run.targets
            ],
        )
        draft = await docs.propose(run.id, proposal)
        assert draft.status == "DRAFT_READY" and not draft.is_current
        return draft

    async with factory.begin() as db:
        original = (Path(__file__).parent / "fixtures/documents/master.xlsx").read_bytes()
        files = FileUploadService(db)
        book = await files.upload(
            user_id=room.user_id, file_data=original, filename="report.xlsx", content_type=XLSX
        )
        fixed_book = await files.upload(
            user_id=room.user_id, file_data=original, filename="fixed.xlsx", content_type=XLSX
        )
        local = await files.upload(
            user_id=room.user_id,
            file_data="수동 근거".encode(),
            filename="local.txt",
            content_type="text/plain",
        )
        docs = DocumentService(db, room.id, room.user_id)
        stale = await prepare_draft(docs, book.id, changed.source_file_id, {"B4": 15000})
        fixed = await prepare_draft(
            docs, fixed_book.id, changed.source_file_id, {"B4": 15000}, fixed=True
        )
        edit = await save_editor(
            docs,
            book.id,
            WorkbookEdit(base_version_id=book.id, proposal_run_id=stale.id, changes=[]),
        )
        mixed = await prepare_draft(docs, book.id, local.id, {"A4": "수동 근거"}, edit_id=edit.id)
        assert len(mixed.changes) == 2

    corrected = await capture("run", Capture("COLLECTED", "공통 제목\n18000\n가상거래처 변경"))
    async with factory.begin() as db:
        docs = DocumentService(db, room.id, room.user_id)
        for outdated in (stale, mixed):
            with pytest.raises(AlreadyExistsError) as error:
                await docs.approve(
                    outdated.id, RunApprove(base_version_id=outdated.base_version_id)
                )
            assert error.value.code == "STALE_NOTICE"
            assert (await docs.get(outdated.id)).status == "DRAFT_READY"
        assert (
            await docs.approve(fixed.id, RunApprove(base_version_id=fixed.base_version_id))
        ).is_current

        detached = await prepare_draft(
            docs, book.id, corrected.source_file_id, {"B4": 18000, "A4": "가상거래처 변경"}
        )
        # An approval that skips the open ledger edit draft would discard it.
        with pytest.raises(AlreadyExistsError) as error:
            await docs.approve(detached.id, RunApprove(base_version_id=detached.base_version_id))
        assert error.value.code == "VERSION_CONFLICT"

        draft = await prepare_draft(
            docs,
            book.id,
            corrected.source_file_id,
            {"B4": 18000, "A4": "가상거래처 변경"},
            edit_id=edit.id,
        )
        assert draft.base_version_id == book.id == stale.base_version_id
        approval = RunApprove(base_version_id=draft.base_version_id)
        approved = await docs.approve(draft.id, approval)
        assert approved.is_current and len(approved.changes) == 2
        assert (await docs.approve(draft.id, approval)).draft_file_id == approved.draft_file_id
        assert (await docs.sources(draft.id))[0].source_url == rule.url
    async with factory.begin() as db:
        docs = DocumentService(db, room.id, room.user_id)
        assert (await docs.get(approved.id)).is_current


def test_calendar_schedule_keeps_local_time_across_dst():
    from app.services.monitoring.schedule import elapsed, next_due

    zone = "America/New_York"
    # The nonexistent Sunday 02:30 shifts to 03:30; Monday returns to 02:30.
    before = datetime(2026, 3, 7, 18, tzinfo=UTC)
    sunday = next_due(before, 60, zone, "02:30", None)
    assert sunday == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    assert elapsed(sunday, sunday, 60, zone, "02:30", None) == (
        1,
        datetime(2026, 3, 9, 6, 30, tzinfo=UTC),
    )
    monday = next_due(before, 60, zone, "09:00", 0)
    assert monday == datetime(2026, 3, 9, 13, tzinfo=UTC)
    assert elapsed(monday, monday + timedelta(days=15), 60, zone, "09:00", 0)[0] == 3


@pytest.mark.anyio
async def test_saved_pages_owner_order_and_url_validation(database):
    from pydantic import ValidationError

    from app.api.routes.v1.pages import PageInput, edit, remove, save, saved

    factory, room, _rule = database
    with pytest.raises(ValidationError):
        PageInput(name="secret", url="https://user:secret@site.example/")
    async with factory.begin() as db:
        owner = await db.get(User, room.user_id)
        other = User(email="someone@example.test")
        db.add(other)
        await db.flush()
        first = await save(
            PageInput(name="공지", url="https://portal.test/news", position=4), db, owner
        )
        second = await save(
            PageInput(name="가격", url="https://portal.test/prices", position=2), db, owner
        )
        assert [item.id for item in await saved(db, owner)] == [second.id, first.id]
        assert not await saved(db, other)
        revised = PageInput(name="가격표", url="https://portal.test/list", position=5)
        with pytest.raises(NotFoundError):
            await edit(first.id, revised, db, other)
        with pytest.raises(NotFoundError):
            await remove(first.id, db, other)
        await edit(second.id, revised, db, owner)
        assert (await saved(db, owner))[1].url == revised.url
        await remove(first.id, db, owner)
        assert [item.name for item in await saved(db, owner)] == ["가격표"]


@pytest.mark.anyio
async def test_schedule_loop_wakes_before_a_due_occurrence_counts_as_missed(database):
    from pipeline.schedule import plan_occurrence

    factory, _room, rule = database
    async with factory.begin() as db:
        now = datetime.now(UTC)
        far = await service._next_schedule_delay(db, now)
        (await db.get(type(rule), rule.id)).next_due = now + timedelta(seconds=1)
    async with factory.begin() as db:
        near = await service._next_schedule_delay(db, now)
    assert near == 1.0
    # An unannounced next_due change is noticed after at most `far` seconds; that occurrence
    # must still run instead of being folded into the missed-schedule review.
    late = now + timedelta(seconds=1 + far)
    plan = plan_occurrence(
        now + timedelta(seconds=1),
        late,
        rule.interval_minutes,
        rule.timezone,
        rule.at_time,
        rule.weekday,
        recovered_at=now,
    )
    assert plan is not None and plan.occurrence is not None and plan.missed_count == 0
