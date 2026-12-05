from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user
from app.db.base import Base
from app.db.models import User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.runtime import DefaultModelChoice
from app.services.protected_runtime import api_runners, doctor, preferences
from app.services.protected_runtime.doctor import RuntimeInfo, RuntimeModel


def _when(day: int) -> float:
    return datetime(2026, 11, day, tzinfo=UTC).timestamp()


def test_api_models_without_a_choice_put_the_newest_release_first():
    listed = [
        ("claude-opus-5-5", _when(1)),
        ("claude-haiku-5-5", _when(20)),
        ("claude-sonnet-5-5", _when(10)),
        ("not-a-chat-model", _when(30)),
    ]
    assert api_runners._order("anthropic", listed) == [
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
    ]
    # Google reports no release dates: the release's candidate leads, then higher versions.
    undated = [
        ("gemini-3.8-flash", None),
        ("gemini-4-neon-preview-11-20", None),
        ("gemini-4-neon", None),
        ("gemini-4-argon", None),
    ]
    assert api_runners._order("google", undated) == [
        "gemini-4-argon",
        "gemini-4-neon",
        "gemini-3.8-flash",
        "gemini-4-neon-preview-11-20",
    ]
    assert api_runners._order("openai", []) == []


def _runner(engine: str, *ids: str) -> RuntimeInfo:
    return RuntimeInfo(
        id=engine,
        label=engine,
        installed=True,
        location="external",
        detail="",
        model=ids[0],
        models=[RuntimeModel(id=model_id, label=model_id, efforts=["medium"]) for model_id in ids],
    )


@pytest.mark.anyio
async def test_a_saved_default_model_leads_until_the_runner_stops_listing_it(tmp_path):
    engine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "defaults.sqlite3"))
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    user = uuid4()
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(User(id=user, email="default-models@example.invalid"))
        async with sessions.begin() as db:
            await preferences.save_default_model(
                db, user, "openai", DefaultModelChoice(model="gpt-5.6-sol")
            )
            await preferences.save_default_model(
                db, user, "claude", DefaultModelChoice(model="claude-sonnet-5-5")
            )
        async with sessions.begin() as db:
            saved = await preferences.read_default_models(db, user)
        assert saved == {"openai": "gpt-5.6-sol", "claude": "claude-sonnet-5-5"}

        openai = _runner("openai", "gpt-6.0", "gpt-5.6-sol")
        claude = _runner("claude", "default", "claude-opus-5-5")
        agy = _runner("agy", "gemini-4-neon")
        doctor._apply_default_models([openai, claude, agy], saved)
        assert (openai.model, openai.saved_model) == ("gpt-5.6-sol", "gpt-5.6-sol")
        # A choice the runner no longer lists is kept but the automatic default runs.
        assert (claude.model, claude.saved_model) == ("default", "claude-sonnet-5-5")
        assert (agy.model, agy.saved_model) == ("gemini-4-neon", None)

        async with sessions.begin() as db:
            await preferences.save_default_model(db, user, "openai", DefaultModelChoice())
        async with sessions.begin() as db:
            assert await preferences.read_default_models(db, user) == {
                "claude": "claude-sonnet-5-5"
            }
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_default_model_route_accepts_only_chat_runners_and_model_ids(client: AsyncClient):
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    url = "/api/v1/runtime/default-models"
    try:
        assert (await client.put(f"{url}/openai", json={"model": "gpt-5.6-sol"})).status_code == 204
        assert (await client.put(f"{url}/claude", json={"model": None})).status_code == 204
        assert (await client.put(f"{url}/local", json={"model": "x"})).status_code == 422
        bad = await client.put(f"{url}/openai", json={"model": "../gpt"})
        assert bad.status_code == 422
        assert (await client.put(f"{url}/openai", json={"other": 1})).status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)
