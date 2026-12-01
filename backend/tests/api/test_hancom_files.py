"""Exercise Hancom uploads through the chat attachment API."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import quote
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.main import app
from app.services import file_upload
from app.services.file_storage import LocalFileStorage

FILES = "/api/v1/files"
INPUT = b"Hancom document fixture"
MARKDOWN = "# 한글 문서\n\n본문입니다."


@pytest.fixture
def saved_uploads(tmp_path, monkeypatch):
    storage = LocalFileStorage(tmp_path)
    user = SimpleNamespace(id=uuid4())
    saved = {}

    async def create(_db, **fields):
        upload = SimpleNamespace(id=uuid4(), **fields)
        saved[upload.id] = upload
        return upload

    async def get_by_id(_db, file_id):
        return saved.get(file_id)

    async def session():
        # Repository rows stay in the fixture, while filesystem commits use real session events.
        async with AsyncSession() as db, db.begin():
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db_session, session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setattr(file_upload, "get_file_storage", lambda: storage)
    monkeypatch.setattr(file_upload.chat_file_repo, "create", create)
    monkeypatch.setattr(file_upload.chat_file_repo, "get_by_id", get_by_id)
    return saved


@pytest.fixture
def extractor(monkeypatch) -> AsyncMock:
    extract = AsyncMock(return_value=MARKDOWN)
    monkeypatch.setattr(file_upload, "extract_hancom_text", extract)
    return extract


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("filename", "content_type", "file_type", "canonical_mime"),
    [
        ("보고서.HWP", "application/octet-stream", "hwp", "application/x-hwp"),
        ("보고서.hwp", "application/haansofthwp", "hwp", "application/x-hwp"),
        ("보고서.hwpx", "application/vnd.hancom.hwpx", "hwpx", "application/hwp+zip"),
        ("보고서.HWPX", "application/zip", "hwpx", "application/hwp+zip"),
    ],
)
async def test_hancom_upload_extracts_text_and_downloads_original(
    client: AsyncClient,
    saved_uploads,
    extractor: AsyncMock,
    filename: str,
    content_type: str,
    file_type: str,
    canonical_mime: str,
) -> None:
    response = await client.post(f"{FILES}/upload", files={"file": (filename, INPUT, content_type)})

    assert response.status_code == 201, response.text
    result = response.json()
    assert result["filename"] == filename
    assert result["file_type"] == file_type
    assert result["mime_type"] == canonical_mime
    extractor.assert_awaited_once_with(INPUT, file_type)
    assert next(iter(saved_uploads.values())).parsed_content == MARKDOWN
    assert result["parsed_text"] == MARKDOWN

    original = await client.get(f"{FILES}/{result['id']}?disposition=attachment")
    assert original.status_code == 200, original.text
    assert original.content == INPUT
    assert original.headers["content-type"] == canonical_mime
    assert (
        original.headers["content-disposition"] == f"attachment; filename*=utf-8''{quote(filename)}"
    )


@pytest.mark.anyio
async def test_hancom_upload_accepts_a_missing_part_content_type(
    client: AsyncClient, saved_uploads, extractor: AsyncMock
) -> None:
    # HTTPX guesses a part Content-Type for its `files` argument. Send the part
    # directly to model browsers that omit it.
    response = await client.post(
        f"{FILES}/upload",
        content=(
            b'--upload\r\nContent-Disposition: form-data; name="file"; filename="report.hwpx"\r\n\r\n'
            + INPUT
            + b"\r\n--upload--\r\n"
        ),
        headers={"Content-Type": "multipart/form-data; boundary=upload"},
    )

    assert response.status_code == 201, response.text
    assert response.json()["mime_type"] == "application/hwp+zip"
    extractor.assert_awaited_once_with(INPUT, "hwpx")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("file.bin", "application/octet-stream"),
        ("report.hwp", "application/zip"),
        ("report.hwpx", "application/x-hwp"),
    ],
)
async def test_hancom_mime_exceptions_are_limited_to_matching_extensions(
    client: AsyncClient, saved_uploads, extractor: AsyncMock, filename: str, content_type: str
) -> None:
    response = await client.post(f"{FILES}/upload", files={"file": (filename, INPUT, content_type)})

    assert response.status_code == 400, response.text
    assert not saved_uploads
    extractor.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("enabled", "message_fragment"), [(False, "disabled"), (True, "requires kordoc")]
)
async def test_hancom_upload_returns_an_error_when_kordoc_is_unavailable(
    client: AsyncClient,
    saved_uploads,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    enabled: bool,
    message_fragment: str,
) -> None:
    monkeypatch.setattr(settings, "KORDOC_ENABLED", enabled)
    monkeypatch.setattr(settings, "KORDOC_DIR", str(tmp_path / "missing-kordoc"))
    response = await client.post(
        f"{FILES}/upload", files={"file": ("report.hwp", INPUT, "application/x-hwp")}
    )

    assert response.status_code == 503, response.text
    assert message_fragment in response.json()["error"]["message"].lower()
    assert not saved_uploads


@pytest.mark.anyio
async def test_hancom_upload_does_not_save_on_parse_failure(
    client: AsyncClient, saved_uploads, extractor: AsyncMock
) -> None:
    extractor.side_effect = BadRequestError(message="Could not parse the Hancom document")
    response = await client.post(
        f"{FILES}/upload", files={"file": ("report.hwp", INPUT, "application/x-hwp")}
    )

    assert response.status_code == 400, response.text
    assert response.json()["error"]["message"] == "Could not parse the Hancom document"
    assert not saved_uploads
