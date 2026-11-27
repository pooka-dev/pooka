"""Exercise schedule planning and validate the physical PNG corpus assets."""

import hashlib
import json
import shutil
import struct
import subprocess
import sys
import zlib
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path

import pytest

from app.core.exceptions import BadRequestError
from app.services.monitoring.definition import preview
from app.services.monitoring.schedule import next_due
from evals.corpus_png import same_redacted_png

BACKEND = Path(__file__).resolve().parents[1]
CASES = json.loads((BACKEND / "evals/corpus/v1/web/cases.json").read_text(encoding="utf-8"))


def by_stage(stage):
    return [pytest.param(case, id=case["case_id"]) for case in CASES if case["stage"] == stage]


@pytest.mark.parametrize("case", by_stage("schedule/plan"))
def test_schedule_vectors_decode_and_match_product_rules(case):
    incoming, expected = case["input"], case["expected"]
    if "yaml" in incoming:
        body = (BACKEND / incoming["yaml"]["$file"]).read_text(encoding="utf-8")
        if expected["accepted"]:
            rule = preview(body).model_dump()
            for key, value in expected.items():
                if key != "accepted":
                    assert rule[key] == value
        else:
            with pytest.raises(BadRequestError):
                preview(body)
    else:
        due = next_due(
            datetime.fromisoformat(incoming["after"]),
            incoming["interval_minutes"],
            incoming["timezone"],
            incoming["at_time"],
            incoming["weekday"],
        )
        assert due == datetime.fromisoformat(expected["next_due"])


@pytest.mark.parametrize("case", by_stage("web/ocr"))
def test_fixed_ocr_rows_describe_the_supplied_png(case):
    incoming = case["input"]
    raw = (BACKEND / incoming["image"]["$file"]).read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR"
    width, height = struct.unpack(">II", raw[16:24])
    assert (width, height) == (780, 220)
    public, private = incoming["ocr_rows"]
    assert (public["text"], private["text"]) == ("Quote 15000", "010-1234-5678")
    for row in (public, private):
        assert all(0 <= x < width and 0 <= y < height for x, y in row["points"])
        assert 0 <= row["score"] <= 1


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="fixture RGB comparison requires ffmpeg")
def test_ocr_golden_image_masks_full_line_and_preserves_public_pixels():
    case = next(c for c in CASES if c["case_id"] == "web.ocr_valid")
    expected = case["expected"]

    def rgb(box, image):
        left, top, right, bottom = box
        return subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                BACKEND / image["$file"],
                "-vf",
                f"crop={right - left}:{bottom - top}:{left}:{top}",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ],
            timeout=10,
        )

    source, golden = case["input"]["image"], expected["redacted_png"]
    public = expected["public_rgb_region"]
    source_text = rgb(public["box_xyxy"], source)
    assert hashlib.sha256(source_text).hexdigest() == public["sha256_rgb24"]
    assert rgb(public["box_xyxy"], golden) == source_text
    private = expected["private_rgb_region"]
    source_text = rgb(private["box_xyxy"], source)
    black = bytes(private["uniform_rgb"]) * (len(source_text) // 3)
    assert rgb(private["box_xyxy"], golden) == black
    assert source_text != black
    assert b"Comment\x00" in (BACKEND / source["$file"]).read_bytes()
    assert b"Comment\x00" not in (BACKEND / golden["$file"]).read_bytes()


def tiny_png(*, public=255, private=0, comment=False, compression=0):
    def chunk(kind, contents):
        return (
            struct.pack(">I", len(contents))
            + kind
            + contents
            + struct.pack(">I", zlib.crc32(kind + contents))
        )

    header = struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)
    pixels = b"\x00" + bytes([public] * 3 + [private] * 3)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + (chunk(b"tEXt", b"Comment\x00synthetic original metadata") if comment else b"")
        + chunk(b"IDAT", zlib.compress(pixels, compression))
        + chunk(b"IEND", b"")
    )


@pytest.mark.skipif(
    find_spec("PIL") is None and shutil.which("ffmpeg") is None, reason="PNG decoder unavailable"
)
@pytest.mark.parametrize(
    ("variant", "matches"),
    [
        ({"compression": 9}, True),
        ({"public": 0}, False),
        ({"private": 255}, False),
        ({"comment": True}, False),
    ],
)
def test_compare_redacted_png(tmp_path, variant, matches):
    golden, actual = tmp_path / "gold.png", tmp_path / "actual.png"
    golden.write_bytes(tiny_png())
    actual.write_bytes(tiny_png(**variant))
    assert golden.read_bytes() != actual.read_bytes()
    assert same_redacted_png(golden, actual) is matches


def test_compare_png_reports_missing_decoder(tmp_path, monkeypatch):
    path = tmp_path / "gold.png"
    path.write_bytes(tiny_png())
    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="requires Pillow or ffmpeg"):
        same_redacted_png(path, path)
