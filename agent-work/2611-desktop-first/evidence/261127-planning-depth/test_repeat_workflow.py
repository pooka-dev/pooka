"""Reproduce repeat-workflow behavior using the product API, a fake portal and disposable SQLite.

Run from backend with PYTHONPATH=. and pytest. Real browser collection is replaced by Capture.
"""

from datetime import UTC, datetime
from importlib.resources import files

import pytest
from app.db.models import Message
from app.services.documents.facade import XLSX
from app.services.documents.ooxml import inspect_target, patch
from app.services.file_upload import FileUploadService
from app.services.monitoring import service
from app.services.monitoring.browser import Capture
from tests.test_monitoring import database  # noqa: F401  # schedule_api fixture dependency
from tests.test_schedule_product_e2e import schedule_api  # noqa: F401


@pytest.fixture
def anyio_backend():
    return "asyncio"


def value_in(workbook, cell):
    return inspect_target(workbook, "Sheet1", cell).expected_value


async def download(client, file_id):
    response = await client.get(f"/api/v1/files/{file_id}")
    assert response.status_code == 200, response.text
    return response.content


async def add_room_workbook(factory, room, data):
    async with factory.begin() as db:
        message = Message(conversation_id=room.id, role="user", content="시험용 현황표")
        db.add(message)
        await db.flush()
        book = await FileUploadService(db).upload(
            user_id=room.user_id,
            file_data=data,
            filename="현황표.xlsx",
            content_type=XLSX,
        )
        book.message_id = message.id
        return str(book.id)


async def run_occurrence(factory, client, monitors, rule_id, *, capture_text=None):
    path = f"{monitors}/{rule_id}"
    response = await client.post(path + "/run")
    assert response.status_code == 200, response.text
    async with factory.begin() as db:
        job = await service.claim_job(db, datetime.now(UTC))
    assert job is not None
    if capture_text is None:
        await service.run_job(job, factory.begin)
    else:
        async with factory.begin() as db:
            await service.publish(db, job[0], Capture("COLLECTED", capture_text))
    history = await client.get(path + "/history")
    assert history.status_code == 200, history.text
    return next(row for row in history.json() if row["id"] == str(job[0]))


async def register_fixed_change(client, monitors, source_id, workbook_id):
    task = {
        "kind": "modify",
        "instruction": "견적 정정",
        "source_id": source_id,
        "change": {
            "workbook_id": workbook_id,
            "sheet": "Sheet1",
            "cell": "B4",
            "value": 15000,
        },
    }
    proposal = await client.post(
        monitors + "/proposals",
        json={"name": "견적 정정", "url": "", "interval_minutes": 1440, "task": task},
    )
    assert proposal.status_code == 201, proposal.text
    saved = await client.post(f"{monitors}/proposals/{proposal.json()['id']}/confirm")
    assert saved.status_code == 200, saved.text
    return saved.json()["id"]


async def approve(
    client, documents, run_id, base_version_id, *, confirm_unverified=False
):
    response = await client.post(
        f"{documents}/{run_id}/approve",
        json={
            "base_version_id": base_version_id,
            "confirm_unverified": confirm_unverified,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_current"]
    return response.json()["draft_file_id"]


async def approve_new_notice(client, documents, workbook_id, source_id, expected_base):
    started = await client.post(
        documents,
        json={
            "workbook_id": workbook_id,
            "source_id": source_id,
            "sheet": "Sheet1",
            "cell": "B4",
        },
    )
    assert started.status_code == 201, started.text
    run = started.json()
    assert run["base_version_id"] == expected_base
    proposal = await client.post(
        f"{documents}/{run['id']}/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": 18000,
                    "basis": "direct",
                    "evidence_refs": [run["evidence"][0]["evidence_ref"]],
                }
            ],
        },
    )
    assert proposal.status_code == 200, proposal.text
    return await approve(
        client, documents, run["id"], expected_base, confirm_unverified=True
    )


