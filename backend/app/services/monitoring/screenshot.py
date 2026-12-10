"""Fail-closed local masking for 7-day visited-page screenshots (ADR 0006 Decision 3).

Unmasked capture bytes remain in RAM only. Only masked, EXIF-stripped PNGs of the allowed read
scope are written to local storage, and never transmitted to any external endpoint.
"""

import io
import math
import re
from datetime import timedelta
from typing import Any

from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.outbound_guard import MaskedField, verify_masked_fields
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

SCREENSHOT_TTL = timedelta(days=7)
MAX_SCREENSHOT_PIXELS = 4_000_000
MAX_SEGMENTS = 4_000
MAX_OPAQUE_RECTS = 512
_PAD_PX = 3
_MASK_COLOR = (17, 17, 17)


_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u00ad\ufeff]+")


def _collapse(text: str) -> str:
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    return re.sub(r"\s+", " ", cleaned).strip().casefold()


def _valid_rect(item: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(item, list | tuple) or len(item) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in item)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        return None
    return (x, y, w, h)


def redact_visit_screenshot(
    raw_png: bytes,
    visible_text: str,
    meta: dict[str, Any],
    *,
    terms: dict[str, str],
    aliases: dict[str, str],
) -> bytes:
    """Validate DOM text completeness, detect PII + opaque media, and paint solid redaction boxes.

    Raises ``ProtectionError`` (fail-closed) whenever the screenshot cannot be parsed or its DOM
    text segments do not account for the full visible text of the captured scope.
    """
    from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

    if not raw_png or not isinstance(meta, dict):
        raise ProtectionError(message="방문 화면 메타데이터를 확인할 수 없습니다.")

    segments = meta.get("segments")
    opaque_rects = meta.get("opaqueRects", [])
    css_width = meta.get("width")
    css_height = meta.get("height")
    if (
        not isinstance(segments, list)
        or len(segments) > MAX_SEGMENTS
        or not isinstance(opaque_rects, list)
        or len(opaque_rects) > MAX_OPAQUE_RECTS
        or not isinstance(css_width, int | float)
        or not isinstance(css_height, int | float)
        or isinstance(css_width, bool)
        or isinstance(css_height, bool)
        or not math.isfinite(css_width)
        or not math.isfinite(css_height)
        or css_width <= 0
        or css_height <= 0
    ):
        raise ProtectionError(message="방문 화면 영역 정보가 유효하지 않습니다.")

    try:
        with Image.open(io.BytesIO(raw_png)) as opened:
            if opened.format != "PNG":
                raise ProtectionError(message="PNG 형식의 방문 화면만 저장할 수 있습니다.")
            if opened.width * opened.height > MAX_SCREENSHOT_PIXELS:
                raise ProtectionError(message="방문 화면 크기가 허용 한도를 넘었습니다.")
            img = ImageOps.exif_transpose(opened).convert("RGB")
    except ProtectionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ProtectionError(message="방문 화면 이미지를 해석할 수 없습니다.") from exc

    # Reconstruct visible text from DOM segments while tracking character offsets per segment.
    parts: list[str] = []
    offsets: list[tuple[int, int, list[tuple[float, float, float, float]]]] = []
    cursor = 0
    for index, item in enumerate(segments):
        if not isinstance(item, dict):
            raise ProtectionError(message="방문 화면 텍스트 항목이 올바르지 않습니다.")
        text = item.get("text")
        raw_rects = item.get("rects")
        offscreen = item.get("offscreen") is True
        gap = item.get("gap", "" if index == 0 else " ")
        if (
            not isinstance(text, str)
            or not isinstance(raw_rects, list)
            or (not raw_rects and not offscreen)
            or gap not in ("", " ", "\n")
        ):
            raise ProtectionError(message="방문 화면 텍스트 좌표가 올바르지 않습니다.")
        rects: list[tuple[float, float, float, float]] = []
        for r in raw_rects:
            rect = _valid_rect(r)
            if rect is None:
                raise ProtectionError(message="방문 화면 텍스트 좌표가 올바르지 않습니다.")
            rects.append(rect)
        if index > 0 and gap:
            parts.append(gap)
            cursor += len(gap)
        start = cursor
        parts.append(text)
        cursor += len(text)
        offsets.append((start, cursor, rects))

    joined = "".join(parts)
    raw_ref = meta.get("visibleText")
    reference = raw_ref if isinstance(raw_ref, str) else visible_text
    if not joined and not opaque_rects:
        raise ProtectionError(
            message="방문 화면에서 검증 가능한 텍스트나 영역을 확인할 수 없습니다."
        )
    if _collapse(joined) != _collapse(reference):
        raise ProtectionError(message="방문 화면의 텍스트와 가림 대상을 완전히 대조할 수 없습니다.")

    # Fail closed if CDP cropped or scaled the PNG non-uniformly (e.g. viewport clamping).
    scale_x = img.width / float(css_width)
    scale_y = img.height / float(css_height)
    if scale_x < 0.95 or scale_y < 0.95 or abs(scale_x - scale_y) > 0.02:
        raise ProtectionError(message="방문 화면 크기와 좌표 비율이 일치하지 않습니다.")

    # Detect PII across the joined text (2-pass + verify_masked_fields) so spans crossing
    # adjacent inline DOM nodes, repeated NER entities, and term variants are all masked/verified.
    detected_spans: list[tuple[int, int]] = []
    if joined:
        with DocumentVault(terms, aliases) as vault:
            entities = ner_spans(joined)
            vault.mask(joined, entities=entities)
            record = MaskedField(joined, entities, {"field": "visit_screenshot"})
            masked = vault.mask(
                joined,
                entities=entities,
                include_known=True,
                on_replacement=record.record_replacement,
            )
            verify_masked_fields(vault, [(record, masked)])
            detected_spans = [(s, e) for s, e, _tok in record.replacements]
            if active_profile()[0] is None and vault.free_text(masked):
                raise ProtectionError(
                    message="검증된 한국어 NER 프로필이 없어 문장이 포함된 방문 화면을 저장하지 않았습니다."
                )

    boxes_to_mask: list[tuple[float, float, float, float]] = []

    for seg_start, seg_end, rects in offsets:
        if any(s < seg_end and e > seg_start for s, e in detected_spans):
            boxes_to_mask.extend(rects)

    for raw_opaque in opaque_rects:
        rect = _valid_rect(raw_opaque)
        if rect is None:
            raise ProtectionError(message="방문 화면 미디어 좌표가 올바르지 않습니다.")
        boxes_to_mask.append(rect)

    if boxes_to_mask:
        draw = ImageDraw.Draw(img)
        for rx, ry, rw, rh in boxes_to_mask:
            x0 = max(0, int(rx * scale_x) - _PAD_PX)
            y0 = max(0, int(ry * scale_y) - _PAD_PX)
            x1 = min(img.width, int((rx + rw) * scale_x) + _PAD_PX)
            y1 = min(img.height, int((ry + rh) * scale_y) + _PAD_PX)
            if x1 > x0 and y1 > y0:
                draw.rectangle((x0, y0, x1, y1), fill=_MASK_COLOR)

    output = io.BytesIO()
    img.save(output, format="PNG", optimize=True)
    return output.getvalue()
