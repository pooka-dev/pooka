"""CPU token classifier with pinned, local artifacts and isolated idle-unloading worker."""

import atexit
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from bisect import bisect_left
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.core.config import settings
from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256, default_bundle
from app.services.protected_runtime.privacy import ProtectionError
from pipeline.privacy.normalization import strip_ignorable_with_offsets

_LOCK = threading.Lock()
_STATE: tuple[tuple[Path, str], Any] | None = None
_ACTIVE_WORKER: "_NerWorker | None" = None
_TIMER: threading.Timer | None = None
_GENERATION = 0
_MAX_REUSED_WINDOWS = 64
_INIT_TIMEOUT_SECONDS = 60.0
_INFER_TIMEOUT_SECONDS = 30.0
_WindowInputs = tuple[tuple[int, ...], ...]


def _close_state(state: tuple[tuple[Path, str], Any] | None) -> None:
    if state is None:
        return
    handle = state[1]
    if isinstance(handle, _NerWorker):
        handle.close()


def _expire(generation: int) -> None:
    global _STATE, _ACTIVE_WORKER
    stale = None
    with _LOCK:
        if generation == _GENERATION:
            stale = _STATE
            _STATE = None
            _ACTIVE_WORKER = None
    _close_state(stale)


def _shutdown_all() -> None:
    global _STATE, _TIMER, _ACTIVE_WORKER
    stale = None
    acquired = _LOCK.acquire(timeout=0.5)
    try:
        if acquired:
            if _TIMER:
                _TIMER.cancel()
                _TIMER = None
            stale = _STATE
            _STATE = None
            _ACTIVE_WORKER = None
        else:
            worker = _ACTIVE_WORKER
            if worker is not None:
                with suppress(OSError):
                    worker._proc.kill()
            return
    finally:
        if acquired:
            _LOCK.release()
    _close_state(stale)


atexit.register(_shutdown_all)


def _bytes(path: Path, digest: str, limit: int) -> bytes:
    if not re.fullmatch("[a-fA-F0-9]{64}", digest) or path.stat().st_size > limit:
        raise ProtectionError()
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest.lower():
        raise ProtectionError(message="NER 파일 무결성 검사에 실패했습니다.")
    return data


def _load(path: Path, digest: str) -> tuple[Any, Any, list[str]]:
    # Kept for direct telemetry/integrity unit tests; runtime inference uses _NerWorker.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    from onnxruntime import InferenceSession, SessionOptions, disable_telemetry_events
    from tokenizers import Tokenizer

    disable_telemetry_events()
    manifest = json.loads(_bytes(path, digest, 64_000))
    # Fixed filenames and in-memory model bytes avoid unverified external graph data.
    model = _bytes(path.parent / "model.onnx", manifest["model_sha256"], 128 * 1024**2)
    tokenizer_bytes = _bytes(
        path.parent / "tokenizer.json", manifest["tokenizer_sha256"], 16 * 1024**2
    )
    labels = manifest["labels"]
    if (
        not isinstance(labels, list)
        or "O" not in labels
        or any(not re.fullmatch(r"O|[BI]-[A-Z]{1,12}", label) for label in labels)
    ):
        raise ProtectionError()
    options = SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = InferenceSession(model, options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_buffer(tokenizer_bytes)
    tokenizer.enable_truncation(max_length=256, stride=32)
    tokenizer.no_padding()
    return session, tokenizer, labels


_DEFAULT_LOAD = _load


class _NerWorker:
    """Long-lived isolated NER child that exits on idle so the OS reclaims ML pages."""

    def __init__(self, path: Path, digest: str) -> None:
        worker = Path(__file__).with_name("ner_worker.py").resolve()
        self._tmp = TemporaryDirectory(prefix="pooka-ner-")
        env = {
            k: os.environ[k]
            for k in ("SYSTEMROOT", "WINDIR", "PATH", "LANG", "VIRTUAL_ENV")
            if k in os.environ
        }
        env.update(
            HOME=self._tmp.name,
            TMPDIR=self._tmp.name,
            TEMP=self._tmp.name,
            TMP=self._tmp.name,
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            ORT_DISABLE_TELEMETRY="1",
        )
        popen_kwargs: dict[str, Any] = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="strict",
            cwd=self._tmp.name,
            env=env,
            **popen_kwargs,
        )
        try:
            reply = self._request(
                {"op": "init", "path": str(path), "digest": digest},
                timeout=_INIT_TIMEOUT_SECONDS,
            )
            if not reply.get("ok"):
                raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.")
        except BaseException:
            self.close()
            raise

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    def _request(
        self, payload: dict[str, Any], *, timeout: float = _INFER_TIMEOUT_SECONDS
    ) -> dict[str, Any]:
        assert self._proc.stdin is not None and self._proc.stdout is not None
        req_lock = threading.Lock()
        done = False
        timed_out = False

        def _kill_on_timeout() -> None:
            nonlocal timed_out
            with req_lock:
                if done:
                    return
                timed_out = True
                with suppress(OSError):
                    self._proc.kill()

        watchdog = threading.Timer(timeout, _kill_on_timeout)
        watchdog.daemon = True
        watchdog.start()
        try:
            # ASCII-escaped JSON prevents locale/surrogate encoding failures across pipes.
            self._proc.stdin.write(json.dumps(payload, ensure_ascii=True, allow_nan=False) + "\n")
            self._proc.stdin.flush()
            line = self._proc.stdout.readline()
        finally:
            with req_lock:
                done = True
            watchdog.cancel()
        if timed_out or not line:
            raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.")
        return json.loads(line)

    def infer(
        self, text: str, comparable: str, source_edges: list[int] | None
    ) -> tuple[list[tuple[int, int, str]], list[tuple[int, int, str]] | None]:
        reply = self._request(
            {
                "op": "infer",
                "text": text,
                "comparable": comparable,
                "source_edges": source_edges,
            }
        )
        if not reply.get("ok"):
            raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.")
        original = [(int(s), int(e), str(k)) for s, e, k in reply["original"]]
        normalized = (
            [(int(s), int(e), str(k)) for s, e, k in reply["normalized"]]
            if reply["normalized"] is not None
            else None
        )
        return original, normalized

    def close(self) -> None:
        with suppress(OSError):
            if self._proc.stdin:
                self._proc.stdin.close()
        with suppress(OSError, subprocess.TimeoutExpired):
            self._proc.wait(timeout=2.0)
        if self._proc.poll() is None:
            with suppress(OSError):
                self._proc.kill()
            with suppress(OSError, subprocess.TimeoutExpired):
                self._proc.wait(timeout=2.0)
        with suppress(OSError):
            if self._proc.stdout:
                self._proc.stdout.close()
        with suppress(OSError):
            self._tmp.cleanup()