@pytest.mark.anyio
async def test_repeat_workflow(schedule_api):  # noqa: F811
    factory, room, client, monitors = schedule_api
    documents = f"/api/v1/conversations/{room.id}/documents/runs"
    original = files("tests").joinpath("fixtures/documents/master.xlsx").read_bytes()
    original_id = await add_room_workbook(factory, room, original)
    rules = await client.get(monitors)
    assert rules.status_code == 200, rules.text
    (web_rule,) = rules.json()

    # Confirm the baseline and the first changed notice, then approve the matching cell draft.
    initial = await run_occurrence(
        factory, client, monitors, web_rule["id"], capture_text="12000"
    )
    first = await run_occurrence(
        factory, client, monitors, web_rule["id"], capture_text="15000"
    )
    assert initial["status"] == "BASELINE_SAVED"
    assert first["status"] == "CHANGED"
    modify_rule = await register_fixed_change(
        client, monitors, first["source_file_id"], original_id
    )
    change = await run_occurrence(factory, client, monitors, modify_rule)
    assert change["status"] == "DOCUMENT_DRAFT_READY"
    version_id = await approve(
        client, documents, change["document_run_id"], original_id
    )
    approved = await download(client, version_id)
    assert value_in(approved, "B4") == 15000

    # The initial upload is readable. The only approved run points to the new version.
    original_download = await download(client, original_id)
    assert original_download == original
    assert value_in(original_download, "B4") == 12000
    history = await client.get(documents)
    assert history.status_code == 200, history.text
    assert [(row["draft_file_id"], row["is_current"]) for row in history.json()] == [
        (version_id, True)
    ]
    initial_restore = await client.post(
        f"{documents}/{original_id}/restore", json={"base_version_id": version_id}
    )
    assert initial_restore.status_code == 404, initial_restore.text

    # The new portal price is saved in the same room. The existing modification rule keeps 15000.
    later = await run_occurrence(
        factory, client, monitors, web_rule["id"], capture_text="18000"
    )
    assert later["status"] == "CHANGED"
    assert later["source_file_id"] != first["source_file_id"]
    assert later["document_run_id"] is None
    assert await download(client, later["source_file_id"]) == b"18000"
    repeated = await run_occurrence(factory, client, monitors, modify_rule)
    assert repeated["status"] == "SKIPPED_NO_CHANGE"
    assert repeated["document_run_id"] is None
    history = await client.get(documents)
    assert history.status_code == 200, history.text
    assert [row["draft_file_id"] for row in history.json()] == [version_id]

    # Edit a downloaded approved copy outside the app and upload it under the same name.
    edited = patch(approved, inspect_target(approved, "Sheet1", "A4"), "외부편집")
    edited_id = await add_room_workbook(factory, room, edited)
    assert edited_id != original_id
    await approve_new_notice(
        client, documents, edited_id, later["source_file_id"], edited_id
    )

    current = await client.get(documents, params={"current_only": "true"})
    assert current.status_code == 200, current.text
    heads = current.json()
    assert len(heads) == 2
    assert {head["workbook_filename"] for head in heads} == {"현황표.xlsx"}
    cells_by_workbook = {}
    for head in heads:
        workbook = await download(client, head["draft_file_id"])
        cells_by_workbook[head["workbook_id"]] = (
            value_in(workbook, "A4"),
            value_in(workbook, "B4"),
        )
    assert cells_by_workbook == {
        original_id: ("가상거래처", 15000),
        edited_id: ("외부편집", 18000),
    }

    # Apply the later notice to the original workbook too. The fixed rule still uses the first notice.
    corrected = await approve_new_notice(
        client, documents, original_id, later["source_file_id"], version_id
    )
    reverse = await run_occurrence(factory, client, monitors, modify_rule)
    assert reverse["status"] == "DOCUMENT_DRAFT_READY"
    response = await client.get(f"{documents}/{reverse['document_run_id']}")
    assert response.status_code == 200, response.text
    proposed = response.json()
    assert proposed["base_version_id"] == corrected
    assert proposed["source_id"] == first["source_file_id"]
    assert value_in(await download(client, proposed["draft_file_id"]), "B4") == 15000
    current = await client.get(documents, params={"current_only": "true"})
    assert current.status_code == 200, current.text
    head = next(row for row in current.json() if row["workbook_id"] == original_id)
    assert head["draft_file_id"] == corrected
    assert value_in(await download(client, head["draft_file_id"]), "B4") == 18000


@pytest.mark.anyio
async def test_fixed_change_proposes_again_after_rejection(schedule_api):  # noqa: F811
    """Capture the fixed-value schedule's behavior on 2026-11-27 for the PL-008 comparison."""
    factory, room, client, monitors = schedule_api
    documents = f"/api/v1/conversations/{room.id}/documents/runs"
    original = files("tests").joinpath("fixtures/documents/master.xlsx").read_bytes()
    workbook_id = await add_room_workbook(factory, room, original)
    rules = await client.get(monitors)
    assert rules.status_code == 200, rules.text
    (web_rule,) = rules.json()
    await run_occurrence(
        factory, client, monitors, web_rule["id"], capture_text="12000"
    )
    notice = await run_occurrence(
        factory, client, monitors, web_rule["id"], capture_text="15000"
    )
    assert notice["status"] == "CHANGED"
    rule = await register_fixed_change(
        client, monitors, notice["source_file_id"], workbook_id
    )

    first = await run_occurrence(factory, client, monitors, rule)
    assert first["status"] == "DOCUMENT_DRAFT_READY"
    rejected = await client.post(f"{documents}/{first['document_run_id']}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"
    second = await run_occurrence(factory, client, monitors, rule)
    assert second["status"] == "DOCUMENT_DRAFT_READY"
    assert first["document_run_id"] != second["document_run_id"]

    history = await client.get(documents)
    assert history.status_code == 200, history.text
    rows = history.json()
    assert len(rows) == 2
    assert {row["id"]: row["status"] for row in rows} == {
        first["document_run_id"]: "REJECTED",
        second["document_run_id"]: "DRAFT_READY",
    }
    for row in rows:
        assert row["source_id"] == notice["source_file_id"]
        assert row["base_version_id"] == workbook_id
        assert value_in(await download(client, row["draft_file_id"]), "B4") == 15000
    assert rows[0]["draft_file_id"] != rows[1]["draft_file_id"]
    current = await client.get(documents, params={"current_only": "true"})
    assert current.status_code == 200, current.text
    assert current.json() == []
    assert value_in(await download(client, workbook_id), "B4") == 12000
