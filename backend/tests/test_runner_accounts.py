"""Added Claude Code and Codex accounts: storage, active selection and sign-in folders."""

import asyncio
import json
import stat
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationError
from app.main import app
from app.services.protected_runtime import cli_account, doctor, runner_accounts
from app.services.protected_runtime.cli_account import CliAccountService
from pipeline.runtime import cli as pipeline_cli
from pipeline.runtime import cli_environment, set_account_home


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", tmp_path / "data" / "pooka.sqlite3")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    yield
    for engine in runner_accounts.ACCOUNT_ENGINES:
        set_account_home(engine, None)


@pytest.fixture
async def logins():
    yield
    await cli_account.stop_cli_logins()


def fake_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, name: str = "fake-cli"
) -> Path:
    # A new name per behaviour: a running script must not see its file rewritten.
    script = tmp_path / name
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(cli_account, "resolve_cli", lambda command: str(script))
    return script


def test_active_account_reaches_only_new_processes_of_that_cli() -> None:
    added = runner_accounts.add("claude", "Work")
    folder = runner_accounts.home(added)
    assert folder.is_dir() and oct(folder.stat().st_mode & 0o777) == "0o700"
    assert "CLAUDE_CONFIG_DIR" not in cli_environment("claude")

    runner_accounts.activate("claude", added.id)
    assert cli_environment("claude")["CLAUDE_CONFIG_DIR"] == str(folder)
    # Codex, the doctor's untargeted probes and the system sign-in stay on the default.
    assert "CODEX_HOME" not in cli_environment("codex")
    assert "CLAUDE_CONFIG_DIR" not in cli_environment()

    # A restart reads the saved choice.
    set_account_home("claude", None)
    runner_accounts.apply_active()
    assert cli_environment("claude")["CLAUDE_CONFIG_DIR"] == str(folder)

    runner_accounts.activate("claude", None)
    assert "CLAUDE_CONFIG_DIR" not in cli_environment("claude")


def test_removing_the_active_account_returns_to_the_system_default() -> None:
    first = runner_accounts.add("codex")
    second = runner_accounts.add("codex")
    assert (first.label, second.label) == ("계정 1", "계정 2")
    runner_accounts.activate("codex", second.id)
    runner_accounts.remove("codex", second.id)
    assert not runner_accounts.home(second).exists()
    listed, active = runner_accounts.accounts("codex")
    assert [a.id for a in listed] == [first.id] and active is None
    assert "CODEX_HOME" not in cli_environment("codex")
    with pytest.raises(NotFoundError):
        runner_accounts.activate("codex", second.id)


def test_damaged_state_or_missing_folder_falls_back_to_the_system_default() -> None:
    added = runner_accounts.add("claude")
    runner_accounts.activate("claude", added.id)
    runner_accounts.home(added).rmdir()
    runner_accounts.apply_active()
    assert "CLAUDE_CONFIG_DIR" not in cli_environment("claude")

    (runner_accounts.root() / "accounts.json").write_text("{broken")
    assert runner_accounts.accounts("claude") == ([], None)
    runner_accounts.apply_active()
    assert "CLAUDE_CONFIG_DIR" not in cli_environment("claude")


def test_limits_and_unsupported_runners() -> None:
    for _ in range(runner_accounts.MAX_ACCOUNTS):
        runner_accounts.add("codex")
    with pytest.raises(ValidationError):
        runner_accounts.add("codex")
    with pytest.raises(ValidationError):
        runner_accounts.add("agy")
    assert runner_accounts.add("claude", "  " + "x" * 80).label == "x" * 60


def test_room_cleanup_covers_every_claude_account_folder() -> None:
    added = runner_accounts.add("claude")
    homes = runner_accounts.homes("claude")
    assert homes[0] == Path.home() / ".claude" and homes[1] == runner_accounts.home(added)


