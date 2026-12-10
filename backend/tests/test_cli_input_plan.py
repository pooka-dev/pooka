"""Exercise long-input REST selection, an actual subprocess, and SQLite persistence together."""

import json
import sys
import tempfile
from datetime import UTC, datetime
from textwrap import dedent
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db_session
from app.api.routes.v1 import runtime
from app.core.security import create_access_token
from app.db.base import Base
from app.db.models import User
from app.db.session import create_sqlite_engine
from app.main import app
from app.repositories import conversation as conversation_repo
from app.services.protected_runtime import DocumentVault, cli
from app.services.protected_runtime.input_plan import CLI_TEXT_LIMIT, HISTORY_PREAMBLE, draft_parts


@pytest.mark.parametrize(
    "ignored",
    [
        pytest.param("\u3164", id="hangul-filler"),
        pytest.param("\uffa0", id="halfwidth-filler"),
        pytest.param("\u034f", id="combining-grapheme-joiner"),
        pytest.param("\ufe0f", id="variation-selector"),
        pytest.param("\u200b", id="zero-width-space"),
        pytest.param("\u0600", id="format-only"),
    ],
)
@pytest.mark.parametrize("position", [CLI_TEXT_LIMIT - 1, CLI_TEXT_LIMIT], ids=["left", "right"])
def test_long_cli_input_does_not_split_next_to_ignorable(ignored: str, position: int) -> None:
    text = "a" * position + ignored + "bbb"
    with DocumentVault() as vault:
        first, second = draft_parts(vault, text, [], entities=[])
    assert first["end"] == second["start"] == position - 1
    assert first["preview"] + second["preview"] == text


@pytest.mark.anyio
async def test_plan_masks_across_boundary_and_only_runs_confirmed_fragment(tmp_path, monkeypatch):
    database = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(tmp_path / "db")))
    sessions = async_sessionmaker(database, expire_on_commit=False)

    async def db_session():
        async with sessions.begin() as db:
            yield db

    binary = tmp_path / "synthetic-claude"
    sent = tmp_path / "stdin.txt"
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json
            import sys
            from pathlib import Path

            prompt = sys.stdin.read()
            with Path({str(sent)!r}).open("a") as out:
                out.write(prompt + "\\n")
            print(json.dumps({{"type": "system", "subtype": "init", "model": {cli.CLI_MODELS["claude"]!r}, "tools": []}}))
            print(json.dumps({{"type": "assistant", "message": {{"model": {cli.CLI_MODELS["claude"]!r}}}}}))
            print(json.dumps({{"type": "result", "subtype": "success", "result": "확인"}}))
            """
        )
    )
    binary.chmod(0o700)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(runtime, "check_cli", AsyncMock(return_value=str(binary)))
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setitem(app.dependency_overrides, get_db_session, db_session)
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            owner, visitor = User(email="owner@example.test"), User(email="visitor@example.test")
            db.add_all([owner, visitor])
            await db.flush()
            room = await conversation_repo.create_conversation(db, user_id=owner.id)
            other = await conversation_repo.create_conversation(db, user_id=owner.id)

        def headers(user):
            return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}

        before_boundary = "a" * (CLI_TEXT_LIMIT - 6) + "\n"
        phone = "010-0000-1234"
        text = before_boundary + " " + phone + "\n나머지 합성 자료"
        url = f"/api/v1/runtime/rooms/{room.id}"
        choose = {"engine": "claude", "allow_external": True, "protected": False}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            request = {"engine": "claude", "text": text}
            result = await http.post(
                f"{url}/cli-input-plan", json=request, headers=headers(visitor)
            )
            assert result.status_code == 404
            result = await http.post(f"{url}/cli-input-plan", json=request, headers=headers(owner))
            assert result.status_code == 200, result.text
            assert not sent.exists()
            body = result.json()
            first, second = body["fragments"]
            assert first["end"] == second["start"] <= text.index(phone)
            assert phone not in second["preview"] and "[T1#" in second["preview"]
            remainder = text[second["start"] : second["end"]]
            payload = {
                **choose,
                "text": remainder,
                "selection": {"id": body["id"], "fragment": 1},
            }
            crossed = await http.post(
                f"/api/v1/runtime/rooms/{other.id}/cli-chat", json=payload, headers=headers(owner)
            )
            assert json.loads(crossed.text)["type"] == "error"
            assert not sent.exists()
            before_run = datetime.now(UTC)
            finished = await http.post(f"{url}/cli-chat", json=payload, headers=headers(owner))
            assert [json.loads(line)["type"] for line in finished.text.splitlines()][-1] == "done"
            assert sent.read_text() == second["preview"] + "\n"
            replay = await http.post(f"{url}/cli-chat", json=payload, headers=headers(owner))
            assert json.loads(replay.text)["type"] == "error"
            assert sent.read_text() == second["preview"] + "\n"
            history = await http.get(f"{url}/cli-chat", headers=headers(owner))
            messages = history.json()["messages"]
            started_at = messages[0]["started_at"]
            assert before_run <= datetime.fromisoformat(started_at) <= datetime.now(UTC)
            assert messages == [
                {"role": "user", "content": remainder, "started_at": started_at},
                {"role": "assistant", "content": "확인", "started_at": started_at},
            ]
            async with sessions.begin() as db:
                await conversation_repo.create_message(
                    db,
                    conversation_id=room.id,
                    role="assistant",
                    model_name="local-schedule",
                    content="체크리스트 전용 항목",
                )
            previous_input = sent.read_text()
            followup = await http.post(
                f"{url}/cli-chat",
                json={**choose, "text": "계속", "include_recent": True},
                headers=headers(owner),
            )
            assert json.loads(followup.text.splitlines()[-1])["type"] == "done"
            followup_input = sent.read_text()[len(previous_input) :]
            assert followup_input.startswith(HISTORY_PREAMBLE)
            projected = json.loads(followup_input[len(HISTORY_PREAMBLE) :])
            assert [item["role"] for item in projected] == ["user", "assistant", "user"]
            assert [item["content"] for item in projected[1:]] == ["확인", "계속"]
            assert "체크리스트 전용 항목" not in followup_input
    finally:
        await database.dispose()
