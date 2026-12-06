"""Synthetic Korean notice -> scoped projection -> value patch -> authorized immutable head."""

import asyncio
import io
import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4
from zipfile import ZipFile

import httpx
import lxml.etree as ET
import pytest
from anyio import Event, create_task_group, fail_after
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.types import Message, Receive, Scope, Send

from app.api.deps import CurrentUser, DBSession, get_current_user, get_db_session
from app.api.routes.v1.documents import owned_service
from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app, create_app
from app.services import protected_runtime
from app.services.documents import columns, editor
from app.services.documents.facade import XLSX, DocumentService
from app.services.documents.ooxml import MAIN, WorkbookAdapter, inspect_target, patch
from app.services.documents.sources import source_ir
from app.services.office import get_office_service
from app.services.protected_runtime import engines
from app.services.protected_runtime import preview as protected_preview
from pipeline import workbook
from pipeline.contracts import Scalar, Target
from pipeline.contracts.workbook import WorkbookReader, WorkbookStage
from pipeline.privacy.normalization import strip_ignorable_with_offsets
from pipeline.workbook import ooxml

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
BOOK = (FIXTURES / "master.xlsx").read_bytes()
NOTICE = (FIXTURES / "notice.hwpx").read_bytes()


def test_copy_preserves_formulas_format_merges_and_other_parts() -> None:
    target = inspect_target(BOOK, "Sheet1", "B4")
    assert target.expected_value == 12000
    assert target.formatted_value == "12,000"
    output = patch(BOOK, target, 15000)
    with ZipFile(io.BytesIO(BOOK)) as before, ZipFile(io.BytesIO(output)) as after:
        assert before.namelist() == after.namelist()
        for name in before.namelist():
            if not name.startswith("xl/worksheets/"):
                assert before.read(name) == after.read(name)
                continue
            old, new = ET.fromstring(before.read(name)), ET.fromstring(after.read(name))
            new_value = new.find(f".//{MAIN}c[@r='B4']/{MAIN}v")
            assert new_value.text == "15000"
            new_value.text = "12000"
            assert ET.tostring(new, method="c14n") == ET.tostring(old, method="c14n")
            assert new.find(f".//{MAIN}c[@r='C4']/{MAIN}f").text == "B4*1.1"
            assert new.find(f".//{MAIN}mergeCell").get("ref") == "A1:C1"


@pytest.mark.parametrize("cell", ["C4", "B1", "B999", "A1048577", "XFE1"])
def test_formula_nonanchor_missing_or_invalid_targets_fail(cell: str) -> None:
    with pytest.raises(BadRequestError):
        inspect_target(BOOK, "Sheet1", cell)


@pytest.mark.parametrize("value", ["0012", "", "=SUM(B4:C4)", None])
def test_text_empty_and_formula_like_literals_remain_exact(value: str | None) -> None:
    target = inspect_target(BOOK, "Sheet1", "A4")
    after = patch(BOOK, target, value)
    assert inspect_target(after, "Sheet1", "A4").expected_value == value


def test_changed_expected_value_type_is_rejected() -> None:
    target = inspect_target(BOOK, "Sheet1", "B4").model_copy(update={"expected_value": "12000"})
    with pytest.raises(BadRequestError):
        patch(BOOK, target, 15000)


def test_copy_verifier_blocks_neighboring_formula_corruption(monkeypatch):
    real_set = ooxml._set_value

    def corrupt_neighbor(cell, value):
        real_set(cell, value)
        cell.getparent().find(f"{MAIN}c[@r='C4']/{MAIN}f").text = "B4*100"

    monkeypatch.setattr(ooxml, "_set_value", corrupt_neighbor)
    with pytest.raises(BadRequestError, match="outside the selected values"):
        patch(BOOK, inspect_target(BOOK, "Sheet1", "B4"), 15000)


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        (123456789012345, True),
        (1000000000000000, True),
        (1234567890123456, False),
    ],
)
def test_excel_significant_digit_limit(value: int, accepted: bool) -> None:
    target = inspect_target(BOOK, "Sheet1", "B4")
    if accepted:
        written = patch(BOOK, target, value)
        assert inspect_target(written, "Sheet1", "B4").expected_value == value
    else:
        with pytest.raises(BadRequestError, match="15 significant"):
            patch(BOOK, target, value)


def test_source_coordinates_and_kordoc_fallback_are_explicit() -> None:
    ir = source_ir(uuid4(), "hwpx", NOTICE, None)
    row = {x.text: x for x in ir.units}
    assert row["010-0000-0000"].column_header == "연락처"
    assert row["가상거래처"].column_header == "거래처"
    assert "row 2, col 2" in row["15000"].location
    legacy = source_ir(uuid4(), "hwp", b"fixture", "견적 15000")
    assert legacy.extraction_status == "partial" and not legacy.units[0].exact


@pytest.fixture
async def workflow(tmp_path, run_alembic, sqlite_db_path, monkeypatch, request):
    workflow_app = app
    if getattr(request, "param", "off") == "manual":
        veilkit = pytest.importorskip("veilkit")
        if not hasattr(veilkit, "project_text_review"):
            pytest.skip("VeilKit keyless text review is unavailable")
        monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "manual")
        workflow_app = create_app()
    run_alembic("upgrade", "head")
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path / "media")
    monkeypatch.setattr(settings, "SQLITE_DB_PATH", sqlite_db_path)
    engine = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(sqlite_db_path)))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions.begin() as db:
        owner = User(email="doc@example.test")
        other = User(email="other@example.test")
        db.add_all([owner, other])
        await db.flush()
        room = Conversation(user_id=owner.id, title="Document test")
        second = Conversation(user_id=owner.id, title="Other room")
        db.add_all([room, second])
        await db.flush()

    async def session():
        async with sessions.begin() as db:
            yield db

    monkeypatch.setitem(workflow_app.dependency_overrides, get_db_session, session)
    monkeypatch.setitem(workflow_app.dependency_overrides, get_current_user, lambda: owner)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=workflow_app), base_url="http://test"
        ) as client:

            async def upload(name, content, mime):
                r = await client.post("/api/v1/files/upload", files={"file": (name, content, mime)})
                assert r.status_code == 201, r.text
                return r.json()["id"]

            book = await upload("master.xlsx", BOOK, XLSX)
            # Native-parser unit tests always exercise the HWPX fixture. For HTTP upload
            # tests on installs without kordoc, use the same UTF-8 notice text.
            integration = (
                Path(__file__).resolve().parents[1] / ".bin/kordoc/node_modules/kordoc/package.json"
            )
            if integration.is_file():
                source = await upload(
                    "notice.hwp", (FIXTURES / "notice.hwp").read_bytes(), "application/x-hwp"
                )
            else:
                source = await upload("notice.txt", b"15000\n010-0000-0000", "text/plain")
            yield (
                client,
                f"/api/v1/conversations/{room.id}/documents/runs",
                {"workbook_id": book, "source_id": source, "cell": "B4", "sheet": "Sheet1"},
                other,
                second,
            )
    finally:
        await engine.dispose()


def _review(prepared: dict) -> dict:
    """The 007-A review confirmation a user gives with consent when the preview asks for it."""
    if prepared.get("confirmation") != "review-and-consent":
        return {}
    return {
        "review_confirmation": {
            "reviewed": True,
            "body_sha256": prepared["body_sha256"],
            "destination": prepared["destination"],
        }
    }


class FixtureWorkbook:
    """Replay known workbook responses without calling the selected implementation."""

    schema_version = 1

    def __init__(self) -> None:
        self.inspected: list[tuple[str, str]] = []
        self.applied: list[Scalar] = []
        original = workbook.inspect_targets(BOOK, [("Sheet1", "B4")])[0]
        first_draft = workbook.patch_many(BOOK, [(original, 15000)])
        revised = workbook.inspect_targets(first_draft, [("Sheet1", "B4")])[0]
        self.targets = {BOOK: original.model_dump_json(), first_draft: revised.model_dump_json()}
        self.copies = {
            (BOOK, 12000, 15000): first_draft,
            (first_draft, 15000, 16000): workbook.patch_many(first_draft, [(revised, 16000)]),
        }

    def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
        assert addresses == [("Sheet1", "B4")]
        self.inspected.extend(addresses)
        target = Target.model_validate_json(self.targets[data])
        return [target.model_copy(update={"target_ref": uuid4().hex})]

    def patch_many(self, data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes:
        ((target, value),) = updates
        assert (target.sheet, target.cell) == ("Sheet1", "B4")
        self.applied.append(value)
        return self.copies[data, target.expected_value, value]


@pytest.mark.anyio
async def test_approval_is_visible_when_the_response_starts(workflow) -> None:
    client, path, request, _, second = workflow
    started = await client.post(path, json=request)
    assert started.status_code == 201, started.text
    run = started.json()
    evidence = next(item for item in run["evidence"] if item["text"] == "15000")
    approval_path = f"{path}/{run['id']}"
    draft = await client.post(
        approval_path + "/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": 15000,
                    "evidence_refs": [evidence["evidence_ref"]],
                }
            ],
        },
    )
    assert draft.status_code == 200, draft.text
    assert draft.json()["status"] == "DRAFT_READY"
    assert (await client.get(approval_path + "/approved-file")).status_code == 404
    visible_ids: list[str] = []

    async def observe_approval(scope: Scope, receive: Receive, send: Send) -> None:
        async def observe_response(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == 200:
                current = await client.get(path, params={"current_only": "true"})
                assert current.status_code == 200, current.text
                visible_ids.extend(item["id"] for item in current.json())
            await send(message)

        await app(scope, receive, observe_response)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=observe_approval), base_url=client.base_url
    ) as observing_client:
        approved = await observing_client.post(
            approval_path + "/approve", json={"base_version_id": run["base_version_id"]}
        )
    assert approved.status_code == 200, approved.text
    assert visible_ids == [run["id"]]
    result = await client.get(approval_path + "/approved-file")
    assert result.status_code == 200
    assert result.headers["content-disposition"].startswith("attachment;")
    assert result.content.startswith(b"PK")
    wrong_room = f"/api/v1/conversations/{second.id}/documents/runs/{run['id']}/approved-file"
    assert (await client.get(wrong_room)).status_code == 404


@pytest.mark.anyio
async def test_protected_local_run_and_version_history(workflow, monkeypatch):
    await _protected_local_run_and_version_history(workflow, monkeypatch)


def _replace_workbook(
    stage: WorkbookStage, monkeypatch: pytest.MonkeyPatch, *, reader: WorkbookReader | None = None
) -> None:
    adapter = WorkbookAdapter(stage, reader=reader)

    async def with_workbook(
        conversation_id: UUID, db: DBSession, user: CurrentUser
    ) -> DocumentService:
        service = DocumentService(db, conversation_id, user.id, workbook=adapter)
        await service.authorize()
        return service

    monkeypatch.setitem(app.dependency_overrides, owned_service, with_workbook)


@pytest.mark.anyio
async def test_protected_local_run_and_version_history_with_replacement(workflow, monkeypatch):
    stage = FixtureWorkbook()
    _replace_workbook(stage, monkeypatch)
    await _protected_local_run_and_version_history(workflow, monkeypatch)
    assert set(stage.inspected) == {("Sheet1", "B4")}
    assert stage.applied == [15000, 15000, 16000]


