"""Run the product ego-browser adapter against a Playwright-Chromium stand-in.

제거 가능 테스트 — 필요 시 분리

``ego-browser.mjs`` in this directory emulates only the ``ego-browser nodejs`` calls that
``app/services/monitoring/read-page.mjs`` makes. It is not ego-lite: real login resume in the same
Space and the user's browser sessions are verified separately on a machine with ego-lite. The
product adapter (``browser.capture_page``) still starts a child process, writes the script to its
stdin, and parses ``POOKA_RESULT`` from its stdout; only the executable it finds is replaced.

Setup (once per checkout): ``npm ci`` here, then ``npx playwright-core install --only-shell
chromium`` (add ``--with-deps`` on Linux CI). Without Node, playwright-core or Chromium,
:func:`skip_reason` returns a stable reason code and callers skip. With
``POOKA_REQUIRE_BROWSER=1`` (set in CI) a missing shim is an error instead, so the browser
tests cannot all skip silently.
"""

import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Any
from unittest.mock import patch

from app.services.monitoring import browser as monitor_browser

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "ego-browser.mjs"
SERVED_ORIGIN = "https://vendor.example/"


@cache
def unavailable() -> str | None:
    """Return why the shim cannot run here, or ``None`` when Chromium launched once."""
    if os.name != "posix":
        return "BROWSER_SHIM_POSIX_ONLY"
    node = shutil.which("node")
    if node is None:
        return "NODE_UNAVAILABLE"
    if not (HERE / "node_modules/playwright-core/package.json").is_file():
        return "PLAYWRIGHT_UNAVAILABLE"
    try:
        # The same filtered environment the product adapter gives its browser child, so a
        # browser found only through an unpassed variable makes the probe fail, not the tests.
        probe = subprocess.run(
            [node, str(SCRIPT), "--probe"],
            capture_output=True,
            timeout=60,
            check=False,
            env=monitor_browser.child_environment(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return "CHROMIUM_UNAVAILABLE"
    if probe.returncode != 0 or b"POOKA_SHIM_READY" not in probe.stdout:
        return "CHROMIUM_UNAVAILABLE"
    return None


class ShimRequired(RuntimeError):
    """``POOKA_REQUIRE_BROWSER=1`` is set but the shim cannot run."""


def skip_reason() -> str | None:
    """Like :func:`unavailable`, but raise when the environment requires the browser tests."""
    reason = unavailable()
    if reason is not None and os.environ.get("POOKA_REQUIRE_BROWSER") == "1":
        raise ShimRequired(f"browser shim required but unavailable: {reason}")
    return reason


def fixture(incoming: dict[str, Any], read: Callable[[dict[str, str]], bytes]) -> dict[str, Any]:
    """Translate a v1 capture input into the shim fixture. Only vendor.example is served."""
    url, page_url = incoming["url"], incoming["page_url"]
    for address in (url, page_url):
        if not address.startswith(SERVED_ORIGIN):
            raise ValueError("the shim serves only the synthetic vendor origin")
    html = read(incoming["html"]).decode()
    if url != page_url:
        # The visit ends on another address of the same origin. Chromium would follow a fulfilled
        # redirect outside routing, so the served document moves its own address instead.
        html = f"<script>history.replaceState(null, '', {json.dumps(page_url)})</script>{html}"
    documents: dict[str, dict[str, str]] = {url: {"html": html}}
    bodies = {
        key: read(value).decode() for key, value in incoming.get("response_bodies", {}).items()
    }
    return {
        "space_id": incoming.get("space_id"),
        "documents": documents,
        "ax_static_text": incoming.get("ax_static_text"),
        "network_events": incoming.get("network_events"),
        "response_bodies": bodies,
    }


def sources(shim_fixture: dict[str, Any]) -> str:
    """Every text the page could expose: served HTML, injected AX names and response bodies."""
    parts = [doc.get("html", "") for doc in shim_fixture["documents"].values()]
    parts += shim_fixture.get("ax_static_text") or []
    parts += list(shim_fixture["response_bodies"].values())
    return "\n".join(parts)


@contextmanager
def ego_browser(shim_fixture: dict[str, Any], directory: Path) -> Generator[Path]:
    """Make ``browser.capture_page`` find the shim as ``ego-browser`` for the duration."""
    reason = unavailable()
    if reason is not None:
        raise RuntimeError(reason)
    node = shutil.which("node")
    assert node is not None
    data = directory / "shim-fixture.json"
    data.write_text(json.dumps(shim_fixture, ensure_ascii=False), encoding="utf-8")
    executable = directory / "ego-browser"
    command = " ".join(shlex.quote(part) for part in (node, str(SCRIPT), str(data)))
    executable.write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
    executable.chmod(0o700)
    real_which = shutil.which

    def which(name: str, *args: Any, **kwargs: Any) -> str | None:
        return str(executable) if name == "ego-browser" else real_which(name, *args, **kwargs)

    with patch.object(monitor_browser.shutil, "which", which):
        yield executable
