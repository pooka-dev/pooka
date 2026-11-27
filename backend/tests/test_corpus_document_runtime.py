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
from tests.corpus_regressions import ObservedRegression
from tests.test_document_workflow import workflow as workflow

CASES = load_cases("documents")
CONTEXT = read_json(CORPUS / "documents/selected-context.json")
SOURCES = {CONTEXT["source"]["$file"], "evals/corpus/v1/documents/line-items-blank-code.hwpx"}


@pytest.mark.parametrize(
    ("fields", "wanted"),
    [
        ({}, False),
        ({"allow_external": False}, False),
        ({"allow_external": True}, True),
        pytest.param({"allow_external": "yes"}, None, id="dispatch-string"),
        pytest.param({"allow_external": 1}, None, id="dispatch-number"),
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
        fixtures = {"hwpx": SOURCES, "hwp": {"tests/fixtures/documents/notice.hwp"}}
        assert data in {asset_path(name).read_bytes() for name in fixtures[kind]}
        return "합성 견적 공지"

    monkeypatch.setattr(file_upload, "extract_hancom_text", extract)


def entity_binding(case=None):
    """The run's approved identifier column and target row, with the case's variation applied."""
    prior = case["upstream_fixture"] if case else {}
    approved = {**CONTEXT["approved_entity_binding"], **prior.get("approved_entity_binding", {})}
    rows = []
    if approved["registry_id"] is not None:
        rows.append(
            {
                "sheet": approved["sheet"],
                "cell": approved["cell"],
                "label": approved["approved_label"],
                "entity_id": approved["registry_id"],
            }
        )
    # The context's approved label is A4's current text; another label is a stale approval.
    current = approved["approved_label"] == CONTEXT["approved_entity_binding"]["approved_label"]
    target_key = approved["registry_id"] if current else None
    return {"source_id_column": approved["source_id_column"], "rows": rows}, target_key


async def open_run(workflow, case=None):
    """Upload the case's notice, then open a run over the workbook with the approved binding."""
    client, route, template, *_ = workflow
    prior = case["upstream_fixture"] if case else {}
    source_file = prior.get("source", CONTEXT["source"])["$file"]
    source = asset_path(source_file)
    uploaded = await client.post(
        "/api/v1/files/upload",
        files={"file": (source.name, source.read_bytes(), "application/hwp+zip")},
    )
    assert uploaded.status_code == 201, uploaded.text
    binding, target_key = entity_binding(case)
    created = await client.post(
        route, json={**template, "source_id": uploaded.json()["id"], "entity_binding": binding}
    )
    assert created.status_code == 201, created.text
    run = created.json()
    (target,) = run["targets"]
    for key in ("cell", "sheet", "expected_value"):
        assert target[key] == CONTEXT["target"][key]
    assert target["field_hint"] == CONTEXT["target"]["field"]
    assert target["row_key"] == target_key
    refs = {}
    for label, evidence in CONTEXT["evidence"].items():
        where = f"table {evidence['table']} (row {evidence['row']}, col {evidence['column']})"
        (matched,) = (
            e for e in run["evidence"] if e["text"] == evidence["text"] and where in e["location"]
        )
        assert matched["exact"] and matched["column_header"] == evidence["header"]
        blank = evidence["row"] in prior.get("empty_identifier_rows", [])
        assert matched["row_key"] == (None if blank else evidence["entity_id"])
        refs[label] = matched["evidence_ref"]
    return client, route + "/" + run["id"], run, refs, source_file


async def assert_originals_unchanged(client, run, source_file):
    for file_id, name in (
        (run["workbook_id"], CONTEXT["workbook"]["$file"]),
        (run["source_id"], source_file),
    ):
        original = await client.get("/api/v1/files/" + file_id)
        assert original.status_code == 200
        assert original.content == asset_path(name).read_bytes()


@pytest.fixture
async def product_run(workflow):
    client, url, run, refs, source_file = await open_run(workflow)
    yield client, url, run, refs
    await assert_originals_unchanged(client, run, source_file)


def local_model(monkeypatch, answer, allowed):
    """Replace the on-device model's HTTP answer. Returns the list of requests it received."""
    requests = []

    def model(request):
        requests.append(request)
        assert request.url.host in {"127.0.0.1", "localhost", "::1"}
        projection = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert {r["evidence_ref"] for r in projection["evidence"]} == set(allowed)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "corpus-synthetic")
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(model), **kw),
    )
    return requests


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
        pytest.param("doc.wrong_vendor", None, id="doc.wrong_vendor"),
        pytest.param("doc.wrong_field", None, id="doc.wrong_field"),
        pytest.param("doc.wrong_field", "r3-quantity", id="doc.wrong_vendor_field"),
        pytest.param("doc.equal_quote_wrong_vendor", None, id="doc.equal_quote_wrong_vendor"),
        pytest.param("doc.target_identifier_empty", None, id="doc.target_identifier_empty"),
        pytest.param("doc.evidence_identifier_empty", None, id="doc.evidence_identifier_empty"),
        pytest.param("doc.stale_binding", None, id="doc.stale_binding"),
    ],
)
async def test_grounded_model_proposal(
    case_id, evidence_variant, workflow, sqlite_db_path, tmp_path, monkeypatch
):
    case = CASES[case_id]
    client, url, run, refs, source_file = await open_run(workflow, case)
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
    requests = local_model(monkeypatch, response, allowed)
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
    (stored_change,) = saved["changes"]
    if "grounding" in case["expected"]:
        # An empty identifier still drafts, a stale approval waits for review; both name the cause.
        expected = case["expected"]
        assert (
            stored_change["grounding"],
            stored_change["row_key"],
            stored_change["grounding_issues"],
        ) == (expected["grounding"], expected["row_key"], expected["grounding_issues"])
        causes = [d for d in saved["diagnostics"] if d.startswith(("ROW_KEY", "COLUMN_HEADER"))]
        assert causes == expected["grounding_issues"]
    if case["expected"]["draft"] is None:
        assert saved["draft_file_id"] is None and stored_change["grounding"] == "unsupported"
    else:
        assert stored_change["origin"] == "model"
        await check_golden(client, saved["draft_file_id"], case["expected"]["draft"], tmp_path)
    await assert_originals_unchanged(client, run, source_file)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("case_id", "override"),
    [
        ("doc.explicit_approve", {}),
        ("doc.declined_approval", {}),
        pytest.param("doc.text_approval", {}, id="doc.text_approval"),
        pytest.param(
            "doc.text_approval",
            {"confirm_unverified": 1},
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


async def issue_second_run(workflow, run):
    """Create another run in the same room over the same uploaded notice and workbook."""
    client, route, template, *_ = workflow
    created = await client.post(route, json={**template, "source_id": run["source_id"]})
    assert created.status_code == 201, created.text
    other = created.json()
    assert other["id"] != run["id"] and other["workbook_id"] == run["workbook_id"]
    return route + "/" + other["id"], other


def quote_ref(run, label="r2-quote"):
    evidence = CONTEXT["evidence"][label]
    where = f"table {evidence['table']} (row {evidence['row']}, col {evidence['column']})"
    (matched,) = (
        e for e in run["evidence"] if e["text"] == evidence["text"] and where in e["location"]
    )
    return matched["evidence_ref"]


@pytest.mark.anyio
@pytest.mark.parametrize("case_id", ["doc.foreign_evidence", "doc.numeric_text"])
async def test_recorded_proposal_rejections(
    case_id, workflow, product_run, sqlite_db_path, monkeypatch
):
    """Replay the recorded proposal on the shared validation path (`/propose`, no transport).

    `/propose` is the user path (`allowed=None`). It shares the domain checks of the model path
    (`DocumentService.propose`) but not the model path's intersection with the evidence refs the
    caller selected for `/execute`. The foreign case uses an evidence reference the product
    really issued to another run in the same room for the same source. Model calls are counted
    at the product's single outbound function, `engines.completion`.
    """
    client, url, run, refs = product_run
    case = CASES[case_id]
    (change,) = case["input"]["model_response"]["changes"]
    evidence_refs = [refs[label] for label in change["evidence_refs"] if label in refs]
    if case_id == "doc.foreign_evidence":
        _, other = await issue_second_run(workflow, run)
        evidence_refs = [quote_ref(other)]
        assert evidence_refs[0] not in {e["evidence_ref"] for e in run["evidence"]}

    calls = []
    real_completion = engines.completion

    async def counted(*args, **kwargs):
        calls.append(1)
        return await real_completion(*args, **kwargs)

    monkeypatch.setattr(engines, "completion", counted)
    before, n_files = persisted_files(sqlite_db_path, run["workbook_id"])
    proposal = {
        **case["input"]["model_response"],
        "changes": [
            {
                **change,
                "target_ref": run["targets"][0]["target_ref"],
                "evidence_refs": evidence_refs,
            }
        ],
    }
    result = await client.post(url + "/propose", json=proposal)
    after, n_new_files = persisted_files(sqlite_db_path, run["workbook_id"])
    saved = (await client.get(url)).json()
    code = result.json().get("error", {}).get("code") if result.status_code != 200 else None
    observed = {
        "case_id": case_id,
        "output": {
            "outcome": "BLOCKED" if result.status_code == 422 else "OK",
            "reason_code": code,
            "current_version": "V0" if after == before == run["base_version_id"] else after,
            "draft": saved["draft_file_id"],
        },
        "effects": {
            "head_updates": int(before != after),
            "drafts_created": n_new_files - n_files,
            "outbound_calls": len(calls),
        },
    }
    assert saved["status"] == "READY"
    mismatch = difference(
        {"case_id": case_id, "output": case["expected"], "effects": case["effects"]},
        observed,
        sqlite_db_path.parent,
    )
    assert mismatch is None, mismatch


@pytest.mark.anyio
async def test_outdated_approval_conflicts_after_another_run_moves_the_head(
    workflow, product_run, sqlite_db_path
):
    """`doc.outdated_approval`: the head moved to an approved second run before this approval."""
    client, url, run, refs = product_run
    case = CASES["doc.outdated_approval"]
    prior = case["upstream_fixture"]
    change = prior["proposed_change"]
    target = run["targets"][0]["target_ref"]
    proposed = await client.post(
        url + "/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "basis": change["basis"],
                    "value": change["value"],
                    "target_ref": target,
                    "evidence_refs": [refs["r2-quote"]],
                }
            ],
        },
    )
    assert proposed.status_code == 200 and proposed.json()["status"] == prior["initial_state"]

    other_url, other = await issue_second_run(workflow, run)
    moved = await client.post(
        other_url + "/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "basis": "direct",
                    "value": change["value"],
                    "target_ref": other["targets"][0]["target_ref"],
                    "evidence_refs": [quote_ref(other)],
                }
            ],
        },
    )
    assert moved.status_code == 200 and moved.json()["status"] == "DRAFT_READY"
    approved = await client.post(
        other_url + "/approve", json={"base_version_id": other["base_version_id"]}
    )
    assert approved.status_code == 200, approved.text
    current, n_files = persisted_files(sqlite_db_path, run["workbook_id"])
    assert current != run["base_version_id"]

    result = await client.post(
        url + "/approve", json={**case["input"]["body"], "base_version_id": run["base_version_id"]}
    )
    after, n_new_files = persisted_files(sqlite_db_path, run["workbook_id"])
    saved = (await client.get(url)).json()
    assert (result.status_code, saved["status"]) == (
        case["expected"]["http_status"],
        case["expected"]["run_state"],
    )
    assert after == current and n_new_files == n_files
    assert saved["draft_file_id"] is None
    assert int(after != current) == case["effects"]["head_updates"]


