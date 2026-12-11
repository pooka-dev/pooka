"""E2E rework (task 261211_002): chat folder names, summaries, legacy cleanup, discovery and names."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.chat_workspace import (
    apply_turn_meta,
    ensure_chat_workspace,
    list_workspace_sections,
    read_chat_context_summary,
    remove_legacy_chat_folders,
    rename_chat_workspace,
    rename_legacy_entries,
    resolve_section_file,
    topic_suffix,
)
from app.services.extensions import discover_cli_extensions, unique_connector_name
from app.services.mcp import build_mcp_gateway_tools, call_stdio_mcp_tool, command_label
from app.services.plugins import inspect_plugin_folder
from app.services.protected_runtime.turn_meta import MetaSplitter, meta_instruction, parse_meta

STARTED = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)
DATE = STARTED.astimezone().strftime("%y%m%d")


def _marker(folder: Path) -> dict:
    return json.loads((folder / ".pooka-chat").read_text(encoding="utf-8"))


def _new_chat(root: Path, room: UUID) -> Path:
    workspace, _ = ensure_chat_workspace(
        room=room,
        title="참석자: 김하늘(한빛상사)",
        configured_workspace=None,
        is_custom=False,
        default_root=root,
        started_at=STARTED,
    )
    return workspace


def test_topic_suffix_drops_tokens_digits_and_detected_values():
    assert topic_suffix("분기 예산 검토 010-1111-2222") == "분기-예산-검토"
    assert topic_suffix("[P1#ab12] 회의록 정리") == "회의록-정리"
    assert topic_suffix("a/b:c*?d") == "a-b-c-d"
    assert topic_suffix("  ---  ") is None
    assert topic_suffix("haneul@example.com 연락") is None
    assert topic_suffix(None) is None
    assert len(topic_suffix("아주 긴 주제 이름을 스무 글자보다 길게 계속 씁니다") or "") <= 20


def test_new_chat_folder_uses_date_and_hash_without_the_title(tmp_path):
    room = uuid4()
    workspace = _new_chat(tmp_path / "pooka", room)
    assert workspace.name == f"{DATE}-{room.hex[:4]}"
    marker = _marker(workspace)
    assert marker["format"] == 2 and marker["managed"] is True
    assert "김하늘" not in (workspace / ".pooka-chat").read_text(encoding="utf-8")


def test_hash_grows_while_another_chat_uses_the_same_prefix(tmp_path):
    root = tmp_path / "pooka"
    first = UUID("abcd0000-0000-4000-8000-000000000001")
    second = UUID("abcd1111-0000-4000-8000-000000000002")
    assert _new_chat(root, first).name == f"{DATE}-abcd"
    assert _new_chat(root, second).name == f"{DATE}-abcd1"


def test_turn_meta_attaches_the_topic_once_and_keeps_the_summary_current(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = _new_chat(root, room)
    base = workspace.name

    # A topic that is detected as personal information is left for a later reply.
    workspace = apply_turn_meta(
        workspace,
        room=room,
        topic="haneul@example.com",
        summary="첫 요약 [P1#ab12]",
        is_custom=False,
        default_root=root,
    )
    assert workspace.name == base
    assert read_chat_context_summary(workspace, room=room) == "첫 요약 [P1#ab12]"

    workspace = apply_turn_meta(
        workspace,
        room=room,
        topic="회의록",
        summary="둘째 요약",
        is_custom=False,
        default_root=root,
    )
    assert workspace.name == f"{base}_회의록"
    assert (workspace / "context" / f"{base}_회의록.md").read_text(encoding="utf-8").strip() == (
        "둘째 요약"
    )

    workspace = apply_turn_meta(
        workspace, room=room, topic="다른 주제", summary=None, is_custom=False, default_root=root
    )
    assert workspace.name == f"{base}_회의록"


def test_rename_while_running_is_applied_when_the_reply_finishes(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = _new_chat(root, room)
    base = workspace.name

    kept = rename_chat_workspace(
        workspace,
        room=room,
        new_title="분기 예산 검토 010-1111-2222",
        is_custom=False,
        default_root=root,
        running=True,
    )
    assert kept == workspace and kept.name == base

    done = apply_turn_meta(
        workspace, room=room, topic="회의록", summary="요약", is_custom=False, default_root=root
    )
    assert done.name == f"{base}_분기-예산-검토"
    assert "010" not in done.name
    assert "pending_rename" not in _marker(done)["chats"][str(room)]


def test_rename_while_running_never_writes_the_title_to_disk(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = _new_chat(root, room)
    rename_chat_workspace(
        workspace,
        room=room,
        new_title="김하늘 분기 예산 010-1111-2222",
        is_custom=False,
        default_root=root,
        running=True,
        known_values=["김하늘"],
    )
    raw = (workspace / ".pooka-chat").read_text(encoding="utf-8")
    assert "김하늘" not in raw and "010" not in raw and "1111" not in raw


def test_topic_suffix_removes_known_names_and_detected_names():
    assert topic_suffix("김하늘 회의록", known_values=["김하늘"]) == "회의록"

    def finder(text: str) -> list[tuple[int, int, str]]:
        at = text.find("박서준")
        return [(at, at + 3, "PER")] if at >= 0 else []

    assert topic_suffix("박서준 면담", find_names=finder) == "면담"

    def broken(text: str) -> list[tuple[int, int, str]]:
        raise RuntimeError("detector down")

    assert topic_suffix("면담", find_names=broken) is None


def test_existing_folder_is_kept_when_its_marker_is_lost(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = apply_turn_meta(
        _new_chat(root, room),
        room=room,
        topic="회의록",
        summary="요약",
        is_custom=False,
        default_root=root,
    )
    (workspace / ".pooka-chat").unlink()
    again, _ = ensure_chat_workspace(
        room=room,
        title=None,
        configured_workspace=str(workspace),
        is_custom=False,
        default_root=root,
        started_at=STARTED,
    )
    assert again == workspace.resolve()
    entry = _marker(again)["chats"][str(room)]
    assert entry["name"] == workspace.name and entry["topic_set"] is True


def test_folder_with_a_current_entry_is_never_treated_as_legacy(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = _new_chat(root, room)
    marker = _marker(workspace)
    marker.pop("format")
    (workspace / ".pooka-chat").write_text(json.dumps(marker), encoding="utf-8")
    assert remove_legacy_chat_folders(root, {str(room)}).removed == ()
    assert workspace.is_dir()


def test_legacy_managed_folders_of_known_chats_are_removed_with_downloads(tmp_path):
    root = tmp_path / "pooka"
    root.mkdir()
    known, unknown = uuid4(), uuid4()

    legacy = root / "아래 메모로 회의록… 김하늘(한빛상사),"
    (legacy / "downloads").mkdir(parents=True)
    (legacy / "downloads" / "주간 회의록.md").write_text("최종", encoding="utf-8")
    (legacy / ".pooka-chat").write_text(
        json.dumps({"managed": True, "chats": {str(known): {"name": legacy.name}}}),
        encoding="utf-8",
    )
    other_install = root / "chat-1234"
    other_install.mkdir()
    (other_install / ".pooka-chat").write_text(
        json.dumps({"managed": True, "chats": {str(unknown): {"name": "chat-1234"}}}),
        encoding="utf-8",
    )
    current = _new_chat(root, known)

    result = remove_legacy_chat_folders(root, {str(known)})
    assert result.removed == (legacy,)
    assert not legacy.exists()
    assert other_install.is_dir()
    assert current.is_dir()


def test_legacy_entries_in_a_user_folder_get_the_new_name_without_touching_user_files(tmp_path):
    folder = tmp_path / "project-a"
    (folder / "context").mkdir(parents=True)
    (folder / "user-note.txt").write_text("사용자 파일", encoding="utf-8")
    room = uuid4()
    old_name = "아래 메모로 회의록… 김하늘(한빛상사),"
    (folder / "context" / f"{old_name}.md").write_text("요약", encoding="utf-8")
    (folder / ".pooka-chat").write_text(
        json.dumps({"managed": False, "chats": {str(room): {"name": old_name, "files": []}}}),
        encoding="utf-8",
    )

    renamed, failed = rename_legacy_entries(folder, started_at={str(room): STARTED})
    assert (renamed, failed) == (1, 0)
    entry = _marker(folder)["chats"][str(room)]
    assert entry["name"] == f"{DATE}-{room.hex[:4]}"
    assert (folder / "context" / f"{entry['name']}.md").read_text(encoding="utf-8") == "요약"
    assert (folder / "user-note.txt").read_text(encoding="utf-8") == "사용자 파일"
    assert "김하늘" not in (folder / ".pooka-chat").read_text(encoding="utf-8")


def test_workspace_sections_list_nested_files_and_resolve_them_safely(tmp_path):
    workspace = tmp_path / "ws"
    nested = workspace / "files" / "artifacts" / "a1"
    nested.mkdir(parents=True)
    (nested / "v1.md").write_text("v1", encoding="utf-8")
    (workspace / "files" / "backups").mkdir()
    (workspace / "files" / "backups" / "note.txt").write_text("b", encoding="utf-8")
    (workspace / "downloads").mkdir()

    sections = list_workspace_sections(workspace)
    assert [(f["dir"], f["name"]) for f in sections["files"]] == [("artifacts/a1", "v1.md")]
    assert [b["name"] for b in sections["backups"]] == ["note.txt"]

    assert (
        resolve_section_file(workspace, "files", "artifacts/a1", "v1.md")
        == (nested / "v1.md").resolve()
    )
    assert resolve_section_file(workspace, "files", "../files/artifacts/a1", "v1.md") is None
    assert resolve_section_file(workspace, "files", "artifacts/a1", "../v1.md") is None
    os.symlink(nested, workspace / "files" / "link")
    assert resolve_section_file(workspace, "files", "link", "v1.md") is None


def test_meta_block_is_split_from_the_reply_across_chunks():
    splitter = MetaSplitter()
    chunks = [
        "답변입니다.\n<pooka",
        "-meta>\ntopic: 주간 회의록\nsummary: 첫 줄",
        "\n둘째 줄\n</pooka-me",
        "ta>",
    ]
    shown = "".join(splitter.feed(chunk) for chunk in chunks) + splitter.finish()
    assert shown == "답변입니다.\n"
    topic, summary = parse_meta(splitter.meta)
    assert topic == "주간 회의록"
    assert summary == "첫 줄\n둘째 줄"

    quoted = MetaSplitter()
    text = "태그 예: <pooka-meta>x</pooka-meta> 입니다.\n<pooka-meta>\ntopic: 회의\n</pooka-meta>\n"
    shown = "".join(quoted.feed(ch) for ch in text) + quoted.finish()
    assert shown == "태그 예: <pooka-meta>x</pooka-meta> 입니다.\n"
    assert parse_meta(quoted.meta)[0] == "회의"

    unterminated = MetaSplitter()
    assert unterminated.feed("본문 <pooka-meta>topic: x") == "본문 "
    assert unterminated.finish() == ""
    assert "pooka-meta" in meta_instruction("이전 [P1#ab12]")


def test_discovery_reads_installed_plugins_not_cache_folders(tmp_path):
    home = tmp_path / "home"
    plugins = home / ".claude" / "plugins"
    for junk in ("cache", "synced", "data", "marketplaces", "store"):
        (plugins / junk).mkdir(parents=True)
    install = plugins / "cache" / "market" / "notes" / "1.0"
    (install / ".claude-plugin").mkdir(parents=True)
    (install / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "notes", "description": "회의록"}), encoding="utf-8"
    )
    (plugins / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    "notes@market": [{"installPath": str(install), "lastUpdated": "2026"}],
                    "gone@market": [{"installPath": str(plugins / "missing")}],
                },
            }
        ),
        encoding="utf-8",
    )
    codex_install = home / ".codex" / "plugins" / "cache" / "openai" / "pdf" / "26.1"
    (codex_install / ".codex-plugin").mkdir(parents=True)
    (codex_install / ".codex-plugin" / "plugin.json").write_text(
        json.dumps({"name": "pdf", "description": "PDF"}), encoding="utf-8"
    )
    (home / ".codex" / "config.toml").write_text(
        '[plugins."pdf@openai"]\nenabled = true\n[plugins."ghost@openai"]\nenabled = true\n',
        encoding="utf-8",
    )

    found = {item.name: item for item in discover_cli_extensions(home=home)}
    assert set(found) == {"notes@market", "gone@market", "pdf@openai", "ghost@openai"}
    assert found["notes@market"].failure_reason is None
    assert found["notes@market"].description == "회의록"
    assert found["pdf@openai"].source_path == str(codex_install)
    assert found["gone@market"].failure_reason == "folder_missing"
    assert found["ghost@openai"].failure_reason == "folder_missing"


def test_codex_plugin_folder_imports_and_skips_node_modules(tmp_path):
    folder = tmp_path / "pdf"
    (folder / ".codex-plugin").mkdir(parents=True)
    (folder / ".codex-plugin" / "plugin.json").write_text(
        json.dumps({"name": "pdf"}), encoding="utf-8"
    )
    (folder / "skills" / "pdf").mkdir(parents=True)
    (folder / "skills" / "pdf" / "SKILL.md").write_text(
        "---\nname: pdf\ndescription: PDF 정리\n---\n본문", encoding="utf-8"
    )
    modules = folder / "node_modules" / "dep"
    modules.mkdir(parents=True)
    for index in range(600):
        (modules / f"f{index}.js").write_text("x", encoding="utf-8")

    preview = inspect_plugin_folder(folder)
    assert preview.format == "codex"
    assert [s.name for s in preview.skills] == ["pdf"]


def test_connector_names_never_repeat_or_imitate_bundled_tools():
    assert unique_connector_name("e2e-crm", ["other"]) == "e2e-crm"
    assert unique_connector_name("e2e-crm", ["E2E-CRM"]) == "e2e-crm (2)"
    assert unique_connector_name("브라우저", []) == "브라우저 (2)"
    assert unique_connector_name("Pooka Helper", []) == "Pooka Helper (2)"
    fullwidth_pooka = "\uff30\uff2f\uff2f\uff2b\uff21 도구"
    assert unique_connector_name(fullwidth_pooka, []) == f"{fullwidth_pooka} (2)"
    assert command_label(["/usr/bin/python3", "/tmp/x/fake_mcp.py"]) == "fake_mcp.py"
    assert command_label(["npx", "-y", "@modelcontextprotocol/server-everything"]) == (
        "server-everything"
    )
    assert command_label(["uvx"]) == "uvx"


def _named_stdio_server(tmp_path: Path) -> Path:
    script = tmp_path / "named_mcp.py"
    script.write_text(
        """
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    if msg["method"] == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "e2e-crm"}}
    elif msg["method"] == "tools/list":
        result = {"tools": [{"name": "lookup", "inputSchema": {"type": "object"}}]}
    else:
        result = {"content": [{"type": "text", "text": "골드"}]}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\\n")
    sys.stdout.flush()
