"""Replay the 2026-11-27 same-value observation. The assertions describe the pre-change API.

The proposed product behavior is to skip these drafts. Run this diagnostic explicitly
from backend with pytest -p tests.conftest -p no:cacheprovider.
"""

import pytest
from tests.test_corpus_document_runtime import entity_binding

pytest_plugins = ("tests.test_document_workflow", "tests.test_corpus_document_runtime")


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def propose_price(client, path, run):
    evidence = next(
        item
        for item in run["evidence"]
        if item["text"] == "17000"
        and item["column_header"] == "견적액"
        and item["row_key"] == "V-001"
    )
    change = {
        "op": "set_cell_value",
        "target_ref": run["targets"][0]["target_ref"],
        "value": 17000,
        "basis": "direct",
        "evidence_refs": [evidence["evidence_ref"]],
    }
    response = await client.post(
        path + "/propose", json={"schema_version": 1, "changes": [change]}
    )
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["status"] == "DRAFT_READY"
    assert draft["changes"][0]["grounding"] == "verified"
    return draft


async def download(client, file_id):
    response = await client.get("/api/v1/files/" + file_id)
    assert response.status_code == 200
    return response.content


@pytest.mark.anyio
async def test_repeated_price_can_publish_a_byte_identical_file(product_run, workflow):
    client, first_path, initial, _ = product_run
    _, runs, template, *_ = workflow
    first = await propose_price(client, first_path, initial)
    approved = await client.post(
        first_path + "/approve", json={"base_version_id": initial["base_version_id"]}
    )
    assert approved.status_code == 200
    head = approved.json()["draft_file_id"]
    assert head == first["draft_file_id"]
    approved_bytes = await download(client, head)

    binding, _ = entity_binding()
    request = {**template, "source_id": initial["source_id"], "entity_binding": binding}
    drafts = []
    for _ in range(2):
        started = await client.post(runs, json=request)
        assert started.status_code == 201
        run = started.json()
        assert run["base_version_id"] == head
        assert run["targets"][0]["expected_value"] == 17000
        path = f"{runs}/{run['id']}"
        draft = await propose_price(client, path, run)
        assert await download(client, draft["draft_file_id"]) == approved_bytes
        drafts.append((path, draft["draft_file_id"]))
    assert len({head, drafts[0][1], drafts[1][1]}) == 3
    chosen_path, chosen_file = drafts[1]
    published = await client.post(
        chosen_path + "/approve", json={"base_version_id": head}
    )
    assert published.status_code == 200
    assert (
        published.json()["is_current"]
        and published.json()["draft_file_id"] == chosen_file
    )
