"""Replay document proposals and review decisions through authenticated product routes."""

import io
import json
import sqlite3
from contextlib import closing
from uuid import UUID
from zipfile import ZipFile

import httpx
import pytest
from lxml import etree
from pydantic import ValidationError

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.schemas.documents import RunApprove, RunExecute
from app.services import file_upload, kordoc
from app.services.protected_runtime import engines
from evals.corpus_io import CORPUS, asset_path, difference, load_cases, read_json
from tests.corpus_regressions import ObservedRegression, known_failure
from tests.test_document_workflow import workflow as workflow

CASES = load_cases("documents")
CONTEXT = read_json(CORPUS / "documents/selected-context.json")
WRONG_EVIDENCE = known_failure("A quote from the wrong vendor or field creates a draft")
COERCED_APPROVAL = known_failure("A non-boolean approval promotes an unverified draft")
COERCED_CONSENT = known_failure("A non-boolean request value enables external transmission")


@pytest.mark.parametrize(
    ("fields", "wanted"),
    [
        ({}, False),
        ({"allow_external": False}, False),
        ({"allow_external": True}, True),
        pytest.param({"allow_external": "yes"}, None, marks=COERCED_CONSENT, id="dispatch-string"),
        pytest.param({"allow_external": 1}, None, marks=COERCED_CONSENT, id="dispatch-number"),
        ({"allow_external": None}, None),
    ],
)
def test_execute_consent_requires_a_json_boolean(fields, wanted):
    body = {"engine": "managed", "evidence_refs": ["r2-quote"], **fields}
    try:
        value = RunExecute.model_validate(body).allow_external
    except ValidationError as exc:
        assert wanted is None
        assert [error["loc"] for error in exc.errors()] == [("allow_external",)]
    else:
        if wanted is None and value is True:
            raise ObservedRegression("An invalid allow_external value became true")
        assert wanted is not None and value is wanted


def test_review_approval_omission_and_null():
    body = {"base_version_id": UUID(int=1)}
    assert RunApprove.model_validate(body).confirm_unverified is False
    with pytest.raises(ValidationError) as error:
        RunApprove.model_validate({**body, "confirm_unverified": None})
    assert [item["loc"] for item in error.value.errors()] == [("confirm_unverified",)]


@pytest.fixture(autouse=True)
def offline_upload_markdown_when_needed(monkeypatch):
    """Only replace the upload text extraction when kordoc/Node is unavailable."""
    if settings.KORDOC_ENABLED:
        try:
            kordoc._resolve_parser()
            return
        except ExternalServiceError:
            pass

    async def extract(data, kind):
        # Both files remain stored unchanged. The product reads the HWPX section XML for /runs.
        fixtures = {
            "hwpx": CONTEXT["source"]["$file"],
            "hwp": "tests/fixtures/documents/notice.hwp",
        }
        assert data == asset_path(fixtures[kind]).read_bytes()
        return "합성 견적 공지"

    monkeypatch.setattr(file_upload, "extract_hancom_text", extract)


@pytest.fixture
async def product_run(workflow):
    client, route, template, *_ = workflow
    source = asset_path(CONTEXT["source"]["$file"])
    uploaded = await client.post(
        "/api/v1/files/upload",
        files={"file": (source.name, source.read_bytes(), "application/hwp+zip")},
    )
    assert uploaded.status_code == 201, uploaded.text
    created = await client.post(route, json={**template, "source_id": uploaded.json()["id"]})
    assert created.status_code == 201, created.text
    run = created.json()
    (target,) = run["targets"]
    for key in ("cell", "sheet", "expected_value"):
        assert target[key] == CONTEXT["target"][key]
    assert target["field_hint"] == CONTEXT["target"]["field"]
    refs = {}
    for label, evidence in CONTEXT["evidence"].items():
        where = f"table {evidence['table']} (row {evidence['row']}, col {evidence['column']})"
        (matched,) = (
            e for e in run["evidence"] if e["text"] == evidence["text"] and where in e["location"]
        )
        assert matched["exact"] and matched["column_header"] == evidence["header"]
        refs[label] = matched["evidence_ref"]
    yield client, route + "/" + run["id"], run, refs
    for field, file_id in (("workbook", run["workbook_id"]), ("source", run["source_id"])):
        original = await client.get("/api/v1/files/" + file_id)
        assert original.status_code == 200
        assert original.content == asset_path(CONTEXT[field]["$file"]).read_bytes()


def persisted_files(db_path, book_id):
    with closing(sqlite3.connect(db_path)) as db:
        (head,) = db.execute(
            "SELECT current_file_id FROM workbook_heads WHERE workbook_id = ?", (UUID(book_id).hex,)
        ).fetchone()
        (n_files,) = db.execute("SELECT count(*) FROM chat_files").fetchone()
    return str(UUID(head)), n_files


