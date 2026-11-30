"""CPU token classifier with pinned, local artifacts and idle unloading."""

import hashlib
import json
import os
import re
import threading
from bisect import bisect_left
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256, default_bundle
from app.services.protected_runtime.privacy import ProtectionError
from pipeline.privacy.normalization import strip_ignorable_with_offsets

_LOCK = threading.Lock()
_STATE: tuple[tuple[Path, str], Any, Any, list[str]] | None = None
_TIMER: threading.Timer | None = None
_GENERATION = 0
_MAX_REUSED_WINDOWS = 64
_WindowInputs = tuple[tuple[int, ...], ...]


def _expire(generation: int) -> None:
    global _STATE
    with _LOCK:
        if generation == _GENERATION:
            _STATE = None


def _bytes(path: Path, digest: str, limit: int) -> bytes:
    if not re.fullmatch("[a-fA-F0-9]{64}", digest) or path.stat().st_size > limit:
        raise ProtectionError()
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest.lower():
        raise ProtectionError(message="NER 파일 무결성 검사에 실패했습니다.")
    return data


def _load(path: Path, digest: str) -> tuple[Any, Any, list[str]]:
    # ONNX Runtime can write telemetry when the native library loads.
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


def _session(path: Path, digest: str) -> tuple[Any, Any, list[str]]:
    global _STATE, _TIMER, _GENERATION
    profile = (path, digest)
    if _STATE is None or _STATE[0] != profile:
        _STATE = (profile, *_load(path, digest))
    _, session, tokenizer, labels = _STATE
    _GENERATION += 1
    if _TIMER:
        _TIMER.cancel()
    _TIMER = threading.Timer(300.0, _expire, args=(_GENERATION,))
    _TIMER.daemon = True
    _TIMER.start()
    return session, tokenizer, labels


def ensure_ner_profile(path: Path, digest: str) -> None:
    """Load and validate the selected profile without running inference."""
    try:
        with _LOCK:
            _session(path, digest)
    except Exception as exc:
        raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.") from exc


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
            # The original character immediately before and after the window include edge gaps.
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
    path, digest = active_profile()
    if path is None:
        if digest:
            raise ProtectionError(message="필수 NER 매니페스트 경로를 찾을 수 없습니다.")
        return []
    try:
        comparable, offsets = strip_ignorable_with_offsets(text)
        with _LOCK:
            session, tokenizer, labels = _session(path, digest)
            if comparable == text:
                return _infer_spans(text, session, tokenizer, labels, None)
            predictions: dict[_WindowInputs, list[int]] = {}
            # Removing a gap can change token boundaries and shorten a previously detected entity.
            original = _infer_spans(text, session, tokenizer, labels, predictions)
            normalized = _infer_spans(
                comparable,
                session,
                tokenizer,
                labels,
                predictions,
                source_edges=[-1, *offsets, len(text)],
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