@pytest.mark.anyio
async def test_http_preview_uses_only_the_injected_reader_for_all_three_reads(
    workflow,
    monkeypatch,
    sqlite_db_path,
):
    stage = FixtureWorkbook()
    fixture = workbook.inspect_targets(BOOK, [("Sheet1", "B4")])
    label_addresses = [("Sheet1", "A4")]
    expected_labels = workbook.cell_labels(BOOK, label_addresses)
    expected_headers = workbook.inspect_headers(BOOK, fixture)
    reads = []

    class Reader:
        schema_version = 1

        def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
            assert data == BOOK and addresses == [("Sheet1", "B4")]
            reads.append("targets")
            return [target.model_copy(update={"target_ref": "untrusted"}) for target in fixture]

        def cell_labels(
            self, data: bytes, addresses: list[tuple[str, str]]
        ) -> dict[tuple[str, str], str | None]:
            assert data == BOOK and addresses == label_addresses
            reads.append("labels")
            return expected_labels

        def inspect_headers(
            self, data: bytes, selections: list[Target]
        ) -> dict[tuple[str, str], dict[int, tuple[str, str]]]:
            assert data == BOOK and selections[0].cell == "B4"
            reads.append("headers")
            return expected_headers

    _replace_workbook(stage, monkeypatch, reader=Reader())
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")

    def unexpected(*args, **kwargs):
        pytest.fail("The default workbook reading function must not run with an injected reader.")

    for method in ("inspect_targets", "cell_labels", "inspect_headers"):
        monkeypatch.setattr(workbook, method, unexpected)

    client, path, request, _, _ = workflow
    upload = await client.post(
        "/api/v1/files/upload", files={"file": ("notice.txt", b"12000 and 12,000", "text/plain")}
    )
    assert upload.status_code == 201
    started = await client.post(
        path,
        json={
            **request,
            "source_id": upload.json()["id"],
            "entity_binding": {
                "source_id_column": "거래처코드",
                "rows": [
                    {
                        "sheet": "Sheet1",
                        "cell": "A4",
                        "label": expected_labels[label_addresses[0]],
                        "entity_id": "V-001",
                    }
                ],
            },
        },
    )
    assert started.status_code == 201, started.text
    run = started.json()
    target = run["targets"][0]
    assert target["row_key"] == "V-001" and target["target_ref"] != "untrusted"
    route = f"{path}/{run['id']}"
    rule = await client.put(f"{route}/column-rules/{target['target_ref']}", json={"kind": "AMT"})
    assert rule.status_code == 200 and rule.json()[0]["state"] == "ACTIVE"
    preview = await client.post(
        f"{route}/preview",
        json={
            "engine": "local",
            "evidence_refs": [unit["evidence_ref"] for unit in run["evidence"]],
        },
    )
    assert preview.status_code == 200, preview.text
    payload = json.dumps(preview.json()["payload"], ensure_ascii=False)
    assert "12000" not in payload and "12,000" not in payload and "[M1#" in payload
    assert reads == ["targets", "labels", "headers", "headers", "headers"]
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        (head,) = connection.execute("SELECT current_file_id FROM workbook_heads").fetchone()
        assert head.replace("-", "") == request["workbook_id"].replace("-", "")


@pytest.mark.anyio
async def test_workbook_replacement_cannot_publish_corrupted_formula(workflow, monkeypatch):
    fixture = Path(__file__).parents[1] / "evals/corpus/v1/documents/quote-wrong-formula.xlsx"

    class CorruptsFormula:
        schema_version = 1
        inspect_targets = staticmethod(workbook.inspect_targets)

        def patch_many(self, data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes:
            return fixture.read_bytes()

    _replace_workbook(CorruptsFormula(), monkeypatch)
    client, path, request, _, _ = workflow
    run = (await client.post(path, json=request)).json()
    run_path = f"{path}/{run['id']}"
    proposal = await client.post(
        run_path + "/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "evidence_refs": [run["evidence"][0]["evidence_ref"]],
                    "value": 17000,
                }
            ],
        },
    )
    assert proposal.status_code == 200 and proposal.json()["status"] == "REVIEW_REQUIRED"
    approval = await client.post(
        run_path + "/approve",
        json={"base_version_id": run["base_version_id"], "confirm_unverified": True},
    )
    assert approval.status_code == 400 and approval.json()["error"]["code"] == "INVALID_DOCUMENT"
    unchanged = (await client.get(run_path)).json()
    assert unchanged["status"] == "REVIEW_REQUIRED" and unchanged["draft_file_id"] is None
    assert (await client.post(path, json=request)).json()["base_version_id"] == run[
        "base_version_id"
    ]


async def _protected_local_run_and_version_history(workflow, monkeypatch):
    client, path, request, other, second = workflow

    async def start():
        r = await client.post(path, json=request)
        assert r.status_code == 201, r.text
        return r.json()

    first, competing = await start(), await start()
    ref = first["targets"][0]["target_ref"]
    evidence = next(e["evidence_ref"] for e in first["evidence"] if e["text"] == "15000")

    def proposal(run, value):
        return {
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": value,
                    "evidence_refs": [
                        next(e["evidence_ref"] for e in run["evidence"] if e["text"] == "15000")
                    ],
                }
            ],
        }

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic-model")
    observed = []

    def handle_request(req: httpx.Request):
        outbound = json.loads(req.content)
        url = str(req.url)
        projection = json.loads(outbound["messages"][1]["content"])
        assert projection["targets"][0]["target_ref"] == ref
        assert {item["evidence_ref"] for item in projection["evidence"]} == {
            e["evidence_ref"] for e in first["evidence"]
        }
        assert "010-0000-0000" not in str(outbound)
        assert "가상거래처" not in str(outbound)
        assert "master.xlsx" not in str(outbound) and "notice.hwp" not in str(outbound)
        assert request["source_id"] not in str(outbound) and first["base_sha256"] not in str(
            outbound
        )
        observed.append(url)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(proposal(first, 15000))}}]}
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle_request), **kwargs),
    )
    a = f"{path}/{first['id']}"
    b = f"{path}/{competing['id']}"
    invalid = await client.post(b + "/propose", json=proposal(first, 15000))
    assert invalid.status_code == 422
    alien = proposal(competing, 15000)
    alien["changes"][0]["evidence_refs"] = [evidence]
    assert (await client.post(b + "/propose", json=alien)).status_code == 422
    assert (await client.post(b + "/propose", json=proposal(competing, "0012"))).json()["error"][
        "code"
    ] == "TYPE_MISMATCH"
    r = await client.post(
        a + "/execute",
        json={"engine": "local", "evidence_refs": [e["evidence_ref"] for e in first["evidence"]]},
    )
    assert r.status_code == 200, r.text
    assert observed and r.json()["status"] == "DRAFT_READY" and not r.json()["is_current"]
    ready = r.json()
    assert ready["changes"][0]["origin"] == "model"
    correction = await client.post(a + "/correct", json=proposal(first, 16000))
    assert correction.status_code == 201, correction.text
    revised = correction.json()
    assert revised["id"] != first["id"] and revised["changes"][0]["origin"] == "user"
    assert revised["targets"][0]["target_ref"] != ref and revised["status"] == "REVIEW_REQUIRED"
    assert (await client.get(a)).json()["changes"][0]["value"] == 15000
    card = ready["a2ui"][1]["updateComponents"]
    assert card["surfaceId"] == "run-" + ready["id"]
    assert card["components"] == [
        {"id": "root", "component": "VerifiedCellChange", "targetRef": ref}
    ]
    assert ready["evidence"][0]["text"] not in json.dumps(ready["a2ui"], ensure_ascii=False)
    assert (await client.post(b + "/propose", json=proposal(competing, 15000))).json()[
        "status"
    ] == "DRAFT_READY"
    waiting = (await client.get("/api/v1/attention")).json()
    assert {item["run_id"] for item in waiting if item["kind"] == "document"} == {
        ready["id"],
        competing["id"],
        revised["id"],
    }
    approved = await client.post(a + "/approve", json={"base_version_id": first["base_version_id"]})
    assert approved.json()["is_current"]
    assert (await client.get("/api/v1/attention")).json() == []
    assert (
        await client.post(b + "/approve", json={"base_version_id": competing["base_version_id"]})
    ).status_code == 409
    data = await client.get("/api/v1/files/" + ready["draft_file_id"])
    assert inspect_target(data.content, "Sheet1", "B4").expected_value == 15000
    assert (await client.get("/api/v1/files/" + request["workbook_id"])).content == BOOK

    next_run = await start()
    assert next_run["base_version_id"] == ready["draft_file_id"]
    c = f"{path}/{next_run['id']}"
    review = await client.post(c + "/propose", json=proposal(next_run, 16000))
    assert review.json()["status"] == "REVIEW_REQUIRED" and review.json()["draft_file_id"] is None
    consent = {"base_version_id": next_run["base_version_id"]}
    assert (await client.post(c + "/approve", json=consent)).status_code == 422
    changed = (
        await client.post(c + "/approve", json={**consent, "confirm_unverified": True})
    ).json()
    earlier_copy = await client.get(a + "/approved-file")
    newer_copy = await client.get(c + "/approved-file")
    assert earlier_copy.content == data.content
    assert inspect_target(newer_copy.content, "Sheet1", "B4").expected_value == 16000
    checkpoint = (await client.get(a + "/restore-preview")).json()
    assert checkpoint == {
        "base_version_id": changed["draft_file_id"],
        "edit_revision_id": None,
        "cells": [
            {"sheet": "Sheet1", "cell": "B4", "current_value": 16000, "restored_value": 15000}
        ],
        "truncated": False,
    }
    rejected = await client.post(
        a + "/restore",
        json={
            "base_version_id": checkpoint["base_version_id"],
            "expected_edit_revision_id": str(uuid4()),
        },
    )
    assert rejected.status_code == 409
    restored = (
        await client.post(
            a + "/restore",
            json={
                "base_version_id": checkpoint["base_version_id"],
                "expected_edit_revision_id": checkpoint["edit_revision_id"],
            },
        )
    ).json()
    assert restored["is_current"] and restored["draft_file_id"] != ready["draft_file_id"]
    assert (await client.get("/api/v1/files/" + restored["draft_file_id"])).content == data.content
    assert sum(run["is_current"] for run in (await client.get(path)).json()) == 1
    room2 = f"/api/v1/conversations/{second.id}/documents/runs"
    assert (await client.get(room2 + "/" + first["id"])).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: other)
    assert (await client.get(a)).status_code == 404
    assert (await client.get(a + "/approved-file")).status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize("workflow", ["off", "manual"], indirect=True)
