"""Exercise Chrome handoff through the real scheduler adapter and a local fixture portal."""

import os
import shlex
import signal
import threading
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import psutil
import pytest

from app.core.config import settings
from app.services.monitoring import chrome
from app.services.monitoring.browser import Capture, capture_page, open_chrome_profile


@pytest.mark.anyio
async def test_chrome_profile_preserves_login_and_resumes_only_the_original_tab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed = chrome.executable()
    if not installed or os.name != "posix":
        pytest.skip("Headless smoke test requires an installed Google Chrome and POSIX launcher")
    project = Path(__file__).resolve().parents[2]
    if not (project / "frontend/node_modules/playwright-core/index.js").is_file():
        pytest.skip("Install the frontend dependencies to run the Chrome driver")

    # Limit all process cleanup to this test instance, launched with a disposable profile.
    pid_file = tmp_path / "browser-pids"
    launcher = tmp_path / "chrome"
    launcher.write_text(
        "#!/bin/sh\necho $$ >> "
        + shlex.quote(str(pid_file))
        + "\nexec "
        + shlex.quote(installed)
        + ' --headless=new --use-mock-keychain "$@"\n'
    )
    launcher.chmod(0o700)
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(chrome, "executable", lambda: str(launcher))
    allow_login = threading.Event()
    returned = threading.Event()
    revoked = threading.Event()

    class Portal(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if self.path == "/challenge":
                self.send_header("Content-Security-Policy", "frame-src 'none'")
                html = "<main>Verify<iframe src='https://www.google.com/recaptcha/api2/anchor'></iframe></main>"
            elif self.path == "/finish" and allow_login.is_set():
                self.send_header("Set-Cookie", "portal=ok; Path=/; HttpOnly; Max-Age=600")
                html = "complete"
            elif (
                self.path == "/report"
                and not revoked.is_set()
                and "portal=ok" in self.headers.get("Cookie", "")
            ):
                html = "<main></main><script>document.querySelector('main').textContent=sessionStorage.original?'same tab':'new tab';</script>"
                returned.set()
            elif self.path == "/report":
                html = """<input type=password><script>
                  sessionStorage.original = 'yes';
                  setInterval(async () => {
                    if (await (await fetch('/finish')).text() === 'complete') location.reload();
                  }, 100);
                </script>"""
            else:
                html = "pending"
            self.end_headers()
            self.wfile.write(html.encode())

    portal = ThreadingHTTPServer(("127.0.0.1", 0), Portal)
    threading.Thread(target=portal.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{portal.server_port}/report"
    owner, run = uuid4(), uuid4()
    try:
        assert (await open_chrome_profile(owner)).status == "CHROME_OPEN"
        waiting = await capture_page(run, address, "main", None, chrome_owner=owner)
        assert waiting.status == "WAITING_AUTH" and waiting.space
        assert await capture_page(
            uuid4(), address, "main", waiting.space, chrome_owner=owner
        ) == Capture("CHROME_TAB_CLOSED")
        assert await capture_page(
            run, address, "main", waiting.space, chrome_owner=uuid4()
        ) == Capture("CHROME_TAB_CLOSED")
        allow_login.set()
        assert returned.wait(timeout=5)
        assert await capture_page(
            run, address, "main", waiting.space, chrome_owner=owner
        ) == Capture("COLLECTED", "same tab")
        assert await capture_page(
            run, address, "main", waiting.space, chrome_owner=owner
        ) == Capture("CHROME_TAB_CLOSED")
        assert await capture_page(uuid4(), address, "main", None, chrome_owner=owner) == Capture(
            "COLLECTED", "new tab"
        )
        challenge = address.replace("/report", "/challenge")
        challenge_run = uuid4()
        manual = await capture_page(challenge_run, challenge, "main", None, chrome_owner=owner)
        assert manual.status == "WAITING_CAPTCHA" and manual.space
        assert await capture_page(
            uuid4(), challenge, "main", None, chrome_owner=owner, skip_captcha=True
        ) == Capture("SKIPPED_CAPTCHA")
        # Playwright's host handles SIGTERM by closing Chrome and flushing the profile.
        host = psutil.Process(int(pid_file.read_text().splitlines()[-1])).parent()
        assert host and any(arg.endswith("/chrome-host.mjs") for arg in host.cmdline())
        host.terminate()
        host.wait(timeout=10)
        closed = await capture_page(
            challenge_run, challenge, "main", manual.space, chrome_owner=owner
        )
        assert closed == Capture("CHROME_TAB_CLOSED")
        reopened = await capture_page(uuid4(), address, "main", None, chrome_owner=owner)
        assert reopened == Capture("COLLECTED", "new tab")
        revoked.set()
        allow_login.clear()
        expired = await capture_page(uuid4(), address, "main", None, chrome_owner=owner)
        assert expired.status == "WAITING_AUTH" and expired.space
    finally:
        portal.shutdown()
        portal.server_close()
        if pid_file.exists():
            for pid in pid_file.read_text().splitlines():
                with suppress(ProcessLookupError):
                    os.kill(int(pid), signal.SIGTERM)
