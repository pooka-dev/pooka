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


def test_worker_cold_detects_dead_worker_and_lone_surrogate_preserves_live_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _StubWorker(ner._NerWorker):
        def __init__(self, alive: bool = True) -> None:
            self._alive = alive
            self.closed = False

        @property
        def alive(self) -> bool:
            return self._alive

        def close(self) -> None:
            self.closed = True

    manifest = tmp_path / "manifest.json"
    digest = "a" * 64
    monkeypatch.setattr(ner, "active_profile", lambda: (manifest, digest))
    monkeypatch.setattr(ner, "_load", ner._DEFAULT_LOAD)

    alive_worker = _StubWorker(alive=True)
    monkeypatch.setattr(ner, "_STATE", ((manifest, digest), alive_worker))
    assert ner.worker_cold() is False

    # Dead worker reports cold so callers get full cold-spawn timeout budget.
    alive_worker._alive = False
    assert ner.worker_cold() is True

    # Profile switch also reports cold.
    alive_worker._alive = True
    monkeypatch.setattr(ner, "_STATE", ((tmp_path / "other.json", digest), alive_worker))
    assert ner.worker_cold() is True

    # Lone surrogate fails closed BEFORE IPC and does not destroy a healthy worker.
    monkeypatch.setattr(ner, "_STATE", ((manifest, digest), alive_worker))
    with pytest.raises(ProtectionError):
        ner.ner_spans("잘못된\ud800입력")
    assert alive_worker.closed is False


def test_ner_worker_offline_hook_blocks_broad_socket_and_exec_events() -> None:
    from app.services.protected_runtime import ner_worker

    for event in (
        "socket.gethostbyname",
        "socket.sendmsg",
        "os.system",
        "os.posix_spawn",
        "os.fork",
        "subprocess.Popen",
        "webbrowser.open",
    ):
        with pytest.raises(PermissionError):
            ner_worker._offline(event, ())


def test_sidecar_head_migration_revision_handles_multiline_tuples_and_fails_closed(
    tmp_path: Path,
) -> None:
    import ast

    sidecar_path = Path(__file__).resolve().parents[2] / "desktop" / "sidecar.py"
    source = sidecar_path.read_text(encoding="utf-8")
    # Load only _head_migration_revision via AST exec to avoid starting uvicorn/importing app.

    tree = ast.parse(source, filename=str(sidecar_path))
    fn_node = next(
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "_head_migration_revision"
    )
    ns: dict[str, object] = {"Path": Path}
    exec(compile(ast.Module(body=[fn_node], type_ignores=[]), str(sidecar_path), "exec"), ns)
    head_fn = ns["_head_migration_revision"]
    assert callable(head_fn)

    # Real alembic versions directory resolves cleanly to the single head.
    real_versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    assert head_fn(real_versions) == "0063_extensions_catalog"

    # Multiline tuple merge revision is parsed accurately.
    (tmp_path / "0001.py").write_text('revision = "r1"\ndown_revision = None\n', encoding="utf-8")
    (tmp_path / "0002.py").write_text('revision = "r2"\ndown_revision = "r1"\n', encoding="utf-8")
    (tmp_path / "0003.py").write_text('revision = "r3"\ndown_revision = "r1"\n', encoding="utf-8")
    (tmp_path / "0004.py").write_text(
        'revision: str = "r4"\ndown_revision = (\n    "r2",\n    "r3",\n)\n',
        encoding="utf-8",
    )
    assert head_fn(tmp_path) == "r4"

    # Unparseable migration file returns None (forcing Alembic upgrade) instead of skipping.
    (tmp_path / "0005.py").write_text("revision = dynamic_call()\n", encoding="utf-8")
    assert head_fn(tmp_path) is None


def test_worker_cold_never_blocks_when_lock_is_contended(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import threading
    import time

    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ner, "active_profile", lambda: (manifest, "digest-1"))
    monkeypatch.setattr(ner, "_load", ner._DEFAULT_LOAD)

    acquired = threading.Event()
    release = threading.Event()

    def hold_lock() -> None:
        with ner._LOCK:
            acquired.set()
            release.wait(timeout=2.0)

    holder = threading.Thread(target=hold_lock, daemon=True)
    holder.start()
    assert acquired.wait(timeout=1.0)
    try:
        t0 = time.perf_counter()
        assert ner.worker_cold() is True
        assert time.perf_counter() - t0 < 0.1
    finally:
        release.set()
        holder.join(timeout=1.0)