async def test_external_approval_sends_exactly_the_selected_one_use_preview(workflow, monkeypatch):
    review_mode = settings.DOCUMENT_TEXT_REVIEW_EXPERIMENT
    client, path, request, _, _ = workflow
    run = (await client.post(path, json=request)).json()
    url = path + "/" + run["id"]
    refs = {e["text"]: e["evidence_ref"] for e in run["evidence"]}
    evidence = [refs["15000"], refs["010-0000-0000"]]
    body = {
        "engine": "managed",
        "evidence_refs": evidence,
        "additional_terms": ["15000"] if review_mode == "off" else [],
        "additional_aliases": [
            {"alias": "010-0000-0000", "canonical": "가상 연락처", "kind": "TERM"}
        ],
    }
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "dummy-test-credential")
    # External document sends need a verified NER profile; its classifier adds no spans here.
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("verified-ner"), "synthetic"))
    captured = []

    def transport(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        captured.append((str(request.url), request.content))
        numeric_token = next(
            item["text"]
            for item in json.loads(payload["messages"][1]["content"])["evidence"]
            if item["evidence_ref"] == refs["15000"]
        )
        proposal = {
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": {"kind": "token", "token": numeric_token, "as_type": "number"},
                    "evidence_refs": [refs["15000"]],
                }
            ],
        }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(proposal)}}]}
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(transport), **kw),
    )
    assert (
        await client.post(url + "/execute", json={**body, "allow_external": True})
    ).status_code == 422
    result = await client.post(url + "/preview", json=body)
    if review_mode == "manual":
        assert result.status_code == 422 and result.json()["error"]["code"] == "PROTECTION_BLOCKED"
        result = await client.post(url + "/text-review", json=body)
        assert result.status_code == 200, result.text
        pending = result.json()
        assert pending["kind"] == "text-review" and "preview_id" not in pending
        assert result.headers["Cache-Control"] == "no-store" and captured == []
        segment = next(item for item in pending["segments"] if item["ref"] == refs["15000"])
        assert segment["text"] == "15000" and segment["candidates"] == []
        result = await client.post(
            url + "/text-review",
            json={
                **body,
                "text_review": {
                    "review_id": pending["review_id"],
                    "add": [{"segment_id": segment["segment_id"], "start": 0, "end": 5}],
                },
            },
        )
    assert result.status_code == 200, result.text
    prepared = result.json()
    assert prepared["expires_in_seconds"] > 0 and captured == []
    preview = json.dumps(prepared["payload"], ensure_ascii=False)
    for private in [
        "15000",
        "010-0000-0000",
        "가상 연락처",
        "dummy-test-credential",
        request["source_id"],
    ]:
        assert private not in preview
    execution = {**body, "preview_id": prepared["preview_id"], **_review(prepared)}
    assert (await client.post(url + "/execute", json=execution)).status_code == 422
    foreign = (await client.post(path, json=request)).json()
    foreign_url = path + "/" + foreign["id"]
    foreign_refs = [foreign["evidence"][0]["evidence_ref"]]
    expired = await client.post(
        foreign_url + "/execute",
        json={**execution, "evidence_refs": foreign_refs, "allow_external": True},
    )
    assert expired.json()["error"]["code"] == "PREVIEW_EXPIRED" and captured == []
    assert (await client.get(foreign_url)).json()["status"] == "READY"
    result = await client.post(url + "/execute", json={**execution, "allow_external": True})
    assert result.status_code == 200, result.text
    assert captured == [(prepared["destination"], prepared["body"].encode())]
    assert result.json()["changes"][0]["value"] == 15000
    assert result.json()["status"] == "DRAFT_READY"
    assert (
        await client.post(url + "/execute", json={**execution, "allow_external": True})
    ).status_code == 409
    assert len(captured) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("workflow", ["manual"], indirect=True)
async def test_experimental_review_scope_refreshes_after_a_protected_column_change(
    workflow, monkeypatch
):
    client, path, request, _, _ = workflow
    source = await client.post(
        "/api/v1/files/upload",
        files={"file": ("review-notice.txt", "원가 12000\n표시 12,000".encode(), "text/plain")},
    )
    run = (await client.post(path, json={**request, "source_id": source.json()["id"]})).json()
    route = path + "/" + run["id"]
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://model.example.test/v1")
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("verified-ner"), "synthetic"))
    args = {
        "engine": "company",
        "evidence_refs": [entry["evidence_ref"] for entry in run["evidence"]],
    }
    pending = (await client.post(route + "/text-review", json=args)).json()
    assert "12000" in str(pending["segments"]) and "12,000" in str(pending["segments"])
    rule = route + "/column-rules/" + run["targets"][0]["target_ref"]
    assert (await client.put(rule, json={"kind": "AMT"})).status_code == 200
    expired = await client.post(
        route + "/text-review", json={**args, "text_review": {"review_id": pending["review_id"]}}
    )
    assert expired.json()["error"]["code"] == "PREVIEW_EXPIRED"
    pending = (await client.post(route + "/text-review", json=args)).json()
    assert "12000" not in str(pending["segments"]) and "12,000" not in str(pending["segments"])
    final = await client.post(
        route + "/text-review", json={**args, "text_review": {"review_id": pending["review_id"]}}
    )
    assert final.status_code == 200, final.text
    assert "[M1#" in final.json()["body"]


@pytest.mark.anyio
async def test_default_openapi_and_preview_reject_experiment_fields(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "off")
    monkeypatch.setattr(settings, "ENVIRONMENT", "local")
    default_app = create_app()
    schema = default_app.openapi()
    route = next(path for path in schema["paths"] if path.endswith("/runs/{run_id}/preview"))
    contract = schema["paths"][route]["post"]
    assert contract["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/RunExecute"
    }
    assert contract["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/RunPreviewRead"
    }
    assert route.replace("/preview", "/text-review") not in schema["paths"]
    assert "RunTextReviewRequest" not in schema["components"]["schemas"]

    default_app.dependency_overrides[owned_service] = lambda: object()
    route = route.format(conversation_id=uuid4(), run_id=uuid4())
    body = {
        "engine": "company",
        "evidence_refs": ["synthetic"],
        "text_review": {"review_id": "synthetic"},
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=default_app), base_url="http://test"
    ) as client:
        assert (
            await client.post(route.replace("/preview", "/text-review"), json=body)
        ).status_code == 404
        invalid = await client.post(route, json=body)
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["type"] == "extra_forbidden"


@pytest.mark.anyio
async def test_delete_room_preserves_other_rooms_inputs_and_cleans_only_its_files(
    workflow, tmp_path
):
    client, path, request, _, other_room = workflow
    first = (await client.post(path, json=request)).json()
    target = first["targets"][0]["target_ref"]
    evidence = next(item["evidence_ref"] for item in first["evidence"] if item["text"] == "15000")
    draft = (
        await client.post(
            path + "/" + first["id"] + "/propose",
            json={
                "schema_version": 1,
                "changes": [
                    {
                        "op": "set_cell_value",
                        "target_ref": target,
                        "value": 15000,
                        "evidence_refs": [evidence],
                    }
                ],
            },
        )
    ).json()
    first_copy = draft["draft_file_id"]
    assert first_copy
    second = f"/api/v1/conversations/{other_room.id}/documents/runs"
    assert (
        await client.post(second, json={**request, "workbook_id": first_copy})
    ).status_code == 201
    # This room uses the draft as its own input and shares the same notice.
    assert (await client.delete(path.removesuffix("/documents/runs"))).status_code == 204
    assert (await client.get("/api/v1/files/" + first_copy)).status_code == 200
    assert (await client.get("/api/v1/files/" + request["source_id"])).status_code == 200
    assert (await client.get("/api/v1/files/" + request["workbook_id"])).status_code == 404
    assert len((await client.get(second)).json()) == 1
    assert (await client.delete(second.removesuffix("/documents/runs"))).status_code == 204
    assert (await client.get("/api/v1/files/" + first_copy)).status_code == 404
    assert not list((tmp_path / "media").rglob("*.xlsx"))
    assert not list((tmp_path / "media").rglob("*.hwp"))


@pytest.mark.anyio
async def test_remembered_columns_mask_raw_and_display_values_and_block_on_header_drift(
    workflow,
    sqlite_db_path,
    monkeypatch,
):
    client, path, request, _, other = workflow
    upload = await client.post(
        "/api/v1/files/upload",
        files={
            "file": (
                "master-notice.txt",
                "원가 12000\n표시 12,000\n공급가액".encode(),
                "text/plain",
            )
        },
    )
    body = {**request, "source_id": upload.json()["id"]}
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")

    async def start(route, setup):
        response = await client.post(route, json=setup)
        assert response.status_code == 201, response.text
        return response.json()

    initial = await start(path, body)
    route = path + "/" + initial["id"]
    rules = route + "/column-rules"
    rule = rules + "/" + initial["targets"][0]["target_ref"]
    args = {"engine": "local", "evidence_refs": [e["evidence_ref"] for e in initial["evidence"]]}
    old = (await client.post(route + "/preview", json=args)).json()
    assert "12,000" in str(old["payload"]) and "12000" in str(old["payload"])
    setup = (await client.get(rules)).json()[0]
    assert (
        setup["state"] == "UNSET" and setup["header_row"] == 3 and setup["header_label"] == "견적액"
    )
    chosen = await client.put(rule, json={"kind": "AMT"})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()[0]["state"] == "ACTIVE"
    blocked = await client.post(route + "/execute", json={**args, "preview_id": old["preview_id"]})
    assert blocked.json()["error"]["code"] == "PREVIEW_EXPIRED"
    current = (await client.post(route + "/preview", json=args)).json()["payload"]
    assert "[M1#" in str(current) and "12000" not in str(current) and "12,000" not in str(current)
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        stored = connection.execute("SELECT * FROM protected_columns").fetchall()
        assert len(stored) == 1 and "12000" not in str(stored)
        assert "견적액" not in str(stored)
    next_run = await start(path, body)
    assert (await client.get(path + "/" + next_run["id"] + "/column-rules")).json()[0][
        "state"
    ] == "ACTIVE"
    otherpath = f"/api/v1/conversations/{other.id}/documents/runs"
    other_run = await start(otherpath, body)
    assert (await client.get(otherpath + "/" + other_run["id"] + "/column-rules")).json()[0][
        "state"
    ] == "UNSET"

    header = await start(path, {**body, "cell": "B3"})
    header_path = path + "/" + header["id"]
    change = {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "target_ref": header["targets"][0]["target_ref"],
                "value": "공급가액",
                "evidence_refs": [
                    next(e["evidence_ref"] for e in header["evidence"] if e["text"] == "공급가액")
                ],
            }
        ],
    }
    assert (await client.post(header_path + "/propose", json=change)).json()[
        "status"
    ] == "DRAFT_READY"
    assert (
        await client.post(
            header_path + "/approve", json={"base_version_id": header["base_version_id"]}
        )
    ).json()["is_current"]
    newer = await start(path, body)
    route = path + "/" + newer["id"]
    rule = route + "/column-rules/" + newer["targets"][0]["target_ref"]
    state = (await client.get(route + "/column-rules")).json()[0]
    assert state["state"] == "CHANGED" and state["header_label"] == "공급가액"
    args["evidence_refs"] = [e["evidence_ref"] for e in newer["evidence"]]
    blocked = await client.post(route + "/preview", json=args)
    assert blocked.json()["error"]["code"] == "COLUMN_SCHEMA_CHANGED"
    assert (
        await client.put(
            rule, json={"kind": "AMT", "header_row": 3, "expected_revision": state["revision"]}
        )
    ).json()[0]["state"] == "ACTIVE"
    active = (await client.get(route + "/column-rules")).json()[0]
    cleared = await client.request(
        "DELETE", rule, json=await _review_column_removal(client, rule, active["revision"])
    )
    assert cleared.status_code == 200
    assert cleared.json()["rules"][0]["state"] == "UNSET"
    before_rebinding = cleared.json()["rules"][0]["revision"]
    rebound = await client.put(
        rule, json={"kind": "AMT", "header_row": 3, "expected_revision": before_rebinding}
    )
    assert rebound.status_code == 200 and rebound.json()[0]["state"] == "ACTIVE"
    assert rebound.json()[0]["revision"] != before_rebinding


_EMPTY_PROTECTION_MESSAGE = "정규화된 보호 용어가 비어 있거나 중복됩니다."


def _replace_fixture_part(data: bytes, part: str, contents: bytes) -> bytes:
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as original, ZipFile(output, "w") as changed:
        for entry in original.infolist():
            changed.writestr(entry, contents if entry.filename == part else original.read(entry))
    return output.getvalue()


