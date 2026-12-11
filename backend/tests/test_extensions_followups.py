"""Follow-ups to the extensions rework: shared-folder marker lock, Antigravity print-mode meta
request and backup restore to the original location."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.exceptions import BadRequestError, NotFoundError
from app.services.chat_workspace import (
    ensure_chat_workspace,
    list_workspace_sections,
    manager,
    record_chat_owned_file,
    rename_legacy_entries,
    restore_backup_file,
    room_lock,
)
from app.services.skills.builtin_tools import build_builtin_tools

STARTED = datetime(2026, 12, 11, 1, 0, tzinfo=UTC)


def _marker(folder: Path) -> dict:
    return json.loads((folder / ".pooka-chat").read_text(encoding="utf-8"))


def _shared_folder(tmp_path: Path, *rooms) -> Path:
    folder = tmp_path / "project-a"
    folder.mkdir()
    for room in rooms:
        ensure_chat_workspace(
            room=room,
            title=None,
            configured_workspace=str(folder),
            is_custom=True,
            default_root=tmp_path / "pooka",
            started_at=STARTED,
        )
    return folder


def test_two_chats_updating_one_user_folder_keep_both_updates(tmp_path):
    first, second = uuid4(), uuid4()
    folder = _shared_folder(tmp_path, first, second)

    def record(room, prefix):
        for idx in range(40):
            record_chat_owned_file(folder, room, f"{prefix}-{idx}.md")

    workers = [
        threading.Thread(target=record, args=(first, "a")),
        threading.Thread(target=record, args=(second, "b")),
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    chats = _marker(folder)["chats"]
    assert len(chats[str(first)]["files"]) == 40
    assert len(chats[str(second)]["files"]) == 40


def test_legacy_rename_never_holds_the_folder_while_waiting_for_a_chat(tmp_path):
    room = uuid4()
    folder = tmp_path / "project-a"
    (folder / "context").mkdir(parents=True)
    (folder / ".pooka-chat").write_text(
        json.dumps({"managed": False, "chats": {str(room): {"name": "예전 이름", "files": []}}}),
        encoding="utf-8",
    )
    result: list[tuple[int, int]] = []
    worker = threading.Thread(
        target=lambda: result.append(rename_legacy_entries(folder, started_at={str(room): STARTED}))
    )
    with room_lock(room):
        worker.start()
        worker.join(timeout=0.2)
        folder_lock = manager._folder_lock(folder)
        assert folder_lock.acquire(timeout=2)
        folder_lock.release()
    worker.join(timeout=5)
    assert result == [(1, 0)]


@pytest.mark.anyio
async def test_a_backup_of_a_top_level_file_restores_to_its_original_place(tmp_path):
    ws = tmp_path / "chat-ws"
    (ws / "files" / "notes").mkdir(parents=True)
    (ws / "user-note.txt").write_text("내선 1234", encoding="utf-8")
    (ws / "files" / "notes" / "plan.md").write_text("v1", encoding="utf-8")
    tools = {t.name: t for t in build_builtin_tools(workspace_dir=ws, enabled_skills=[])}
    write = tools["workspace_write"].handler
    assert write is not None

    await write({"path": "user-note.txt", "content": "내선 5678"})
    await write({"path": "files/notes/plan.md", "content": "v2"})

    backups = {item["name"]: item for item in list_workspace_sections(ws)["backups"]}
    origins = sorted(item["original"] for item in backups.values())
    assert origins == ["files/notes/plan.md", "user-note.txt"]
    assert not any(name.startswith(".") for name in backups)
    note_backup = next(n for n, item in backups.items() if item["original"] == "user-note.txt")

    restore_backup_file(ws, note_backup, backups[note_backup]["original"])

    assert (ws / "user-note.txt").read_text(encoding="utf-8") == "내선 1234"
    assert not (ws / "files" / "user-note.txt").exists()
    after = list_workspace_sections(ws)["backups"]
    before_restore = [item for item in after if "-before-restore-" in item["name"]]
    assert [item["original"] for item in before_restore] == ["user-note.txt"]


def test_backups_without_a_valid_record_have_no_original(tmp_path):
    backups = tmp_path / "ws" / "files" / "backups"
    backups.mkdir(parents=True)
    for name in ("old-20261211-010000.txt", "up-20261211-010000.txt", "abs-20261211-010000.txt"):
        (backups / name).write_text("b", encoding="utf-8")
    (backups / ".pooka-backups.json").write_text(
        json.dumps(
            {"up-20261211-010000.txt": "../outside.txt", "abs-20261211-010000.txt": "/etc/hosts"}
        ),
        encoding="utf-8",
    )

    items = list_workspace_sections(tmp_path / "ws")["backups"]

    assert {item["name"]: item["original"] for item in items} == {
        "old-20261211-010000.txt": None,
        "up-20261211-010000.txt": None,
        "abs-20261211-010000.txt": None,
    }


def test_a_damaged_backup_record_is_ignored(tmp_path):
    backups = tmp_path / "ws" / "files" / "backups"
    backups.mkdir(parents=True)
    (backups / "a-20261211-010000.txt").write_text("b", encoding="utf-8")
    (backups / ".pooka-backups.json").write_text("{not json", encoding="utf-8")

    assert list_workspace_sections(tmp_path / "ws")["backups"][0]["original"] is None


@pytest.mark.anyio
async def test_a_write_still_succeeds_when_the_backup_location_cannot_be_recorded(
    tmp_path, monkeypatch
):
    ws = tmp_path / "chat-ws"
    (ws / "files").mkdir(parents=True)
    (ws / "user-note.txt").write_text("v1", encoding="utf-8")

    def refuse(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(manager.tempfile, "mkstemp", refuse)
    write = {t.name: t for t in build_builtin_tools(workspace_dir=ws, enabled_skills=[])}[
        "workspace_write"
    ].handler
    assert write is not None

    out = await write({"path": "user-note.txt", "content": "v2"})

    assert '"replaced": true' in out
    assert (ws / "user-note.txt").read_text(encoding="utf-8") == "v2"
    assert [item["original"] for item in list_workspace_sections(ws)["backups"]] == [None]


def test_restoring_twice_in_a_row_keeps_every_safety_backup(tmp_path):
    ws = tmp_path / "ws"
    backups = ws / "files" / "backups"
    backups.mkdir(parents=True)
    (backups / "user-note-20261211-010000.txt").write_text("v1", encoding="utf-8")
    (ws / "user-note.txt").write_text("v2", encoding="utf-8")

    restore_backup_file(ws, "user-note-20261211-010000.txt", "user-note.txt")
    (ws / "user-note.txt").write_text("v3", encoding="utf-8")
    restore_backup_file(ws, "user-note-20261211-010000.txt", "user-note.txt")

    safety = sorted(
        p.read_text(encoding="utf-8") for p in backups.iterdir() if "-before-restore-" in p.name
    )
    assert safety == ["v2", "v3"]


def test_restore_refuses_the_hidden_backup_record(tmp_path):
    ws = tmp_path / "ws"
    backups = ws / "files" / "backups"
    backups.mkdir(parents=True)
    (backups / ".pooka-backups.json").write_text("{}", encoding="utf-8")

    with pytest.raises(NotFoundError):
        restore_backup_file(ws, ".pooka-backups.json", "note.json")
    assert not (ws / "note.json").exists()


@pytest.mark.anyio
async def test_a_linked_backup_folder_is_never_written_listed_or_restored_from(tmp_path):
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note-20261211-010000.txt").write_text("b", encoding="utf-8")
    (ws / "files").mkdir(parents=True)
    (ws / "files" / "backups").symlink_to(outside, target_is_directory=True)
    (ws / "user-note.txt").write_text("v1", encoding="utf-8")
    write = {t.name: t for t in build_builtin_tools(workspace_dir=ws, enabled_skills=[])}[
        "workspace_write"
    ].handler
    assert write is not None

    with pytest.raises(ValueError):
        await write({"path": "user-note.txt", "content": "v2"})
    with pytest.raises(BadRequestError):
        restore_backup_file(ws, "note-20261211-010000.txt", "user-note.txt")

    assert (ws / "user-note.txt").read_text(encoding="utf-8") == "v1"
    assert list_workspace_sections(ws)["backups"] == []
    assert sorted(p.name for p in outside.iterdir()) == ["note-20261211-010000.txt"]