async def check_golden(client, file_id, golden, tmp_path, *, proposed_number=None):
    download = await client.get("/api/v1/files/" + file_id)
    assert download.status_code == 200, download.text[:120]
    destination = tmp_path / "observed.xlsx"
    if proposed_number is None:
        destination.write_bytes(download.content)
    else:
        # The bad draft has exactly one permitted difference from the control workbook:
        # its numeric B4. Normalize that value before comparing every ZIP member to gold.
        with (
            ZipFile(io.BytesIO(download.content)) as observed,
            ZipFile(destination, "w") as normalized,
        ):
            for item in observed.infolist():
                data = observed.read(item)
                if item.filename == "xl/worksheets/sheet1.xml":
                    sheet = etree.fromstring(data)
                    (value,) = sheet.xpath("//*[local-name()='c' and @r='B4']/*[local-name()='v']")
                    assert value.text == str(proposed_number)
                    value.text = str(
                        CASES["doc.right_quote"]["input"]["model_response"]["changes"][0]["value"]
                    )
                    data = etree.tostring(sheet)
                normalized.writestr(item, data)
    assert difference(golden, {"$artifact": destination.name}, tmp_path) is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("case_id", "evidence_variant"),
    [
        pytest.param("doc.right_quote", None, id="doc.right_quote"),
        pytest.param("doc.wrong_vendor", None, marks=WRONG_EVIDENCE, id="doc.wrong_vendor"),
        pytest.param("doc.wrong_field", None, marks=WRONG_EVIDENCE, id="doc.wrong_field"),
        pytest.param(
            "doc.wrong_field", "r3-quantity", marks=WRONG_EVIDENCE, id="doc.wrong_vendor_field"
        ),
        pytest.param(
            "doc.equal_quote_wrong_vendor",
            None,
            marks=WRONG_EVIDENCE,
            id="doc.equal_quote_wrong_vendor",
        ),
    ],
)
async def test_grounded_model_proposal(
    case_id, evidence_variant, product_run, sqlite_db_path, tmp_path, monkeypatch
):
    client, url, run, refs = product_run
    case = CASES[case_id]
    raw = case["input"]["model_response"]
    (change,) = raw["changes"]
    if evidence_variant:
        change = {
            **change,
            "evidence_refs": [evidence_variant],
            "value": int(CONTEXT["evidence"][evidence_variant]["text"]),
        }
    allowed = [refs[k] for k in CONTEXT["approved_evidence_refs"]]
    response = {
        **raw,
        "changes": [
            {
                **change,
                "target_ref": run["targets"][0]["target_ref"],
                "evidence_refs": [refs[k] for k in change["evidence_refs"]],
            }
        ],
    }
    requests = []

    def model(request):
        requests.append(request)
        assert request.url.host in {"127.0.0.1", "localhost", "::1"}
        projection = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert {r["evidence_ref"] for r in projection["evidence"]} == set(allowed)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "corpus-synthetic")
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(model), **kw),
    )
    before, file_count = persisted_files(sqlite_db_path, run["workbook_id"])
    result = await client.post(url + "/execute", json={"engine": "local", "evidence_refs": allowed})
    assert result.status_code == 200, result.text
    assert len(requests) == 1
    saved = (await client.get(url)).json()
    after, new_count = persisted_files(sqlite_db_path, run["workbook_id"])
    assert after == before == run["base_version_id"]
    assert result.json()["status"] == saved["status"]
    if (
        case["expected"]["draft"] is None
        and saved["status"] == "DRAFT_READY"
        and saved["draft_file_id"]
        and new_count == file_count + 1
    ):
        (stored_change,) = saved["changes"]
        assert stored_change["origin"] == "model" and stored_change["value"] == change["value"]
        assert stored_change["evidence_refs"] == response["changes"][0]["evidence_refs"]
        await check_golden(
            client,
            saved["draft_file_id"],
            CASES["doc.right_quote"]["expected"]["draft"],
            tmp_path,
            proposed_number=change["value"],
        )
        raise ObservedRegression(f"{case_id}: the unsupported proposal produced a draft")
    assert saved["status"] == case["expected"]["run_state"]
    assert new_count - file_count == case["effects"]["drafts_created"]
    if case["expected"]["draft"] is None:
        assert saved["draft_file_id"] is None
    else:
        assert saved["changes"][0]["origin"] == "model"
        await check_golden(client, saved["draft_file_id"], case["expected"]["draft"], tmp_path)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("case_id", "override"),
    [
        ("doc.explicit_approve", {}),
        ("doc.declined_approval", {}),
        pytest.param("doc.text_approval", {}, marks=COERCED_APPROVAL, id="doc.text_approval"),
        pytest.param(
            "doc.text_approval",
            {"confirm_unverified": 1},
            marks=COERCED_APPROVAL,
            id="doc.numeric_approval",
        ),
    ],
)
async def test_review_approval(case_id, override, product_run, sqlite_db_path, tmp_path):
    client, url, run, refs = product_run
    case = CASES[case_id]
    change = case["upstream_fixture"]["proposed_change"]
    proposal = {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "basis": change["basis"],
                "value": change["value"],
                "target_ref": run["targets"][0]["target_ref"],
                "evidence_refs": [refs["r2-quote"]],
            }
        ],
    }
    proposed = await client.post(url + "/propose", json=proposal)
    assert (
        proposed.status_code == 200
        and proposed.json()["status"] == case["upstream_fixture"]["initial_state"]
    )
    before, n_files = persisted_files(sqlite_db_path, run["workbook_id"])
    result = await client.post(
        url + "/approve",
        json={**case["input"]["body"], **override, "base_version_id": run["base_version_id"]},
    )
    after, n_new_files = persisted_files(sqlite_db_path, run["workbook_id"])
    saved = (await client.get(url)).json()
    if (
        case_id == "doc.text_approval"
        and result.status_code == 200
        and saved["status"] == "APPROVED"
        and before != after
        and saved["draft_file_id"] == after
        and saved["is_current"]
    ):
        assert n_new_files == n_files + 1
        await check_golden(
            client,
            after,
            CASES["doc.explicit_approve"]["expected"]["newly_approved_file"],
            tmp_path,
        )
        raise ObservedRegression("A non-boolean approval moved the current version")
    assert (result.status_code, saved["status"], int(before != after)) == (
        case["expected"]["http_status"],
        case["expected"]["run_state"],
        case["effects"]["head_updates"],
    )
    if case["expected"]["newly_approved_file"]:
        assert saved["draft_file_id"] == after and saved["is_current"]
        await check_golden(client, after, case["expected"]["newly_approved_file"], tmp_path)
    else:
        assert n_new_files == n_files and saved["draft_file_id"] is None