async def _upload_document(client: httpx.AsyncClient, name: str, data: bytes, mime: str) -> str:
    response = await client.post("/api/v1/files/upload", files={"file": (name, data, mime)})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _start_document(client: httpx.AsyncClient, path: str, body: dict) -> dict:
    response = await client.post(path, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def _review_column_removal(client: httpx.AsyncClient, rule: str, revision: str) -> dict:
    review = await client.request(
        "DELETE", rule, json={"confirm": False, "expected_revision": revision}
    )
    assert review.status_code == 200, review.text
    return {
        "confirm": True,
        "expected_revision": revision,
        "impact_token": review.json()["impact_token"],
    }


@pytest.fixture
def filler_transport(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "dummy-test-credential")
    calls = []

    async def capture(*args, **kwargs):
        calls.append("send")
        pytest.fail("Unexpected document transmission")

    monkeypatch.setattr(engines, "completion", capture)
    monkeypatch.setattr(engines, "run_isolated", capture)
    yield calls
    assert calls == []


async def _approve_filler_test_baseline(client: httpx.AsyncClient, path: str, book: str) -> tuple:
    root = f"{path.removesuffix('/runs')}/workbooks/{book}"
    draft = await client.post(
        root + "/edits",
        json={
            "base_version_id": book,
            "changes": [{"sheet": "Sheet1", "cell": "B4", "value": 15000}],
        },
    )
    assert draft.status_code == 201, draft.text
    run = draft.json()
    url = f"{path}/{run['id']}/approved-file"
    approved = await client.post(f"{path}/{run['id']}/approve", json={"base_version_id": book})
    assert approved.status_code == 200, approved.text
    copy = await client.get(url)
    assert copy.status_code == 200
    assert inspect_target(copy.content, "Sheet1", "B4").expected_value == 15000
    return root, url, approved.json()["draft_file_id"], copy.content


async def _assert_filler_blocked(
    client: httpx.AsyncClient,
    path: str,
    run: dict,
    code: str,
    message: str,
    final_status: str,
    details: dict,
) -> None:
    url = f"{path}/{run['id']}"
    evidence = [e["evidence_ref"] for e in run["evidence"] if e["text"] == "15000"]
    assert len(evidence) == 1
    for action, engine in [("preview", "managed"), ("execute", "local")]:
        response = await client.post(
            url + "/" + action, json={"engine": engine, "evidence_refs": evidence}
        )
        assert response.status_code == 422, response.text
        expected_details = details
        if action == "execute" and final_status == "FAILED":
            expected_details = {
                **details,
                "guidance": (
                    "오류 위치에 따라 셀, 방 사전 또는 가림 표현을 수정하거나 근거 자료를 교체하세요. "
                    "새 작업으로 다시 준비하세요."
                ),
            }
        assert response.json() == {
            "error": {"code": code, "message": message, "details": expected_details}
        }
        result = (await client.get(url)).json()
        assert result["status"] == ("READY" if action == "preview" else final_status)
        assert result["draft_file_id"] is None and not result["is_current"]
    assert (await client.get(url + "/draft-file")).status_code == 404


def _empty_filler_details(*locations: dict) -> dict:
    return {
        "reason": "EMPTY_PROTECTION_TERM",
        "locations": list(locations),
        "location_count": len(locations),
        "guidance": (
            "오류 위치에 따라 셀, 방 사전 또는 가림 표현을 수정하거나 근거 자료를 교체하세요. "
            "새 미리보기를 만드세요."
        ),
    }


def _cell_location(target: dict) -> dict:
    column = target["cell"].rstrip("0123456789")
    return {
        "field": "target",
        "target_ref": target["target_ref"],
        "row": int(target["cell"][len(column) :]),
        "column": column,
    }


@pytest.fixture
def managed_filler_receiver(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "dummy-test-credential")
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("verified-ner"), "synthetic"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])
    captured = []
    reply = {}

    def receive(request: httpx.Request) -> httpx.Response:
        captured.append((str(request.url), request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(receive), **kwargs),
    )
    return captured, reply


async def _assert_filler_files_preserved(
    client: httpx.AsyncClient, original: dict[str, bytes], approved: tuple
) -> None:
    root, url, version, data = approved
    assert (await client.get(root)).json()["version"] == version
    assert (await client.get(url)).content == data
    for file_id, uploaded in original.items():
        assert (await client.get(f"/api/v1/files/{file_id}")).content == uploaded


@pytest.mark.anyio
@pytest.mark.parametrize(
    "values",
    [
        pytest.param(["\u3164"], id="single-cell"),
        pytest.param(["\u3164", "\uffa0", "\u3164\u3164", "\u3164\uffa0"], id="multiple-cells"),
        pytest.param(["가상테스트거래처", "\u3164\uffa0"], id="mixed-with-real-value"),
    ],
)
async def test_filler_only_remembered_column_values_are_skipped(
    workflow, managed_filler_receiver, values
):
    client, path, request, _, _ = workflow
    captured, reply = managed_filler_receiver
    part = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(BOOK)) as archive:
        sheet = ET.fromstring(archive.read(part))
    sheet.find(f".//{MAIN}c[@r='A4']/{MAIN}v").text = values[0]
    sheet_data = sheet.find(f"{MAIN}sheetData")
    for row, value in enumerate(values[1:], 5):
        row_element = ET.SubElement(sheet_data, f"{MAIN}row", r=str(row))
        cell = ET.SubElement(row_element, f"{MAIN}c", r=f"A{row}", t="str")
        ET.SubElement(cell, f"{MAIN}v").text = value
    original = _replace_fixture_part(BOOK, part, ET.tostring(sheet))
    book = await _upload_document(client, "filler.xlsx", original, XLSX)
    approved = await _approve_filler_test_baseline(client, path, book)
    edit = await client.post(
        approved[0] + "/edits",
        json={
            "base_version_id": approved[2],
            "changes": [{"sheet": "Sheet1", "cell": "B4", "value": 16000}],
        },
    )
    assert edit.status_code == 201, edit.text
    edit_url = f"{path}/{edit.json()['id']}/draft-file"
    edit_bytes = (await client.get(edit_url)).content
    visible_value = "가상테스트거래처"
    source = await _upload_document(
        client, "explicit-values.txt", f"15000\n{visible_value}".encode(), "text/plain"
    )
    run = await _start_document(
        client,
        path,
        {
            **request,
            "workbook_id": book,
            "source_id": source,
            "cell": "A4",
            "edit_id": edit.json()["id"],
            "additional_targets": [
                *[{"sheet": "Sheet1", "cell": f"A{row}"} for row in range(5, 4 + len(values))],
                {"sheet": "Sheet1", "cell": "B4"},
            ],
        },
    )
    assert [t["expected_value"] for t in run["targets"]] == [*values, 16000]
    url = f"{path}/{run['id']}"
    rule_url = f"{url}/column-rules/{run['targets'][0]['target_ref']}"
    rules = await client.put(rule_url, json={"kind": "ORG", "header_row": 3})
    assert rules.status_code == 200, rules.text
    assert [rule["state"] for rule in rules.json()] == ["ACTIVE"] * len(values) + ["UNSET"]
    skipped = [
        _cell_location(target)
        for target in run["targets"][:-1]
        if target["expected_value"] != visible_value
    ]
    evidence = {e["text"]: e["evidence_ref"] for e in run["evidence"]}
    args = {
        "engine": "managed",
        "evidence_refs": list(evidence.values())
        if visible_value in values
        else [evidence["15000"]],
    }
    preview = await client.post(url + "/preview", json=args)
    assert preview.status_code == 200, preview.text
    prepared = preview.json()
    assert prepared["skipped_protected_cells"] == skipped and captured == []
    body = prepared["body"]
    assert prepared["body_bytes"] == len(body.encode())
    assert prepared["body_sha256"] == sha256(body.encode()).hexdigest()
    projection = json.loads(prepared["payload"]["messages"][1]["content"])
    targets = {item["target_ref"]: item["text"] for item in projection["targets"]}
    assert all("현재 값" not in targets[item["target_ref"]] for item in skipped)
    assert "현재 값" in targets[run["targets"][-1]["target_ref"]]
    assert all(char not in body and char not in preview.text for char in ["\u3164", "\uffa0"])
    assert "skipped_protected_cells" not in body and visible_value not in body
    if visible_value in values:
        assert any("[O" in item["text"] for item in projection["evidence"])
    reply.update(
        schema_version=1,
        changes=[
            {
                "op": "set_cell_value",
                "target_ref": run["targets"][-1]["target_ref"],
                "value": 15000,
                "evidence_refs": [evidence["15000"]],
            }
        ],
    )
    result = await client.post(
        url + "/execute",
        json={
            **args,
            "allow_external": True,
            "preview_id": prepared["preview_id"],
            **_review(prepared),
        },
    )
    assert result.status_code == 200, result.text
    assert captured == [(prepared["destination"], body.encode())]
    assert (await client.get(edit_url)).content == edit_bytes
    await _assert_filler_files_preserved(client, {book: original}, approved)


@pytest.mark.anyio
async def test_filler_only_changed_protected_header_blocks_document(
    workflow, filler_transport, monkeypatch
):
    client, path, request, _, _ = workflow
    book = request["workbook_id"]
    approved = await _approve_filler_test_baseline(client, path, book)
    initial = await _start_document(client, path, {**request, "cell": "A4"})
    rule_url = f"{path}/{initial['id']}/column-rules/{initial['targets'][0]['target_ref']}"
    saved = await client.put(rule_url, json={"kind": "ORG", "header_row": 3})
    assert saved.status_code == 200, saved.text
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("verified-ner"), "synthetic"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])
    earlier_preview = await client.post(
        f"{path}/{initial['id']}/preview",
        json={
            "engine": "managed",
            "evidence_refs": [
                e["evidence_ref"] for e in initial["evidence"] if e["text"] == "15000"
            ],
        },
    )
    assert earlier_preview.status_code == 200, earlier_preview.text
    edit = await client.post(
        approved[0] + "/edits",
        json={
            "base_version_id": approved[2],
            "changes": [{"sheet": "Sheet1", "cell": "A3", "value": "\u3164\uffa0"}],
        },
    )
    assert edit.status_code == 201, edit.text
    run = await _start_document(
        client, path, {**request, "cell": "A4", "edit_id": edit.json()["id"]}
    )
    rules = (await client.get(f"{path}/{run['id']}/column-rules")).json()
    assert rules[0]["state"] == "CHANGED" and rules[0]["header_label"] == "\u3164\uffa0"
    message = "기억한 열의 헤더가 달라졌습니다. 보호 규칙을 다시 확인하세요."
    details = {
        "reason": "EMPTY_PROTECTED_HEADER",
        "target_ref": run["targets"][0]["target_ref"],
        "header_row": 3,
        "guidance": "헤더 이름을 수정하거나 이름이 있는 헤더 행을 다시 선택한 뒤 새 미리보기를 만드세요.",
    }
    await _assert_filler_blocked(
        client, path, run, "COLUMN_SCHEMA_CHANGED", message, "READY", details
    )
    evidence = [e["evidence_ref"] for e in run["evidence"] if e["text"] == "15000"]
    url = f"{path}/{run['id']}"
    external = await client.post(
        url + "/execute",
        json={
            "engine": "managed",
            "evidence_refs": evidence,
            "allow_external": True,
            "preview_id": earlier_preview.json()["preview_id"],
        },
    )
    assert external.status_code == 422
    assert external.json() == {
        "error": {"code": "COLUMN_SCHEMA_CHANGED", "message": message, "details": details}
    }
    assert (await client.get(url)).json()["status"] == "READY"
    await _assert_filler_files_preserved(client, {book: BOOK}, approved)
    rebound = await client.put(
        f"{path}/{run['id']}/column-rules/{run['targets'][0]['target_ref']}",
        json={"kind": "ORG", "header_row": 3, "expected_revision": rules[0]["revision"]},
    )
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()[0]["state"] == "ACTIVE"
    preview = await client.post(
        url + "/preview", json={"engine": "local", "evidence_refs": evidence}
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()["body"]
    assert "\u3164" not in body and "\uffa0" not in body and "가상거래처" not in body
    await _assert_filler_files_preserved(client, {book: BOOK}, approved)


@pytest.mark.anyio
async def test_filler_only_hwpx_value_under_protected_header_blocks_document(
    workflow, filler_transport, monkeypatch
):
    client, path, request, _, _ = workflow
    book = request["workbook_id"]
    approved = await _approve_filler_test_baseline(client, path, book)
    part = "Contents/section0.xml"
    with ZipFile(io.BytesIO(NOTICE)) as archive:
        section = archive.read(part)
    original = _replace_fixture_part(
        NOTICE, part, section.replace(b"010-0000-0000", "\uffa0".encode())
    )
    monkeypatch.setattr(
        "app.services.file_upload.extract_hancom_text", AsyncMock(return_value=None)
    )
    source = await _upload_document(client, "filler.hwpx", original, "application/hwp+zip")
    run = await _start_document(client, path, {**request, "source_id": source})
    value = next(e for e in run["evidence"] if e["text"] == "\uffa0")
    assert value["column_header"] == "연락처"
    await _assert_filler_blocked(
        client,
        path,
        run,
        "PROTECTION_BLOCKED",
        _EMPTY_PROTECTION_MESSAGE,
        "FAILED",
        _empty_filler_details({"field": "evidence", "evidence_ref": value["evidence_ref"]}),
    )
    await _assert_filler_files_preserved(client, {book: BOOK, source: original}, approved)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("alias", "canonical"),
    [("\u3164", "가상대표표기"), ("가상별칭", "\uffa0")],
    ids=["alias", "canonical"],
)
async def test_filler_only_legacy_room_dictionary_blocks_document(
    workflow, filler_transport, sqlite_db_path, alias, canonical
):
    client, path, request, _, _ = workflow
    book = request["workbook_id"]
    approved = await _approve_filler_test_baseline(client, path, book)
    room = UUID(path.split("/")[4])
    alias_url = f"/api/v1/runtime/rooms/{room}/aliases"
    result = await client.put(
        alias_url, json={"alias": alias, "canonical": canonical, "kind": "ORG"}
    )
    assert result.status_code == 422 and (await client.get(alias_url)).json() == []
    with closing(sqlite3.connect(sqlite_db_path)) as connection, connection:
        connection.execute(
            "INSERT INTO alias_map (conversation_id, alias, canonical, kind) VALUES (?, ?, ?, ?)",
            (room.hex, alias, canonical, "ORG"),
        )
    run = await _start_document(client, path, request)
    await _assert_filler_blocked(
        client,
        path,
        run,
        "PROTECTION_BLOCKED",
        _EMPTY_PROTECTION_MESSAGE,
        "FAILED",
        _empty_filler_details(
            {"field": "room_dictionary", "part": "alias" if alias == "\u3164" else "canonical"}
        ),
    )
    await _assert_filler_files_preserved(client, {book: BOOK}, approved)


