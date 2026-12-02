"""Access rules tightened after the adversarial review (conversations, sessions, models)."""

import contextlib
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.assistant import _build_model
from app.api.routes.v1.agent import agent_websocket, list_models
from app.core.config import Settings, settings
from app.core.exceptions import AuthorizationError, NotFoundError
from app.services import agent_session as session_mod
from app.services.agent import persist_user_turn
from app.services.agent_session import AgentSession
from app.services.conversation import ConversationService

OWNER = uuid.uuid4()
OTHER = uuid.uuid4()
CONV = uuid.uuid4()


def _service() -> ConversationService:
    return ConversationService(MagicMock())


def _repos(share_permission: str | None):
    conv = SimpleNamespace(id=CONV, user_id=OWNER, messages=[])
    repo = MagicMock()
    repo.get_conversation_by_id = AsyncMock(return_value=conv)
    repo.delete_conversation = AsyncMock()
    repo.archive_conversation = AsyncMock(return_value=conv)
    repo.update_conversation = AsyncMock(return_value=conv)
    repo.get_messages_by_conversation = AsyncMock(return_value=[])
    repo.count_messages = AsyncMock(return_value=0)
    share_repo = MagicMock()
    share = SimpleNamespace(permission=share_permission) if share_permission else None
    share_repo.get_share = AsyncMock(return_value=share)
    return (
        patch("app.services.conversation.conversation_repo", repo),
        patch("app.services.conversation.conversation_share_repo", share_repo),
        repo,
    )


@pytest.mark.anyio
async def test_list_messages_refuses_users_without_access() -> None:
    p_repo, p_share, _ = _repos(share_permission=None)
    with p_repo, p_share, pytest.raises(NotFoundError):
        await _service().list_messages(CONV, user_id=OTHER)


@pytest.mark.anyio
@pytest.mark.parametrize("permission", ["view", "edit"])
async def test_shared_users_cannot_delete_or_archive(permission: str) -> None:
    p_repo, p_share, repo = _repos(share_permission=permission)
    with p_repo, p_share:
        with pytest.raises(AuthorizationError):
            await _service().delete_conversation(CONV, user_id=OTHER)
        with pytest.raises(AuthorizationError):
            await _service().archive_conversation(CONV, user_id=OTHER)
    repo.delete_conversation.assert_not_called()
    repo.archive_conversation.assert_not_called()


@pytest.mark.anyio
async def test_rename_needs_an_edit_share() -> None:
    from app.schemas.conversation import ConversationUpdate

    p_repo, p_share, repo = _repos(share_permission="view")
    with p_repo, p_share, pytest.raises(AuthorizationError):
        await _service().update_conversation(CONV, ConversationUpdate(title="x"), user_id=OTHER)
    p_repo, p_share, repo = _repos(share_permission="edit")
    with p_repo, p_share:
        await _service().update_conversation(CONV, ConversationUpdate(title="x"), user_id=OTHER)
    repo.update_conversation.assert_called_once()


@pytest.mark.anyio
async def test_owner_delete_schedules_the_workspace_for_cleanup() -> None:
    p_repo, p_share, repo = _repos(share_permission=None)
    service = _service()
    repo.delete_conversation.return_value = ["room/artifact"]
    with p_repo, p_share, patch("app.services.documents.cleanup.after_room_deleted") as cleanup:
        assert await service.delete_conversation(CONV, user_id=OWNER)
    cleanup.assert_called_once_with(service.db, CONV, ["room/artifact"])


@contextlib.asynccontextmanager
async def _db():
    yield MagicMock()


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [RuntimeError("db down"), None])
async def test_persist_user_turn_never_adopts_an_unchecked_conversation(failure) -> None:
    service = MagicMock()
    service.get_conversation = AsyncMock(side_effect=failure or RuntimeError("unused"))
    service.add_message = AsyncMock()
    requested = "not-a-uuid" if failure is None else str(uuid.uuid4())
    with (
        patch("app.services.agent.get_db_context", _db),
        patch("app.services.agent.get_conversation_service", return_value=service),
        pytest.raises(NotFoundError),
    ):
        await persist_user_turn(
            MagicMock(id=OTHER),
            "hi",
            [],
            requested_conversation_id=requested,
            current_conversation_id=None,
        )
    service.add_message.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize("legacy_name", ["openai/gpt-4.1", "google/gemini-2.5-pro"])
async def test_legacy_websocket_cannot_fall_back_to_provider_keys(monkeypatch, legacy_name):
    monkeypatch.setenv("AI_MODEL", legacy_name)
    mode = Settings(_env_file=None).AI_MODEL
    assert mode == "cli"
    monkeypatch.setattr(settings, "AI_MODEL", mode)
    ws = AsyncMock()
    await agent_websocket(ws, MagicMock(id=OWNER))
    ws.close.assert_awaited_once()
    ws.accept.assert_not_awaited()
    with pytest.raises(ValueError, match="CLI"):
        _build_model()
    assert await list_models() == {
        "default": "claude-opus-5-5",
        "models": ["claude-opus-5-5", "gpt-6.2-astra", "gemini-4-neon"],
    }


def test_scripted_demo_requires_local_environment(monkeypatch):
    monkeypatch.setattr(settings, "AI_MODEL", "demo")
    monkeypatch.setattr(settings, "ENVIRONMENT", "local")
    assert _build_model().model_name == "demo"
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="CLI"):
        _build_model()


class _Socket:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.events.append(data)


@pytest.mark.anyio
async def test_turn_that_fails_early_still_completes() -> None:
    ws = _Socket()
    session = AgentSession(ws, MagicMock(id=OWNER))  # type: ignore[arg-type]
    with patch.object(session, "_owned_file_ids", AsyncMock(side_effect=RuntimeError("boom"))):
        await session._run_turn({"message": "hi"})
    assert [e["type"] for e in ws.events] == ["error", "complete"]


@pytest.mark.anyio
async def test_explicit_null_conversation_starts_a_new_chat() -> None:
    ws = _Socket()
    session = AgentSession(ws, MagicMock(id=OWNER))  # type: ignore[arg-type]
    session.current_conversation_id = str(CONV)
    seen: dict = {}

    async def fake_persist(
        user, message, file_ids, *, requested_conversation_id, current_conversation_id
    ):
        seen["current"] = current_conversation_id
        raise NotFoundError(message="stop here")

    with patch.object(session_mod, "persist_user_turn", fake_persist):
        await session.process_message({"message": "hi", "conversation_id": None})
    assert seen["current"] is None


@pytest.mark.anyio
async def test_oversized_messages_are_refused() -> None:
    ws = _Socket()
    session = AgentSession(ws, MagicMock(id=OWNER))  # type: ignore[arg-type]
    await session.process_message({"message": "x" * (session_mod.MAX_MESSAGE_CHARS + 1)})
    assert ws.events[0]["type"] == "error"
