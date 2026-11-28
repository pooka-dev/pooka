"""Verify that image evidence reaches the real prompt without masked originals."""

import io
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.services.documents import images
from app.services.protected_runtime import engines
from tests.test_document_workflow import workflow as workflow

_FIXTURE = Path(__file__).parent / "fixtures" / "documents" / "notice-image.png"
_PHONE = "010-0000-9876"


@pytest.fixture
def image_rows():
    # Synthetic OCR boxes. The raster and redaction code are still the real product code.
    lines = [
        {"points": [[8, 8], [90, 8], [90, 34], [8, 34]], "text": "15000", "score": 1},
        {
            "points": [[10, 45], [145, 45], [145, 68], [10, 68]],
            "text": "전화 " + _PHONE,
            "score": 1,
        },
        {
            "points": [[10, 70], [145, 70], [145, 95], [10, 95]],
            "text": "재확인 " + _PHONE,
            "score": 1,
        },
    ]
    calls = []

    async def recognize(data):
        calls.append(data)
        return lines if len(calls) == 1 else lines[:1]

    return calls, recognize


@pytest.mark.anyio
async def test_redacted_image_http_raster_and_prompt_do_not_expose_masked_original(
    workflow, image_rows, monkeypatch
) -> None:
    from PIL import Image

    client, runs, request, *_ = workflow
    calls, recognize = image_rows
    monkeypatch.setattr(images, "find_spec", lambda _: True)
    monkeypatch.setattr(images, "recognize", recognize)
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic-in-process")
    upload = await client.post(
        "/api/v1/files/upload",
        files={"file": ("source.png", _FIXTURE.read_bytes(), "image/png")},
    )
    assert upload.status_code == 201
    report = await client.post(
        runs.removesuffix("/runs") + "/image-redactions", json={"image_id": upload.json()["id"]}
    )
    assert report.status_code == 201, report.text
    ids = report.json()
    redacted = await client.get("/api/v1/files/" + ids["redacted_file_id"])
    assert len(calls) == 2 and calls[-1] == redacted.content
    with Image.open(io.BytesIO(redacted.content)) as picture:
        assert picture.getpixel((25, 55)) == (0, 0, 0)
        assert picture.getpixel((25, 85)) == (0, 0, 0)

    protected = (await client.get("/api/v1/files/" + ids["source_file_id"])).text
    assert _PHONE not in protected
    assert protected.count("[IMAGE_VALUE_1]") == 2
    run = await client.post(runs, json={**request, "source_id": ids["source_file_id"]})
    assert run.status_code == 201, run.text
    data = run.json()
    preview = await client.post(
        runs + "/" + data["id"] + "/preview",
        json={
            "engine": "local",
            "evidence_refs": [line["evidence_ref"] for line in data["evidence"]],
        },
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()["body"]
    assert "[IMAGE_VALUE_1]" in body and _PHONE not in body
    assert "data:image" not in body
    assert "[IMAGE_VALUE_" in json.dumps(preview.json()["payload"])
    transmitted = []

    async def completion(url, headers, payload):
        transmitted.append(payload)
        proposal = {
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": data["targets"][0]["target_ref"],
                    "value": 15000,
                    "evidence_refs": [data["evidence"][0]["evidence_ref"]],
                }
            ],
        }
        return json.dumps(proposal), {}

    monkeypatch.setattr(engines, "completion", completion)
    executed = await client.post(
        runs + "/" + data["id"] + "/execute",
        json={
            "engine": "local",
            "evidence_refs": [line["evidence_ref"] for line in data["evidence"]],
            "preview_id": preview.json()["preview_id"],
        },
    )
    assert executed.status_code == 200, executed.text
    assert len(transmitted) == 1 and b"[IMAGE_VALUE_1]" in transmitted[0]
    assert _PHONE.encode() not in transmitted[0] and b"data:image" not in transmitted[0]


@pytest.mark.anyio
async def test_residual_ocr_blocks_image_before_publication(
    workflow, image_rows, monkeypatch
) -> None:
    client, runs, *_ = workflow
    calls, initial_ocr = image_rows

    async def recognize(data):
        await initial_ocr(data)
        return [{"points": [[10, 45], [145, 45], [145, 68], [10, 68]], "text": _PHONE, "score": 1}]

    monkeypatch.setattr(images, "find_spec", lambda _: True)
    monkeypatch.setattr(images, "recognize", recognize)
    upload = await client.post(
        "/api/v1/files/upload",
        files={"file": ("source.png", _FIXTURE.read_bytes(), "image/png")},
    )
    report = await client.post(
        runs.removesuffix("/runs") + "/image-redactions", json={"image_id": upload.json()["id"]}
    )
    assert report.status_code == 422 and len(calls) == 2
    assert "redacted_file_id" not in report.json()


@pytest.mark.anyio
async def test_empty_rescan_when_text_was_copied_refuses_output(image_rows, monkeypatch) -> None:
    calls, initial_ocr = image_rows

    async def recognize(data):
        rows = await initial_ocr(data)
        return rows if len(calls) == 1 else []

    monkeypatch.setattr(images, "find_spec", lambda _: True)
    monkeypatch.setattr(images, "recognize", recognize)
    from app.core.exceptions import BadRequestError

    with pytest.raises(BadRequestError):
        await images.process_image(_FIXTURE.read_bytes(), {}, {}, verify_output=True)
    assert len(calls) == 2
