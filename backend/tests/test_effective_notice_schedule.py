"""Replay effective-notice cases through the current fixed-value schedule entry points."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Conversation
from app.db.models.monitor import MonitorRun
from app.repositories.document import head
from app.services.documents.facade import XLSX
from app.services.documents.ooxml import inspect_target
from app.services.file_storage import get_file_storage
from app.services.monitoring import proposals, service
from tests.test_monitoring import database  # noqa: F401
from tests.test_schedule_product_e2e import schedule_api as base_schedule_api  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
NOTICES = FIXTURES / "schedule" / "effective-notices"
FIXED_SCHEDULE = FIXTURES / "schedule" / "effective-notice-fixed-schedule.json"
WORKBOOK = FIXTURES / "documents" / "master.xlsx"
FIRST_DUE = datetime(2031, 1, 30, 15, 30, tzinfo=UTC)  # Jan 31, 00:30 in Seoul.
NEXT_DUE = FIRST_DUE + timedelta(days=1)
YEAR_END_DUE = datetime(2030, 12, 30, 15, 30, tzinfo=UTC)

ScheduleAPI = tuple[async_sessionmaker[AsyncSession], Conversation, AsyncClient, str]


@pytest.fixture
async def notice_api(
    base_schedule_api: ScheduleAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> ScheduleAPI:
    _, _, client, path = base_schedule_api
    default_rule = (await client.get(path)).json()[0]["id"]
    response = await client.patch(f"{path}/{default_rule}", json={"enabled": False})
    assert response.status_code == 200, response.text
    monkeypatch.setattr(proposals, "utc_now", lambda: FIRST_DUE - timedelta(hours=1))
    return base_schedule_api


async def attach(api: ScheduleAPI, *paths: Path) -> dict[str, UUID]:
    _, _, client, root = api
    files = {}
    for path in paths:
        content_type = XLSX if path.suffix == ".xlsx" else "text/plain"
        upload = await client.post(
            root + "/task-sources",
            files={"file": (path.name, path.read_bytes(), content_type)},
        )
        assert upload.status_code == 201, upload.text
        files[path.stem] = UUID(upload.json()["id"])

    return files


def fixed_proposal(book: UUID, source: UUID, value: int) -> dict[str, Any]:
    payload = json.loads(FIXED_SCHEDULE.read_text(encoding="utf-8"))
    payload["task"]["source_id"] = str(source)
    payload["task"]["change"].update(workbook_id=str(book), value=value)
    return payload


def effective_proposal(book: UUID, *candidates: UUID) -> dict[str, Any]:
    payload = json.loads(FIXED_SCHEDULE.read_text(encoding="utf-8"))
    task = payload["task"]
    del task["source_id"]
    task.pop("change")
    task["notice_scope"] = {
        "origin": "합성 구매 포털",
        "vendor": "가상 제비 공급",
        "targets": [{"item": "T-17", "sheet": "Sheet1", "cell": "B4"}],
        "source_ids": [str(candidate) for candidate in candidates],
        "workbook_id": str(book),
    }
    return payload


async def register(api: ScheduleAPI, payload: dict[str, Any]) -> dict[str, Any]:
    _, _, client, path = api
    proposal = await client.post(path + "/proposals", json=payload)
    assert proposal.status_code == 201, proposal.text
    response = await client.post(f"{path}/proposals/{proposal.json()['id']}/confirm")
    assert response.status_code == 200, response.text
    return response.json()


async def run_at(api: ScheduleAPI, rule_id: str, due: datetime) -> dict[str, Any]:
    factory, _, client, path = api
    async with factory.begin() as db:
        assert await service.advance_due(db, due) == 1
        job = await service.claim_job(db, datetime.now(UTC))
        assert job is not None
        run = await db.get(MonitorRun, job[0])
        assert run is not None
        assert (run.rule_id, run.occurrence) == (UUID(rule_id), due.isoformat())
    await service.run_job(job, factory.begin)
    await service.run_job(job, factory.begin)
    history = await client.get(f"{path}/{rule_id}/history")
    assert history.status_code == 200, history.text
    return next(row for row in history.json() if row["id"] == str(job[0]))


async def current_version(api: ScheduleAPI, workbook_id: UUID) -> UUID:
    factory, room, _, _ = api
    async with factory.begin() as db:
        return await head(db, room.id, workbook_id)


@pytest.mark.anyio
async def test_schedule_proposal_accepts_one_room_source_and_rejects_source_ids(
    notice_api: ScheduleAPI,
) -> None:
    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "previous.txt", NOTICES / "current.txt")
    payload = fixed_proposal(files["master"], files["previous"], 13000)
    assert (await client.post(path + "/proposals", json=payload)).status_code == 201
    task = payload["task"]
    alternatives = [str(files["previous"]), str(files["current"])]
    for keep_single in (True, False):
        multiple = {**task, "source_ids": alternatives}
        if not keep_single:
            del multiple["source_id"]
        rejected = await client.post(path + "/proposals", json={**payload, "task": multiple})
        assert rejected.status_code == 422, rejected.text
        assert [(detail["loc"], detail["type"]) for detail in rejected.json()["detail"]] == [
            (["body", "task", "source_ids"], "extra_forbidden")
        ]
    missing = await client.post(
        path + "/proposals", json={**payload, "task": {**task, "source_id": None}}
    )
    assert missing.status_code == 422, missing.text
    assert "Select one source from this room" in missing.json()["detail"][0]["msg"]
    assert len((await client.get(path)).json()) == 1  # Only the preexisting web rule.


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("first_due", "local_dates"),
    [
        pytest.param(FIRST_DUE, (date(2031, 1, 31), date(2031, 2, 1)), id="february-boundary"),
        pytest.param(YEAR_END_DUE, (date(2030, 12, 31), date(2031, 1, 1)), id="year-boundary"),
    ],
)
async def test_fixed_schedule_retains_source_and_value_after_api_read(
    notice_api: ScheduleAPI,
    monkeypatch: pytest.MonkeyPatch,
    first_due: datetime,
    local_dates: tuple[date, date],
) -> None:
    _, room, client, path = notice_api
    monkeypatch.setattr(proposals, "utc_now", lambda: first_due - timedelta(hours=1))
    documents = path.removesuffix("/monitors") + "/documents/runs"
    files = await attach(
        notice_api,
        WORKBOOK,
        *(
            NOTICES / f"{name}.txt"
            for name in (
                "previous",
                "current",
                "future",
                "future-labeled",
                "other-origin",
                "other-vendor",
                "other-item",
            )
        ),
    )
    listed = (await client.get(path + "/task-sources")).json()
    assert {row["id"]: row["format"] for row in listed} == {
        str(file_id): "workbook" if name == "master" else "text" for name, file_id in files.items()
    }
    book = files["master"]
    payload = fixed_proposal(book, files["previous"], 13000)
    rule = await register(notice_api, payload)
    stored_first_due = datetime.fromisoformat(rule["next_due"])
    assert stored_first_due == first_due
    assert stored_first_due.astimezone(ZoneInfo(rule["timezone"])).date() == local_dates[0]
    first = await run_at(notice_api, rule["id"], first_due)
    assert first["status"] == "DOCUMENT_DRAFT_READY"
    draft_path = f"{documents}/{first['document_run_id']}"
    draft = (await client.get(draft_path)).json()
    assert draft["source_id"] == str(files["previous"])
    assert draft["targets"][0]["expected_value"] == 12000
    assert draft["changes"][0]["value"] == 13000
    assert draft["changes"][0]["evidence_refs"] == [
        item["evidence_ref"] for item in draft["evidence"] if item["text"] == "13000"
    ]
    assert await current_version(notice_api, book) == book
    approval = {"base_version_id": str(book)}
    accepted = await client.post(draft_path + "/approve", json=approval)
    assert accepted.status_code == 200, accepted.text
    approved_id = UUID(accepted.json()["draft_file_id"])
    assert await current_version(notice_api, book) == approved_id
    duplicate = await client.post(draft_path + "/approve", json=approval)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["draft_file_id"] == str(approved_id)
    approved_bytes = (await client.get(draft_path + "/approved-file")).content
    assert inspect_target(approved_bytes, "Sheet1", "B4").expected_value == 13000

    reopened = next(row for row in (await client.get(path)).json() if row["id"] == rule["id"])
    assert (reopened["timezone"], reopened["at_time"], reopened["interval_minutes"]) == (
        "Asia/Seoul",
        "00:30",
        1440,
    )
    assert reopened["task"] == payload["task"]
    next_due = datetime.fromisoformat(reopened["next_due"])
    assert next_due == first_due + timedelta(days=1)
    assert next_due.astimezone(ZoneInfo(reopened["timezone"])).date() == local_dates[1]
    assert next_due.astimezone(UTC).date() != local_dates[1]
    second = await run_at(notice_api, rule["id"], next_due)
    assert second["status"] == "SKIPPED_NO_CHANGE" and second["document_run_id"] is None
    assert await current_version(notice_api, book) == approved_id
    assert (await client.get(draft_path + "/approved-file")).content == approved_bytes
    assert (
        await client.get(f"{settings.API_V1_STR}/files/{book}")
    ).content == WORKBOOK.read_bytes()
    posts = (await client.get(path + "/posts")).json()
    assert len(posts) == 1 and posts[0]["conversation_id"] == str(room.id)
    assert "Sheet1!B4" in posts[0]["content"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "scenario",
    ["ambiguous-effective", "ambiguous-origin", "current-correction", "changed-bytes"],
)
async def test_fixed_schedule_approval_checks_selected_notice_bytes(
    notice_api: ScheduleAPI, scenario: str
) -> None:
    factory, _, client, path = notice_api
    documents = path.removesuffix("/monitors") + "/documents/runs"
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    book, notice = files["master"], files["current"]
    if scenario in {"ambiguous-effective", "ambiguous-origin"}:
        await attach(notice_api, NOTICES / f"{scenario}.txt")
    rule = await register(notice_api, fixed_proposal(book, notice, 15000))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["status"] == "DOCUMENT_DRAFT_READY"
    assert await current_version(notice_api, book) == book
    draft_path = f"{documents}/{run['document_run_id']}"

    if scenario == "changed-bytes":
        async with factory.begin() as db:
            file = await db.get(ChatFile, notice)
            assert file is not None
        stored = get_file_storage().get_full_path(file.storage_path)
        assert stored is not None
        stored.write_bytes((NOTICES / "current-correction.txt").read_bytes())
    elif scenario == "current-correction":
        await attach(notice_api, NOTICES / "current-correction.txt")

    accepted = await client.post(draft_path + "/approve", json={"base_version_id": str(book)})
    if scenario == "changed-bytes":
        assert accepted.status_code == 409, accepted.text
        assert accepted.json()["error"]["code"] == "VERSION_CONFLICT"
        assert await current_version(notice_api, book) == book
        assert (await client.get(draft_path)).json()["status"] == "DRAFT_READY"
    else:
        assert accepted.status_code == 200, accepted.text
        result = accepted.json()
        assert (result["source_id"], result["changes"][0]["value"]) == (str(notice), 15000)
        assert await current_version(notice_api, book) == UUID(result["draft_file_id"])


@pytest.mark.anyio
async def test_effective_notice_selects_r3_on_february_first_in_seoul(
    notice_api: ScheduleAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, client, path = notice_api
    monkeypatch.setattr(proposals, "utc_now", lambda: NEXT_DUE - timedelta(hours=1))
    files = await attach(
        notice_api,
        WORKBOOK,
        NOTICES / "previous.txt",
        NOTICES / "current.txt",
        NOTICES / "future-labeled.txt",
        NOTICES / "other-origin.txt",
        NOTICES / "other-vendor.txt",
        NOTICES / "other-item.txt",
    )
    book = files.pop("master")
    rule = await register(notice_api, effective_proposal(book, *files.values()))
    run = await run_at(notice_api, rule["id"], NEXT_DUE)
    assert run["status"] == "DOCUMENT_DRAFT_READY"
    documents = path.removesuffix("/monitors") + "/documents/runs"
    draft = await client.get(f"{documents}/{run['document_run_id']}")
    assert draft.status_code == 200, draft.text
    assert draft.json()["source_id"] == str(files["future-labeled"])
    assert [change["value"] for change in draft.json()["changes"]] == [17000]
    assert await current_version(notice_api, book) == book


@pytest.mark.anyio
async def test_effective_notice_holds_approval_when_revisions_conflict(
    notice_api: ScheduleAPI,
) -> None:
    files = await attach(
        notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "ambiguous-effective.txt"
    )
    book = files.pop("master")
    rule = await register(notice_api, effective_proposal(book, *files.values()))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["status"] == "NOTICE_CONFIRMATION_REQUIRED"
    assert run["document_run_id"] is None
    assert await current_version(notice_api, book) == book


@pytest.mark.anyio
async def test_new_attachment_blocks_acceptance_and_same_run_rebuilds(
    notice_api: ScheduleAPI,
) -> None:
    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    book = files["master"]
    rule = await register(notice_api, effective_proposal(book, files["current"]))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    document_path = path.removesuffix("/monitors") + "/documents/runs/"
    approve = {"base_version_id": str(book)}
    correction = (await attach(notice_api, NOTICES / "current-correction.txt"))[
        "current-correction"
    ]
    result = await client.post(document_path + run["document_run_id"] + "/approve", json=approve)
    assert result.status_code == 409, result.text
    assert result.json()["error"]["code"] == "STALE_NOTICE"
    rule_path = f"{path}/{rule['id']}"
    held = (await client.get(rule_path + "/history")).json()[0]
    assert held["status"] == "NOTICE_CONFIRMATION_REQUIRED"
    assert held["notice_review"]["reason"] == "REGISTRATION_REQUIRED"
    assert await current_version(notice_api, book) == book
    registered = await client.post(rule_path + "/notices", json={"source_ids": [str(correction)]})
    assert registered.status_code == 200, registered.text
    checked = await client.post(
        f"{rule_path}/runs/{run['id']}/notice-review",
        json={"version": held["notice_review"]["version"]},
    )
    assert checked.status_code == 200, checked.text
    held = checked.json()
    assert held["notice_review"]["reason"] == "AMBIGUOUS_REPLACEMENT"
    selected = await client.post(
        f"{rule_path}/runs/{run['id']}/notice-review",
        json={"version": held["notice_review"]["version"], "choices": {"T-17": str(correction)}},
    )
    assert selected.status_code == 200, selected.text
    ready = selected.json()
    assert ready["id"] == run["id"]
    assert ready["notice_review"]["selected"] == {"T-17": str(correction)}
    assert ready["status"] == "DOCUMENT_DRAFT_READY"
    accepted = await client.post(
        document_path + ready["document_run_id"] + "/approve", json=approve
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["changes"][0]["value"] == 16000
    duplicate = await client.post(
        document_path + ready["document_run_id"] + "/approve", json=approve
    )
    assert duplicate.json()["draft_file_id"] == accepted.json()["draft_file_id"]


@pytest.mark.anyio
async def test_registry_pin_and_preexisting_unregistered_notice(notice_api: ScheduleAPI) -> None:
    factory, _, client, path = notice_api
    files = await attach(
        notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "current-correction.txt"
    )
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    root = f"{path}/{rule['id']}"
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["notice_review"]["reason"] == "REGISTRATION_REQUIRED"
    change = {"register_ids": [str(files["current-correction"])], "remove_ids": []}
    assert (await client.patch(root + "/notices", json=change)).status_code == 422
    assert (
        await client.patch(root + "/notices", json={**change, "confirmed": True})
    ).status_code == 200
    async with factory.begin() as db:
        file = await db.get(ChatFile, files["current"])
        get_file_storage().get_full_path(file.storage_path).write_bytes(b"invalid")
    check = root + f"/runs/{run['id']}/notice-review"
    result = (await client.post(check, json={"version": run["notice_review"]["version"]})).json()
    assert result["notice_review"]["reason"] == "REGISTERED_BYTES_CHANGED"
    removed = await client.patch(
        root + "/notices",
        json={"confirmed": True, "remove_ids": [str(files["current"])], "register_ids": []},
    )
    assert removed.status_code == 200
    audit = (await client.get(root + "/notices/history")).json()
    assert audit[-1]["removed"] == [str(files["current"])]


@pytest.mark.anyio
async def test_unknown_origin_selection_retry_and_editor_guard(notice_api: ScheduleAPI) -> None:
    _, _, client, path = notice_api
    files = await attach(
        notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "ambiguous-origin.txt"
    )
    book = files.pop("master")
    rule = await register(notice_api, effective_proposal(book, *files.values()))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["notice_review"]["reason"] == "UNVERIFIED_ORIGIN"
    url = f"{path}/{rule['id']}/runs/{run['id']}/notice-review"
    version = run["notice_review"]["version"]
    for name in ("ambiguous-origin", "current"):
        checked = await client.post(
            url, json={"version": version, "choices": {"T-17": str(files[name])}}
        )
        assert checked.status_code == 200, checked.text
        run = checked.json()
        assert run["notice_review"]["version"] == version
    assert run["status"] == "DOCUMENT_DRAFT_READY"
    root = path.removesuffix("/monitors") + "/documents"
    doc = (await client.get(root + "/runs/" + run["document_run_id"])).json()
    assert doc["changes"][0]["origin"] == "notice"
    assert doc["evidence"][0]["notice_source"]["id"] == str(files["current"])
    edit = await client.post(
        f"{root}/workbooks/{book}/edits",
        json={"base_version_id": str(book), "changes": [], "proposal_run_id": doc["id"]},
    )
    assert edit.status_code == 400, edit.text


@pytest.mark.anyio
async def test_newer_accepted_notice_supersedes_old_review(notice_api: ScheduleAPI) -> None:
    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "future.txt")
    book = files.pop("master")
    rule = await register(notice_api, effective_proposal(book, *files.values()))
    first = await run_at(notice_api, rule["id"], FIRST_DUE)
    second = await run_at(notice_api, rule["id"], NEXT_DUE)
    docs = path.removesuffix("/monitors") + "/documents/runs/"
    approval = {"base_version_id": str(book)}
    assert (
        await client.post(docs + second["document_run_id"] + "/approve", json=approval)
    ).status_code == 200
    for _ in range(2):
        rejection = await client.post(docs + first["document_run_id"] + "/approve", json=approval)
        assert rejection.status_code == 409, rejection.text
        assert rejection.json()["error"]["code"] == "STALE_NOTICE"
    history = (await client.get(f"{path}/{rule['id']}/history")).json()
    older = next(row for row in history if row["id"] == first["id"])
    assert older["status"] == "NOTICE_SUPERSEDED"
    recheck = await client.post(
        f"{path}/{rule['id']}/runs/{first['id']}/notice-review",
        json={"version": older["notice_review"]["version"]},
    )
    assert recheck.status_code == 409


@pytest.mark.anyio
async def test_registration_is_serialized_with_acceptance(
    notice_api: ScheduleAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.services.monitoring import notice_review

    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "future.txt")
    book = files.pop("master")
    rule = await register(notice_api, effective_proposal(book, files["current"]))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    entered, release = asyncio.Event(), asyncio.Event()
    validate = notice_review.validate_approval

    async def paused(*args):
        entered.set()
        await release.wait()
        await validate(*args)

    monkeypatch.setattr(notice_review, "validate_approval", paused)
    doc = path.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
    accepting = asyncio.create_task(
        client.post(doc + "/approve", json={"base_version_id": str(book)})
    )
    await asyncio.wait_for(entered.wait(), 3)
    addition = asyncio.create_task(
        client.post(f"{path}/{rule['id']}/notices", json={"source_ids": [str(files["future"])]})
    )
    try:
        done, _ = await asyncio.wait({addition}, timeout=0.25)
        assert not done
    finally:
        release.set()
        accepted, added = await asyncio.gather(accepting, addition)
    assert accepted.status_code == added.status_code == 200


@pytest.mark.anyio
async def test_version_change_without_selection_change_blocks_approval(
    notice_api: ScheduleAPI,
) -> None:
    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "future.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    added = await client.post(
        f"{path}/{rule['id']}/notices", json={"source_ids": [str(files["future"])]}
    )
    assert added.status_code == 200
    doc = path.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
    rejected = await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
    assert rejected.status_code == 409 and rejected.json()["error"]["code"] == "STALE_NOTICE"


@pytest.mark.anyio
async def test_effective_missed_occurrences_retain_each_date_after_interruption(
    notice_api: ScheduleAPI,
) -> None:
    factory, _, _, _ = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "future.txt")
    rule = await register(
        notice_api, effective_proposal(files["master"], files["current"], files["future"])
    )
    now = NEXT_DUE + timedelta(minutes=1)
    async with factory.begin() as db:
        await service.advance_due(db, now, recovered_at=now)
    for day in (date(2031, 1, 31), date(2031, 2, 1)):
        async with factory.begin() as db:
            from app.db.models.monitor import MonitorRule

            saved = await db.get(MonitorRule, UUID(rule["id"]))
            await service.act(db, saved, "confirm", clock=lambda: now)
            job = await service.claim_job(db, datetime.now(UTC))
            run_id = job[0]
        async with factory.begin() as db:
            await service.recover_interrupted(db, datetime.now(UTC))
            restored = await service.claim_job(db, datetime.now(UTC))
            assert restored and restored[0] == run_id
        await service.run_job(restored, factory.begin)
        async with factory.begin() as db:
            run = await db.get(MonitorRun, run_id)
            assert run.business_date == day and str(day) in run.summary
            assert run.status == "DOCUMENT_DRAFT_READY"


@pytest.mark.anyio
async def test_effective_no_change_reuses_previous_acceptance(
    notice_api: ScheduleAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, client, path = notice_api
    due = FIRST_DUE - timedelta(days=1)
    monkeypatch.setattr(proposals, "utc_now", lambda: due - timedelta(hours=1))
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    first = await run_at(notice_api, rule["id"], due)
    accepted = await client.post(
        path.removesuffix("/monitors") + "/documents/runs/" + first["document_run_id"] + "/approve",
        json={"base_version_id": str(files["master"])},
    )
    assert accepted.status_code == 200, accepted.text
    second = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert second["status"] == "SKIPPED_NO_CHANGE" and second["document_run_id"] is None
    assert await current_version(notice_api, files["master"]) == UUID(
        accepted.json()["draft_file_id"]
    )


@pytest.mark.anyio
async def test_text_price_and_two_notice_sources_share_one_acceptance(
    notice_api: ScheduleAPI, tmp_path: Path
) -> None:
    from zipfile import ZipFile

    _, _, client, path = notice_api
    book_path = tmp_path / "ledger.xlsx"
    with ZipFile(WORKBOOK) as source, ZipFile(book_path, "w") as dest:
        for part in source.namelist():
            body = source.read(part)
            if part == "xl/worksheets/sheet1.xml":
                body = body.replace("가상거래처".encode(), "12,000원".encode())
            dest.writestr(part, body)
    second = tmp_path / "second.txt"
    second.write_text(
        (NOTICES / "current.txt").read_text().replace("T-17", "T-18").replace("15000", "16000")
    )
    files = await attach(notice_api, book_path, NOTICES / "current.txt", second)
    book = files.pop("ledger")
    payload = effective_proposal(book, *files.values())
    payload["task"]["notice_scope"]["targets"].append(
        {"sheet": "Sheet1", "cell": "A4", "item": "T-18"}
    )
    rule = await register(notice_api, payload)
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["status"] == "DOCUMENT_DRAFT_READY"
    doc = path.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
    accepted = await client.post(doc + "/approve", json={"base_version_id": str(book)})
    assert accepted.status_code == 200, accepted.text
    result = accepted.json()
    evidence = {e["evidence_ref"]: e["notice_source"] for e in result["evidence"]}
    assert [(c["value"], evidence[c["evidence_refs"][0]]["id"]) for c in result["changes"]] == [
        (15000, str(files["current"])),
        ("16,000원", str(files["second"])),
    ]
    original = (await client.get(f"{settings.API_V1_STR}/files/{book}")).content
    assert original == book_path.read_bytes()


@pytest.mark.anyio
async def test_fixed_conversion_target_and_disabled_hold(notice_api: ScheduleAPI) -> None:
    _, room, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    rule = await register(notice_api, fixed_proposal(files["master"], files["current"], 15000))
    root = f"{path}/{rule['id']}"
    scope = effective_proposal(files["master"])["task"]["notice_scope"]
    scope["targets"][0]["cell"] = "A4"
    body = {"confirmed": True, "notice_scope": scope}
    assert (await client.post(root + "/convert-notice", json=body)).status_code == 400
    switched = await client.post(
        root + "/convert-notice", json={**body, "confirm_target_change": True}
    )
    assert switched.status_code == 200, switched.text
    held = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert held["status"] == "NOTICE_CONFIRMATION_REQUIRED"
    assert (await client.patch(root, json={"enabled": False})).status_code == 200
    rechecked = await client.post(
        root + f"/runs/{held['id']}/notice-review",
        json={"version": held["notice_review"]["version"]},
    )
    assert rechecked.status_code == 200 and rechecked.json() == held
    attention = (await client.get(settings.API_V1_STR + "/attention")).json()
    assert not any(
        i["kind"] == "notice" and i["room_id"] == str(room.id) and i["run_id"] == held["id"]
        for i in attention
    )


@pytest.mark.anyio
async def test_reregister_changed_bytes_requires_confirmation(notice_api: ScheduleAPI) -> None:
    factory, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    root = f"{path}/{rule['id']}"
    async with factory.begin() as db:
        file = await db.get(ChatFile, files["current"])
        stored = get_file_storage().get_full_path(file.storage_path)
        stored.write_bytes(stored.read_bytes().replace(b"15000", b"15100"))
    same = await client.post(root + "/notices", json={"source_ids": [str(files["current"])]})
    assert same.status_code == 200
    held = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert held["notice_review"]["reason"] == "REGISTERED_BYTES_CHANGED"
    register_id = {"confirmed": True, "register_ids": [str(files["current"])]}
    assert (await client.patch(root + "/notices", json=register_id)).status_code == 200
    ready = await client.post(
        root + f"/runs/{held['id']}/notice-review",
        json={"version": held["notice_review"]["version"]},
    )
    assert ready.status_code == 200
    assert ready.json()["status"] == "DOCUMENT_DRAFT_READY"
    assert "15100" in ready.json()["summary"]


@pytest.mark.anyio
async def test_invalid_in_scope_attachment_can_be_reviewed_and_dismissed(
    notice_api: ScheduleAPI, tmp_path: Path
) -> None:
    _, _, client, path = notice_api
    invalid = tmp_path / "damaged.txt"
    invalid.write_text((NOTICES / "current.txt").read_text().replace("15000", "15,00원"))
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", invalid)
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    root = f"{path}/{rule['id']}"
    held = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert held["notice_review"]["reason"] == "REGISTRATION_REQUIRED"
    assert (
        await client.post(root + "/notices", json={"source_ids": [str(files["damaged"])]})
    ).status_code == 200
    check = root + f"/runs/{held['id']}/notice-review"
    held = (await client.post(check, json={"version": held["notice_review"]["version"]})).json()
    assert held["notice_review"]["reason"] == "INVALID_NOTICE"
    assert (
        await client.patch(
            root + "/notices", json={"remove_ids": [str(files["damaged"])], "confirmed": True}
        )
    ).status_code == 200
    ready = (await client.post(check, json={"version": held["notice_review"]["version"]})).json()
    assert ready["status"] == "DOCUMENT_DRAFT_READY"


@pytest.mark.anyio
async def test_notice_room_attachment_and_run_lookup_are_owner_scoped(
    notice_api: ScheduleAPI,
) -> None:
    from uuid import uuid4

    _, _, client, root = notice_api
    other = f"{settings.API_V1_STR}/conversations/{uuid4()}/monitors"
    upload = {"file": ("current.txt", b"synthetic", "text/plain")}
    assert (await client.post(other + "/task-sources", files=upload)).status_code == 404
    assert (
        await client.post(
            root + "/task-sources", files={"file": ("other.csv", b"synthetic", "text/csv")}
        )
    ).status_code == 400
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert (await client.get(other + "/runs/" + run["id"])).status_code == 404
    assert (await client.get(root + "/runs/" + run["id"])).json() == run
    doc = (
        await client.get(
            root.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
        )
    ).json()
    assert doc["notice_run_id"] == run["id"]


@pytest.mark.anyio
async def test_dismiss_by_bytes_detach_and_explicit_reregistration(
    notice_api: ScheduleAPI, tmp_path: Path
) -> None:
    _, _, client, path = notice_api
    files = await attach(
        notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "ambiguous-effective.txt"
    )
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    root = path + "/" + rule["id"]
    correction = str(files["ambiguous-effective"])
    assert (
        await client.patch(root + "/notices", json={"confirmed": True, "remove_ids": [correction]})
    ).status_code == 200
    copy = tmp_path / "copy.txt"
    copy.write_bytes((NOTICES / "ambiguous-effective.txt").read_bytes())
    copied = str((await attach(notice_api, copy))["copy"])
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["status"] == "DOCUMENT_DRAFT_READY"
    url = root + "/notices"
    assert (await client.patch(url, json={"detach_ids": [correction]})).status_code == 422
    assert (
        await client.patch(url, json={"confirmed": True, "detach_ids": [correction]})
    ).status_code == 200
    sources = (await client.get(path + "/task-sources")).json()
    assert correction not in [f["id"] for f in sources] and copied in [f["id"] for f in sources]
    assert (await client.get(root + "/notices/history")).json()[-1]["detached"] == [correction]
    assert (
        await client.get(f"{settings.API_V1_STR}/files/{correction}")
    ).content == copy.read_bytes()
    assert (
        await client.patch(url, json={"confirmed": True, "register_ids": [copied]})
    ).status_code == 200
    doc = path.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
    assert (
        await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
    ).status_code == 409


@pytest.mark.anyio
async def test_pins_are_bound_to_displayed_proposal(notice_api: ScheduleAPI) -> None:
    factory, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    body = effective_proposal(files["master"], files["current"])
    preview = (await client.post(path + "/proposals", json=body)).json()
    assert len(preview["notice_pins"][str(files["current"])]) == 64
    async with factory.begin() as db:
        f = await db.get(ChatFile, files["current"])
        get_file_storage().get_full_path(f.storage_path).write_bytes(
            (NOTICES / "future.txt").read_bytes()
        )
    result = await client.post(path + "/proposals/" + preview["id"] + "/confirm")
    assert (
        result.status_code == 409 and result.json()["error"]["code"] == "SCHEDULE_REVIEW_REQUIRED"
    )
    assert len((await client.get(path)).json()) == 1


@pytest.mark.anyio
async def test_large_room_holds_and_hash_cache_reuses_parsed_notices(
    notice_api: ScheduleAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.monitoring import notices

    _, _, client, path = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", NOTICES / "future.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    monkeypatch.setattr(notices, "MAX_NOTICE_FILES", 1)
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["notice_review"]["reason"] == "NOTICE_SCAN_LIMIT"
    monkeypatch.setattr(notices, "MAX_NOTICE_FILES", 256)
    monkeypatch.setattr(notices, "MAX_FILE_BYTES", 16)
    url = f"{path}/{rule['id']}/runs/{run['id']}/notice-review"
    run = (await client.post(url, json={"version": run["notice_review"]["version"]})).json()
    assert run["notice_review"]["reason"] == "OVERSIZED"
    assert all(c["reason"] == "OVERSIZED" for c in run["notice_review"]["candidates"])
    monkeypatch.setattr(notices, "MAX_FILE_BYTES", 1024 * 1024)
    with monkeypatch.context() as small_budget:
        small_budget.setattr(notices, "MAX_REVIEW_BYTES", (NOTICES / "current.txt").stat().st_size)
        run = (await client.post(url, json={"version": run["notice_review"]["version"]})).json()
        assert run["notice_review"]["reason"] == "NOTICE_SCAN_LIMIT"
    from unittest.mock import patch

    notices._PARSE_CACHE.clear()
    with patch.object(notices, "parse", wraps=notices.parse) as parse_calls:
        run = (await client.post(url, json={"version": run["notice_review"]["version"]})).json()
        assert parse_calls.call_count == 2
        doc = path.removesuffix("/monitors") + "/documents/runs/" + run["document_run_id"]
        assert (
            await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
        ).status_code == 200
        assert parse_calls.call_count == 2


@pytest.mark.anyio
async def test_installed_fixed_schedule_upgrade_and_process_restart(
    notice_api: ScheduleAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import os
    import sqlite3
    import subprocess
    import sys
    from contextlib import closing
    from uuid import uuid4

    _, room, client, path = notice_api
    old_due = FIRST_DUE - timedelta(days=2)
    monkeypatch.setattr(proposals, "utc_now", lambda: old_due - timedelta(hours=1))
    files = await attach(notice_api, WORKBOOK, NOTICES / "previous.txt")
    payload = fixed_proposal(files["master"], files["previous"], 13000)
    rule = await register(notice_api, payload)
    old = await run_at(notice_api, rule["id"], old_due)
    doc = path.removesuffix("/monitors") + "/documents/runs/" + old["document_run_id"]
    accepted = await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
    assert accepted.status_code == 200
    state = tmp_path / "restart.json"
    state.with_suffix(".xlsx").write_bytes((await client.get(doc + "/approved-file")).content)
    state.write_text(
        json.dumps(
            {
                "fixed": payload["task"],
                "approved": old["document_run_id"],
                "approved_file": accepted.json()["draft_file_id"],
                "room": str(room.id),
                "book": str(files["master"]),
                "previous": str(files["previous"]),
                "rule": rule["id"],
            }
        )
    )
    installed = tmp_path / "installed.sqlite3"
    env = {
        **os.environ,
        "MEDIA_DIR": str(settings.MEDIA_DIR),
        "SQLITE_DB_PATH": str(installed),
        "ORT_DISABLE_TELEMETRY": "1",
    }

    def process(module, *args):
        result = subprocess.run(
            [sys.executable, "-m", module, *args],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    process("alembic", "upgrade", "0046_column_rule_enabled")
    with closing(sqlite3.connect(installed)) as db:
        # Populate the actual previous schema with a fixed rule, original attachments,
        # document history and approved workbook bytes from the legacy API path.
        db.execute("ATTACH DATABASE ? AS sample", (str(tmp_path / "db.sqlite3"),))
        for table in (
            "users",
            "conversations",
            "messages",
            "chat_files",
            "monitor_rules",
            "workbook_heads",
            "document_runs",
            "monitor_runs",
        ):
            columns = ", ".join(
                '"' + r[1] + '"' for r in db.execute(f"PRAGMA main.table_info({table})")
            )
            db.execute(f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM sample.{table}")
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        db.commit()
    process("alembic", "upgrade", "0047_effective_notice")
    legacy = uuid4()
    missing = uuid4()
    with closing(sqlite3.connect(installed)) as db:
        task = effective_proposal(files["master"], files["previous"], missing)["task"]
        db.execute(
            "INSERT INTO monitor_rules (id,conversation_id,name,url,selector,interval_minutes,timezone,enabled,next_due,missed_count,last_status,task) VALUES (?,?,?,'','main',1440,'Asia/Seoul',0,?,0,'READY',?)",
            (legacy.hex, room.id.hex, "0047", FIRST_DUE.isoformat(), json.dumps(task)),
        )
        db.commit()
    process("alembic", "upgrade", "head")
    with closing(sqlite3.connect(installed)) as db:
        pins, pending = db.execute(
            "SELECT notice_pins,pending_notice_pins FROM monitor_rules WHERE id=?", (legacy.hex,)
        ).fetchone()
        assert json.loads(pins) == {
            str(files["previous"]): hashlib.sha256(
                (NOTICES / "previous.txt").read_bytes()
            ).hexdigest()
        }
        assert set(json.loads(pending)) == {str(missing), str(files["previous"])}
    for phase in ("interrupt", "recover", "hold", "accept", "reopen"):
        process("tests.notice_restart_probe", phase, str(state))


@pytest.mark.anyio
async def test_partial_choice_cannot_resolve_an_unclear_two_item_correction(
    notice_api: ScheduleAPI, tmp_path: Path
) -> None:
    _, _, client, root = notice_api
    parent = tmp_path / "original.txt"
    correction = tmp_path / "partial.txt"
    common = "출처 합성 구매 포털\n거래처 가상 제비 공급\n효력 기간 2031-01-01 ~ 2031-01-31\n"
    parent.write_text(common + "개정 R1\n게시일 2030-12-10\nT-17 단가 15000\nT-18 단가 16000")
    correction.write_text(common + "개정 R2\n게시일 2030-12-20\n대체 개정 R1\nT-17 단가 18000")
    files = await attach(notice_api, WORKBOOK, parent, correction)
    body = effective_proposal(files["master"], files["original"], files["partial"])
    body["task"]["notice_scope"]["targets"].append(
        {"item": "T-18", "sheet": "Sheet1", "cell": "A4"}
    )
    rule = await register(notice_api, body)
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    result = await client.post(
        f"{root}/{rule['id']}/runs/{run['id']}/notice-review",
        json={
            "version": run["notice_review"]["version"],
            "choices": {"T-17": str(files["partial"])},
        },
    )
    assert result.status_code == 200
    assert result.json()["status"] == "NOTICE_CONFIRMATION_REQUIRED"
    assert result.json()["notice_review"]["reason"] == "AMBIGUOUS_REPLACEMENT"
    assert result.json()["document_run_id"] is None


@pytest.mark.anyio
async def test_upgraded_pins_need_one_confirmation_and_cannot_detach_another_rooms_file(
    notice_api: ScheduleAPI,
) -> None:
    from app.db.models.monitor import MonitorRule

    factory, room, client, root = notice_api
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt")
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    path = root + "/" + rule["id"]
    fid = str(files["current"])
    async with factory.begin() as db:
        saved = await db.get(MonitorRule, UUID(rule["id"]))
        saved.pending_notice_pins = [fid]
        other = Conversation(user_id=room.user_id)
        db.add(other)
        await db.flush()
        other_root = f"{settings.API_V1_STR}/conversations/{other.id}/monitors"
    foreign = await client.post(
        other_root + "/task-sources", files={"file": ("other.txt", b"synthetic", "text/plain")}
    )
    foreign_id = foreign.json()["id"]
    assert (
        await client.patch(path + "/notices", json={"confirmed": True, "detach_ids": [foreign_id]})
    ).status_code == 400
    assert any(
        r["id"] == foreign_id for r in (await client.get(other_root + "/task-sources")).json()
    )
    assert (await client.post(path + "/notices", json={"source_ids": [fid]})).status_code == 200
    run = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert run["notice_review"]["reason"] == "UPGRADE_CONFIRMATION_REQUIRED"
    assert (
        await client.patch(path + "/notices", json={"confirmed": True, "register_ids": [fid]})
    ).status_code == 200
    ready = await client.post(
        path + "/runs/" + run["id"] + "/notice-review",
        json={"version": run["notice_review"]["version"]},
    )
    assert ready.json()["status"] == "DOCUMENT_DRAFT_READY"


@pytest.mark.anyio
async def test_oversized_candidates_can_be_dismissed_without_reading_workbooks_or_dismissed_bytes(
    notice_api: ScheduleAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import Mock
    from zipfile import ZipFile

    from app.db.models.conversation import Message
    from app.repositories.document import open_head, publish
    from app.services.monitoring import notices
    from app.services.protected_runtime.persistence import recent_cli_turns

    factory, room, client, path = notice_api
    # Both workbook attachments remain valid ZIP packages with a synthetic, uncompressed payload.
    large_book = tmp_path / "sales.xlsx"
    large_book.write_bytes(WORKBOOK.read_bytes())
    with ZipFile(large_book, "a") as archive:
        archive.writestr("synthetic.bin", bytes(5 * 1024 * 1024))
    base_book = tmp_path / "sales-base.xlsx"
    base_book.write_bytes(large_book.read_bytes())
    large_text = tmp_path / "가상고객-010-0000-1234.txt"
    large_text.write_bytes(b"a" * (5 * 1024 * 1024))
    large_sheet = tmp_path / "candidate.xlsx"
    large_sheet.write_bytes(large_book.read_bytes())
    files = await attach(
        notice_api,
        WORKBOOK,
        NOTICES / "current.txt",
        base_book,
        large_book,
        large_text,
        large_sheet,
    )
    async with factory.begin() as db:
        base = await open_head(db, room.id, files["sales-base"])
        await publish(db, room.id, base, base, files["sales"])
        source = await db.get(ChatFile, files[large_text.stem])
        message = await db.get(Message, source.message_id)
        assert message.content == "예약 자료를 첨부했습니다."
        assert source.filename == large_text.name
        assert await recent_cli_turns(db, room.id) == []
    rule = await register(notice_api, effective_proposal(files["master"], files["current"]))
    root = f"{path}/{rule['id']}"
    oversized = {str(files[large_text.stem]), str(files["candidate"])}
    for book_id in (files["sales-base"], files["sales"]):
        rejected = await client.patch(
            root + "/notices", json={"confirmed": True, "detach_ids": [str(book_id)]}
        )
        assert rejected.status_code == 400 and "장부" in rejected.text

    actual_read = notices._read

    def read_only_registered(file, remaining):
        assert file.id == files["current"], file.filename
        return actual_read(file, remaining)

    monkeypatch.setattr(notices, "_read", read_only_registered)
    hash_file = Mock(wraps=notices.fingerprint)
    monkeypatch.setattr(notices, "fingerprint", hash_file)
    held = await run_at(notice_api, rule["id"], FIRST_DUE)
    review = held["notice_review"]
    assert review["reason"] == "OVERSIZED"
    assert {c["id"] for c in review["candidates"] if c["reason"] == "OVERSIZED"} == oversized
    assert all(
        c["id"] not in {str(files["sales-base"]), str(files["sales"])} for c in review["candidates"]
    )
    assert (
        await client.patch(
            root + "/notices", json={"confirmed": True, "remove_ids": sorted(oversized)}
        )
    ).status_code == 200
    alias = tmp_path / "reattached.txt"
    alias.write_bytes(large_text.read_bytes())
    alias_id = (await attach(notice_api, alias))[alias.stem]
    check = root + f"/runs/{held['id']}/notice-review"
    ready = (await client.post(check, json={"version": review["version"]})).json()
    assert ready["status"] == "DOCUMENT_DRAFT_READY"
    assert {
        c["id"] for c in ready["notice_review"]["candidates"] if c["reason"] == "DISMISSED"
    } == oversized | {str(alias_id)}
    doc = path.removesuffix("/monitors") + "/documents/runs/" + ready["document_run_id"]
    reattached = (await attach(notice_api, alias))[alias.stem]
    accepted = await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
    assert accepted.status_code == 200, accepted.text
    saved = (await client.get(path + "/runs/" + ready["id"])).json()["notice_review"]
    assert saved["version"] == ready["notice_review"]["version"]
    assert any(
        c["id"] == str(reattached) and c["reason"] == "DISMISSED" for c in saved["candidates"]
    )
    hash_file.assert_not_called()
    async with factory.begin() as db:
        original = await db.get(ChatFile, files[large_text.stem])
        with get_file_storage().get_full_path(original.storage_path).open("r+b") as stream:
            stream.write(b"b")
    later = await run_at(notice_api, rule["id"], NEXT_DUE)
    assert {
        c["id"] for c in later["notice_review"]["candidates"] if c["reason"] == "OVERSIZED"
    } == {str(files[large_text.stem])}


@pytest.mark.anyio
async def test_duplicate_registered_bytes_have_one_selection_and_one_review(
    notice_api: ScheduleAPI, tmp_path: Path
) -> None:
    _, _, client, path = notice_api
    alias = tmp_path / "same-price.txt"
    alias.write_bytes((NOTICES / "current.txt").read_bytes())
    files = await attach(notice_api, WORKBOOK, NOTICES / "current.txt", alias)
    rule = await register(
        notice_api, effective_proposal(files["master"], files["current"], files[alias.stem])
    )
    ready = await run_at(notice_api, rule["id"], FIRST_DUE)
    assert ready["status"] == "DOCUMENT_DRAFT_READY"
    review = ready["notice_review"]
    assert review["selected"] == {"T-17": str(files["current"])}
    assert [(c["id"], c["reason"]) for c in review["candidates"]] == [
        (str(files["current"]), ""),
        (str(files[alias.stem]), "DUPLICATE_NOTICE"),
    ]
    doc = path.removesuffix("/monitors") + "/documents/runs/" + ready["document_run_id"]
    assert (
        await client.post(doc + "/approve", json={"base_version_id": str(files["master"])})
    ).status_code == 200
