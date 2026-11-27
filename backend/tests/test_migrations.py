"""Exercise Alembic against an isolated SQLite file."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from uuid import uuid4


def test_upgrade_head(run_alembic: Callable[..., str], sqlite_db_path: Path) -> None:
    run_alembic("upgrade", "head")

    assert sqlite_db_path.is_file()
    assert "(head)" in run_alembic("current")
    assert "No new upgrade operations detected" in run_alembic("check")


def test_reapply_head_is_idempotent(run_alembic: Callable[..., str]) -> None:
    run_alembic("upgrade", "head")
    run_alembic("upgrade", "head")

    assert "(head)" in run_alembic("current")


def test_upgrade_downgrade_cycle(run_alembic: Callable[..., str], sqlite_db_path: Path) -> None:
    run_alembic("upgrade", "head")
    run_alembic("downgrade", "base")

    with closing(sqlite3.connect(sqlite_db_path)) as db:
        tables = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        assert tables == [("alembic_version",)]

    run_alembic("upgrade", "head")
    assert "(head)" in run_alembic("current")


def test_existing_sqlite_conversation_survives_upgrade(
    run_alembic: Callable[..., str], sqlite_db_path: Path
) -> None:
    run_alembic("upgrade", "0023")
    conversation_id, message_id = uuid4().hex, uuid4().hex
    created_at = "2026-11-25 01:02:03.000000"
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        db.execute(
            "INSERT INTO conversations (id, title, created_at) VALUES (?, ?, ?)",
            (conversation_id, "예전 대화", created_at),
        )
        db.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (message_id, conversation_id, "user", "기존 메시지", created_at),
        )
        db.commit()

    run_alembic("upgrade", "head")

    with closing(sqlite3.connect(sqlite_db_path)) as db:
        row = db.execute("SELECT content, thinking FROM messages WHERE id = ?", (message_id,))
        assert row.fetchone() == ("기존 메시지", None)


def test_room_cli_preferences_keep_the_latest_historical_engine(
    run_alembic: Callable[..., str], sqlite_db_path: Path
) -> None:
    run_alembic("upgrade", "0038_monitor_account_scope")
    cli_room, empty_room, other_room, unsupported_room = (uuid4().hex for _ in range(4))
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        db.executemany(
            "INSERT INTO conversations (id, created_at) VALUES (?, CURRENT_TIMESTAMP)",
            [(room_id,) for room_id in (cli_room, empty_room, other_room, unsupported_room)],
        )
        db.executemany(
            "INSERT INTO cli_turns (conversation_id, engine, prompt, answer) VALUES (?, ?, '', '')",
            [
                (cli_room, "claude"),
                (cli_room, "codex"),
                (other_room, "claude"),
                (unsupported_room, "legacy"),
            ],
        )
        db.commit()

    run_alembic("upgrade", "head")

    with closing(sqlite3.connect(sqlite_db_path)) as db:
        rows = db.execute("SELECT conversation_id, engine, effort FROM room_cli_preferences")
        assert set(rows) == {(cli_room, "codex", "medium"), (other_room, "claude", "medium")}
        assert list(db.execute("SELECT DISTINCT started_at FROM cli_turns")) == [(None,)]


def test_historical_monitor_run_upgrades_to_an_empty_checklist(
    run_alembic: Callable[..., str], sqlite_db_path: Path
) -> None:
    run_alembic("upgrade", "0041_file_pseudonym_vault")
    room, rule, run = (uuid4().hex for _ in range(3))
    due = "2026-11-25 09:00:00"
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        db.execute("INSERT INTO conversations (id, created_at) VALUES (?, ?)", (room, due))
        db.execute(
            "INSERT INTO monitor_rules (id, conversation_id, name, url, selector, interval_minutes, "
            "timezone, enabled, next_due, missed_count, last_status) "
            "VALUES (?, ?, '어제 알림', '', 'main', 60, 'UTC', 1, ?, 0, 'REMINDER_POSTED')",
            (rule, room, due),
        )
        db.execute(
            "INSERT INTO monitor_runs (id, rule_id, occurrence, status, created_at, summary, source_url) "
            "VALUES (?, ?, ?, 'REMINDER_POSTED', ?, '이전 알림', '')",
            (run, rule, due, due),
        )
        db.commit()
    run_alembic("upgrade", "head")
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        assert db.execute(
            "SELECT summary, checklist FROM monitor_runs WHERE id = ?", (run,)
        ).fetchone() == (
            "이전 알림",
            "[]",
        )