@pytest.mark.anyio
async def test_cli_processes_launch_with_the_active_account(tmp_path: Path) -> None:
    record = tmp_path / "env"
    script = tmp_path / "cli"
    script.write_text(f"#!/bin/sh\nenv > {record}\n")
    script.chmod(0o755)
    added = runner_accounts.add("codex")
    runner_accounts.activate("codex", added.id)
    async with pipeline_cli.open_cli_process(
        str(script), [], str(tmp_path), engine="codex"
    ) as proc:
        await proc.wait()
    assert f"CODEX_HOME={runner_accounts.home(added)}" in record.read_text().splitlines()


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_sign_in_and_sign_out_target_the_chosen_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "record"
    fake_cli(tmp_path, monkeypatch, f'echo "$@" > {record}\nenv >> {record}\nexit 0\n')
    added = runner_accounts.add("codex", "Personal")
    service = CliAccountService()

    started = await service.start_login("codex", added.id)
    assert started.account == added.id
    async with asyncio.timeout(5):
        while service.status("codex").state != "connected":
            await asyncio.sleep(0.02)
    assert f"CODEX_HOME={runner_accounts.home(added)}" in record.read_text().splitlines()

    # The system default sign-in ignores the active added account.
    runner_accounts.activate("codex", added.id)
    await service.start_login("codex")
    async with asyncio.timeout(5):
        while (
            service.status("codex").account is not None
            or service.status("codex").state != "connected"
        ):
            await asyncio.sleep(0.02)
    assert not any(line.startswith("CODEX_HOME=") for line in record.read_text().splitlines())

    await service.logout("codex", added.id)
    lines = record.read_text().splitlines()
    assert lines[0] == "logout" and f"CODEX_HOME={runner_accounts.home(added)}" in lines


@pytest.mark.anyio
async def test_codex_identity_reads_only_the_added_folder(tmp_path: Path) -> None:
    added = runner_accounts.add("codex")
    assert await doctor.account_identity("codex", runner_accounts.home(added)) is None
    (runner_accounts.home(added) / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt"}))
    identity = await doctor.account_identity("codex", runner_accounts.home(added))
    assert identity == doctor.RuntimeAccount(method="chatgpt")


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_account_routes(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "sleep 30\n")

    async def identity(engine, folder):
        return (
            doctor.RuntimeAccount(email="fixture@example.com", method="chatgpt")
            if (folder / "signed").exists()
            else None
        )

    from app.api.routes.v1 import runtime as routes

    monkeypatch.setattr(routes, "account_identity", identity)
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    try:
        added = await client.post("/api/v1/runtime/runner-accounts/codex", json={"label": "Work"})
        assert added.status_code == 200, added.text
        body = added.json()
        assert (
            body["login"]["state"] == "waiting"
            and body["login"]["account"] == body["account"]["id"]
        )
        assert body["account"] | {"created_at": None} == {
            "id": body["account"]["id"],
            "label": "Work",
            "created_at": None,
            "active": False,
            "signed_in": False,
            "in_use": False,
            "account": None,
        }
        account = body["account"]["id"]
        (runner_accounts.root() / "codex" / account / "signed").touch()

        chosen = await client.put(
            "/api/v1/runtime/runner-accounts/codex/active", json={"account": account}
        )
        assert chosen.json()["active"] == account
        assert chosen.json()["accounts"][0]["account"]["email"] == "fixture@example.com"
        assert cli_environment("codex")["CODEX_HOME"].endswith(account)

        bad = await client.put(
            "/api/v1/runtime/runner-accounts/codex/active", json={"account": "../x"}
        )
        assert bad.status_code == 422
        assert (await client.get("/api/v1/runtime/runner-accounts/agy")).status_code == 422

        removed = await client.delete(f"/api/v1/runtime/runner-accounts/codex/{account}")
        assert removed.json() == {"engine": "codex", "active": None, "accounts": []}
        assert "CODEX_HOME" not in cli_environment("codex")
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_folders_are_private_and_vanished_folders_fall_back() -> None:
    added = runner_accounts.add("codex")
    for folder in (runner_accounts.root(), runner_accounts.root() / "codex"):
        assert oct(folder.stat().st_mode & 0o777) == "0o700"
    runner_accounts.activate("codex", added.id)
    runner_accounts.home(added).rmdir()
    assert "CODEX_HOME" not in cli_environment("codex")


def test_one_bad_entry_never_costs_the_valid_ones() -> None:
    kept = runner_accounts.add("codex")
    state = runner_accounts.root() / "accounts.json"
    data = json.loads(state.read_text())
    data["accounts"].append({"id": "..", "engine": "codex", "label": "x", "created_at": ""})
    state.write_text(json.dumps(data))
    assert [a.id for a in runner_accounts.accounts("codex")[0]] == [kept.id]
    runner_accounts.add("claude")
    saved = json.loads(state.read_text())
    assert kept.id in [a["id"] for a in saved["accounts"]]
    assert {"id": "..", "engine": "codex", "label": "x", "created_at": ""} in saved["unreadable"]
    bad = runner_accounts.RunnerAccount.model_construct(
        id="..", engine="codex", label="x", created_at=""
    )
    with pytest.raises(ValidationError):
        runner_accounts.home(bad)

    state.write_text("{broken")
    assert runner_accounts.accounts("codex") == ([], None)
    assert list(runner_accounts.root().glob("accounts.unreadable-*.json"))


def test_a_symlinked_account_folder_is_ignored_at_startup(tmp_path: Path) -> None:
    added = runner_accounts.add("claude")
    runner_accounts.activate("claude", added.id)
    folder = runner_accounts.home(added)
    folder.rmdir()
    folder.symlink_to(tmp_path)
    runner_accounts.apply_active()
    assert "CLAUDE_CONFIG_DIR" not in cli_environment("claude")
    assert runner_accounts.accounts("claude") == ([], None)


@pytest.mark.anyio
async def test_an_account_in_use_cannot_be_removed(tmp_path: Path) -> None:
    script = tmp_path / "cli"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    added = runner_accounts.add("codex")
    runner_accounts.activate("codex", added.id)
    async with pipeline_cli.open_cli_process(str(script), [], str(tmp_path), engine="codex"):
        runner_accounts.activate("codex", None)  # switching away does not free the running folder
        assert runner_accounts.in_use(added)
        with pytest.raises(ValidationError):
            runner_accounts.remove("codex", added.id)
    assert not runner_accounts.in_use(added)
    runner_accounts.remove("codex", added.id)
    assert not runner_accounts.home(added).exists()


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_one_account_never_ends_another_accounts_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "sleep 30\n")
    first = runner_accounts.add("codex")
    second = runner_accounts.add("codex")
    service = CliAccountService()
    await service.start_login("codex", second.id)
    with pytest.raises(ValidationError):
        await service.start_login("codex", first.id)
    with pytest.raises(ValidationError):
        await service.start_login("codex")
    with pytest.raises(ValidationError):
        await service.open_install_terminal("codex")
    fake_cli(tmp_path, monkeypatch, "exit 0\n", name="fake-logout")
    await service.logout("codex", first.id)
    status = service.status("codex")
    assert (status.state, status.account) == ("waiting", second.id)


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_removal_and_failed_add_without_the_cli(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_account, "resolve_cli", lambda command: None)
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    try:
        added = runner_accounts.add("codex")
        removed = await client.delete(f"/api/v1/runtime/runner-accounts/codex/{added.id}")
        assert removed.status_code == 200 and removed.json()["accounts"] == []
        assert not runner_accounts.home(added).exists()

        failed = await client.post("/api/v1/runtime/runner-accounts/codex", json={})
        assert failed.status_code == 422
        assert runner_accounts.accounts("codex") == ([], None)
        assert list((runner_accounts.root() / "codex").iterdir()) == []

        traversal = await client.delete("/api/v1/runtime/runner-accounts/codex/..%2F..%2Fx")
        assert traversal.status_code in (404, 422)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.anyio
