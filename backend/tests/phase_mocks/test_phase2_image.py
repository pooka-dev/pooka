"""Phase 2 can start at an image, without a Phase 1 server, OCR installation or external sender."""

import asyncio
import io
from typing import Any

import pytest
from PIL import Image

from app.core.exceptions import AppException
from tests.phase_mocks.handoffs import PROTECTED_EVIDENCE
from tests.phase_mocks.phase2 import (
    ORIGINAL,
    PHONE,
    PRIVATE_NOTE,
    REDACTED,
    ROOM,
    TEXT,
    USER,
    image_phase,
    ocr_row,
)


@pytest.mark.anyio
@pytest.mark.parametrize("image_format", ["PNG", "JPEG", "WEBP"])
async def test_image_publishes_only_verified_evidence_and_raster(
    image_format: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    phase = image_phase(monkeypatch, image_format=image_format)
    result = await phase.service.redact_image(ORIGINAL)
    assert (result.source_file_id, result.redacted_file_id) == (TEXT, REDACTED)
    assert (result.width, result.height, result.total_lines, result.redacted_lines) == (
        180,
        60,
        2,
        1,
    )
    phase.storage.load.assert_awaited_once_with("fixture/source")

    evidence, raster = (call.kwargs for call in phase.save_file.await_args_list)
    assert evidence["user_id"] == raster["user_id"] == USER
    assert evidence["mime_type"] == "text/plain" and evidence["file_type"] == "text"
    assert evidence["data"].decode() == evidence["parsed_content"] == PROTECTED_EVIDENCE
    assert PHONE not in evidence["parsed_content"]
    assert (raster["mime_type"], raster["file_type"]) == ("image/png", "image")
    assert raster["data"] == phase.recognize.await_args_list[1].args[0]
    assert phase.recognize.await_count == 2
    with Image.open(io.BytesIO(raster["data"])) as picture:
        assert picture.format == "PNG"
        assert not picture.info
        assert picture.getpixel((172, 52)) == (255, 255, 255)
        assert picture.crop((4, 32, 165, 47)).getextrema() == ((0, 0), (0, 0), (0, 0))
        assert any(picture.crop((4, 4, 165, 19)).convert("L").histogram()[:100])
    assert PRIVATE_NOTE.encode() not in raster["data"]

    phase.database.add.assert_called_once()
    record = phase.database.add.call_args.args[0]
    assert (record.conversation_id, record.original_id, record.text_id, record.redacted_id) == (
        ROOM,
        ORIGINAL,
        TEXT,
        REDACTED,
    )
    phase.database.flush.assert_awaited_once_with()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("ocr_results", "code"),
    [
        ([[ocr_row(PHONE, 32, score=0.84)]], "OCR_UNCERTAIN"),
        ([[ocr_row("15000", 4), ocr_row(PHONE, 32)], []], "OCR_UNCERTAIN"),
        ([[ocr_row("15000", 4), ocr_row(PHONE, 32)], [ocr_row(PHONE, 32)]], "PROTECTION_BLOCKED"),
    ],
    ids=["uncertain-input", "missing-safe-line-on-rescan", "residual-private-value"],
)
async def test_failed_verification_never_publishes_a_file_or_record(
    ocr_results: list[list[dict[str, Any]]], code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    phase = image_phase(monkeypatch, ocr_results=ocr_results)
    with pytest.raises(AppException) as caught:
        await phase.service.redact_image(ORIGINAL)
    assert caught.value.code == code
    assert phase.recognize.await_count == len(ocr_results)
    phase.save_file.assert_not_awaited()
    phase.database.add.assert_not_called()
    phase.database.flush.assert_not_awaited()


@pytest.mark.anyio
async def test_cancel_during_rescan_keeps_both_outputs_unpublished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    phase = image_phase(monkeypatch)
    rescan_started = asyncio.Event()
    input_rows = [ocr_row("15000", 4), ocr_row(PHONE, 32)]

    async def hold_rescan(data: bytes) -> list[dict[str, Any]]:
        if phase.recognize.await_count == 1:
            return input_rows
        rescan_started.set()
        return await asyncio.Future[list[dict[str, Any]]]()

    phase.recognize.side_effect = hold_rescan
    async with asyncio.timeout(5):
        job = asyncio.create_task(phase.service.redact_image(ORIGINAL))
        try:
            await rescan_started.wait()
        finally:
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
    assert phase.recognize.await_count == 2
    phase.save_file.assert_not_awaited()
    phase.database.add.assert_not_called()
    phase.database.flush.assert_not_awaited()
