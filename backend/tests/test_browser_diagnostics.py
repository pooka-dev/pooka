"""Browser captures report why they stopped, keep details local and end their helpers."""

import asyncio
import json
import logging
import os
import stat
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import web_reading
from app.services.monitoring import browser
from app.services.monitoring.browser import Capture
from app.services.protected_runtime import doctor
from app.services.web_reading import WebReadingService


def script(tmp_path: Path, body: str) -> tuple[str, str]:
    path = tmp_path / "child.py"
    path.write_text(body)
    return (sys.executable, str(path))


@pytest.mark.anyio
async def test_a_script_reason_is_kept_and_details_stay_in_the_local_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    command = script(
        tmp_path,
        "import sys\n"
        "sys.stdin.read()\n"
        "print('Error: profile list failed at https://mail.example/inbox', file=sys.stderr)\n"
        'print(\'POOKA_RESULT {"status":"BROWSER_ERROR","reason":"no_profile"}\')\n',
    )
    with caplog.at_level(logging.WARNING, logger=browser.__name__):
        result = await browser._child(command, "{}", None, False)

    assert (result.status, result.reason) == ("BROWSER_ERROR", "no_profile")
    assert "script_no_profile" in caplog.text
    assert "profile list failed" in caplog.text
    assert "POOKA_RESULT" not in caplog.text
    log = browser.settings.sqlite_db_path.parent / "logs" / "browser.log"
    assert "script_no_profile" in log.read_text()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("import sys\nsys.stdin.read()\nsys.exit(3)\n", "exit"),
        ("import sys\nsys.stdin.read()\nprint('nothing')\n", "no_result"),
        (
            "import sys\nsys.stdin.read()\n"
            "print('A browser permission prompt for notifications has appeared.')\n",
            "browser_prompt",
        ),
        (
            "import sys\nsys.stdin.read()\n"
            'print(\'POOKA_RESULT {"status":"BROWSER_ERROR","reason":"Bad Reason!"}\')\n',
            "unexpected_status",
        ),
    ],
)
async def test_failures_carry_a_fixed_reason_code(tmp_path: Path, body: str, reason: str) -> None:
    result = await browser._child(script(tmp_path, body), "{}", None, False)
    assert (result.status, result.reason) == ("BROWSER_ERROR", reason)


@pytest.mark.anyio
@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")
async def test_a_timed_out_capture_ends_its_helper_processes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper_pid = tmp_path / "helper.pid"
    command = script(
        tmp_path,
        "import subprocess, sys, time\n"
        "sys.stdin.read()\n"
        "helper = subprocess.Popen(['sleep', '30'])\n"
        f"open({str(helper_pid)!r}, 'w').write(str(helper.pid))\n"
        "time.sleep(30)\n",
    )
    monkeypatch.setattr(browser, "CAPTURE_TIMEOUT", 1)

    result = await browser._child(command, "{}", None, False)

    assert (result.status, result.reason) == ("BROWSER_ERROR", "timeout")
    pid = int(helper_pid.read_text())
    async with asyncio.timeout(5):
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            await asyncio.sleep(0.05)


@pytest.mark.anyio
async def test_the_browser_script_receives_a_deadline_before_the_host_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict = {}

    async def child(command, body, response_scope, skip_captcha):
        seen.update(json.loads(body.split("\n", 1)[0].removeprefix("const input = ").rstrip(";")))
        return Capture("COLLECTED", "text")

    monkeypatch.setattr(browser.shutil, "which", lambda name: "/usr/local/bin/ego-browser")
    monkeypatch.setattr(browser, "_child", child)
    started = asyncio.get_running_loop().time()
    await browser.capture_page(uuid4(), "https://example.com/", "body", None, chat=True)

    remaining = seen["deadline"] / 1000 - time.time()
    assert 0 < remaining < browser.CAPTURE_TIMEOUT
    assert asyncio.get_running_loop().time() - started < 5


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("capture_reason", "shown"),
    [
        ("timeout", "timeout"),
        ("chrome_start", "browser_start"),
        ("browser_prompt", "browser_prompt"),
        ("exit", None),
    ],
)
async def test_a_chat_read_shows_only_known_reasons(
    monkeypatch: pytest.MonkeyPatch, capture_reason: str, shown: str | None
) -> None:
    monkeypatch.setattr(web_reading, "resolves_publicly", AsyncMock(return_value=True))
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))
    monkeypatch.setattr(
        web_reading,
        "capture_page",
        AsyncMock(return_value=Capture("BROWSER_ERROR", reason=capture_reason)),
    )
    result = await WebReadingService(AsyncMock()).read(uuid4(), uuid4(), "https://example.com/")
    assert (result.status, result.reason) == ("BROWSER_ERROR", shown)


def fake_ego(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    binary = tmp_path / "ego-browser"
    binary.write_text("#!/bin/sh\n" + body)
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")


@pytest.mark.anyio
@pytest.mark.skipif(os.name != "posix", reason="shell script stand-in")
async def test_doctor_runs_ego_browser_instead_of_trusting_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_ego(tmp_path, monkeypatch, 'echo "ego-browser 0.6.4.23"\necho "  chromium 158"\n')
    ready = await doctor._cli("ego-lite")
    assert (ready.available, ready.version) == (True, "0.6.4.23")

    fake_ego(tmp_path, monkeypatch, "echo 'dyld: Library not loaded' >&2\nexit 1\n")
    broken = await doctor._cli("ego-lite")
    assert broken.installed and not broken.available
    assert "다시 설치" in broken.detail