@pytest.mark.anyio
async def test_duplicate_protection_term_keeps_generic_error(workflow, filler_transport):
    client, path, request, _, _ = workflow
    run = await _start_document(client, path, request)
    body = {
        "engine": "local",
        "evidence_refs": [run["evidence"][0]["evidence_ref"]],
        "additional_terms": ["Acme", "\uff21\uff43\uff4d\uff45"],
    }
    response = await client.post(f"{path}/{run['id']}/preview", json=body)
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "PROTECTION_BLOCKED",
            "message": _EMPTY_PROTECTION_MESSAGE,
            "details": None,
        }
    }
    response = await client.post(
        f"{path}/{run['id']}/preview", json={**body, "additional_terms": ["\u3164"]}
    )
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "PROTECTION_BLOCKED",
            "message": _EMPTY_PROTECTION_MESSAGE,
            "details": _empty_filler_details({"field": "additional_terms", "index": 0}),
        }
    }


@pytest.mark.anyio
@pytest.mark.parametrize("empty_first", [False, True], ids=["duplicates-first", "empty-first"])
async def test_empty_protection_term_takes_precedence_over_duplicates(
    workflow, filler_transport, empty_first
):
    client, path, request, _, _ = workflow
    run = await _start_document(client, path, request)
    duplicates = ["김가람", "김가람\u200b"]
    terms = ["\u3164", *duplicates] if empty_first else [*duplicates, "\u3164"]
    response = await client.post(
        f"{path}/{run['id']}/preview",
        json={
            "engine": "local",
            "evidence_refs": [run["evidence"][0]["evidence_ref"]],
            "additional_terms": terms,
        },
    )
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "PROTECTION_BLOCKED",
            "message": _EMPTY_PROTECTION_MESSAGE,
            "details": _empty_filler_details(
                {"field": "additional_terms", "index": 0 if empty_first else 2}
            ),
        }
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "value",
    [
        pytest.param("\u3164 ", id="space"),
        pytest.param("\u3164-", id="separator"),
        pytest.param("\u31641", id="digit"),
        pytest.param("김\uffa0", id="hangul"),
        pytest.param("-\u3164-\uffa0-", id="separators-around-gaps"),
        pytest.param("\u3164++$~", id="symbols-after-gap"),
    ],
)
async def test_filler_with_short_value_is_blocked_before_masking(
    workflow, filler_transport, monkeypatch, caplog, value
):
    client, path, request, _, _ = workflow
    original = patch(BOOK, inspect_target(BOOK, "Sheet1", "A4"), value)
    book = await _upload_document(client, "short-value.xlsx", original, XLSX)
    approved = await _approve_filler_test_baseline(client, path, book)
    run = await _start_document(client, path, {**request, "workbook_id": book, "cell": "A4"})
    assert run["targets"][0]["expected_value"] == value
    url = f"{path}/{run['id']}"
    saved = await client.put(
        f"{url}/column-rules/{run['targets'][0]['target_ref']}",
        json={"kind": "PER", "header_row": 3},
    )
    assert saved.status_code == 200, saved.text
    payload = AsyncMock(side_effect=AssertionError("Short residual reached the masking pipeline"))
    monkeypatch.setattr(engines, "_document_payload", payload)
    await _assert_filler_blocked(
        client,
        path,
        run,
        "PROTECTION_BLOCKED",
        "채움 문자를 제외한 보호 셀의 값을 확인하세요.",
        "READY",
        {
            "reason": "SHORT_PROTECTED_CELL_RESIDUAL",
            "locations": [_cell_location(run["targets"][0])],
            "location_count": 1,
            "guidance": "표시된 셀의 값을 수정하거나 실제로 비운 뒤 새 미리보기를 만드세요.",
        },
    )
    payload.assert_not_called()
    assert value not in caplog.text
    assert all(value not in str(getattr(record, "details", "")) for record in caplog.records)
    await _assert_filler_files_preserved(client, {book: original}, approved)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "value",
    [
        pytest.param("\u3164\U000e0031\U000e007f", id="tag-characters"),
        pytest.param("\uffa0\ufe0f", id="variation-selector"),
        pytest.param("\u202e\u202c", id="bidi-control-only"),
        pytest.param("\U000e0100", id="ideographic-variation-selector-only"),
        pytest.param("\u00ad", id="soft-hyphen-only"),
    ],
)
async def test_protected_cell_with_unsupported_control_characters_is_blocked(
    workflow, filler_transport, caplog, value
):
    client, path, request, _, _ = workflow
    original = patch(BOOK, inspect_target(BOOK, "Sheet1", "A4"), value)
    book = await _upload_document(client, "control-value.xlsx", original, XLSX)
    approved = await _approve_filler_test_baseline(client, path, book)
    run = await _start_document(client, path, {**request, "workbook_id": book, "cell": "A4"})
    rule = f"{path}/{run['id']}/column-rules/{run['targets'][0]['target_ref']}"
    saved = await client.put(rule, json={"kind": "ORG"})
    assert saved.status_code == 200, saved.text
    await _assert_filler_blocked(
        client,
        path,
        run,
        "PROTECTION_BLOCKED",
        "보호 셀에 확인이 필요한 제어 문자가 있습니다.",
        "READY",
        {
            "reason": "UNSUPPORTED_PROTECTED_CELL_CONTROL",
            "locations": [_cell_location(run["targets"][0])],
            "location_count": 1,
            "guidance": "표시된 셀의 값을 수정하거나 실제로 비운 뒤 새 미리보기를 만드세요.",
        },
    )
    assert value not in caplog.text
    assert all(value not in str(getattr(record, "details", "")) for record in caplog.records)
    await _assert_filler_files_preserved(client, {book: original}, approved)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("raw", "expected", "display", "error"),
    [
        pytest.param("\u3164", "\u3164", None, "COLUMN_DISPLAY_UNKNOWN", id="display-unknown"),
        pytest.param("\u3164", "\u3164", "MISSING", "VERSION_CONFLICT", id="display-missing"),
        pytest.param("\u3164", "\u3164", "가상표시값", "PROTECTION_BLOCKED", id="display-value"),
        pytest.param("\u3164", "가상기대값", "\u3164", "VERSION_CONFLICT", id="expected-value"),
        pytest.param("\u3164숨은가상값", "\u3164", "\u3164", "VERSION_CONFLICT", id="raw-value"),
    ],
)
async def test_filler_requires_all_cell_representations(
    workflow, filler_transport, sqlite_db_path, raw, expected, display, error
):
    client, path, request, _, _ = workflow
    original = patch(BOOK, inspect_target(BOOK, "Sheet1", "A4"), raw)
    book = await _upload_document(client, "different-values.xlsx", original, XLSX)
    approved = await _approve_filler_test_baseline(client, path, book)
    run = await _start_document(client, path, {**request, "workbook_id": book, "cell": "A4"})
    url = f"{path}/{run['id']}"
    saved = await client.put(
        f"{url}/column-rules/{run['targets'][0]['target_ref']}", json={"kind": "ORG"}
    )
    assert saved.status_code == 200, saved.text
    with closing(sqlite3.connect(sqlite_db_path)) as connection, connection:
        connection.execute(
            "UPDATE document_runs SET workbook_ir = json_set(workbook_ir, "
            "'$.units[0].expected_value', ?, '$.units[0].formatted_value', ?) WHERE id = ?",
            (expected, display, UUID(run["id"]).hex),
        )
        if display == "MISSING":
            connection.execute(
                "UPDATE document_runs SET workbook_ir = json_remove(workbook_ir, "
                "'$.units[0].formatted_value') WHERE id = ?",
                (UUID(run["id"]).hex,),
            )
    for action in ("preview", "execute"):
        response = await client.post(
            f"{url}/{action}",
            json={"engine": "local", "evidence_refs": [run["evidence"][0]["evidence_ref"]]},
        )
        assert response.status_code in {409, 422}, response.text
        assert response.json()["error"]["code"] == error
        assert all(
            value not in response.text for value in ("가상표시값", "가상기대값", "숨은가상값")
        )
        if error == "PROTECTION_BLOCKED":
            assert response.json()["error"]["details"]["locations"] == [
                _cell_location(run["targets"][0])
            ]
    await _assert_filler_files_preserved(client, {book: original}, approved)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "1",
        "\u3164\u200b가상테스트거래처",
        "가상\uffa0테스트거래처",
        "가상테스트거래처\u3164",
        "가상정여울\u200e",
        "\u202a010-0000-0017\u202c",
        "샘플연락처☎\ufe0f",
        "☎\ufe0f",
        "漢\U000e0100",
    ],
)
async def test_column_recovery_preserves_existing_value_types_and_masks_hidden_text(
    workflow, filler_transport, monkeypatch, value
):
    client, path, request, _, _ = workflow
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])
    book = request["workbook_id"]
    approved = await _approve_filler_test_baseline(client, path, book)
    edit = await client.post(
        approved[0] + "/edits",
        json={
            "base_version_id": approved[2],
            "changes": [{"sheet": "Sheet1", "cell": "A4", "value": value}],
        },
    )
    assert edit.status_code == 201, edit.text
    edit_id = edit.json()["id"]
    run = await _start_document(client, path, {**request, "cell": "A4", "edit_id": edit_id})
    assert run["targets"][0]["expected_value"] == value
    url = f"{path}/{run['id']}"
    saved = await client.put(
        f"{url}/column-rules/{run['targets'][0]['target_ref']}", json={"kind": "ORG"}
    )
    assert saved.status_code == 200, saved.text
    preview = await client.post(
        url + "/preview",
        json={"engine": "local", "evidence_refs": [run["evidence"][0]["evidence_ref"]]},
    )
    if value == "":
        assert preview.status_code == 422
        assert preview.json()["error"]["code"] == "PROTECTION_BLOCKED"
    else:
        assert preview.status_code == 200, preview.text
        data = preview.json()
        assert data["skipped_protected_cells"] == []
        target = json.loads(data["payload"]["messages"][1]["content"])["targets"][0]["text"]
        if value:
            current = target.split("현재 값: ", 1)[1]
            token, _ = strip_ignorable_with_offsets(current)
            assert token.startswith("[") and token.endswith("]")
            visible, _ = strip_ignorable_with_offsets(value)
            if len(visible) > 1:
                assert visible not in data["body"] and value not in data["body"]
        assert "가상테스트거래처" not in data["body"]
    assert (await client.get(approved[0])).json()["edit_id"] == edit_id
    await _assert_filler_files_preserved(client, {book: BOOK}, approved)