def worker_cold() -> bool:
    """True when an active NER profile would need to spawn a cold child worker."""
    path, digest = active_profile()
    if path is None or _load is not _DEFAULT_LOAD:
        return False
    profile = (path, digest)
    # Never block the caller (often the asyncio event loop) while another thread holds _LOCK
    # across cold startup or inference; treat contention conservatively as cold.
    if not _LOCK.acquire(blocking=False):
        return True
    try:
        if _STATE is None or _STATE[0] != profile:
            return True
        handle = _STATE[1]
        if isinstance(handle, _NerWorker) and not handle.alive:
            return True
        _touch_timer()
        return False
    finally:
        _LOCK.release()


def active_profile() -> tuple[Path | None, str]:
    path = settings.DOCUMENT_NER_MANIFEST
    digest = settings.DOCUMENT_NER_MANIFEST_SHA256
    if path is None and not digest:
        default = default_bundle(settings.MEDIA_DIR)
        if (default.parent / "korean-ner.enabled").is_file():
            return default / "manifest.json", MANIFEST_SHA256
        if bundled := os.environ.get("POOKA_BUNDLED_NER_MANIFEST"):
            return Path(bundled), MANIFEST_SHA256
    return path, digest


def _touch_timer() -> None:
    global _TIMER, _GENERATION
    _GENERATION += 1
    if _TIMER:
        _TIMER.cancel()
    _TIMER = threading.Timer(300.0, _expire, args=(_GENERATION,))
    _TIMER.daemon = True
    _TIMER.start()


def _session(
    path: Path, digest: str, *, stale_out: list[tuple[tuple[Path, str], Any]] | None = None
) -> Any:
    global _STATE, _ACTIVE_WORKER
    profile = (path, digest)
    # Honor tests that explicitly monkeypatch _load with an in-process stub.
    use_in_process = _load is not _DEFAULT_LOAD
    if _STATE is not None:
        same_profile = _STATE[0] == profile
        handle = _STATE[1]
        is_worker = isinstance(handle, _NerWorker)
        valid = same_profile and (not is_worker or (not use_in_process and handle.alive))
        if not valid:
            stale = _STATE
            _STATE = None
            _ACTIVE_WORKER = None
            if stale_out is not None:
                stale_out.append(stale)
            else:
                _close_state(stale)
    if _STATE is None:
        handle = _load(path, digest) if use_in_process else _NerWorker(path, digest)
        _STATE = (profile, handle)
        _ACTIVE_WORKER = handle if isinstance(handle, _NerWorker) else None
    _touch_timer()
    return _STATE[1]


