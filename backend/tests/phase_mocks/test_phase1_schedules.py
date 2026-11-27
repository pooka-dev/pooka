"""Enter detection, confirmation and worker stages independently of their neighbors."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Literal
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.exceptions import AlreadyExistsError
from app.db.base import Base
from app.db.models import Conversation, Message
from app.db.models.monitor import MonitorRule, MonitorRun, ScheduleProposal
from app.db.models.user import User
from app.db.session import create_sqlite_engine
from app.schemas.monitor import ScheduleIntentInput
from app.services.monitoring import definition, proposals, service, tasks
from tests.phase_mocks import phase1

RoomStore = async_sessionmaker[AsyncSession]


@pytest.fixture
async def room_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[RoomStore]:
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    engine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "room.sqlite3"))
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions.begin() as db:
            db.add(User(id=phase1.OWNER, email="owner@example.test"))
            await db.flush()
            db.add(Conversation(id=phase1.ROOM, user_id=phase1.OWNER))
        yield sessions
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("text", "status"),
    [
        (phase1.CHECKLIST_REQUEST, "proposal"),
        ("내일 4시에 한 번만 알려줘", "unsupported_once"),
        ("어제 공지를 요약해줘", "ordinary"),
    ],
)
def test_detection_hands_only_recurring_input_to_review(text: str, status: str) -> None:
    result = definition.detect_intent(ScheduleIntentInput(text=text, timezone="Asia/Seoul"))
    assert result.status == status
    assert (result.recurrence.model_dump() if result.recurrence else None) == (
        phase1.recurrence() if status == "proposal" else None
    )


@pytest.mark.anyio
async def test_review_produces_the_pending_confirmation_fixture(
    room_store: RoomStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(proposals, "utc_now", lambda: phase1.PREVIEWED_AT)
    async with room_store.begin() as db:
        view = await proposals.propose(db, phase1.ROOM, phase1.OWNER, phase1.checklist_input())
        saved = await db.get(ScheduleProposal, view.id)
        assert saved and saved.data == phase1.pending_proposal().data
        assert view.next_due == phase1.FIRST_DUE
        assert (await db.scalars(select(MonitorRule))).all() == []


@pytest.mark.anyio
@pytest.mark.parametrize("expired", [False, True], ids=["confirmed", "past-preview"])
async def test_confirmation_from_stored_proposal(
    room_store: RoomStore, monkeypatch: pytest.MonkeyPatch, expired: bool
) -> None:
    now = phase1.FIRST_DUE if expired else phase1.PREVIEWED_AT + timedelta(seconds=2)
    monkeypatch.setattr(proposals, "utc_now", lambda: now)
    async with room_store.begin() as db:
        db.add(phase1.pending_proposal())
    async with room_store.begin() as db:
        if expired:
            with pytest.raises(AlreadyExistsError) as exc:
                await proposals.confirm(db, phase1.ROOM, phase1.OWNER, phase1.PROPOSAL)
            assert exc.value.code == "SCHEDULE_REVIEW_REQUIRED"
            assert (await db.scalars(select(MonitorRule))).all() == []
        else:
            saved = await proposals.confirm(db, phase1.ROOM, phase1.OWNER, phase1.PROPOSAL)
            assert saved.next_due == phase1.FIRST_DUE
            assert saved.task == phase1.claimed_checklist()[1].task
        assert (await db.scalars(select(MonitorRun))).all() == []


@pytest.mark.anyio
@pytest.mark.parametrize("expired", [False, True], ids=["post-once", "expired-lease"])
async def test_worker_from_claimed_checklist(
    room_store: RoomStore, monkeypatch: pytest.MonkeyPatch, expired: bool
) -> None:
    now = phase1.FIRST_DUE + timedelta(minutes=1 if expired else 0)
    monkeypatch.setattr(tasks, "datetime", Mock(now=lambda _zone: now))
    capture = AsyncMock(side_effect=AssertionError("A room checklist launched a web capture"))
    async with room_store.begin() as db:
        rule, run = phase1.claimed_checklist()
        db.add(rule)
        await db.flush()
        db.add(run)
    job = (phase1.RUN, "", "main", None, None)
    await service.run_job(job, room_store.begin, capture)
    await service.run_job(job, room_store.begin, capture)
    capture.assert_not_awaited()
    async with room_store.begin() as db:
        saved = await db.get(MonitorRun, phase1.RUN)
        posts = (await db.scalars(select(Message))).all()
        assert saved
        if expired:
            assert saved.status == "RUNNING" and not saved.checklist and not posts
        else:
            assert saved.status == "CHECKLIST_POSTED"
            assert saved.checklist == [{"label": label, "checked": False} for label in phase1.ITEMS]
            assert [(p.conversation_id, p.model_name, p.content) for p in posts] == [
                (phase1.ROOM, "local-schedule", "주간 마감\n\n• 발주서 확인\n• 마감표 저장")
            ]


@pytest.mark.anyio
@pytest.mark.parametrize("decision", ["confirm", "skip"])
async def test_restart_from_three_missed_occurrences(
    room_store: RoomStore, monkeypatch: pytest.MonkeyPatch, decision: Literal["confirm", "skip"]
) -> None:
    # Third Friday, just after the same scheduled local hour. The clock and power
    # lifecycle come from this snapshot; starting or sleeping the desktop is unnecessary.
    recovered_at = phase1.FIRST_DUE + timedelta(weeks=2, minutes=1)
    monkeypatch.setattr(service, "read_power_state", lambda: (False, recovered_at))
    async with room_store.begin() as db:
        rule, _ = phase1.claimed_checklist()
        rule.active_id, rule.next_due = None, phase1.FIRST_DUE
        db.add(rule)
    async with room_store.begin() as db:
        await service.advance_due(db, recovered_at, recovered_at=recovered_at)
        rule = await service.get_rule(db, phase1.ROOM, phase1.RULE)
        assert rule.missed_count == 3 and rule.active_id is None
        assert rule.next_due == phase1.FIRST_DUE + timedelta(weeks=3)
        assert (await db.scalars(select(MonitorRun))).all() == []
        assert (await db.scalars(select(Message))).all() == []
    async with room_store.begin() as db:
        rule = await service.get_rule(db, phase1.ROOM, phase1.RULE)
        await service.act(db, rule, decision, clock=lambda: recovered_at)
        only_run = (await db.scalars(select(MonitorRun))).one()
        assert only_run.occurrence.startswith("missed:3:")
        assert rule.missed_count == 0
        if decision == "confirm":
            assert only_run.status == "QUEUED" and rule.active_id == only_run.id
            assert only_run.task == phase1.claimed_checklist()[1].task
        else:
            assert only_run.status == "SKIPPED_MISSED" and rule.active_id is None
        assert (await db.scalars(select(Message))).all() == []
