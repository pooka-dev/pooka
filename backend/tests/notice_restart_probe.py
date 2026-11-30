"""One backend process in the synthetic installed-database restart regression."""

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from app.core.security import create_access_token
from app.db.models.conversation import Conversation
from app.db.session import async_session_maker
from app.main import app
from app.services.monitoring import service
from tests.test_effective_notice_schedule import (
    FIRST_DUE,
    NEXT_DUE,
    NOTICES,
    WORKBOOK,
    attach,
    effective_proposal,
    run_at,
)


async def interrupt(api, state) -> None:
    _, _, client, path = api
    book, rule = UUID(state["book"]), state["rule"]
    rules = (await client.get(path)).json()
    saved = next(row for row in rules if row["id"] == rule)
    assert (
        saved["task"] == state["fixed"]
        and saved["timezone"] == "Asia/Seoul"
        and saved["at_time"] == "00:30"
    )
    assert {r["id"] for r in (await client.get(path + "/task-sources")).json()} == {
        str(book),
        state["previous"],
    }
    previous = await run_at(api, rule, FIRST_DUE - timedelta(days=1))
    assert previous["status"] == "SKIPPED_NO_CHANGE" and not previous["document_run_id"]
    files = await attach(api, NOTICES / "current.txt", NOTICES / "future.txt")
    scope = effective_proposal(book, *files.values())["task"]["notice_scope"]
    converted = await client.post(
        path + "/" + rule + "/convert-notice",
        json={"confirmed": True, "notice_scope": scope},
    )
    assert converted.status_code == 200, converted.text
    async with async_session_maker.begin() as db:
        assert await service.advance_due(db, FIRST_DUE) == 1
        job = await service.claim_job(db, datetime.now(UTC))
        state["run"] = str(job[0])
    assert (await client.get(path + "/runs/" + state["run"])).json()["status"] == "RUNNING"


async def verify_next_occurrence(
    client: AsyncClient, root: str, history: str, prior_run: str, previous_file: str
) -> None:
    # This process uses the production background worker to claim and publish R3.
    async with async_session_maker.begin() as db:
        assert await service.advance_due(db, NEXT_DUE) == 1
    async with asyncio.timeout(15):
        while True:
            rows = (await client.get(history)).json()
            if rows[0]["status"] == "DOCUMENT_DRAFT_READY" and rows[0]["id"] != prior_run:
                break
            await asyncio.sleep(0.05)
    r3 = (await client.get(root + "/documents/runs/" + rows[0]["document_run_id"])).json()
    assert rows[0]["notice_review"]["business_date"] == "2031-02-01"
    assert r3["base_version_id"] == previous_file and r3["changes"][0]["value"] == 17000
    assert len([row for row in rows if row["id"] == prior_run]) == 1


async def after_restart(phase: str, api, state, root: str) -> None:
    _, _, client, path = api
    rule = state["rule"]
    async with asyncio.timeout(15):
        while True:
            run = (await client.get(path + "/runs/" + state["run"])).json()
            if run["status"] == (
                "NOTICE_CONFIRMATION_REQUIRED" if phase == "accept" else "DOCUMENT_DRAFT_READY"
            ):
                break
            await asyncio.sleep(0.05)
    assert run["notice_review"]["business_date"] == "2031-01-31"
    if phase == "accept":
        assert run["notice_review"] == state["held"] and run["id"] == state["run"]
        pending = (await client.get("/api/v1/attention")).json()
        assert any(i["kind"] == "notice" and i["run_id"] == run["id"] for i in pending)
        removed = await client.patch(
            path + "/" + rule + "/notices",
            json={"confirmed": True, "remove_ids": [state["correction"]]},
        )
        assert removed.status_code == 200
        ready = await client.post(
            path + "/" + rule + "/runs/" + run["id"] + "/notice-review",
            json={"version": run["notice_review"]["version"]},
        )
        assert ready.status_code == 200 and ready.json()["status"] == "DOCUMENT_DRAFT_READY", (
            ready.text
        )
        run = ready.json()
    doc = root + "/documents/runs/" + run["document_run_id"]
    draft = (await client.get(doc)).json()
    if phase == "recover":
        assert draft["base_version_id"] == state["approved_file"]
        assert draft["status"] == "DRAFT_READY" and draft["changes"][0]["value"] == 15000
        state["review"] = run["notice_review"]
        state["doc"] = run["document_run_id"]
    elif phase == "hold":
        assert state["doc"] == run["document_run_id"] and run["notice_review"] == state["review"]
        files = await attach(api, NOTICES / "ambiguous-effective.txt")
        state["correction"] = str(files["ambiguous-effective"])
        blocked = await client.post(
            doc + "/approve", json={"base_version_id": draft["base_version_id"]}
        )
        assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "STALE_NOTICE"
        state["held"] = (await client.get(path + "/runs/" + run["id"])).json()["notice_review"]
    elif phase == "accept":
        assert draft["base_version_id"] == state["approved_file"]
        approved = await client.post(
            doc + "/approve", json={"base_version_id": draft["base_version_id"]}
        )
        assert approved.status_code == 200, approved.text
        state["r2_file"] = approved.json()["draft_file_id"]
        assert state["r2_file"] != state["approved_file"]
    else:
        assert draft["status"] == "APPROVED" and draft["draft_file_id"] == state["r2_file"]
        await verify_next_occurrence(
            client, root, path + "/" + rule + "/history", run["id"], state["r2_file"]
        )


async def exercise(phase: str, state_path: Path) -> None:
    state = json.loads(state_path.read_text())
    room_id, book = UUID(state["room"]), UUID(state["book"])
    async with async_session_maker.begin() as db:
        room = await db.get(Conversation, room_id)
        token = create_access_token(room.user_id)
    root = f"/api/v1/conversations/{room_id}"
    path = root + "/monitors"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer " + token},
    ) as client:
        api = async_session_maker, room, client, path
        first_doc = root + "/documents/runs/" + state["approved"]
        assert (await client.get(first_doc)).json()["draft_file_id"] == state["approved_file"]
        assert (await client.get(first_doc + "/approved-file")).content == state_path.with_suffix(
            ".xlsx"
        ).read_bytes()
        assert (await client.get("/api/v1/files/" + str(book))).content == WORKBOOK.read_bytes()
        if phase == "interrupt":
            await interrupt(api, state)
        else:
            async with app.router.lifespan_context(app):
                await after_restart(phase, api, state, root)
    state_path.write_text(json.dumps(state))


if __name__ == "__main__":
    asyncio.run(exercise(sys.argv[1], Path(sys.argv[2])))
