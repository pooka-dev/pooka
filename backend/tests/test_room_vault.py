"""Tests for encrypted per-room chat pseudonym vault and Alembic migration 0060 (PD-20, PD-29)."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.exceptions import BadRequestError
from app.db.base import Base
from app.db.models.conversation import Conversation
from app.db.models.user import User
from app.services.protected_runtime.privacy import DocumentVault
from app.services.protected_runtime.room_vault import (
    list_room_pseudonym_entries,
    load_room_chat_vault,
    open_room_vault_state,
    save_room_chat_vault,
    seal_room_vault_state,
)


def test_room_vault_cipher_isolates_rooms_and_revisions():
    room_a = uuid4()
    room_b = uuid4()
    state = {
        "scope": "abc123",
        "entries": [{"kind": "PER", "original": "김철수", "token": "[P1#a1b2]"}],
        "counts": {"PER": 1},
    }
    cipher = seal_room_vault_state(state, room=room_a, revision=1, secret="test-secret-key")
    assert cipher.startswith("enc:chat-vault-v1:")
    assert "김철수" not in cipher

    opened = open_room_vault_state(cipher, room=room_a, revision=1, secret="test-secret-key")
    assert opened == state

    # Wrong room fails closed
    with pytest.raises(BadRequestError):
        open_room_vault_state(cipher, room=room_b, revision=1, secret="test-secret-key")

    # Wrong revision fails closed
    with pytest.raises(BadRequestError):
        open_room_vault_state(cipher, room=room_a, revision=2, secret="test-secret-key")

    # Wrong secret fails closed
    with pytest.raises(BadRequestError):
        open_room_vault_state(cipher, room=room_a, revision=1, secret="other-secret")


@pytest.mark.anyio
async def test_room_vault_persists_across_turns_and_isolates_rooms(tmp_path):
    db_path = tmp_path / "room_vault.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    user_id = uuid4()
    room_a = uuid4()
    room_b = uuid4()

    async with session_factory() as db:
        db.add(User(id=user_id, email="vault@test.local", hashed_password="x", is_active=True))
        db.add(Conversation(id=room_a, user_id=user_id, title="Room A"))
        db.add(Conversation(id=room_b, user_id=user_id, title="Room B"))
        await db.commit()

    # Turn 1 in Room A masks 김철수 and saves vault
    async with session_factory() as db:
        vault1 = DocumentVault({"김철수": "PER"})
        with vault1:
            rev = await load_room_chat_vault(db, room=room_a, vault=vault1)
            assert rev == 0
            turn1 = vault1.mask("담당자 김철수에게 보내주세요", include_known=True)
            rev = await save_room_chat_vault(db, room=room_a, vault=vault1, current_revision=rev)
            assert rev == 1
        await db.commit()

    # Turn 2 in Room A reuses the exact same token even without explicit dictionary term
    async with session_factory() as db:
        vault2 = DocumentVault()
        with vault2:
            rev = await load_room_chat_vault(db, room=room_a, vault=vault2)
            assert rev == 1
            turn2 = vault2.mask("김철수 일정 확인해줘", include_known=True)
            assert vault2.restore(turn2) == "김철수 일정 확인해줘"
        entries = await list_room_pseudonym_entries(db, room=room_a)
        assert len(entries) == 1
        token_a = entries[0]["token"]
        assert token_a in turn1
        assert token_a in turn2

    # Room B has completely isolated empty vault and mints a different scope/token
    async with session_factory() as db:
        assert await list_room_pseudonym_entries(db, room=room_b) == []
        vault_b = DocumentVault({"김철수": "PER"})
        with vault_b:
            turn_b = vault_b.mask("김철수", include_known=True)
            assert turn_b != token_a

    await engine.dispose()


def test_alembic_migration_0060_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_test.db"
    backend_dir = Path(__file__).resolve().parents[1]
    env = {**os.environ, "SQLITE_DB_PATH": str(db_file)}

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr

    async def _inspect_tables() -> tuple[set[str], set[str]]:
        eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
        async with eng.connect() as conn:
            tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
            cols = await conn.run_sync(
                lambda c: {col["name"] for col in inspect(c).get_columns("room_cli_preferences")}
            )
        await eng.dispose()
        return tables, cols

    tables, cols = asyncio.run(_inspect_tables())
    assert "room_chat_pseudonym_vaults" in tables
    assert "user_extension_settings" in tables
    assert "permission_level" in cols

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0059_prompt_schedules"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr

    tables_after, cols_after = asyncio.run(_inspect_tables())
    assert "room_chat_pseudonym_vaults" not in tables_after
    assert "user_extension_settings" not in tables_after
    assert "permission_level" not in cols_after
