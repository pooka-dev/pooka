"""Tests for Phase 2 artifacts, versioning, diff, export, A2UI show_ui, and migration 0062 (F2)."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.base import Base
from app.db.models.conversation import Conversation
from app.db.models.user import User
from app.services.artifacts import (
    build_artifact_tools,
    diff_artifact_versions,
    export_artifact_to_downloads,
    read_artifact_version_content,
    save_artifact_version,
)


@pytest.mark.anyio
async def test_artifact_versions_diff_user_edit_eviction_and_export(tmp_path):
    db_path = tmp_path / "artifacts.db"
    ws = tmp_path / "ws"
    ws.mkdir()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    user_id = uuid4()
    room = uuid4()
    async with factory() as db:
        db.add(User(id=user_id, email="art@test.local", hashed_password="x", is_active=True))
        db.add(Conversation(id=room, user_id=user_id, title="Art Room"))
        await db.commit()

    async with factory() as db:
        art, v1 = await save_artifact_version(
            db,
            room=room,
            workspace=ws,
            title="임대차 요약",
            kind="markdown",
            data=b"# v1\nline 1\n",
        )
        assert v1.version == 1 and v1.origin == "assistant"

        art, v2 = await save_artifact_version(
            db,
            room=room,
            workspace=ws,
            title="임대차 요약",
            kind="markdown",
            data=b"# v2\nline 1\nline 2\n",
            artifact_id=art.id,
        )
        assert v2.version == 2

        art, v3 = await save_artifact_version(
            db,
            room=room,
            workspace=ws,
            title="임대차 요약",
            kind="markdown",
            data=b"# v3 user\nline 1\nline 2\n",
            artifact_id=art.id,
            origin="user_edit",
        )
        assert v3.version == 3 and v3.origin == "user_edit"

        # Diff v1 -> v3
        diff = diff_artifact_versions(ws, art, 1, 3)
        assert any("+line 2" in line for line in diff)

        # Export md (same artifact overwrite vs unrelated file collision)
        (ws / "downloads").mkdir(exist_ok=True)
        (ws / "downloads" / "임대차 요약.md").write_text("unrelated", encoding="utf-8")
        dest1, name1 = await export_artifact_to_downloads(
            db, workspace=ws, artifact=art, version_num=3, fmt="md"
        )
        assert name1 == "임대차 요약 (2).md"
        assert dest1.read_text(encoding="utf-8").startswith("# v3 user")

        # Exporting same artifact & format overwrites previous export file cleanly
        dest2, name2 = await export_artifact_to_downloads(
            db, workspace=ws, artifact=art, version_num=2, fmt="md"
        )
        assert name2 == "임대차 요약 (2).md"
        assert dest2.read_text(encoding="utf-8").startswith("# v2")

        # Export markdown as html
        dest_html, name_html = await export_artifact_to_downloads(
            db, workspace=ws, artifact=art, version_num=3, fmt="html"
        )
        assert name_html.endswith(".html")
        assert "<!doctype html>" in dest_html.read_text(encoding="utf-8")

        # Simulate LRU eviction of v1 file
        (ws / v1.rel_path).unlink()
        _, content, evicted, too_large = read_artifact_version_content(ws, art, 1)
        assert evicted is True and content is None and too_large is False
        with pytest.raises(BadRequestError, match="공간 확보로 삭제"):
            diff_artifact_versions(ws, art, 1, 3)

        await db.commit()
    await engine.dispose()


def test_show_ui_tool_respects_a2ui_enabled_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "A2UI_ENABLED", False)
    tools = build_artifact_tools(room=uuid4(), workspace_dir=tmp_path)
    assert "show_ui" not in {t.name for t in tools}

    monkeypatch.setattr(settings, "A2UI_ENABLED", True)
    tools2 = build_artifact_tools(room=uuid4(), workspace_dir=tmp_path)
    assert "show_ui" in {t.name for t in tools2}


def test_alembic_migration_0062_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "mig62.db"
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

    async def _tables() -> set[str]:
        eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
        async with eng.connect() as conn:
            tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
        await eng.dispose()
        return tables

    tables = asyncio.run(_tables())
    assert "artifacts" in tables and "artifact_versions" in tables

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0061_chat_workspaces"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr
    tables_after = asyncio.run(_tables())
    assert "artifacts" not in tables_after and "artifact_versions" not in tables_after


@pytest.mark.anyio
async def test_show_ui_tool_emits_valid_a2ui_v1_wire_messages(tmp_path):
    import json

    from app.agents.a2ui import BASIC_CATALOG_ID, PROTOCOL_VERSION
    from app.services.artifacts.tools import build_artifact_tools
    from app.services.protected_runtime.privacy import DocumentVault
    from app.services.tool_gateway import PermissionLevel, ToolGateway

    tools = build_artifact_tools(room=uuid4(), workspace_dir=tmp_path)
    show_ui = next(t for t in tools if t.name == "show_ui")
    vault = DocumentVault({})
    activities = []

    async def capture(rec):
        activities.append(rec)

    with vault:
        gw = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.AUTO,
            on_activity=capture,
            use_ner=False,
        )
        gw.register(show_ui)
        ok, raw = await gw.execute(
            "show_ui",
            {"title": "요약 카드", "blocks": [{"title": "항목 1", "text": "내용"}]},
        )
        assert ok is True
        parsed = json.loads(raw)
        assert parsed["text"] == "요약 카드"
        msgs = parsed["a2ui"]
        assert isinstance(msgs, list) and len(msgs) == 1
        assert msgs[0]["version"] == PROTOCOL_VERSION
        assert msgs[0]["createSurface"]["catalogId"] == BASIC_CATALOG_ID
        assert activities and isinstance(activities[-1].detail, dict)
        assert activities[-1].detail["messages"] == msgs
