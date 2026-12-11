"""Follow-ups to the extensions rework: shared-folder marker lock, Antigravity print-mode meta
request and backup restore to the original location."""

import asyncio
import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import BadRequestError, NotFoundError
from app.services.chat_workspace import (
    apply_turn_meta,
    cleanup_chat_workspace_on_delete,
    ensure_chat_workspace,
    list_workspace_sections,
    manager,
    record_chat_owned_file,
    rename_legacy_entries,
    restore_backup_file,
    room_lock,
    switch_chat_workspace,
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


def _hold_folder_lock(folder: Path) -> tuple[threading.Event, threading.Thread]:
    """Hold the folder lock from another thread until the returned event is set."""
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with manager._folder_lock(folder):
            held.set()
            release.wait(10)

    worker = threading.Thread(target=hold)
    worker.start()
    assert held.wait(5)
    return release, worker


async def _max_loop_gap(seconds: float) -> float:
    gap, last = 0.0, time.monotonic()
    end = last + seconds
    while time.monotonic() < end:
        await asyncio.sleep(0.02)
        now = time.monotonic()
        gap, last = max(gap, now - last), now
    return gap


@pytest.mark.anyio
async def test_a_write_waiting_for_a_shared_folder_keeps_the_server_responsive(tmp_path):
    room = uuid4()
    folder = _shared_folder(tmp_path, room)
    write = {
        t.name: t for t in build_builtin_tools(workspace_dir=folder, enabled_skills=[], room=room)
    }["workspace_write"].handler
    assert write is not None
    release, worker = _hold_folder_lock(folder)

    task = asyncio.create_task(write({"path": "files/note.md", "content": "v1"}))
    gap = await _max_loop_gap(0.6)
    waiting = not task.done()
    release.set()
    await asyncio.wait_for(task, 10)
    worker.join(5)

    assert waiting
    assert gap < 0.5
    assert "note.md" in _marker(folder)["chats"][str(room)]["files"]


@pytest.mark.anyio
async def test_opening_a_chat_folder_while_another_chat_holds_it_keeps_the_server_responsive(
    tmp_path, monkeypatch
):
    from app.api.routes.v1 import workspaces as workspace_routes

    room = uuid4()
    folder = _shared_folder(tmp_path, room)
    conv = SimpleNamespace(
        workspace_path=str(folder), workspace_is_custom=True, title=None, created_at=STARTED
    )
    monkeypatch.setattr(workspace_routes, "_load_owned_conversation", AsyncMock(return_value=conv))
    monkeypatch.setattr(
        workspace_routes,
        "read_extension_settings",
        AsyncMock(return_value=SimpleNamespace(default_workspace_path=str(tmp_path / "pooka"))),
    )
    monkeypatch.setattr(workspace_routes, "_count_shared", AsyncMock(return_value=1))
    release, worker = _hold_folder_lock(folder)

    task = asyncio.create_task(
        workspace_routes.get_chat_workspace(
            room=room, user=SimpleNamespace(id=uuid4()), db=AsyncMock(), conversations=AsyncMock()
        )
    )
    gap = await _max_loop_gap(0.6)
    waiting = not task.done()
    release.set()
    result = await asyncio.wait_for(task, 10)
    worker.join(5)

    assert waiting
    assert gap < 0.5
    assert Path(result.path) == folder.resolve()


def _race(*jobs) -> None:
    workers = [threading.Thread(target=job) for job in jobs]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
    assert not any(worker.is_alive() for worker in workers)


def _record_many(folder: Path, room, prefix: str, count: int = 40):
    return lambda: [record_chat_owned_file(folder, room, f"{prefix}-{i}.md") for i in range(count)]


def test_a_reply_summary_and_another_chats_files_both_survive(tmp_path):
    first, second = uuid4(), uuid4()
    folder = _shared_folder(tmp_path, first, second)

    def replies() -> None:
        for i in range(40):
            apply_turn_meta(
                folder,
                room=first,
                topic="분기 예산 검토",
                summary=f"요약 {i}",
                is_custom=True,
                default_root=tmp_path / "pooka",
            )

    _race(replies, _record_many(folder, second, "b"))

    chats = _marker(folder)["chats"]
    assert chats[str(first)].get("topic_set") is True
    assert len(chats[str(second)]["files"]) == 40


def test_moving_a_chat_into_a_shared_folder_keeps_the_other_chats_files(tmp_path):
    staying, moving = uuid4(), uuid4()
    folder = _shared_folder(tmp_path, staying)
    others = [uuid4() for _ in range(6)]
    for room in [moving, *others]:
        ensure_chat_workspace(
            room=room,
            title=None,
            configured_workspace=None,
            is_custom=False,
            default_root=tmp_path / "pooka",
            started_at=STARTED,
        )

    def moves() -> None:
        for room in [moving, *others]:
            old, _ = ensure_chat_workspace(
                room=room,
                title=None,
                configured_workspace=None,
                is_custom=False,
                default_root=tmp_path / "pooka",
                started_at=STARTED,
            )
            switch_chat_workspace(
                room=room,
                title=None,
                old_workspace=old,
                old_is_custom=False,
                new_workspace=folder,
                new_is_custom=True,
                started_at=STARTED,
            )

    _race(moves, _record_many(folder, staying, "s"))

    chats = _marker(folder)["chats"]
    assert {str(r) for r in [moving, *others]} <= set(chats)
    assert len(chats[str(staying)]["files"]) == 40


def test_deleting_a_chat_keeps_the_other_chats_files_in_a_shared_folder(tmp_path):
    staying = uuid4()
    leaving = [uuid4() for _ in range(8)]
    folder = _shared_folder(tmp_path, staying, *leaving)

    def deletes() -> None:
        for room in leaving:
            cleanup_chat_workspace_on_delete(folder, room=room, is_custom=True)

    _race(deletes, _record_many(folder, staying, "s"))

    chats = _marker(folder)["chats"]
    assert not {str(r) for r in leaving} & set(chats)
    assert len(chats[str(staying)]["files"]) == 40


def test_a_late_file_record_does_not_bring_back_a_deleted_chat(tmp_path):
    staying, deleted = uuid4(), uuid4()
    folder = _shared_folder(tmp_path, staying, deleted)
    cleanup_chat_workspace_on_delete(folder, room=deleted, is_custom=True)

    record_chat_owned_file(folder, deleted, "late.md")

    assert str(deleted) not in _marker(folder)["chats"]


def test_a_late_file_record_does_not_recreate_a_removed_folder(tmp_path):
    room = uuid4()
    gone = tmp_path / "gone"

    record_chat_owned_file(gone, room, "late.md")

    assert not gone.exists()


@pytest.mark.anyio
async def test_two_writes_to_one_file_keep_a_backup_of_each_replaced_version(tmp_path):
    room = uuid4()
    folder = _shared_folder(tmp_path, room)
    (folder / "note.md").write_text("v0", encoding="utf-8")
    write = {
        t.name: t for t in build_builtin_tools(workspace_dir=folder, enabled_skills=[], room=room)
    }["workspace_write"].handler
    assert write is not None

    await asyncio.gather(*(write({"path": "note.md", "content": f"v{i}"}) for i in (1, 2, 3)))

    backups = sorted(
        p.read_text(encoding="utf-8")
        for p in (folder / "files" / "backups").iterdir()
        if not p.name.startswith(".")
    )
    final = (folder / "note.md").read_text(encoding="utf-8")
    assert len(backups) == 3
    assert sorted([*backups, final]) == ["v0", "v1", "v2", "v3"]


def test_delete_cleanup_runs_inline_without_an_event_loop():
    from app.services.documents import cleanup

    seen: list[str] = []
    cleanup._run_off_loop(lambda name: seen.append(name), "done")

    assert seen == ["done"]


@pytest.mark.anyio
async def test_delete_cleanup_leaves_the_event_loop_while_a_folder_is_busy(tmp_path):
    from app.services.documents import cleanup

    staying, deleted = uuid4(), uuid4()
    folder = _shared_folder(tmp_path, staying, deleted)
    release, worker = _hold_folder_lock(folder)

    cleanup._run_off_loop(cleanup_chat_workspace_on_delete, folder, room=deleted, is_custom=True)
    gap = await _max_loop_gap(0.4)
    still_there = str(deleted) in _marker(folder)["chats"]
    release.set()
    worker.join(5)
    for _ in range(50):
        if str(deleted) not in _marker(folder)["chats"]:
            break
        await asyncio.sleep(0.05)

    assert gap < 0.5
    assert still_there
    assert str(deleted) not in _marker(folder)["chats"]
    assert str(staying) in _marker(folder)["chats"]
