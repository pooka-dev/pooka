"""Connecting the device's Claude Code and Codex accounts through each CLI's own sign-in."""

import asyncio
import os
import stat
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user
from app.core.exceptions import ExternalServiceError, ValidationError
from app.main import app
from app.services.protected_runtime import cli_account
from app.services.protected_runtime.cli_account import CliAccountService, sign_in_url

SIGN_IN = "https://auth.openai.com/oauth/authorize?client_id=app&state=abc"


@pytest.fixture
async def logins():
    yield
    await cli_account.stop_cli_logins()


def fake_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> Path:
    script = tmp_path / "fake-cli"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(cli_account, "resolve_cli", lambda command: str(script))
    return script


async def settled(service: CliAccountService, engine, state: str) -> None:
    async with asyncio.timeout(5):
        while service.status(engine).state != state:
            await asyncio.sleep(0.02)


@pytest.mark.parametrize(
    ("engine", "output", "expected"),
    [
        ("codex", f"Starting server on http://localhost:1455\n\n  {SIGN_IN}\n", SIGN_IN),
        ("codex", f"\x1b[1m{SIGN_IN}\x1b[0m.", SIGN_IN),
        ("codex", "https://auth.openai.com.example.net/oauth", None),
        ("codex", "https://user@auth.openai.com/oauth", None),
        (
            "claude",
            "Visit: https://claude.ai/oauth/authorize?code=true",
            "https://claude.ai/oauth/authorize?code=true",
        ),
        ("claude", SIGN_IN, None),
    ],
)
def test_sign_in_url_keeps_only_the_vendor_sign_in_page(engine, output, expected) -> None:
    assert sign_in_url(engine, output) == expected


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_codex_login_runs_the_official_command_and_reports_the_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "record"
    fake_cli(
        tmp_path,
        monkeypatch,
        f'echo "$@" > {record}\nenv >> {record}\necho "Open {SIGN_IN}"\nsleep 0.3\nexit 0\n',
    )
    monkeypatch.setenv("SECRET_KEY", "app-secret")
    service = CliAccountService()

    started = await service.start_login("codex")
    assert started.state == "waiting"
    async with asyncio.timeout(5):
        while service.status("codex").url is None:
            await asyncio.sleep(0.02)
    assert service.status("codex").url == SIGN_IN
    again = await service.start_login("codex")
    assert again.state == "waiting"

    await settled(service, "codex", "connected")
    lines = record.read_text().splitlines()
    assert lines[0] == "login"
    assert "SECRET_KEY=app-secret" not in lines
    assert service.status("codex").url is None


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_claude_login_uses_the_subscription_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "record"
    fake_cli(tmp_path, monkeypatch, f'echo "$@" > {record}\nexit 0\n')
    service = CliAccountService()
    await service.start_login("claude")
    await settled(service, "claude", "connected")
    assert record.read_text().strip() == "auth login --claudeai"


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_a_failed_sign_in_reports_a_retry_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "exit 1\n")
    service = CliAccountService()
    await service.start_login("claude")
    await settled(service, "claude", "failed")
    assert "다시 연결" in (service.status("claude").detail or "")


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_cancel_stops_a_waiting_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file = tmp_path / "pid"
    fake_cli(tmp_path, monkeypatch, f"echo $$ > {pid_file}\nsleep 30\n")
    service = CliAccountService()
    await service.start_login("codex")
    async with asyncio.timeout(5):
        while not pid_file.exists() or not pid_file.read_text().strip():
            await asyncio.sleep(0.02)
    pid = int(pid_file.read_text())

    cancelled = await service.cancel_login("codex")

    assert cancelled.state == "idle"
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_a_sign_in_left_open_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "sleep 30\n")
    monkeypatch.setattr(cli_account, "LOGIN_TIMEOUT", 0.2)
    service = CliAccountService()
    await service.start_login("codex")
    await settled(service, "codex", "failed")
    assert service.status("codex").detail == "로그인 시간이 지났습니다. 다시 연결하세요."


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_a_missing_cli_cannot_start_a_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_account, "resolve_cli", lambda command: None)
    with pytest.raises(ValidationError):
        await CliAccountService().start_login("claude")


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_logout_runs_the_official_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "record"
    fake_cli(tmp_path, monkeypatch, f'echo "$@" > {record}\nexit 0\n')
    assert (await CliAccountService().logout("claude")).state == "idle"
    assert record.read_text().strip() == "auth logout"

    fake_cli(tmp_path, monkeypatch, "exit 2\n")
    with pytest.raises(ExternalServiceError):
        await CliAccountService().logout("codex")


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_account_routes_accept_only_the_supported_clis(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "sleep 30\n")
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    try:
        started = await client.post("/api/v1/runtime/cli-accounts/codex/login")
        assert started.status_code == 200
        assert started.json()["state"] == "waiting"
        status = await client.get("/api/v1/runtime/cli-accounts/codex/login")
        assert status.json()["state"] == "waiting"
        cancelled = await client.delete("/api/v1/runtime/cli-accounts/codex/login")
        assert cancelled.json()["state"] == "idle"
        unknown = await client.post("/api/v1/runtime/cli-accounts/gemini/login")
        assert unknown.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_a_pasted_code_reaches_only_a_waiting_claude_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "record"
    fake_cli(tmp_path, monkeypatch, f'read code\necho "$code" > {record}\nexit 0\n')
    service = CliAccountService()
    with pytest.raises(ValidationError):
        await service.submit_code("claude", "abc")
    await service.start_login("claude")
    with pytest.raises(ValidationError):
        await service.submit_code("claude", "two words")
    with pytest.raises(ValidationError):
        await service.submit_code("codex", "abc")

    await service.submit_code("claude", "  sign-in-code#state  ")

    await settled(service, "claude", "connected")
    assert record.read_text().strip() == "sign-in-code#state"


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_simultaneous_connect_requests_start_one_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    starts = tmp_path / "starts"
    fake_cli(tmp_path, monkeypatch, f"echo start >> {starts}\nsleep 30\n")
    service = CliAccountService()
    results = await asyncio.gather(*(service.start_login("codex") for _ in range(3)))
    assert [result.state for result in results] == ["waiting"] * 3
    async with asyncio.timeout(5):
        while not starts.exists():
            await asyncio.sleep(0.02)
    await asyncio.sleep(0.3)
    assert starts.read_text().splitlines() == ["start"]


