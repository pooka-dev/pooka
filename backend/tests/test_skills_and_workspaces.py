"""Tests for Phase 1 bundled skills, built-in tools, and chat workspaces (F1, F8, F10, F11, PD-12, PD-30)."""

import asyncio
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.services.chat_workspace import (
    cleanup_chat_workspace_on_delete,
    enforce_files_lru_limit,
    ensure_chat_workspace,
    is_cloud_synced_folder,
    move_default_workspace_root,
    rename_chat_workspace,
    restore_backup_file,
    switch_chat_workspace,
    validate_workspace_choice,
    write_chat_context_summary,
)
from app.services.document_tools import DocumentToolService
from app.services.skills import build_builtin_tools, list_bundled_skills


def test_bundled_skills_exclude_archify_and_respect_flags(monkeypatch):
    skills = list_bundled_skills(browser_installed=True)
    ids = {s.id for s in skills}
    assert "archify" not in ids
    assert "officecli-docx" in ids
    assert "kordoc" in ids
    assert "ego-browser" in ids

    monkeypatch.setattr(settings, "OFFICE_TOOLS_ENABLED", False)
    monkeypatch.setattr(settings, "KORDOC_ENABLED", False)
    disabled_skills = list_bundled_skills(browser_installed=False)
    by_id = {s.id: s for s in disabled_skills}
    assert by_id["officecli-docx"].status == "disabled"
    assert by_id["officecli-docx"].toggle_readonly is True
    assert by_id["officecli-docx"].enabled is False
    assert by_id["kordoc"].status == "disabled"
    assert by_id["kordoc"].toggle_readonly is True
    assert by_id["ego-browser"].status == "missing"
    assert by_id["ego-browser"].toggle_readonly is True


@pytest.mark.anyio
async def test_document_tools_excludes_archify_in_release_build(monkeypatch):
    monkeypatch.setenv("POOKA_RELEASE_BUILD", "1")
    items = await DocumentToolService().statuses()
    assert "archify" not in {i.id for i in items}


@pytest.mark.anyio
async def test_workspace_write_backs_up_replaced_file_and_restores(tmp_path):
    ws = tmp_path / "chat-ws"
    (ws / "files").mkdir(parents=True)
    existing = ws / "report.md"
    existing.write_text("v1 original", encoding="utf-8")

    tools = {t.name: t for t in build_builtin_tools(workspace_dir=ws, enabled_skills=[])}
    assert "workspace_write" in tools
    assert tools["workspace_write"].handler is not None
    out = await tools["workspace_write"].handler({"path": "report.md", "content": "v2 updated"})
    assert '"replaced": true' in out
    assert existing.read_text(encoding="utf-8") == "v2 updated"

    backups = [p for p in (ws / "files" / "backups").iterdir() if not p.name.startswith(".")]
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "v1 original"

    restore_backup_file(ws, backups[0].name, "report.md")
    assert existing.read_text(encoding="utf-8") == "v1 original"
    assert len([p for p in (ws / "files" / "backups").iterdir() if not p.name.startswith(".")]) == 2


def test_forbidden_workspace_validation_and_cloud_sync_detection(tmp_path):
    default_root = tmp_path / "pooka"
    default_root.mkdir()
    other_chat = default_root / "other-chat"
    other_chat.mkdir()
    (other_chat / ".pooka-chat").write_text('{"chats":{}}', encoding="utf-8")
    (other_chat / "files").mkdir()

    # Forbidden: root, HOME, default_root itself, parent of default_root, other chat's files/
    for bad in (Path("/"), Path.home(), default_root, default_root.parent, other_chat / "files"):
        with pytest.raises(BadRequestError):
            validate_workspace_choice(
                bad, default_root=default_root, app_data_dir=tmp_path / "appdata"
            )

    # Allowed: sibling project folder
    project = tmp_path / "projects" / "lease-review"
    project.mkdir(parents=True)
    assert (
        validate_workspace_choice(
            project, default_root=default_root, app_data_dir=tmp_path / "appdata"
        )
        == project.resolve()
    )

    # Cloud-sync detection
    assert is_cloud_synced_folder(tmp_path / "Dropbox" / "work") is True
    assert is_cloud_synced_folder(tmp_path / "OneDrive" / "docs") is True
    assert is_cloud_synced_folder(project) is False


