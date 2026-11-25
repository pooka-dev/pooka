"""Compare the pixels and metadata removal of a single redacted PNG."""

import io
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _dimensions(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(_SIGNATURE):
        return None
    offset = len(_SIGNATURE)
    size = None
    has_pixels = False
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + length
        if end + 4 > len(data):
            return None
        if zlib.crc32(data[offset + 4 : end]) != struct.unpack_from(">I", data, end)[0]:
            return None
        if kind == b"IHDR" and size is None and length == 13:
            size = struct.unpack_from(">II", data, offset + 8)
        elif size is None:
            return None
        elif kind == b"IDAT":
            has_pixels = True
        elif kind == b"IEND":
            return size if length == 0 and end + 4 == len(data) and has_pixels else None
        elif kind not in {b"PLTE", b"tRNS"}:
            # The reference stripped every metadata chunk. Palette and alpha encode pixels.
            return None
        offset = end + 4
    return None


def _rgba(data: bytes) -> bytes | None:
    try:
        from PIL import Image
    except ImportError:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("PNG pixel comparison requires Pillow or ffmpeg") from None
        try:
            result = subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-xerror",
                    "-f",
                    "image2pipe",
                    "-c:v",
                    "png",
                    "-i",
                    "pipe:0",
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgba",
                    "pipe:1",
                ],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        return result.stdout if result.returncode == 0 else None
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            return image.convert("RGBA").tobytes()
    except (OSError, ValueError, SyntaxError):
        return None


def same_redacted_png(expected: Path, actual: Path) -> bool:
    reference, candidate = expected.read_bytes(), actual.read_bytes()
    size = _dimensions(reference)
    if size is None or _dimensions(candidate) != size:
        return False
    pixels = _rgba(reference)
    return (
        pixels is not None and len(pixels) == size[0] * size[1] * 4 and _rgba(candidate) == pixels
    )