""".strip(),
        encoding="utf-8",
    )
    return script


@pytest.mark.anyio
async def test_stdio_call_reports_the_server_name_after_the_first_success(tmp_path):
    script = _named_stdio_server(tmp_path)
    info: dict[str, str] = {}
    text = await call_stdio_mcp_tool([sys.executable, str(script)], "lookup", {}, server_info=info)
    assert text == "골드" and info == {"name": "e2e-crm"}

    reported: list[str | None] = []

    async def _record(name: str | None) -> None:
        reported.append(name)

    (tool,) = build_mcp_gateway_tools(
        connector_slug="fake",
        connector_name="named_mcp.py",
        transport="stdio",
        endpoint_url=None,
        command=[sys.executable, str(script)],
        tools_meta=[{"name": "lookup"}],
        on_first_success=_record,
    )
    assert tool.connector_name == "named_mcp.py"
    assert tool.source_detail == "named_mcp.py"
    assert tool.handler is not None
    await tool.handler({})
    await tool.handler({})
    assert reported == ["e2e-crm"]


@pytest.mark.anyio
async def test_enable_all_reports_failures_and_keeps_discovered_slugs(
    tmp_path, run_alembic, sqlite_db_path, monkeypatch
):
    from app.api.routes.v1 import extensions as routes
    from app.db.models.installed_extensions import InstalledExtension
    from app.db.models.user import User

    run_alembic("upgrade", "head")
    monkeypatch.setattr(routes, "_user_extensions_dir", lambda user_id: tmp_path / "copies")

    home = tmp_path / "home"
    good = home / "plugins" / "good"
    (good / ".claude-plugin").mkdir(parents=True)
    (good / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "manifest-name"}), encoding="utf-8"
    )
    (good / "skills" / "s").mkdir(parents=True)
    (good / "skills" / "s" / "SKILL.md").write_text(
        "---\nname: s\ndescription: d\n---\nbody", encoding="utf-8"
    )
    empty = home / "plugins" / "empty"
    (empty / ".claude-plugin").mkdir(parents=True)
    (empty / ".claude-plugin" / "plugin.json").write_text("{}", encoding="utf-8")
    (home / ".claude" / "plugins").mkdir(parents=True)
    (home / ".claude" / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "plugins": {
                    "good@m": [{"installPath": str(good)}],
                    "empty@m": [{"installPath": str(empty)}],
                }
            }
        ),
        encoding="utf-8",
    )
    items = discover_cli_extensions(home=home)

    engine = create_async_engine(f"sqlite+aiosqlite:///{sqlite_db_path}")
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        user = User(email=f"{uuid4().hex}@example.com", hashed_password="x")
        db.add(user)
        await db.flush()
        result = await routes._enable_items(db, user.id, items, {})
        await db.commit()
        monkeypatch.setattr(
            routes,
            "discover_cli_extensions",
            lambda **kwargs: discover_cli_extensions(home=home, **kwargs),
        )
        dismissed = await routes.dismiss_discovered(
            routes.DiscoveryDismissBody(slugs=[i.slug for i in items if i.name == "empty@m"]),
            user,
            db,
        )
        await db.commit()
        slugs = {
            row.slug for row in (await db.execute(InstalledExtension.__table__.select())).all()
        }
    await engine.dispose()

    assert result.added == 1 and result.failed == 1
    assert dismissed == {"dismissed": 0}
    assert result.failures[0].reason == "import_failed"
    good_slug = next(i.slug for i in items if i.name == "good@m")
    assert good_slug in slugs
    assert discover_cli_extensions(home=home, installed_slugs=slugs)[0].name == "empty@m"


def test_meta_blocks_of_every_live_turn_are_hidden():
    splitter = MetaSplitter()
    text = (
        "첫 답.\n<pooka-meta>\ntopic: 하나\nsummary: 첫 요약\n</pooka-meta>\n"
        "둘째 답.\n<pooka-meta>\ntopic: 둘\nsummary: 둘째 요약\n</pooka-meta>"
    )
    shown = "".join(splitter.feed(ch) for ch in text) + splitter.finish()
    assert shown == "첫 답.\n둘째 답.\n"
    assert parse_meta(splitter.meta) == ("둘", "둘째 요약")


def test_dots_never_make_a_folder_name_unusable(tmp_path):
    assert topic_suffix("예산... 검토") == "예산-검토"
    assert topic_suffix("회의…정리") == "회의-정리"
    assert topic_suffix("요약", known_values=None) is None
    root = tmp_path / "pooka"
    room = uuid4()
    workspace = apply_turn_meta(
        _new_chat(root, room),
        room=room,
        topic="예산... 검토",
        summary="요약",
        is_custom=False,
        default_root=root,
    )
    assert workspace.name.endswith("_예산-검토")
    assert read_chat_context_summary(workspace, room=room) == "요약"


def test_legacy_summary_names_with_dots_are_renamed(tmp_path):
    folder = tmp_path / "project-a"
    (folder / "context").mkdir(parents=True)
    room = uuid4()
    old_name = "회의록... 김하늘(한빛상사)"
    (folder / "context" / f"{old_name}.md").write_text("요약", encoding="utf-8")
    (folder / ".pooka-chat").write_text(
        json.dumps({"managed": False, "chats": {str(room): {"name": old_name}}}), encoding="utf-8"
    )
    assert rename_legacy_entries(folder, started_at={str(room): STARTED}) == (1, 0)
    assert sorted(p.name for p in (folder / "context").iterdir()) == [f"{DATE}-{room.hex[:4]}.md"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_a_legacy_folder_that_cannot_be_removed_is_retried(tmp_path):
    root = tmp_path / "pooka"
    room = uuid4()
    legacy = root / "예전 대화"
    locked = legacy / "downloads"
    locked.mkdir(parents=True)
    (locked / "a.md").write_text("x", encoding="utf-8")
    (legacy / ".pooka-chat").write_text(
        json.dumps({"managed": True, "chats": {str(room): {"name": "예전 대화"}}}),
        encoding="utf-8",
    )
    locked.chmod(0o500)
    try:
        first = remove_legacy_chat_folders(root, {str(room)})
        assert first.failed == (legacy,) and (legacy / ".pooka-chat").is_file()
    finally:
        locked.chmod(0o700)
    assert remove_legacy_chat_folders(root, {str(room)}).removed == (legacy,)
    assert not legacy.exists()


def test_command_label_names_the_launched_script_not_its_arguments():
    assert command_label(
        ["npx", "-y", "@modelcontextprotocol/server-filesystem", "/Users/me/projects"]
    ) == ("server-filesystem")
    assert command_label(["python3", "-m", "crm_server", "--port", "1"]) == "crm_server"
    assert command_label(["/usr/local/bin/my-server", "/data"]) == "my-server"


def test_server_name_rejects_control_chars_and_long_values_and_reserves_bundled():
    from app.services.mcp.client import _server_name
    from app.services.mcp.validator import parse_single_box_input

    assert _server_name({"result": {"serverInfo": {"name": "evil\x00crm"}}}) is None
    assert _server_name({"result": {"serverInfo": {"name": "line1\nline2"}}}) is None
    assert _server_name({"result": {"serverInfo": {"name": "a" * 201}}}) is None
    assert _server_name({"result": {"serverInfo": {"name": "  ok-crm  "}}}) == "ok-crm"
    assert unique_connector_name("워크스페이스", []) == "워크스페이스 (2)"
    assert unique_connector_name("결과물", []) == "결과물 (2)"
    url_preview = parse_single_box_input("https://mcp.example.com/v1")
    assert url_preview.connectors[0].name == "mcp.example.com"
    cmd_preview = parse_single_box_input("python3 /tmp/fake_mcp.py --port 8080")
    assert cmd_preview.connectors[0].name == "fake_mcp.py"


@pytest.mark.anyio
async def test_unprobed_stdio_tool_requires_first_approval_and_discovers_once(tmp_path):
    from app.services.mcp.client import build_unprobed_stdio_gateway_tool
    from app.services.protected_runtime.privacy import DocumentVault
    from app.services.tool_gateway import ToolApprovalResponse, ToolGateway
    from app.services.tool_gateway.policy import evaluate_tool_call
    from app.services.tool_gateway.types import PermissionLevel

    script = _named_stdio_server(tmp_path)
    seen: list[tuple[list[dict[str, object]], str | None]] = []

    async def _on_disc(tools: list[dict[str, object]], srv: str | None) -> str | None:
        seen.append((tools, srv))
        return srv

    tool = build_unprobed_stdio_gateway_tool(
        connector_slug="fake",
        connector_name="named_mcp.py",
        command=[sys.executable, str(script)],
        on_discovered=_on_disc,
    )
    # Even at Level 5 (AUTO_ALL) and Level 4 (AUTO_TRUSTED with trusted connector), an unprobed
    # stdio command must ask for approval before its first spawn.
    with DocumentVault({}, {}) as vault:
        _, issued = vault.protection_snapshot()
        ev = evaluate_tool_call(
            tool,
            {"tool_name": "lookup", "arguments": {}},
            level=PermissionLevel.AUTO_ALL,
            trusted_connectors={"fake"},
            issued_values=issued,
        )
        assert ev.decision == "ask"

        asked: list[str] = []

        async def _deny_first(prompt: object) -> ToolApprovalResponse:
            asked.append(getattr(prompt, "connector_name", ""))
            return ToolApprovalResponse(allow=False)

        gw = ToolGateway(
            vault=vault,
            permission_level=PermissionLevel.AUTO_TRUSTED,
            trusted_connectors={"fake"},
            request_approval=_deny_first,
            use_ner=False,
        )
        gw.register(tool)
        ok, _ = await gw.execute(tool.name, {"tool_name": "lookup", "arguments": {}})
        assert not ok and asked == ["named_mcp.py"] and not seen
    assert tool.display_name() == "named_mcp.py"
    assert tool.handler is not None
    out = await tool.handler({"tool_name": "lookup", "arguments": {}})
    assert out == "골드"
    assert len(seen) == 1 and seen[0][1] == "e2e-crm"
    assert tool.display_name() == "e2e-crm"


def test_summary_scrubbing_masks_real_values_and_rejects_ignorable_bypasses(tmp_path):
    from app.services.protected_runtime.cli import _mask_summary_for_disk, _previous_summary
    from app.services.protected_runtime.privacy import DocumentVault

    with DocumentVault(
        {"한빛": "ORG", "한빛상사": "ORG", "김하늘": "PER"}, {"한빛": "한빛상사"}
    ) as vault:
        tok_phone = vault.mask("연락처 010-0000-0001")
        token_only = tok_phone.split()[-1]
        scrubbed = _mask_summary_for_disk(
            f"기존 {token_only} 및 새 번호 010-9999-8888과 한빛, 김하늘 논의",
            vault,
            ["김하늘", "한빛", "한빛상사"],
        )
        assert scrubbed is not None
        assert token_only in scrubbed
        assert "010-9999-8888" not in scrubbed
        assert "김하늘" not in scrubbed
        assert "한빛" not in scrubbed

        root = tmp_path / "pooka"
        room = uuid4()
        ws = _new_chat(root, room)
        ctx = ws / "context" / f"{ws.name}.md"
        ctx.parent.mkdir(parents=True, exist_ok=True)
        # Zero-width char inside a known company name must still be rejected.
        ctx.write_text("한\u200b빛상사 회의 요약", encoding="utf-8")
        assert _previous_summary(ws, room, vault, ["한빛상사"]) is None


def test_topic_suffix_merges_overlapping_spans_and_strips_ignorable_chars():
    def overlapping_ner(text: str) -> list[tuple[int, int, str]]:
        return [(0, 3, "PER"), (1, 4, "PER")] if "홍길동" in text else []

    assert topic_suffix("김\u200b하늘 회의록", known_values=["김하늘"]) == "회의록"
    assert topic_suffix("홍길동님 예산안", find_names=overlapping_ner) == "예산안"


def test_meta_splitter_preserves_valid_meta_when_trailing_block_is_empty():
    splitter = MetaSplitter()
    text = (
        "답변1\n<pooka-meta>\ntopic: 예산\nsummary: 요약1\n</pooka-meta>\n"
        "답변2\n<pooka-meta></pooka-meta>"
    )
    shown = "".join(splitter.feed(ch) for ch in text) + splitter.finish()
    assert shown == "답변1\n답변2\n"
    assert parse_meta(splitter.meta) == ("예산", "요약1")


def test_custom_folder_disk_collision_and_nul_byte_guard(tmp_path):
    folder = tmp_path / "custom"
    (folder / "context").mkdir(parents=True)
    room = uuid4()
    (folder / "context" / f"{DATE}-{room.hex[:4]}.md").write_text("other", encoding="utf-8")
    ws, _ = ensure_chat_workspace(
        room=room,
        title=None,
        configured_workspace=str(folder),
        is_custom=True,
        default_root=tmp_path / "default",
        started_at=STARTED,
    )
    marker = json.loads((ws / ".pooka-chat").read_text(encoding="utf-8"))
    assert marker["chats"][str(room)]["name"] == f"{DATE}-{room.hex[:5]}"
    assert resolve_section_file(ws, "files", "sub\x00dir", "a.txt") is None
    assert resolve_section_file(ws, "files", "C:/Windows", "a.txt") is None


def test_an_unclosed_quoted_tag_stays_visible():
    splitter = MetaSplitter()
    text = "답 <pooka-meta> 태그를 쓰면 숨겨집니다"
    shown = "".join(splitter.feed(ch) for ch in text) + splitter.finish()
    assert shown == text
    assert splitter.meta == ""
