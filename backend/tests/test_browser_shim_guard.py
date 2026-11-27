"""Availability probe and CI guard of the Playwright browser shim.

제거 가능 테스트 — 필요 시 분리

These run without Node or Chromium. The probe must see the same filtered environment the product
adapter gives its browser child, and CI must not let the browser tests all skip silently.
"""

import subprocess
from pathlib import Path

import pytest

from app.services.monitoring import browser
from evals import browser_shim


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    package = tmp_path / "node_modules/playwright-core/package.json"
    package.parent.mkdir(parents=True)
    package.write_text("{}")
    calls: list[dict] = []

    def run(args, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(args, 0, b"POOKA_SHIM_READY\n", b"")

    real_which = browser_shim.shutil.which
    monkeypatch.setattr(browser_shim, "HERE", tmp_path)
    monkeypatch.setattr(browser_shim.subprocess, "run", run)
    monkeypatch.setattr(
        browser_shim.shutil,
        "which",
        lambda name, *a, **k: "/usr/bin/node" if name == "node" else real_which(name, *a, **k),
    )
    browser_shim.unavailable.cache_clear()
    yield calls
    browser_shim.unavailable.cache_clear()


def test_probe_uses_the_product_child_environment(probe, monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "/custom/browsers")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-reach-the-child")
    assert browser_shim.unavailable() is None
    (call,) = probe
    assert call["env"] == browser.child_environment()
    assert not {"PLAYWRIGHT_BROWSERS_PATH", "OPENAI_API_KEY"} & call["env"].keys()


def test_required_browser_turns_a_skip_into_an_error(monkeypatch):
    monkeypatch.setattr(browser_shim, "unavailable", lambda: "NODE_UNAVAILABLE")
    monkeypatch.delenv("POOKA_REQUIRE_BROWSER", raising=False)
    assert browser_shim.skip_reason() == "NODE_UNAVAILABLE"
    monkeypatch.setenv("POOKA_REQUIRE_BROWSER", "1")
    with pytest.raises(browser_shim.ShimRequired, match="NODE_UNAVAILABLE"):
        browser_shim.skip_reason()
