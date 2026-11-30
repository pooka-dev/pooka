"""Disposable CPU-only RapidOCR subprocess. Stdin is a normalized, metadata-free PNG."""

import io
import json
import os
import sys


def offline(event: str, args: tuple) -> None:
    if event.startswith(
        ("socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen")
    ):
        raise PermissionError("Offline OCR worker")


def main() -> None:
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    sys.addaudithook(offline)
    import numpy as np
    from onnxruntime import disable_telemetry_events
    from PIL import Image
    from rapidocr import RapidOCR
    from rapidocr.utils.output import RapidOCROutput

    disable_telemetry_events()
    engine = RapidOCR(
        params={
            "Global.log_level": "critical",
            "Global.text_score": 0,
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )
    with Image.open(io.BytesIO(sys.stdin.buffer.read(17 * 1024**2))) as image:
        bgr = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
    result = engine(bgr)
    if not isinstance(result, RapidOCROutput):
        raise ValueError("Unknown OCR output")
    if result.boxes is None and result.txts is None and result.scores is None:
        # An empty rescan can be valid for an image containing only redacted rows.
        sys.stdout.buffer.write(b"[]")
        return
    if result.boxes is None or not result.txts or result.scores is None or len(result.txts) > 256:
        raise ValueError("No usable OCR output")
    rows = [
        {"points": box.tolist(), "text": text, "score": float(score)}
        for box, text, score in zip(result.boxes, result.txts, result.scores, strict=True)
    ]
    encoded = json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()
    if len(encoded) > 256 * 1024:
        raise ValueError("OCR output is too large")
    sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    main()