def ensure_ner_profile(path: Path, digest: str) -> None:
    """Load and validate the selected profile without running inference."""
    stale_out: list[tuple[tuple[Path, str], Any]] = []
    try:
        with _LOCK:
            _session(path, digest, stale_out=stale_out)
    except Exception as exc:
        raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.") from exc
    finally:
        for stale in stale_out:
            _close_state(stale)


def _infer_spans(
    text: str,
    session: Any,
    tokenizer: Any,
    labels: list[str],
    predictions: dict[_WindowInputs, list[int]] | None,
    *,
    source_edges: list[int] | None = None,
) -> list[tuple[int, int, str]]:
    import numpy as np

    enc = tokenizer.encode(text)
    spans = []
    names = [item.name for item in session.get_inputs()]
    windows = [enc, *enc.overflowing]
    for window, part in enumerate(windows):
        token_offsets = part.offsets
        if source_edges is not None:
            start = next((s for s, e in token_offsets if s < e), 0) if window else 0
            end = (
                next((e for s, e in reversed(token_offsets) if s < e), start)
                if window + 1 < len(windows)
                else len(text)
            )
            if not 0 <= start <= end <= len(text):
                raise ProtectionError()
            if source_edges[end + 1] - source_edges[start] == end - start + 1:
                continue
        inputs = {
            "input_ids": part.ids,
            "attention_mask": part.attention_mask,
            "token_type_ids": part.type_ids,
        }
        key = None
        indices = None
        if predictions is not None:
            key = tuple(tuple(inputs[name]) for name in names)
            indices = predictions.get(key)
        if indices is None:
            feed = {name: np.array([inputs[name]], dtype=np.int64) for name in names}
            scores = session.run(None, feed)[0]
            if scores.shape != (1, len(part.ids), len(labels)) or not np.isfinite(scores).all():
                raise ProtectionError()
            indices = scores.argmax(-1)[0].tolist()
            if (
                predictions is not None
                and key is not None
                and len(predictions) < _MAX_REUSED_WINDOWS
            ):
                predictions[key] = indices
        active: tuple[int, int, str] | None = None
        for n, (start, end) in zip(indices, token_offsets, strict=True):
            if not 0 <= start <= end <= len(text):
                raise ProtectionError()
            label = labels[n]
            if label != "O" and start < end:
                kind = label[2:]
                if active and label.startswith("I-") and active[2] == kind:
                    active = (active[0], end, kind)
                else:
                    if active:
                        spans.append(active)
                    active = (start, end, kind)
            elif active:
                spans.append(active)
                active = None
        if active:
            spans.append(active)
    return spans


def ner_spans(text: str) -> list[tuple[int, int, str]]:
    global _STATE, _ACTIVE_WORKER
    path, digest = active_profile()
    if path is None:
        if digest:
            raise ProtectionError(message="필수 NER 매니페스트 경로를 찾을 수 없습니다.")
        return []
    stale_out: list[tuple[tuple[Path, str], Any]] = []
    try:
        # Reject lone surrogates before IPC so malformed input fails closed without killing the worker.
        text.encode("utf-8")
        comparable, offsets = strip_ignorable_with_offsets(text)
        source_edges = None if comparable == text else [-1, *offsets, len(text)]
        with _LOCK:
            handle = _session(path, digest, stale_out=stale_out)
            if isinstance(handle, _NerWorker):
                try:
                    original, normalized = handle.infer(text, comparable, source_edges)
                except Exception:
                    if _STATE is not None:
                        stale_out.append(_STATE)
                    _STATE = None
                    _ACTIVE_WORKER = None
                    raise
                if normalized is None:
                    return original
            else:
                session, tokenizer, labels = handle
                if comparable == text:
                    return _infer_spans(text, session, tokenizer, labels, None)
                predictions: dict[_WindowInputs, list[int]] = {}
                original = _infer_spans(text, session, tokenizer, labels, predictions)
                normalized = _infer_spans(
                    comparable,
                    session,
                    tokenizer,
                    labels,
                    predictions,
                    source_edges=source_edges,
                )

        spans = {(offsets[start], offsets[end - 1] + 1, kind) for start, end, kind in normalized}
        for start, end, kind in original:
            first = bisect_left(offsets, start)
            last = bisect_left(offsets, end, lo=first)
            if first < last:
                spans.add((offsets[first], offsets[last - 1] + 1, kind))
        return sorted(spans)
    except Exception as exc:
        raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.") from exc
    finally:
        for stale in stale_out:
            _close_state(stale)