@pytest.mark.anyio
async def test_correct_wrong_vendor_creates_an_independent_user_draft(
    workflow, sqlite_db_path, tmp_path, monkeypatch
):
    """`doc.correct_wrong_vendor`: correct a model's wrong-vendor quote that waits for review."""
    case = CASES["doc.correct_wrong_vendor"]
    prior = case["upstream_fixture"]
    client, url, run, refs, source_file = await open_run(workflow, case)
    target = run["targets"][0]["target_ref"]
    previous = prior["previous_change"]
    assert previous["target_ref"] == CONTEXT["target"]["target_ref"]
    answer = {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "target_ref": target,
                "evidence_refs": [refs[label] for label in previous["evidence_refs"]],
                "basis": previous["basis"],
                "value": previous["value"],
            }
        ],
    }
    allowed = [refs[k] for k in CONTEXT["approved_evidence_refs"]]
    local_model(monkeypatch, answer, allowed)
    executed = await client.post(
        url + "/execute", json={"engine": "local", "evidence_refs": allowed}
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == prior["initial_state"]
    assert executed.json()["changes"][0]["origin"] == previous["origin"]

    # Effects are the increase caused by the correction alone.
    calls = []
    real_completion = engines.completion

    async def counted(*args, **kwargs):
        calls.append(1)
        return await real_completion(*args, **kwargs)

    monkeypatch.setattr(engines, "completion", counted)
    before, n_files = persisted_files(sqlite_db_path, run["workbook_id"])
    (change,) = case["input"]["user_proposal"]["changes"]
    labels = {CONTEXT["target"]["target_ref"]: target, **refs}
    proposal = {
        **case["input"]["user_proposal"],
        "changes": [
            {
                **change,
                "target_ref": labels[change["target_ref"]],
                "evidence_refs": [labels[ref] for ref in change["evidence_refs"]],
            }
        ],
    }
    corrected = await client.post(url + "/" + case["input"]["action"], json=proposal)
    after, n_new_files = persisted_files(sqlite_db_path, run["workbook_id"])
    assert corrected.status_code == 201, corrected.text
    new = corrected.json()
    old = (await client.get(url)).json()
    draft = None
    if new["draft_file_id"]:
        download = await client.get("/api/v1/files/" + new["draft_file_id"])
        (tmp_path / "corrected.xlsx").write_bytes(download.content)
        draft = {"$artifact": "corrected.xlsx"}
    old_refs = {t["target_ref"] for t in old["targets"]} | {
        e["evidence_ref"] for e in old["evidence"]
    }
    new_refs = {t["target_ref"] for t in new["targets"]} | {
        e["evidence_ref"] for e in new["evidence"]
    }
    observed = {
        "case_id": case["case_id"],
        "output": {
            "outcome": "OK",
            "run_state": new["status"],
            "current_version": "V0" if after == before == run["base_version_id"] else after,
            "draft": draft,
            "new_change_origin": new["changes"][0]["origin"],
            "prior_run_state": old["status"],
            "new_run_id_distinct": new["id"] != old["id"],
            "new_refs_distinct": not old_refs & new_refs,
        },
        "effects": {
            "head_updates": int(before != after),
            "drafts_created": n_new_files - n_files,
            "outbound_calls": len(calls),
        },
    }
    golden = {"case_id": case["case_id"], "output": case["expected"], "effects": case["effects"]}
    assert difference(golden, observed, tmp_path) is None, difference(golden, observed, tmp_path)
    await assert_originals_unchanged(client, run, source_file)
