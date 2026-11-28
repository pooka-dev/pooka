"""Exercise the application's async persistence against a real SQLite file."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message as ASGIMessage
from starlette.types import Receive, Scope, Send

from app.core.config import settings
from app.core.security import create_access_token
from app.db.models import ChatFile, CliTurn, Conversation, Message, ToolCall, User
from app.db.session import create_sqlite_engine, get_db_session
from app.main import app
from app.repositories import conversation as conversation_repo
from app.services import storage_budget
from app.services.protected_runtime.models import RoomCliPreferences
from app.services.storage_budget import StorageFull


def test_default_database_path_keeps_existing_data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", None)
    current = tmp_path / "pooka.sqlite3"
    previous = tmp_path / "agent_kit.sqlite3"
    assert settings.sqlite_db_path == current

    previous.touch()
    assert settings.DATABASE_URL.database == str(previous)
    assert settings.DATABASE_URL_SYNC.database == str(previous)
    current.touch()
    assert settings.sqlite_db_path == current

    custom = tmp_path / "existing-custom-name.db"
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", custom)
    assert settings.sqlite_db_path == custom


@pytest.fixture
def migrated_url(run_alembic: Callable[..., str], sqlite_db_path: Path) -> URL:
    run_alembic("upgrade", "head")
    return URL.create("sqlite+aiosqlite", database=str(sqlite_db_path))


@pytest.fixture
async def session_factory(migrated_url: URL) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_sqlite_engine(migrated_url)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_restart_preserves_message_and_tool_result_and_foreign_keys_cascade(
    migrated_url: URL,
) -> None:
    initial_engine = create_sqlite_engine(migrated_url)
    initial_session = async_sessionmaker(initial_engine, expire_on_commit=False)
    local_start = datetime(2026, 11, 25, 12, tzinfo=timezone(timedelta(hours=9)))
    payload = {"title": "결과", "cells": ["B5", 7, None]}

    try:
        async with initial_session.begin() as db:
            assert await db.scalar(text("PRAGMA journal_mode")) == "wal"
            owner = User(email="owner@example.com")
            db.add(owner)
            await db.flush()
            conversation = await conversation_repo.create_conversation(db, user_id=owner.id)
            message = await conversation_repo.create_message(
                db, conversation_id=conversation.id, role="assistant", content="완료"
            )
            tool = await conversation_repo.create_tool_call(
                db,
                message_id=message.id,
                tool_call_id="call_1",
                tool_name="office",
                args=payload,
                started_at=local_start,
            )
            await conversation_repo.complete_tool_call(
                db,
                db_tool_call=tool,
                result="result.docx",
                completed_at=local_start.astimezone(UTC) + timedelta(milliseconds=120),
            )
            db.add(
                ChatFile(
                    user_id=owner.id,
                    message_id=message.id,
                    filename="notes.txt",
                    mime_type="text/plain",
                    size=5,
                    storage_path="notes.txt",
                    file_type="text",
                )
            )
    finally:
        await initial_engine.dispose()

    restarted_engine = create_sqlite_engine(migrated_url)
    restarted_session = async_sessionmaker(restarted_engine)
    try:
        async with restarted_session.begin() as db:
            assert await db.scalar(text("PRAGMA foreign_keys")) == 1
            reloaded = await conversation_repo.get_conversation_by_id(
                db, conversation.id, include_messages=True
            )
            assert reloaded is not None
            assert isinstance(reloaded.id, UUID)
            assert reloaded.created_at.tzinfo is UTC
            assert reloaded.messages[0].content == "완료"
            saved_tool = reloaded.messages[0].tool_calls[0]
            assert saved_tool.args == payload
            assert saved_tool.result == "result.docx"
            assert saved_tool.started_at == local_start.astimezone(UTC)
            assert saved_tool.started_at.tzinfo is UTC
            assert saved_tool.duration_ms == 120
            assert reloaded.messages[0].files[0].filename == "notes.txt"

        async with restarted_session.begin() as db:
            saved_owner = await db.get(User, owner.id)
            assert saved_owner is not None
            await db.delete(saved_owner)

        async with restarted_session() as db:
            for model in (Conversation, Message, ChatFile, ToolCall):
                assert await db.scalar(select(func.count()).select_from(model)) == 0
    finally:
        await restarted_engine.dispose()


@pytest.mark.anyio
async def test_simultaneous_writes_to_sqlite_file_complete(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    second_started = asyncio.Event()

    async def second_write() -> None:
        async with session_factory.begin() as db:
            db.add(User(email="second@example.com"))
            second_started.set()
            await db.flush()

    async with asyncio.TaskGroup() as tasks, session_factory.begin() as db:
        db.add(User(email="first@example.com"))
        await db.flush()
        tasks.create_task(second_write())
        await second_started.wait()
        await asyncio.sleep(0.05)

    async with session_factory() as db:
        assert list(await db.scalars(select(User.email).order_by(User.email))) == [
            "first@example.com",
            "second@example.com",
        ]


@pytest.mark.anyio
async def test_sqlite_growth_quota_blocks_large_writes_and_preserves_read_status_cleanup(
    migrated_url, sqlite_db_path, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", sqlite_db_path)
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path / "files")
    storage_budget.set_limit(storage_budget.usage()["used_bytes"] + 512 * 1024)
    storage_budget.set_policy({"sqlite_cache_kib": 1024, "warning_percent": 82})
    engine = create_sqlite_engine(migrated_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions.begin() as db:
            assert await db.scalar(text("PRAGMA cache_size")) == -1024
            owner = User(email="quota@example.test")
            db.add(owner)
            await db.flush()
            assert 1 < await db.scalar(text("PRAGMA max_page_count")) < 100_000
            room = await conversation_repo.create_conversation(db, user_id=owner.id)
        with pytest.raises(StorageFull):
            async with sessions.begin() as db:
                await conversation_repo.create_message(
                    db, conversation_id=room.id, role="user", content="x" * 2_000_000
                )
        storage_budget.set_limit(1)
        assert storage_budget.policy()["warning_percent"] == 82
        storage_budget.set_policy({"sqlite_cache_kib": 3072})
        with pytest.raises(StorageFull):
            async with sessions.begin() as db:
                await conversation_repo.create_message(
                    db, conversation_id=room.id, role="user", content="작은 새 메시지"
                )
        with monkeypatch.context() as mp:

            def forbid_scan(*args, **kwargs):
                raise AssertionError("Reading existing rows must not scan managed storage.")

            mp.setattr(storage_budget, "usage", forbid_scan)
            async with sessions() as db:
                assert await db.scalar(text("PRAGMA cache_size")) == -3072
                assert await db.scalar(select(User.email)) == owner.email
                assert await db.scalar(select(func.count()).select_from(Message)) == 0
        async with sessions.begin() as db:
            item = await db.get(Conversation, room.id)
            item.title = "정리"
        async with sessions.begin() as db:
            await db.delete(await db.get(User, owner.id))
        async with sessions() as db:
            assert await db.scalar(select(func.count()).select_from(User)) == 0
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_conversation_search_and_export_cursor_use_canonical_uuid_and_timestamp(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    same_second = datetime(2026, 11, 25, 12, tzinfo=UTC)
    oldest_id = UUID("a1b2c3d4-e5f6-7890-1234-56789abcdef0")

    async with session_factory.begin() as db:
        db.add_all(
            [
                Conversation(id=oldest_id, title="Oldest", created_at=same_second),
                Conversation(id=UUID(int=1), title="Same time", created_at=same_second),
                Conversation(
                    title="Next by time", created_at=same_second + timedelta(microseconds=1)
                ),
            ]
        )

    async with session_factory() as db:
        for search in (str(oldest_id), str(oldest_id)[:12]):
            found, total = await conversation_repo.get_all_conversations_with_count(
                db, search=search
            )
            assert total == 1
            assert found[0][0].id == oldest_id

        page = await conversation_repo.export_chunk(db, last_created_at=None, last_id=None, limit=2)
        next_page = await conversation_repo.export_chunk(
            db, last_created_at=page[-1].created_at, last_id=page[-1].id, limit=2
        )
        assert len(page) == 2
        assert len(next_page) == 1
        assert len({row.id for row in page + next_page}) == 3


@pytest.mark.anyio
async def test_cli_turn_counts_match_in_owner_and_admin_views_but_stay_private(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory.begin() as db:
        owner = User(email="count-owner@example.com")
        db.add(owner)
        await db.flush()
        room = Conversation(user_id=owner.id, title="Mixed history", is_demo=True)
        db.add(room)
        await db.flush()
        db.add_all(
            [
                Message(conversation_id=room.id, role="user", content="legacy message"),
                CliTurn(conversation_id=room.id, engine="codex", prompt="one", answer="two"),
                CliTurn(conversation_id=room.id, engine="claude", prompt="three", answer="four"),
            ]
        )
        room_id, user_id = room.id, owner.id

    async with session_factory() as db:
        rooms = await conversation_repo.get_conversations_by_user(db, user_id)
        assert [row.message_count for row in rooms] == [5]
        for read_list in (
            conversation_repo.get_all_conversations_with_count,
            conversation_repo.admin_list_with_users,
        ):
            rows, total = await read_list(db)
            assert total == 1
            assert rows[0][1] == 5
        for options, expected in (
            ({"include_cli_count": True, "viewer_id": user_id}, 5),
            ({"include_cli_count": True, "viewer_id": UUID(int=7)}, 1),
            ({}, 1),
        ):
            detail = await conversation_repo.get_conversation_by_id(
                db, room_id, include_messages=True, **options
            )
            assert detail is not None and detail.message_count == expected
            assert [message.content for message in detail.messages] == ["legacy message"]
        demo, _ = await conversation_repo.get_demo_conversations_with_count(db)
        assert demo[0][1] == 1


@pytest.mark.anyio
async def test_cli_preferences_are_durable_and_room_owned(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def db_session() -> AsyncIterator[AsyncSession]:
        async with session_factory.begin() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db_session, db_session)
    async with session_factory.begin() as db:
        owner = User(email="owner@example.com")
        visitor = User(email="visitor@example.com")
        db.add_all([owner, visitor])
        await db.flush()
        room = await conversation_repo.create_conversation(db, user_id=owner.id)
        another = await conversation_repo.create_conversation(db, user_id=owner.id)
        db.add(
            CliTurn(
                conversation_id=room.id, engine="claude", prompt="이전 질문", answer="이전 답변"
            )
        )

    owner_headers = {"Authorization": f"Bearer {create_access_token(str(owner.id))}"}
    visitor_headers = {"Authorization": f"Bearer {create_access_token(str(visitor.id))}"}
    room_url = f"/api/v1/runtime/rooms/{room.id}"
    settings_url = f"{room_url}/cli-preferences"
    history_url = f"{room_url}/cli-chat"
    choice = {"engine": "codex", "effort": "high"}
    committed: list[dict[str, str]] = []

    async def observe_response(scope: Scope, receive: Receive, send: Send) -> None:
        async def observe_start(event: ASGIMessage) -> None:
            if (
                event["type"] == "http.response.start"
                and event["status"] == 200
                and scope["method"] == "PUT"
                and scope["path"] == settings_url
            ):
                async with session_factory() as db:
                    row = await db.get(RoomCliPreferences, room.id)
                    assert row is not None
                    committed.append({"engine": row.engine, "effort": row.effort})
            await send(event)

        await app(scope, receive, observe_start)

    async with AsyncClient(
        transport=ASGITransport(app=observe_response), base_url="http://test"
    ) as client:
        history = await client.get(history_url, headers=owner_headers)
        assert history.json() == {
            "messages": [
                {"role": "user", "content": "이전 질문"},
                {"role": "assistant", "content": "이전 답변"},
            ],
            "preferences": None,
        }
        assert (await client.put(settings_url, json=choice)).status_code == 401
        assert (
            await client.put(settings_url, json=choice, headers=visitor_headers)
        ).status_code == 404
        assert (await client.get(history_url, headers=visitor_headers)).status_code == 404

        old_choice = {"engine": "claude", "effort": "low"}
        for saved in (old_choice, choice):
            response = await client.put(settings_url, json=saved, headers=owner_headers)
            assert response.status_code == 200
            assert response.json() == saved
        assert committed == [old_choice, choice]

        invalid = await client.put(
            settings_url, json={**choice, "effort": True}, headers=owner_headers
        )
        assert invalid.status_code == 422
        revisited = await client.get(history_url, headers=owner_headers)
        assert revisited.json() == {**history.json(), "preferences": choice}
        other_room = await client.get(
            f"/api/v1/runtime/rooms/{another.id}/cli-chat", headers=owner_headers
        )
        assert other_room.json() == {"messages": [], "preferences": None}

    async with session_factory.begin() as db:
        await db.delete(await db.merge(room))
    async with session_factory() as db:
        assert await db.get(RoomCliPreferences, room.id) is None


def test_storage_policy_repair_preserves_valid_limits_and_existing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    profile = tmp_path / ".storage-limit.json"
    original = tmp_path / "fixture.txt"
    original.write_text("합성 원본")
    profile.write_text('{"limit_bytes": 2097152, "memory_limit_bytes": false}')
    with pytest.raises(storage_budget.StorageSettingsUnreadable):
        storage_budget.set_policy({"warning_percent": 88})
    assert profile.read_text() == '{"limit_bytes": 2097152, "memory_limit_bytes": false}'
    repaired = storage_budget.repair_policy()
    assert repaired["limit_bytes"] == 2097152
    assert repaired["memory_limit_bytes"] == 8 * 1024**2
    assert original.read_text() == "합성 원본"
    assert storage_budget.usage()["remaining_bytes"] > 0
