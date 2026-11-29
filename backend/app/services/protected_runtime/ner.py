"""CPU token classifier with pinned, local artifacts and idle unloading."""

import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256, default_bundle
from app.services.protected_runtime.privacy import ProtectionError

_LOCK = threading.Lock()
_STATE: tuple[tuple[Path, str], Any, Any, list[str]] | None = None
_TIMER: threading.Timer | None = None
_GENERATION = 0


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


def ner_spans(text: str) -> list[tuple[int, int, str]]:
    path, digest = active_profile()
    if path is None:
        if digest:
            raise ProtectionError(message="필수 NER 매니페스트 경로를 찾을 수 없습니다.")
        return []
    try:
        import numpy as np

        with _LOCK:
            session, tokenizer, labels = _session(path, digest)
            enc = tokenizer.encode(text)
            spans = []
            for part in [enc, *enc.overflowing]:
                inputs = {
                    "input_ids": part.ids,
                    "attention_mask": part.attention_mask,
                    "token_type_ids": part.type_ids,
                }
                feed = {
                    i.name: np.array([inputs[i.name]], dtype=np.int64) for i in session.get_inputs()
                }
                scores = session.run(None, feed)[0]
                if scores.shape != (1, len(part.ids), len(labels)) or not np.isfinite(scores).all():
                    raise ProtectionError()
                active: tuple[int, int, str] | None = None
                for n, (start, end) in zip(scores.argmax(-1)[0], part.offsets, strict=True):
                    label = labels[int(n)]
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
    except Exception as exc:
        raise ProtectionError(message="필수 NER 검사를 완료하지 못했습니다.") from exc
