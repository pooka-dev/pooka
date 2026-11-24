"""Attached file ids come from the client; only the user's own uploads may be used."""

import contextlib
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.services import agent_session as session_mod
from app.services.agent_session import AgentSession


@pytest.mark.anyio
async def test_owned_file_ids_drops_other_users_files_and_garbage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    me, someone_else = uuid4(), uuid4()
    mine, theirs = uuid4(), uuid4()
    files = [SimpleNamespace(id=mine, user_id=me), SimpleNamespace(id=theirs, user_id=someone_else)]
    requested: list[list[str]] = []

    class FakeConversations:
        async def list_attached_files(self, file_ids: list[str]) -> list[Any]:
            requested.append(file_ids)
            return [f for f in files if str(f.id) in file_ids]

    @contextlib.asynccontextmanager
    async def fake_db():
        yield object()

    monkeypatch.setattr(session_mod, "get_db_context", fake_db)
    monkeypatch.setattr(session_mod, "get_conversation_service", lambda db: FakeConversations())

    session = AgentSession(websocket=None, user=SimpleNamespace(id=me))  # type: ignore[arg-type]
    result = await session._owned_file_ids([str(mine), str(theirs), "not-a-uuid", 42])

    assert result == [str(mine)]
    assert requested == [[str(mine), str(theirs)]]


@pytest.mark.anyio
async def test_owned_file_ids_without_ids_skips_the_database() -> None:
    session = AgentSession(websocket=None, user=SimpleNamespace(id=uuid4()))  # type: ignore[arg-type]
    assert await session._owned_file_ids([]) == []
    assert await session._owned_file_ids(None) == []