def _entry(folder: Path, room) -> dict:
    import json

    return json.loads((folder / ".pooka-chat").read_text(encoding="utf-8"))["chats"][str(room)]


def test_workspace_rename_switch_move_rollback_and_pd30_cleanup(tmp_path):
    default_root = tmp_path / "pooka"
    started = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)
    date = started.astimezone().strftime("%y%m%d")
    room_a = uuid4()
    room_b = uuid4()

    # Standalone default chat: `YYMMDD-hash`, the title is never written to disk
    ws_a, fell_back = ensure_chat_workspace(
        room=room_a,
        title="김하늘 회의",
        configured_workspace=None,
        is_custom=False,
        default_root=default_root,
        started_at=started,
    )
    assert not fell_back
    assert ws_a.name == f"{date}-{room_a.hex[:4]}"
    assert "김하늘" not in (ws_a / ".pooka-chat").read_text(encoding="utf-8")
    write_chat_context_summary(
        ws_a, room=room_a, title=None, pseudonymized_summary="담당자 [P1#a1b2]"
    )
    (ws_a / "downloads" / "final.docx").write_text("exported", encoding="utf-8")

    renamed = rename_chat_workspace(
        ws_a, room=room_a, new_title="임대차 계약", is_custom=False, default_root=default_root
    )
    base_a = f"{date}-{room_a.hex[:4]}"
    assert renamed.name == f"{base_a}_임대차-계약"
    assert (renamed / "context" / f"{base_a}_임대차-계약.md").is_file()
    assert (renamed / "downloads" / "final.docx").is_file()

    # Shared custom workspace for room_a and room_b
    shared = tmp_path / "company" / "shared-lease"
    shared.mkdir(parents=True)
    (shared / "user-original.txt").write_text("keep me", encoding="utf-8")

    ws_a_shared, was_shared = switch_chat_workspace(
        room=room_a,
        title="임대차 계약",
        old_workspace=renamed,
        old_is_custom=False,
        new_workspace=shared,
        new_is_custom=True,
    )
    assert ws_a_shared == shared.resolve()
    assert was_shared is False
    assert (shared / "downloads" / "final.docx").is_file()
    assert (shared / "context" / f"{base_a}_임대차-계약.md").is_file()

    ensure_chat_workspace(
        room=room_b,
        title="공유 초안",
        configured_workspace=str(shared),
        is_custom=True,
        default_root=default_root,
        started_at=started,
    )
    write_chat_context_summary(
        shared, room=room_b, title=None, pseudonymized_summary="초안 [P2#cc11]"
    )

    # Renaming a shared chat keeps the project folder name and renames only its summary file
    base_b = _entry(shared, room_b)["base"]
    still_shared = rename_chat_workspace(
        shared, room=room_b, new_title="임대차 검토", is_custom=True, default_root=default_root
    )
    assert still_shared == shared
    assert (shared / "context" / f"{base_b}_임대차-검토.md").is_file()

    # PD-30: Delete room_a -> removes only room_a's context, preserves room_b, user file, downloads
    cleanup_chat_workspace_on_delete(shared, room=room_a, is_custom=True)
    assert not (shared / "context" / f"{base_a}_임대차-계약.md").exists()
    assert (shared / "context" / f"{base_b}_임대차-검토.md").is_file()
    assert (shared / "user-original.txt").is_file()
    assert (shared / "downloads" / "final.docx").is_file()

    # PD-30: Delete last chat room_b -> preserves folder, user file, downloads; removes .pooka-chat & empty context/files
    cleanup_chat_workspace_on_delete(shared, room=room_b, is_custom=True)
    assert shared.is_dir()
    assert (shared / "user-original.txt").is_file()
    assert (shared / "downloads" / "final.docx").is_file()
    assert not (shared / ".pooka-chat").exists()

    # Default workspace move rollback on collision
    root1 = tmp_path / "root1"
    root2 = tmp_path / "root2"
    one, _ = ensure_chat_workspace(
        room=uuid4(), title="one", configured_workspace=None, is_custom=False, default_root=root1
    )
    two, _ = ensure_chat_workspace(
        room=uuid4(), title="two", configured_workspace=None, is_custom=False, default_root=root1
    )
    (root2 / two.name).mkdir(parents=True)  # collision!
    with pytest.raises(BadRequestError, match="원래 위치"):
        move_default_workspace_root(root1, root2)
    assert one.is_dir() and two.is_dir()