@pytest.mark.anyio
async def test_column_removal_requires_confirmation_and_expires_only_affected_previews(
    workflow, managed_filler_receiver, monkeypatch
):
    client, path, request, other, _ = workflow
    captured, reply = managed_filler_receiver
    book = request["workbook_id"]
    approved = await _approve_filler_test_baseline(client, path, book)
    edit = await client.post(
        approved[0] + "/edits",
        json={
            "base_version_id": approved[2],
            "changes": [{"sheet": "Sheet1", "cell": "A4", "value": "\u3164가상해제대상"}],
        },
    )
    assert edit.status_code == 201, edit.text
    edit_id = edit.json()["id"]
    edit_url = f"{path}/{edit_id}/draft-file"
    edit_bytes = (await client.get(edit_url)).content
    run = await _start_document(
        client,
        path,
        {**request, "edit_id": edit_id, "additional_targets": [{"sheet": "Sheet1", "cell": "A4"}]},
    )
    url = f"{path}/{run['id']}"
    rule = f"{url}/column-rules/{run['targets'][1]['target_ref']}"
    evidence = next(e["evidence_ref"] for e in run["evidence"] if e["text"] == "15000")
    args = {"engine": "managed", "evidence_refs": [evidence]}

    async def preview(route: str, body: dict) -> dict:
        response = await client.post(route + "/preview", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    earlier_run = await _start_document(client, path, {**request, "edit_id": edit_id, "cell": "A4"})
    earlier_url = f"{path}/{earlier_run['id']}"
    earlier_args = {
        "engine": "managed",
        "evidence_refs": [earlier_run["evidence"][0]["evidence_ref"]],
    }
    before_rule = await preview(earlier_url, earlier_args)
    unrelated = await _start_document(client, path, request)
    unrelated_url = f"{path}/{unrelated['id']}"
    unrelated_args = {
        "engine": "managed",
        "evidence_refs": [unrelated["evidence"][0]["evidence_ref"]],
    }
    unaffected = await preview(unrelated_url, unrelated_args)
    saved = await client.put(rule, json={"kind": "ORG"})
    assert saved.status_code == 200, saved.text
    assert before_rule["preview_id"] not in {
        entry.identifier for entry in protected_preview._held.values()
    }
    revision = saved.json()[1]["revision"]
    assert revision
    protected = await preview(url, args)
    assert "가상해제대상" not in protected["body"]
    confirmation = await _review_column_removal(client, rule, revision)
    assert (await client.delete(rule)).status_code == 422
    for missing in (
        {"expected_revision": revision},
        {"confirm": True},
        {"confirm": True, "expected_revision": revision},
        {"confirm": "true", "expected_revision": revision},
    ):
        blocked = await client.request("DELETE", rule, json=missing)
        assert blocked.status_code == 422 and captured == []
    stale = await client.request(
        "DELETE", rule, json={**confirmation, "expected_revision": str(uuid4())}
    )
    assert stale.status_code == 409
    with monkeypatch.context() as unauthorized:
        unauthorized.setitem(app.dependency_overrides, get_current_user, lambda: other)
        assert (await client.request("DELETE", rule, json=confirmation)).status_code in {403, 404}
    assert (await client.get(url + "/column-rules")).json()[1]["revision"] == revision
    removed = await client.request("DELETE", rule, json=confirmation)
    assert removed.status_code == 200, removed.text
    data = removed.json()
    held_ids = {entry.identifier for entry in protected_preview._held.values()}
    assert protected["preview_id"] not in held_ids and unaffected["preview_id"] in held_ids
    assert data["rules"][1]["state"] == "UNSET"
    assert data["rules"][1]["revision"] != revision
    assert data["impact"] == {
        "conversation_id": path.split("/")[4],
        "workbook_id": book,
        "sheet": "Sheet1",
        "column": "A",
        "target_refs": [run["targets"][1]["target_ref"]],
        "ready_run_count": 2,
        "subsequent_runs": "SAME_WORKBOOK_COLUMN",
        "may_leave_values_unmasked": True,
    }
    assert "가상해제대상" not in removed.text
    for route, body, earlier in ((earlier_url, earlier_args, before_rule), (url, args, protected)):
        stale = await client.post(
            route + "/execute",
            json={**body, "allow_external": True, "preview_id": earlier["preview_id"]},
        )
        assert stale.json()["error"]["code"] == "PREVIEW_EXPIRED" and captured == []
        assert (await client.get(route)).json()["status"] == "READY"
    fresh = await preview(url, args)
    assert (
        await client.post(url + "/execute", json={**args, "preview_id": fresh["preview_id"]})
    ).status_code == 422
    assert captured == []
    reply.update(
        schema_version=1,
        changes=[
            {
                "op": "set_cell_value",
                "target_ref": run["targets"][0]["target_ref"],
                "value": 15000,
                "evidence_refs": [evidence],
            }
        ],
    )
    consent = {
        **args,
        "allow_external": True,
        "preview_id": fresh["preview_id"],
        **_review(fresh),
    }
    assert (await client.post(url + "/execute", json=consent)).status_code == 200
    assert (await client.post(url + "/execute", json=consent)).status_code == 409
    assert captured == [(fresh["destination"], fresh["body"].encode())]
    reply["changes"][0]["target_ref"] = unrelated["targets"][0]["target_ref"]
    reply["changes"][0]["evidence_refs"] = unrelated_args["evidence_refs"]
    unchanged = await client.post(
        unrelated_url + "/execute",
        json={
            **unrelated_args,
            "allow_external": True,
            "preview_id": unaffected["preview_id"],
            **_review(unaffected),
        },
    )
    assert unchanged.status_code == 200, unchanged.text
    assert captured[1:] == [(unaffected["destination"], unaffected["body"].encode())]
    assert (await client.get(edit_url)).content == edit_bytes
    await _assert_filler_files_preserved(client, {book: BOOK}, approved)


@pytest.mark.anyio
async def test_column_removal_wire_contract_used_by_workbench(workflow):
    client, path, request, _, _ = workflow
    run = await _start_document(client, path, request)
    await _start_document(client, path, request)
    await _start_document(client, path, {**request, "cell": "A4"})
    route = f"{path}/{run['id']}"
    rules = route + "/column-rules"
    rule = rules + "/" + run["targets"][0]["target_ref"]
    wire_path = Path(__file__).parents[2] / "test-fixtures/column-rule-removal.json"
    template = wire_path.read_text(encoding="utf-8")
    spec = json.loads(template)
    saved = await client.put(rule, json=spec["save"]["request"])
    assert saved.status_code == 200, saved.text
    revision = saved.json()[0]["revision"]
    spec = json.loads(
        template.replace('"t1"', json.dumps(run["targets"][0]["target_ref"]))
        .replace(spec["inspect"]["expected_revision"], revision)
        .replace(spec["impact"]["conversation_id"], path.split("/")[4])
        .replace(spec["impact"]["workbook_id"], request["workbook_id"])
    )
    assert saved.json() == spec["save"]["rules"]
    inspected = await client.request("DELETE", rule, json=spec["inspect"])
    assert inspected.status_code == 200, inspected.text
    token = inspected.json()["impact_token"]
    assert inspected.json() == {
        "rules": spec["save"]["rules"],
        "impact": spec["impact"],
        "impact_token": token,
    }
    assert (await client.get(rules)).json() == spec["save"]["rules"]

    stale = await client.put(rule, json=spec["save"]["request"])
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "COLUMN_RULE_CHANGED"
    removed = await client.request(
        "DELETE", rule, json={**spec["remove"]["request"], "impact_token": token}
    )
    assert removed.status_code == 200, removed.text
    removed_revision = removed.json()["rules"][0]["revision"]
    assert removed_revision != revision
    spec["remove"]["rules"][0]["revision"] = removed_revision
    assert removed.json() == {
        "rules": spec["remove"]["rules"],
        "impact": spec["impact"],
        "impact_token": None,
    }

    stale = await client.put(rule, json={**spec["save"]["request"], "expected_revision": revision})
    assert stale.status_code == 409
    assert (await client.get(rules)).json() == spec["remove"]["rules"]
    rebound = await client.put(
        rule, json={**spec["save"]["request"], "expected_revision": removed_revision}
    )
    assert rebound.status_code == 200 and rebound.json()[0]["state"] == "ACTIVE"
    assert rebound.json()[0]["revision"] != removed_revision


@pytest.mark.anyio
async def test_column_removal_token_expires_and_binds_run_revision_and_impact(
    workflow, monkeypatch
):
    client, path, request, _, _ = workflow
    clock = 1000.0
    monkeypatch.setattr(columns, "monotonic", lambda: clock)
    first = await _start_document(client, path, request)
    second = await _start_document(client, path, request)
    first_rule = f"{path}/{first['id']}/column-rules/{first['targets'][0]['target_ref']}"
    second_rule = f"{path}/{second['id']}/column-rules/{second['targets'][0]['target_ref']}"
    saved = await client.put(first_rule, json={"kind": "AMT"})
    assert saved.status_code == 200, saved.text
    revision = saved.json()[0]["revision"]
    old = await client.request(
        "DELETE", first_rule, json={"confirm": False, "expected_revision": str(uuid4())}
    )
    assert old.status_code == 409 and old.json()["error"]["code"] == "COLUMN_RULE_CHANGED"

    approval = await _review_column_removal(client, first_rule, revision)
    token = approval["impact_token"]
    forged = {**approval, "impact_token": token[:-1] + ("a" if token[-1] != "a" else "b")}
    for target, body in ((second_rule, approval), (first_rule, forged)):
        rejected = await client.request("DELETE", target, json=body)
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "COLUMN_RULE_IMPACT_EXPIRED"

    clock += 61
    expired = await client.request("DELETE", first_rule, json=approval)
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "COLUMN_RULE_IMPACT_EXPIRED"

    approval = await _review_column_removal(client, first_rule, revision)
    await _start_document(client, path, request)
    drift = await client.request("DELETE", first_rule, json=approval)
    assert drift.status_code == 409
    assert drift.json()["error"]["code"] == "COLUMN_RULE_IMPACT_EXPIRED"
    assert (await client.get(first_rule.rsplit("/", 1)[0])).json()[0]["revision"] == revision
    approved = await _review_column_removal(client, first_rule, revision)
    removed = await client.request("DELETE", first_rule, json=approved)
    assert removed.status_code == 200, removed.text
    assert removed.json()["impact"]["ready_run_count"] == 3
    assert (await client.request("DELETE", first_rule, json=approved)).status_code == 409


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("action", "pause_during_recheck"),
    [("preview", False), ("execute", False), ("execute", True)],
)
async def test_column_removal_blocks_overlapping_preparation_and_dispatch(
    workflow, managed_filler_receiver, monkeypatch, action, pause_during_recheck
):
    client, path, request, _, _ = workflow
    captured, _ = managed_filler_receiver
    run = await _start_document(client, path, request)
    url = f"{path}/{run['id']}"
    another = await _start_document(client, path, request)
    rule = f"{path}/{another['id']}/column-rules/{another['targets'][0]['target_ref']}"
    saved = await client.put(rule, json={"kind": "AMT"})
    assert saved.status_code == 200, saved.text
    revision = saved.json()[0]["revision"]
    args = {"engine": "managed", "evidence_refs": [run["evidence"][0]["evidence_ref"]]}
    if action == "execute":
        if not pause_during_recheck:
            args.update(engine="claude-managed")
        preview = await client.post(url + "/preview", json=args)
        assert preview.status_code == 200, preview.text
        args.update(
            preview_id=preview.json()["preview_id"],
            allow_external=True,
            **_review(preview.json()),
        )
    paused = Event()
    resume = Event()
    if pause_during_recheck:
        read_dictionary = protected_runtime.room_dictionary
        seen = False

        async def pending_dictionary(db, room):
            nonlocal seen
            if seen:
                paused.set()
                await resume.wait()
            seen = True
            return await read_dictionary(db, room)

        monkeypatch.setattr(protected_runtime, "room_dictionary", pending_dictionary)
    elif action == "preview":
        original = engines._document_payload

        async def pending(*args, **kwargs):
            paused.set()
            await resume.wait()
            return await original(*args, **kwargs)

        monkeypatch.setattr(engines, "_document_payload", pending)
    else:

        async def pending(*, prompt, infer):
            paused.set()
            await resume.wait()
            try:
                return await infer()
            except engines.NotSent as declined:
                raise declined.outcome from None

        monkeypatch.setattr(engines, "run_isolated", pending)
    responses = []

    async def act() -> None:
        responses.append(await client.post(f"{url}/{action}", json=args))

    async with create_task_group() as workers:
        workers.start_soon(act)
        with fail_after(10):
            await paused.wait()
        removed = await client.request(
            "DELETE", rule, json=await _review_column_removal(client, rule, revision)
        )
        assert removed.status_code == 200, removed.text
        resume.set()
    assert responses[0].json()["error"]["code"] == "PREVIEW_EXPIRED"
    assert captured == []
    assert (await client.get(url)).json()["status"] == "READY"