async def test_live_runs_count_and_removal_blocks_new_runs(tmp_path: Path) -> None:
    script = tmp_path / "cli"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    added = runner_accounts.add("claude")
    runner_accounts.activate("claude", added.id)
    folder = str(runner_accounts.home(added))
    env = {**cli_environment("claude"), "ENABLE_TOOL_SEARCH": "false"}
    async with pipeline_cli.open_cli_process(
        str(script), [], str(tmp_path), engine="claude", isolated_env=env
    ):
        assert pipeline_cli.folder_in_use(folder)
    assert not pipeline_cli.folder_in_use(folder)

    pipeline_cli.block_folder(folder)
    try:
        with pytest.raises(pipeline_cli.LocalCliError):
            async with pipeline_cli.open_cli_process(
                str(script), [], str(tmp_path), engine="claude"
            ):
                pass
    finally:
        pipeline_cli.unblock_folder(folder)
    assert not pipeline_cli.folder_in_use(folder)


@pytest.mark.anyio
async def test_cleanup_failure_still_releases_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "cli"
    script.write_text("#!/bin/sh\nsleep 5\n")
    script.chmod(0o755)
    added = runner_accounts.add("codex")
    runner_accounts.activate("codex", added.id)

    async def broken(proc):
        raise PermissionError

    monkeypatch.setattr(pipeline_cli, "_stop", broken)
    with pytest.raises(PermissionError):
        async with pipeline_cli.open_cli_process(
            str(script), [], str(tmp_path), engine="codex"
        ) as proc:
            stray = proc
    stray.kill()
    await stray.wait()
    assert not pipeline_cli.folder_in_use(str(runner_accounts.home(added)))


def test_state_with_wrong_shapes_is_set_aside() -> None:
    runner_accounts.root().mkdir(parents=True)
    state = runner_accounts.root() / "accounts.json"
    for body in ('{"accounts": 5}', '{"unreadable": 3}', '{"accounts": "ab"}'):
        state.write_text(body)
        assert runner_accounts.accounts("codex") == ([], None)
        runner_accounts.apply_active()
    assert len(list(runner_accounts.root().glob("accounts.unreadable-*.json"))) == 3
