"""Reproduce the 2026-11-27 approval behavior using synthetic files and disposable SQLite.

A correction leaves the original draft approvable. Overlapping approvals of the same draft
return 200 and 409; a later retry returns 200. Rejection prevents a subsequent approval.
The overlap probe synchronizes two ASGI requests immediately before the real SQLite update.

Run this probe explicitly from backend/ with pytest -p tests.conftest. Its filename keeps
these historical observations out of default discovery when the approval contract changes.
"""

import asyncio
from hashlib import sha256

import pytest
from app.api.deps import get_current_user
from app.main import app
from app.repositories import document as repository

pytest_plugins = ("tests.test_document_workflow", "tests.test_corpus_document_runtime")
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def proposal(run, value):
    reference = next(
        e["evidence_ref"] for e in run["evidence"] if e["text"] == str(value)
    )
    return {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "target_ref": run["targets"][0]["target_ref"],
                "value": value,
                "evidence_refs": [reference],
            }
        ],
    }


@pytest.fixture
async def draft(workflow):
    client, path, request, _, _ = workflow
    upload = await client.post(
        "/api/v1/files/upload",
        files={"file": ("synthetic.txt", b"15000\n16000", "text/plain")},
    )
    assert upload.status_code == 201
    start = await client.post(path, json={**request, "source_id": upload.json()["id"]})
    assert start.status_code == 201
    run = start.json()
    url = f"{path}/{run['id']}"
    ready = await client.post(f"{url}/propose", json=proposal(run, 15000))
    assert ready.status_code == 200 and ready.json()["status"] == "DRAFT_READY"
    return ready.json(), url, {"base_version_id": run["base_version_id"]}


async def download_hash(client, file_id):
    response = await client.get(f"/api/v1/files/{file_id}")
    assert response.status_code == 200
    return sha256(response.content).hexdigest()


async def current_files(client, path):
    response = await client.get(path, params={"current_only": "true"})
    assert response.status_code == 200
    return [run["draft_file_id"] for run in response.json()]


async def test_original_draft_can_win_after_correction(workflow, draft, monkeypatch):
    client, path, _, other_user, other_room = workflow
    original, url, approval = draft
    corrected = await client.post(f"{url}/correct", json=proposal(original, 16000))
    assert corrected.status_code == 201 and corrected.json()["status"] == "DRAFT_READY"
    assert original["draft_file_id"] != corrected.json()["draft_file_id"]
    other_route = (
        f"/api/v1/conversations/{other_room.id}/documents/runs/{original['id']}/approve"
    )
    assert (await client.post(other_route, json=approval)).status_code == 404

    original_file = original["draft_file_id"]
    original_hash = await download_hash(client, original_file)
    first = await client.post(f"{url}/approve", json=approval)
    retry = await client.post(f"{url}/approve", json=approval)
    revised = await client.post(
        f"{path}/{corrected.json()['id']}/approve", json=approval
    )
    assert (first.status_code, retry.status_code, revised.status_code) == (
        200,
        200,
        409,
    )
    assert (
        first.json()["draft_file_id"] == retry.json()["draft_file_id"] == original_file
    )
    assert await download_hash(client, original_file) == original_hash
    assert await current_files(client, path) == [original_file]
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: other_user)
    assert (await client.post(f"{url}/approve", json=approval)).status_code == 404


async def test_repeated_rejection_blocks_approval(workflow, draft):
    client, path, _, _, _ = workflow
    _, url, approval = draft
    for _ in range(2):
        rejected = await client.post(f"{url}/reject")
        assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
    assert (await client.post(f"{url}/approve", json=approval)).status_code == 409
    assert await current_files(client, path) == []


async def test_overlapping_approvals_publish_once_and_one_reports_conflict(
    workflow, draft, monkeypatch
):
    client, path, _, _, _ = workflow
    original, url, approval = draft
    publish = repository.publish
    barrier = asyncio.Barrier(2)

    async def publish_together(*args, **kwargs):
        await asyncio.wait_for(barrier.wait(), timeout=10)
        return await publish(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(repository, "publish", publish_together)
        responses = await asyncio.gather(
            client.post(f"{url}/approve", json=approval),
            client.post(f"{url}/approve", json=approval),
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    retry = await client.post(f"{url}/approve", json=approval)
    assert (
        retry.status_code == 200
        and retry.json()["draft_file_id"] == original["draft_file_id"]
    )
    assert await current_files(client, path) == [original["draft_file_id"]]