@pytest.mark.anyio
@pytest.mark.usefixtures("logins")
async def test_the_terminal_button_runs_only_the_official_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cli(tmp_path, monkeypatch, "exit 0\n")
    ran: list[list[str]] = []
    monkeypatch.setattr(
        cli_account.subprocess, "run", lambda command, **kwargs: ran.append(command)
    )
    monkeypatch.setattr(cli_account.sys, "platform", "darwin")
    monkeypatch.setattr(cli_account.tempfile, "tempdir", str(tmp_path))

    assert (await CliAccountService().open_terminal("claude")).state == "idle"

    command = ran[-1]
    assert command[:3] == ["/usr/bin/open", "-a", "Terminal"]
    script = Path(command[3])
    body = script.read_text()
    assert f"{tmp_path / 'fake-cli'} auth login --claudeai" in body
    assert script.stat().st_mode & 0o777 == 0o700

    opened: list[tuple[list[str], int]] = []
    monkeypatch.setattr(
        cli_account.subprocess,
        "Popen",
        lambda command, *, creationflags, **kwargs: opened.append((command, creationflags)),
    )
    monkeypatch.setattr(cli_account.sys, "platform", "win32")
    await CliAccountService().open_terminal("codex")
    # Started in a new console directly: `cmd /c start TITLE` would run TITLE as the program.
    assert opened[-1] == (["cmd.exe", "/k", str(tmp_path / "fake-cli"), "login"], 0x10)

    def broken(command, **kwargs):
        raise OSError("no terminal")

    monkeypatch.setattr(cli_account.subprocess, "Popen", broken)
    with pytest.raises(ExternalServiceError):
        await CliAccountService().open_terminal("codex")
