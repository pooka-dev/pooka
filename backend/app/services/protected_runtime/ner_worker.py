"""Isolated CPU-only Korean NER subprocess.

Loads ONNX Runtime, NumPy and tokenizers on its own main thread (preventing the Windows
worker-thread loader-lock deadlock) and exits on idle EOF so the OS reclaims 100% of ML memory.
"""

import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_MAX_REUSED_WINDOWS = 64
_WindowInputs = tuple[tuple[int, ...], ...]


_BLOCKED_AUDIT_PREFIXES = (
    "socket.",
    "subprocess.",
    "os.system",
    "os.posix_spawn",
    "os.spawn",
    "os.fork",
    "os.exec",
    "os.startfile",
    "webbrowser.",
)


def _offline(event: str, _args: tuple[Any, ...]) -> None:
    if event.startswith(_BLOCKED_AUDIT_PREFIXES):
        raise PermissionError("Offline NER worker")


def _read_checked(path: Path, digest: str, limit: int) -> bytes:
    if not re.fullmatch("[a-fA-F0-9]{64}", digest) or path.stat().st_size > limit:
        raise ValueError("Invalid NER artifact")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest.lower():
        raise ValueError("NER artifact checksum mismatch")
    return data


def _load(path: Path, digest: str) -> tuple[Any, Any, list[str]]:
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from onnxruntime import InferenceSession, SessionOptions, disable_telemetry_events
    from tokenizers import Tokenizer

    disable_telemetry_events()
    manifest = json.loads(_read_checked(path, digest, 64_000))
    model = _read_checked(path.parent / "model.onnx", manifest["model_sha256"], 128 * 1024**2)
    tokenizer_bytes = _read_checked(
        path.parent / "tokenizer.json", manifest["tokenizer_sha256"], 16 * 1024**2
    )
    labels = manifest["labels"]
    if (
        not isinstance(labels, list)
        or "O" not in labels
        or any(not re.fullmatch(r"O|[BI]-[A-Z]{1,12}", label) for label in labels)
    ):
        raise ValueError("Invalid NER labels")
    options = SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = InferenceSession(model, options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_buffer(tokenizer_bytes)
    tokenizer.enable_truncation(max_length=256, stride=32)
    tokenizer.no_padding()
    return session, tokenizer, labels


def _infer_spans(
    text: str,
    session: Any,
    tokenizer: Any,
    labels: list[str],
    predictions: dict[_WindowInputs, list[int]] | None,
    *,
    source_edges: list[int] | None = None,
) -> list[list[Any]]:
    import numpy as np

    enc = tokenizer.encode(text)
    spans: list[list[Any]] = []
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
                raise ValueError("Invalid token offset range")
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
                raise ValueError("Invalid NER scores")
            indices = scores.argmax(-1)[0].tolist()
            if (
                predictions is not None
                and key is not None
                and len(predictions) < _MAX_REUSED_WINDOWS
            ):
                predictions[key] = indices
        active: list[Any] | None = None
        for n, (start, end) in zip(indices, token_offsets, strict=True):
            if not 0 <= start <= end <= len(text):
                raise ValueError("Invalid span offset")
            label = labels[n]
            if label != "O" and start < end:
                kind = label[2:]
                if active and label.startswith("I-") and active[2] == kind:
                    active = [active[0], end, kind]
                else:
                    if active:
                        spans.append(active)
                    active = [start, end, kind]
            elif active:
                spans.append(active)
                active = None
        if active:
            spans.append(active)
    return spans


def _reply(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, allow_nan=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if isinstance(sys.stdin, io.TextIOWrapper):
        sys.stdin.reconfigure(encoding="utf-8", errors="strict")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    sys.addaudithook(_offline)

    init_line = sys.stdin.readline()
    if not init_line:
        return
    try:
        init = json.loads(init_line)
        if init.get("op") != "init":
            raise ValueError("Expected init")
        session, tokenizer, labels = _load(Path(init["path"]), str(init["digest"]))
    except Exception:
        _reply({"ok": False, "error": "init_failed"})
        return
    _reply({"ok": True})

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            if req.get("op") == "ping":
                _reply({"ok": True})
                continue
            if req.get("op") != "infer":
                raise ValueError("Unknown op")
            text = req["text"]
            comparable = req["comparable"]
            source_edges = req.get("source_edges")
            if comparable == text:
                original = _infer_spans(text, session, tokenizer, labels, None)
                _reply({"ok": True, "original": original, "normalized": None})
            else:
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
                _reply({"ok": True, "original": original, "normalized": normalized})
        except Exception:
            _reply({"ok": False, "error": "infer_failed"})


if __name__ == "__main__":
    main()
