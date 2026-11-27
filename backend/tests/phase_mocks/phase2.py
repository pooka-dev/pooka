"""In-memory neighbors for the real image → protected evidence service."""

import io
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from PIL import Image, ImageDraw, PngImagePlugin
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_file import ChatFile
from app.services import protected_runtime
from app.services.documents import facade, images
from app.services.file_storage import BaseFileStorage

ORIGINAL = UUID(int=301)
TEXT = UUID(int=302)
REDACTED = UUID(int=303)
ROOM = UUID(int=304)
USER = UUID(int=305)
PHONE = "010-0000-9876"
PRIVATE_NOTE = "phase2-private-image-note"


def ocr_row(text: str, top: int, *, score: float = 1.0) -> dict[str, Any]:
    return {
        "points": [[4, top], [165, top], [165, top + 15], [4, top + 15]],
        "text": text,
        "score": score,
    }


def source_image(image_format: str) -> bytes:
    image = Image.new("RGB", (180, 60), "white")
    draw = ImageDraw.Draw(image)
    draw.text((6, 5), "15000", fill="black")
    draw.text((6, 33), PHONE, fill="black")
    # A colored area outside both OCR boxes must never reach the redacted artifact.
    draw.rectangle((170, 50, 176, 57), fill="red")
    stream = io.BytesIO()
    if image_format == "PNG":
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Comment", PRIVATE_NOTE)
        image.save(stream, "PNG", pnginfo=metadata)
    else:
        image.save(stream, image_format)
    return stream.getvalue()


@dataclass
class ImagePhase:
    service: facade.DocumentService
    database: AsyncMock
    storage: AsyncMock
    save_file: AsyncMock
    recognize: AsyncMock


def image_phase(
    monkeypatch: pytest.MonkeyPatch,
    *,
    image_format: str = "PNG",
    ocr_results: list[list[dict[str, Any]]] | None = None,
) -> ImagePhase:
    database = AsyncMock(spec_set=AsyncSession)
    storage = AsyncMock(spec_set=BaseFileStorage)
    storage.load.return_value = source_image(image_format)
    monkeypatch.setattr(facade, "get_file_storage", lambda: storage)
    service = facade.DocumentService(database, ROOM, USER)
    monkeypatch.setattr(
        service.files,
        "get_user_file",
        AsyncMock(
            return_value=ChatFile(id=ORIGINAL, file_type="image", storage_path="fixture/source")
        ),
    )
    save_file = AsyncMock(side_effect=[ChatFile(id=TEXT), ChatFile(id=REDACTED)])
    monkeypatch.setattr(service.files, "save_file", save_file)
    monkeypatch.setattr(protected_runtime, "room_dictionary", AsyncMock(return_value=({}, {})))
    # The OCR model and NER model are fixture boundaries. Pillow, masking and output verification are real.
    monkeypatch.setattr(
        images,
        "find_spec",
        lambda name: True if name in {"rapidocr", "onnxruntime"} else find_spec(name),
    )
    monkeypatch.setattr(images, "ner_spans", Mock(return_value=[]))
    if ocr_results is None:
        amount = ocr_row("15000", 4)
        ocr_results = [[amount, ocr_row(PHONE, 32)], [amount]]
    recognize = AsyncMock(side_effect=ocr_results)
    monkeypatch.setattr(images, "recognize", recognize)
    return ImagePhase(service, database, storage, save_file, recognize)
