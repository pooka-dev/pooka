"""Local-only OCR and irreversible raster redaction of recognized notice lines."""

import asyncio
import io
import json
import math
import os
import sys
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.protected_runtime.ner import ner_spans
from app.services.protected_runtime.privacy import TOKEN as _TOKEN
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

_SLOT = asyncio.Semaphore(1)
_MAX_PIXELS = 4_000_000


def invalid() -> BadRequestError:
    return BadRequestError(
        message="전체 글줄과 위치를 확실하게 읽지 못했습니다. 더 선명한 영역을 선택하세요.",
        code="OCR_UNCERTAIN",
    )


def normalize(data: bytes) -> bytes:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as source:
            if source.width * source.height > _MAX_PIXELS or getattr(source, "n_frames", 1) != 1:
                raise invalid()
            oriented = ImageOps.exif_transpose(source)
            if oriented is None:
                raise invalid()
            oriented = oriented.convert("RGBA")
            image = Image.new("RGB", oriented.size, "white")
            image.paste(oriented, mask=oriented.getchannel("A"))
            output = io.BytesIO()
            image.save(output, "PNG")
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise invalid() from exc


async def recognize(image: bytes) -> list[dict]:
    worker = Path(__file__).with_name("ocr_worker.py").resolve()
    with TemporaryDirectory(prefix="pooka-ocr-") as tmp:
        env = {
            k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH", "LANG") if k in os.environ
        }
        env.update(
            HOME=tmp,
            TMPDIR=tmp,
            TEMP=tmp,
            TMP=tmp,
            OMP_NUM_THREADS="2",
            OPENBLAS_NUM_THREADS="1",
            ORT_DISABLE_TELEMETRY="1",
        )
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(worker),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=tmp,
            env=env,
        )
        try:
            async with asyncio.timeout(45):
                assert proc.stdin and proc.stdout
                proc.stdin.write(image)
                await proc.stdin.drain()
                proc.stdin.close()
                try:
                    await proc.stdout.readexactly(256 * 1024 + 1)
                    raise invalid()
                except asyncio.IncompleteReadError as end:
                    if await proc.wait() != 0:
                        raise invalid() from None
                    return json.loads(end.partial)
        except (TimeoutError, ValueError, BrokenPipeError, ConnectionResetError) as exc:
            raise invalid() from exc
        finally:
            if proc.returncode is None:
                with suppress(ProcessLookupError):
                    proc.kill()
                await proc.communicate()


@dataclass
class Redaction:
    text: str
    png: bytes
    total: int
    hidden: int
    width: int
    height: int
    prompt_text: str | None = None


def redact(
    image_bytes: bytes, rows: list[dict], terms: dict[str, str], aliases: dict[str, str]
) -> Redaction:
    from PIL import Image, ImageDraw

    with Image.open(io.BytesIO(image_bytes)) as source, DocumentVault(terms, aliases) as vault:
        width, height = source.size
        picture = Image.new("RGB", source.size, "white")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
            raise invalid()
        rectangles = []
        texts = []
        prompt_lines = []
        markers: dict[str, str] = {}
        compact = []
        individually_masked = []
        for row in rows:
            if not isinstance(row, dict):
                raise invalid()
            points, text, score = row.get("points"), row.get("text"), row.get("score")
            if (
                not isinstance(text, str)
                or not text.strip()
                or len(text) > 4096
                or not isinstance(score, (int, float))
                or isinstance(score, bool)
                or not 0.85 <= score <= 1
                or not isinstance(points, list)
                or len(points) != 4
            ):
                raise invalid()
            if any(
                not isinstance(p, list)
                or len(p) != 2
                or any(type(v) not in {float, int} or not math.isfinite(v) for v in p)
                or not (0 <= p[0] <= width and 0 <= p[1] <= height)
                for p in points
            ):
                raise invalid()
            xs, ys = zip(*points, strict=True)
            box = (math.floor(min(xs)), math.floor(min(ys)), math.ceil(max(xs)), math.ceil(max(ys)))
            if box[2] <= box[0] or box[3] <= box[1]:
                raise invalid()
            masked = vault.mask(text, entities=ner_spans(text))
            joined = "".join(text.split())
            compact.append(joined)
            individually_masked.append(vault.mask(joined))
            if masked != text or individually_masked[-1] != joined:
                rectangles.append(
                    (
                        max(0, box[0] - 2),
                        max(0, box[1] - 2),
                        min(width - 1, box[2] + 2),
                        min(height - 1, box[3] + 2),
                    )
                )
                texts.append("[가림]")
                region_refs = []
                for token in _TOKEN.findall(masked if masked != text else individually_masked[-1]):
                    if token not in markers:
                        markers[token] = f"[IMAGE_VALUE_{len(markers) + 1}]"
                    if markers[token] not in region_refs:
                        region_refs.append(markers[token])
                prompt_lines.append(" ".join(("[가림]", *region_refs)))
            else:
                # Only reproduce recognized text regions. Unclassified photos and metadata are discarded.
                picture.paste(source.crop(box), box[:2])
                texts.append(text)
                prompt_lines.append(text)
        combined_tokens = Counter(_TOKEN.findall(vault.mask("".join(compact))))
        individual_tokens = Counter(_TOKEN.findall("".join(individually_masked)))
        if combined_tokens - individual_tokens:
            # A cross-line identifier cannot be mapped back to one trusted box.
            raise ProtectionError(
                message="줄 경계의 민감정보 위치가 모호해 이미지 생성을 중단했습니다."
            )
        for rect in rectangles:
            ImageDraw.Draw(picture).rectangle(rect, fill="black")
        png = io.BytesIO()
        picture.save(png, "PNG")
        return Redaction(
            "\n".join(texts),
            png.getvalue(),
            len(rows),
            len(rectangles),
            width,
            height,
            prompt_text="\n".join(prompt_lines),
        )


async def process_image(
    data: bytes, terms: dict[str, str], aliases: dict[str, str], *, verify_output: bool = False
) -> Redaction:
    if not all(find_spec(p) for p in ("rapidocr", "onnxruntime", "PIL")):
        raise ExternalServiceError(
            message="로컬 OCR 설치가 필요합니다. backend에서 uv sync --extra image-ocr를 실행하세요.",
            code="OCR_MISSING",
        )
    async with _SLOT:
        plain = await asyncio.to_thread(normalize, data)
        rows = await recognize(plain)
        result = await asyncio.to_thread(redact, plain, rows, terms, aliases)
        if verify_output:
            remaining = await recognize(result.png)
            if not isinstance(remaining, list) or (not remaining and result.hidden < result.total):
                raise invalid()
            if remaining:
                checked = await asyncio.to_thread(redact, result.png, remaining, terms, aliases)
                if checked.hidden:
                    raise ProtectionError(
                        message="가림 사본의 재검사에서 민감한 값을 발견했습니다."
                    )
                expected = "".join(result.text.replace("[가림]", "").split())
                if expected != "".join(checked.text.split()):
                    raise invalid()
        return result