def test_files_lru_eviction_never_touches_downloads_and_protects_active(tmp_path):
    ws_old = tmp_path / "old"
    ws_active = tmp_path / "active"
    for ws in (ws_old, ws_active):
        (ws / "files").mkdir(parents=True)
        (ws / "downloads").mkdir(parents=True)

    old_file = ws_old / "files" / "old.bin"
    old_file.write_bytes(b"a" * 600)
    os.utime(old_file, (time.time() - 3600, time.time() - 3600))

    dl_file = ws_old / "downloads" / "final.docx"
    dl_file.write_bytes(b"d" * 2000)

    active_file = ws_active / "files" / "live.bin"
    active_file.write_bytes(b"b" * 700)

    report = enforce_files_lru_limit(
        [ws_old, ws_active], limit_bytes=800, active_workspace=ws_active
    )
    assert not old_file.exists()
    assert active_file.exists()
    assert dl_file.exists()
    assert report.downloads_bytes == 2000
    assert report.protected_over_limit is False

    # Protected files alone exceeding limit triggers warning without deleting active files
    report2 = enforce_files_lru_limit(
        [ws_old, ws_active], limit_bytes=500, active_workspace=ws_active
    )
    assert active_file.exists()
    assert report2.protected_over_limit is True


def test_alembic_migration_0061_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "mig61.db"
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

    async def _cols() -> set[str]:
        eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
        async with eng.connect() as conn:
            cols = await conn.run_sync(
                lambda c: {col["name"] for col in inspect(c).get_columns("conversations")}
            )
        await eng.dispose()
        return cols

    cols = asyncio.run(_cols())
    assert "workspace_path" in cols
    assert "workspace_is_custom" in cols

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0060_extensions_phase0"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr
    cols_after = asyncio.run(_cols())
    assert "workspace_path" not in cols_after
    assert "workspace_is_custom" not in cols_after


def test_switch_chat_workspace_same_folder_and_missing_old_workspace(tmp_path):
    room = uuid4()
    target = tmp_path / "custom-ws"
    target.mkdir()

    # Switching when old_workspace is None or does not exist must not raise UnboundLocalError
    resolved, was_shared = switch_chat_workspace(
        room=room,
        title="프로젝트",
        old_workspace=tmp_path / "nonexistent",
        old_is_custom=False,
        new_workspace=target,
        new_is_custom=True,
    )
    assert resolved == target.resolve()
    assert was_shared is False

    # Re-switching to the exact same folder must preserve tracked files
    (target / "files" / "note.txt").write_text("hi", encoding="utf-8")
    marker_path = target / ".pooka-chat"
    import json

    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    marker["chats"][str(room)]["files"] = ["note.txt"]
    marker_path.write_text(json.dumps(marker), encoding="utf-8")

    resolved2, _ = switch_chat_workspace(
        room=room,
        title="프로젝트",
        old_workspace=target,
        old_is_custom=True,
        new_workspace=target,
        new_is_custom=True,
    )
    assert resolved2 == target.resolve()
    marker_after = json.loads(marker_path.read_text(encoding="utf-8"))
    assert marker_after["chats"][str(room)]["files"] == ["note.txt"]
