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
from app.db.models.conversation import Conversation, Message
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


class EffectiveNoticeProposalUnavailable(Exception):
    """The baseline proposal schema does not accept the draft 3B input."""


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
    factory, room, client, _ = api
    files = {}
    for path in paths:
        content_type = XLSX if path.suffix == ".xlsx" else "text/plain"
        upload = await client.post(
            f"{settings.API_V1_STR}/files/upload",
            files={"file": (path.name, path.read_bytes(), content_type)},
        )
        assert upload.status_code == 201, upload.text
        files[path.stem] = UUID(upload.json()["id"])

    # Model the room's attachment link without sending a chat message to a CLI.
    async with factory.begin() as db:
        message = Message(conversation_id=room.id, role="user", content="합성 업무 자료")
        db.add(message)
        await db.flush()
        for file_id in files.values():
            file = await db.get(ChatFile, file_id)
            assert file is not None
            file.message_id = message.id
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
    task["source_ids"] = [str(candidate) for candidate in candidates]
    task["notice_scope"] = {
        "origin": "합성 구매 포털",
        "vendor": "가상 제비 공급",
        "item": "T-17",
    }
    task["change"]["workbook_id"] = str(book)
    del task["change"]["value"]
    return payload


async def register(api: ScheduleAPI, payload: dict[str, Any]) -> dict[str, Any]:
    _, _, client, path = api
    proposal = await client.post(path + "/proposals", json=payload)
    if proposal.status_code == 422 and "notice_scope" in payload["task"]:
        errors = {(tuple(detail["loc"]), detail["type"]) for detail in proposal.json()["detail"]}
        if errors == {
            (("body", "task", "change", "value"), "missing"),
            (("body", "task", "source_ids"), "extra_forbidden"),
            (("body", "task", "notice_scope"), "extra_forbidden"),
        }:
            raise EffectiveNoticeProposalUnavailable(proposal.text)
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
@pytest.mark.xfail(
    strict=True,
    raises=EffectiveNoticeProposalUnavailable,
    reason="ADR 0011 3B automatic notice proposals are unavailable on fbaebd6",
)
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
@pytest.mark.xfail(
    strict=True,
    raises=EffectiveNoticeProposalUnavailable,
    reason="ADR 0011 3B notice confirmation runs are unavailable on fbaebd6",
)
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