@pytest.mark.anyio
async def test_new_files_follow_commit_savepoint_outer_rollback_and_failed_insert(
    workflow, sqlite_db_path, tmp_path
):
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from app.services.file_upload import FileUploadService

    engine = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(sqlite_db_path)))
    sessions = async_sessionmaker(engine)
    async with sessions() as db:
        owner = await db.scalar(select(User.id).where(User.email == "doc@example.test"))

        async def save(name, uid=owner):
            return await FileUploadService(db).upload(
                user_id=uid, file_data=b"test", filename=name, content_type="text/plain"
            )

        def exists(row):
            return (tmp_path / "media" / row).is_file()

        before = (await save("outer.txt")).storage_path
        nested = await db.begin_nested()
        nested_drop = (await save("savepoint.txt")).storage_path
        await nested.rollback()
        assert exists(before) and not exists(nested_drop)
        async with db.begin_nested():
            nested_keep = (await save("keep.txt")).storage_path
        assert exists(nested_keep)
        await db.rollback()
        assert not exists(before) and not exists(nested_keep)
        committed = (await save("committed.txt")).storage_path
        await db.commit()
        assert exists(committed)
        from app.services.documents.cleanup import after_room_deleted

        async with db.begin_nested():
            after_room_deleted(db, uuid4(), [committed])
        assert exists(committed)
        await db.rollback()
        assert exists(committed)
        with pytest.raises(IntegrityError):
            await save("invalid-owner.txt", uuid4())
        await db.rollback()
        assert not list((tmp_path / "media").rglob("*invalid-owner.txt"))
        abandoned = (await save("abandoned.txt")).storage_path
    assert exists(committed) and not exists(abandoned)
    await engine.dispose()


@pytest.mark.anyio
async def test_concurrent_model_dispatch_claims_once(workflow, monkeypatch):
    import asyncio

    from app.services import protected_runtime

    client, path, request, _, _ = workflow
    run = (await client.post(path, json=request)).json()
    ref = run["evidence"][0]["evidence_ref"]
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def slow(**kwargs):
        calls.append(1)
        entered.set()
        await release.wait()
        return {
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": 15000,
                    "evidence_refs": [ref],
                }
            ],
        }

    monkeypatch.setattr(protected_runtime, "run_protected_document", slow)
    url = path + "/" + run["id"] + "/execute"
    body = {"engine": "local", "evidence_refs": [ref]}
    first = asyncio.create_task(client.post(url, json=body))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        assert (await client.post(url, json=body)).status_code == 409
    finally:
        release.set()
    assert (await first).status_code == 200 and len(calls) == 1


@pytest.mark.parametrize(
    ("excerpt", "value", "direct"),
    [
        ("견적액: -15,000원", -15000, True),
        ("금액-15000", 15000, False),
        ("식별자 15000", 15000, False),
        ("코드0015000", 15000, False),
        ("0012", 12, False),
        ("1.2.3", 2, False),
        ("A-15000", 15000, False),
        ("1.25", 1, False),
        ("15,000", 15000, True),
    ],
)
def test_direct_numeric_evidence_is_a_complete_field(excerpt, value, direct):
    from app.schemas.documents import Evidence
    from app.services.documents.facade import _supported

    assert (
        _supported(value, [Evidence(evidence_ref="a", text=excerpt, location="line 1")]) is direct
    )
    assert not _supported(
        15000, [Evidence(evidence_ref="b", text="15000", location="line", column_header="품목코드")]
    )


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["all", "review_subset", "draft_subset"])
async def test_multiple_selected_targets_apply_as_one_approval(workflow, mode):
    client, path, request, _, _ = workflow
    select_subset = mode != "all"
    draft_ready = mode == "draft_subset"
    if draft_ready:
        upload = await client.post(
            "/api/v1/files/upload",
            files={
                "file": ("notice.txt", "15000\n새 가상거래처".encode(), "text/plain"),
            },
        )
        assert upload.status_code == 201
        request = {**request, "source_id": upload.json()["id"]}
    extra = {"sheet": "Sheet1", "cell": "A4"}
    r = await client.post(path, json={**request, "additional_targets": [extra]})
    run = r.json()
    assert len(run["targets"]) == 2
    ir = (await client.get(path + "/" + run["id"] + "/sources")).json()
    assert ir[0]["fingerprint"] and len(ir[1]["units"]) == 2
    evidence = next(u for u in run["evidence"] if u["text"] == "15000")
    changes = [
        {
            "op": "set_cell_value",
            "target_ref": run["targets"][0]["target_ref"],
            "value": 15000,
            "evidence_refs": [evidence["evidence_ref"]],
        },
        {
            "op": "set_cell_value",
            "target_ref": run["targets"][1]["target_ref"],
            "value": "새 가상거래처",
            "evidence_refs": [evidence["evidence_ref"]],
            "basis": "derived",
        },
    ]
    if draft_ready:
        name_evidence = next(unit for unit in run["evidence"] if unit["text"] == "새 가상거래처")
        changes[1].update(evidence_refs=[name_evidence["evidence_ref"]], basis="direct")
    route = path + "/" + run["id"]
    assert (
        await client.post(
            route + "/propose", json={"schema_version": 1, "changes": changes + changes}
        )
    ).status_code == 422
    review = (
        await client.post(route + "/propose", json={"schema_version": 1, "changes": changes})
    ).json()
    assert review["status"] == ("DRAFT_READY" if draft_ready else "REVIEW_REQUIRED")
    assert len(review["a2ui"]) == 4
    decision = {"base_version_id": run["base_version_id"], "confirm_unverified": True}
    if select_subset:
        ref = changes[0]["target_ref"]
        for invalid in ([], [ref, ref], ["unknown"]):
            refused = await client.post(
                route + "/approve", json={**decision, "selected_targets": invalid}
            )
            assert refused.status_code in {409, 422}
        decision = {"base_version_id": run["base_version_id"], "selected_targets": [ref]}
    response = await client.post(route + "/approve", json=decision)
    assert response.is_success, response.text
    approved = response.json()
    output = (await client.get("/api/v1/files/" + approved["draft_file_id"])).content
    assert inspect_target(output, "Sheet1", "B4").expected_value == 15000
    if select_subset:
        assert (
            inspect_target(output, "Sheet1", "A4").expected_value
            == inspect_target(BOOK, "Sheet1", "A4").expected_value
        )
        assert [item["target_ref"] for item in approved["changes"]] == [changes[0]["target_ref"]]
        assert [item["target_ref"] for item in approved["excluded_changes"]] == [
            changes[1]["target_ref"]
        ]
        assert (await client.post(route + "/approve", json=decision)).json()[
            "draft_file_id"
        ] == approved["draft_file_id"]
    else:
        assert inspect_target(output, "Sheet1", "A4").expected_value == "새 가상거래처"
    if draft_ready:
        assert approved["proposal_file_id"] == review["draft_file_id"]
        full_proposal = await client.get(route + "/draft-file")
        assert (
            inspect_target(full_proposal.content, "Sheet1", "A4").expected_value == "새 가상거래처"
        )
    assert len((await client.get(path + "?current_only=true")).json()) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("pinned_ner", [False, True], ids=["rules", "korean-ner"])
async def test_local_rapidocr_redacts_actual_pixels_and_returns_reusable_evidence(
    workflow, pinned_ner, monkeypatch
):
    pytest.importorskip("rapidocr")
    from PIL import Image

    from app.services.protected_runtime.ner import active_profile
    from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256

    if pinned_ner:
        path, digest = active_profile()
        if path is None or digest != MANIFEST_SHA256:
            pytest.skip("Configure the pinned Korean NER profile to exercise OCR with NER.")
    else:
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
        monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)

    client, path, request, _, _ = workflow
    source = (FIXTURES / "notice-image.png").read_bytes()
    saved = await client.post(
        "/api/v1/files/upload", files={"file": ("notice.png", source, "image/png")}
    )
    r = await client.post(
        path.removesuffix("/runs") + "/image-redactions", json={"image_id": saved.json()["id"]}
    )
    assert r.status_code == 201, r.text
    report = r.json()
    assert (report["total_lines"], report["redacted_lines"]) == (2, 2 if pinned_ner else 1)
    result = await client.get("/api/v1/files/" + report["redacted_file_id"])
    redacted = Image.open(io.BytesIO(result.content))
    assert redacted.getpixel((130, 145)) == (0, 0, 0)
    assert "Comment" not in redacted.info
    text = (await client.get("/api/v1/files/" + report["source_file_id"])).text
    assert ("15000" in text) == (not pinned_ner)
    assert "010" not in text and "[가림]" in text
    run = await client.post(path, json={**request, "source_id": report["source_file_id"]})
    assert run.status_code == 201 and run.json()["evidence"][0]["text"] in text


@pytest.mark.parametrize(
    "change",
    [
        {"points": [[0, 0], [800, 0], [800, 20], [0, 20]]},
        {"score": 0.5},
        {"score": True},
        {"points": [[0, 0]] * 4},
    ],
)
def test_uncertain_ocr_never_generates_partial_output(change):
    pytest.importorskip("PIL")
    from app.services.documents.images import redact

    with pytest.raises(BadRequestError):
        redact(
            (FIXTURES / "notice-image.png").read_bytes(),
            [
                {
                    "points": [[0, 0], [20, 0], [20, 20], [0, 20]],
                    "text": "tiny",
                    "score": 1,
                    **change,
                }
            ],
            {},
            {},
        )


