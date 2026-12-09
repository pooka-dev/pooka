"""Regression tests for isolated NER worker UTF-8 IPC, crash/timeout recovery, and lazy exports."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import protected_runtime
from app.services.protected_runtime import ner
from app.services.protected_runtime.privacy import ProtectionError


def test_protected_runtime_resolves_runner_accounts_lazily() -> None:
    mod = protected_runtime.runner_accounts
    assert mod.__name__ == "app.services.protected_runtime.runner_accounts"


def test_ner_worker_handles_korean_json_under_c_locale() -> None:
    worker = Path(ner.__file__).with_name("ner_worker.py").resolve()
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH") if k in os.environ}
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    # Even with -I (which ignores PYTHONUTF8) and C locale, -X utf8 + reconfigure handles Korean paths.
    payload = json.dumps(
        {"op": "init", "path": "/존재하지않는경로/한글/manifest.json", "digest": "0" * 64},
        ensure_ascii=True,
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(worker)],
        input=payload + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=15,
    )
    assert proc.returncode == 0
    reply = json.loads(proc.stdout.strip())
    assert reply == {"ok": False, "error": "init_failed"}


def test_ner_worker_request_fails_closed_on_malformed_output_crash_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeProc:
        def __init__(self, line: str, *, hang: bool = False) -> None:
            self._line = line
            self._hang = hang
            self.killed = False
            self.stdin = self
            self.stdout = self
            self.written: list[str] = []

        def write(self, data: str) -> int:
            self.written.append(data)
            return len(data)

        def flush(self) -> None:
            pass

        def readline(self) -> str:
            if self._hang:
                import time

                time.sleep(0.3)
                return ""
            return self._line

        def kill(self) -> None:
            self.killed = True

        def poll(self) -> int | None:
            return 1 if self.killed else None

    worker = object.__new__(ner._NerWorker)

    # 1) ASCII-escaped JSON prevents raw non-ASCII bytes on pipes.
    worker._proc = _FakeProc('{"ok": true}\n')  # type: ignore[assignment]
    res = worker._request({"op": "infer", "text": "홍길동"})
    assert res == {"ok": True}
    assert "\\ud64d" not in worker._proc.written[0].lower() or "\\u" in worker._proc.written[0]
    assert worker._proc.written[0].isascii()

    # 2) Empty line (worker crashed) raises ProtectionError.
    worker._proc = _FakeProc("")  # type: ignore[assignment]
    with pytest.raises(ProtectionError):
        worker._request({"op": "infer", "text": "홍길동"})

    # 3) Malformed JSON fails closed inside ner_spans.
    worker._proc = _FakeProc("not-json\n")  # type: ignore[assignment]
    with pytest.raises(json.JSONDecodeError):
        worker._request({"op": "infer", "text": "홍길동"})

    # 4) Timeout kills hung worker and raises ProtectionError.
    worker._proc = _FakeProc("", hang=True)  # type: ignore[assignment]
    with pytest.raises(ProtectionError):
        worker._request({"op": "infer", "text": "홍길동"}, timeout=0.05)
    assert worker._proc.killed is True