@pytest.mark.anyio
async def test_native_hwp_to_approved_excel_over_loopback(workflow, monkeypatch):
    import asyncio
    import os

    from app.services.protected_runtime.isolated_claude import supported_binary

    if (
        os.getenv("POOKA_NATIVE_PRIVACY_TEST", os.getenv("AGENT_KIT_NATIVE_PRIVACY_TEST")) != "1"
        or not supported_binary()
    ):
        pytest.skip("Requires a supported native Claude binary and local listening sockets.")
    client, path, request, _, _ = workflow
    run = (await client.post(path, json=request)).json()
    ref = next(e["evidence_ref"] for e in run["evidence"] if e["text"] == "15000")
    assert "15000" in str(run["evidence"])
    response = {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "target_ref": run["targets"][0]["target_ref"],
                "value": 15000,
                "evidence_refs": [ref],
            }
        ],
    }
    observed = []

    async def endpoint(reader, writer):
        headers = await reader.readuntil(b"\r\n\r\n")
        length = next(
            int(s.split(b":")[1])
            for s in headers.lower().splitlines()
            if s.startswith(b"content-length:")
        )
        observed.append(json.loads(await reader.readexactly(length)))
        data = json.dumps({"choices": [{"message": {"content": json.dumps(response)}}]}).encode()
        writer.write(
            f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode()
            + data
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(endpoint, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", f"http://127.0.0.1:{port}/v1")
        monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
        run_url = path + "/" + run["id"]
        proposed = await client.post(
            run_url + "/execute",
            json={
                "engine": "claude-local",
                "evidence_refs": [e["evidence_ref"] for e in run["evidence"]],
            },
        )
        assert proposed.status_code == 200 and proposed.json()["status"] == "DRAFT_READY", (
            proposed.text
        )
    assert len(observed) == 1
    wire = json.dumps(observed[0], ensure_ascii=False)
    assert "[O1#" in wire and "[T1#" in wire
    for private in [
        "가상거래처",
        "010-0000-0000",
        run["base_sha256"],
        "master.xlsx",
        "notice.hwp",
        request["source_id"],
    ]:
        assert private not in wire
    approval = await client.post(
        run_url + "/approve", json={"base_version_id": run["base_version_id"]}
    )
    assert approval.status_code == 200 and approval.json()["is_current"]
    copy = await client.get("/api/v1/files/" + approval.json()["draft_file_id"])
    assert inspect_target(copy.content, "Sheet1", "B4").expected_value == 15000


@pytest.mark.anyio
async def test_workspace_workbook_reuses_the_room_copy(workflow, tmp_path, monkeypatch):
    client, path, _, other, second = workflow
    root = path.rsplit("/", 1)[0]
    room = root.split("/")[-2]
    monkeypatch.setattr(settings, "OFFICE_WORKSPACE_DIR", tmp_path / "workspaces")
    office = get_office_service.__wrapped__()
    monkeypatch.setattr(editor, "get_office_service", lambda: office)
    original = office.workspace_for(room) / "agent.xlsx"
    original.write_bytes(BOOK)
    payload = {"filename": original.name}
    import_url = root + "/workspace-workbook"
    first, second_import = await asyncio.gather(
        client.post(import_url, json=payload), client.post(import_url, json=payload)
    )
    assert first.status_code == second_import.status_code == 200
    assert first.json() == second_import.json()
    workbook_id = first.json()["id"]
    view_url = f"{root}/workbooks/{workbook_id}"
    edited = await client.post(
        view_url + "/edits",
        json={
            "base_version_id": workbook_id,
            "changes": [{"sheet": "Sheet1", "cell": "B4", "value": 15000}],
        },
    )
    assert edited.status_code == 201, edited.text
    assert (await client.post(import_url, json=payload)).json()["id"] == workbook_id
    assert (await client.get(view_url)).json()["edit_id"] == edited.json()["id"]
    assert original.read_bytes() == BOOK
    other_room_url = f"/api/v1/conversations/{second.id}/documents/workbooks/{workbook_id}"
    assert (await client.get(other_room_url)).status_code == 404
    assert (await client.post(import_url, json={"filename": "../agent.xlsx"})).status_code == 404

    original.write_bytes(patch(BOOK, inspect_target(BOOK, "Sheet1", "B4"), 18000))
    updated = await client.post(import_url, json=payload)
    assert updated.status_code == 200 and updated.json()["id"] != workbook_id
    assert (await client.get(view_url)).json()["edit_id"] == edited.json()["id"]
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: other)
    assert (await client.post(import_url, json=payload)).status_code == 404


@pytest.mark.anyio
async def test_workbook_editor_download_and_manual_approval(workflow):
    client, path, request, _, _ = workflow
    root = f"{path.rsplit('/', 1)[0]}/workbooks/{request['workbook_id']}"
    read = await client.get(root)
    assert read.status_code == 200, read.text
    view = read.json()
    b4 = next(c for c in view["sheets"][0]["cells"] if c["address"] == "B4")
    assert b4["editable"] and b4["value"] == 12000
    body = {
        "base_version_id": view["version"],
        "changes": [{"sheet": "Sheet1", "cell": "B4", "value": 15000}],
    }
    saved = await client.post(root + "/edits", json=body)
    assert saved.status_code == 201, saved.text
    draft = saved.json()
    assert draft["changes"][0]["origin"] == "user" and draft["changes"][0]["evidence_refs"] == []
    assert (await client.post(root + "/edits", json=body)).status_code == 409
    pending = (await client.get(root)).json()
    assert pending["edit_id"] == draft["id"]
    assert pending["edits"] == body["changes"]
    url = f"{path}/{draft['id']}"
    copy = await client.get(url + "/draft-file")
    assert copy.status_code == 200 and "draft-" in copy.headers["content-disposition"]
    assert inspect_target(copy.content, "Sheet1", "B4").expected_value == 15000
    assert (await client.get(url + "/approved-file")).status_code == 404
    for _ in range(2):
        result = await client.post(url + "/approve", json={"base_version_id": view["version"]})
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "APPROVED"
    assert (await client.get(url + "/approved-file")).content == copy.content
    assert (await client.get(root)).json()["edit_id"] is None


@pytest.mark.anyio
async def test_workbook_editor_masks_current_revision_and_expires_previous_preview(
    workflow, monkeypatch
):
    client, path, request, _, _ = workflow
    root = f"{path.rsplit('/', 1)[0]}/workbooks/{request['workbook_id']}"
    view = (await client.get(root)).json()
    old, new = "010-1234-5678", "010-2345-6789"
    request = {**request, "cell": "A4"}

    async def edit(value, expected=None):
        saved = await client.post(
            root + "/edits",
            json={
                "base_version_id": view["version"],
                "expected_edit_id": expected,
                "changes": [{"sheet": "Sheet1", "cell": "A4", "value": value}],
            },
        )
        assert saved.status_code == 201, saved.text
        return saved.json()["id"]

    async def prepare(revision):
        started = await client.post(path, json={**request, "edit_id": revision})
        assert started.status_code == 201, started.text
        run = started.json()
        url = path + "/" + run["id"]
        body = {"engine": "managed", "evidence_refs": [run["evidence"][0]["evidence_ref"]]}
        result = await client.post(url + "/preview", json=body)
        assert result.status_code == 200, result.text
        return url, body, result.json()

    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "dummy-test-credential")
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("verified-ner"), "synthetic"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])
    calls = []

    def transport(request):
        calls.append(request)
        return httpx.Response(503)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(transport), **kw),
    )
    first = await edit(old)
    former, body, preview = await prepare(first)
    second = await edit(new, first)
    assert (
        await client.post(
            former + "/execute",
            json={
                **body,
                "preview_id": preview["preview_id"],
                "allow_external": True,
            },
        )
    ).status_code == 409
    assert calls == []
    current_url, current_body, current = await prepare(second)
    assert old not in current["body"] and new not in current["body"]
    assert "현재 값" in current["body"]
    assert new not in preview["body"] and old not in preview["body"]
    rejected = await client.post(
        current_url + "/execute",
        json={
            **current_body,
            "preview_id": current["preview_id"],
            "allow_external": True,
            **_review(current),
        },
    )
    assert rejected.status_code >= 400
    assert len(calls) == 1
    assert calls[0].content.decode() == current["body"]


@pytest.mark.anyio
async def test_hancom_page_is_an_isolated_local_image(workflow):
    client, path, request, _, _ = workflow
    if not (Path(__file__).resolve().parents[1] / ".bin/kordoc/node_modules/kordoc").is_dir():
        pytest.skip("requires the bundled kordoc package")
    response = await client.get(f"{path.rsplit('/', 1)[0]}/hancom/{request['source_id']}/page/1")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert "15000" in response.text


@pytest.mark.anyio
async def test_workbook_editor_restores_a_room_vault_and_keeps_the_upload(
    workflow, monkeypatch, workbook_with_empty_core_authors
):
    from types import SimpleNamespace

    from app.repositories import file_pseudonym
    from app.services.pii.file_keysets import seal_vault
    from pipeline.file_pseudonyms import Vault, mask

    client, path, request, _, other_room = workflow
    phone = "010-1234-5678"
    book_source = workbook_with_empty_core_authors
    raw = patch(book_source, inspect_target(book_source, "Sheet1", "A4"), phone)
    room_url = path.removesuffix("/documents/runs")
    room_id = UUID(room_url.rsplit("/", 1)[1])
    vault = Vault()

    def detect_phone(text):
        start = text.find(phone)
        return [] if start < 0 else [(start, start + len(phone))]

    data, report = mask(raw, ".xlsx", detect=detect_phone, vault=vault)
    assert report.changed == 1
    assert "[FILE_PII_" in inspect_target(data, "Sheet1", "A4").expected_value
    ciphertext = seal_vault(vault, room=room_id, revision=1, secret=settings.SECRET_KEY)

    async def keyset(_, room):
        return SimpleNamespace(ciphertext=ciphertext, revision=1) if room == room_id else None

    monkeypatch.setattr(file_pseudonym, "read", keyset)
    uploaded = await client.post(
        "/api/v1/files/upload", files={"file": ("masked.xlsx", data, XLSX)}
    )
    assert uploaded.status_code == 201, uploaded.text
    book = uploaded.json()["id"]
    wrong = await client.get(f"/api/v1/conversations/{other_room.id}/documents/workbooks/{book}")
    assert wrong.status_code == 400
    root = f"{room_url}/documents/workbooks/{book}"
    opened = await client.get(root)
    assert opened.status_code == 200, opened.text
    opened = opened.json()
    assert (
        next(c for c in opened["sheets"][0]["cells"] if c["address"] == "A4")["value"]
        == "010-1234-5678"
    )
    result = await client.post(
        root + "/edits",
        json={
            "base_version_id": book,
            "changes": [{"sheet": "Sheet1", "cell": "A4", "value": "010-2345-6789"}],
        },
    )
    assert result.status_code == 201, result.text
    draft = result.json()
    wrong_draft = await client.get(
        f"/api/v1/conversations/{other_room.id}/documents/workbooks/{draft['draft_file_id']}"
    )
    assert wrong_draft.status_code == 404
    copy = await client.get(f"{path}/{draft['id']}/draft-file")
    assert inspect_target(copy.content, "Sheet1", "A4").expected_value == "010-2345-6789"
    original = await client.get(f"/api/v1/files/{book}?disposition=attachment")
    assert original.content == data
