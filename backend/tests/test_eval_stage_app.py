"""The v1 evaluation app: stage runners, HTTP contract and report (TDD API-01…08)."""

import asyncio
import json
import secrets
from pathlib import Path

import httpx
import pytest

from app.main import app as product_app
from evals import report, stages
from evals.corpus_io import asset_path, compare, load_cases
from evals.eval_app import PREFIX, create_eval_app
from pipeline import workbook
from pipeline.contracts import OUTCOMES, Skipped

CASES = load_cases()
TOKEN = secrets.token_urlsafe(24)
RUNNER_CASES = [c for c in CASES.values() if stages.disposition(c)[0] == "runner"]

# TDD API-08: every planned stage route. Written out here so the check cannot follow the code.
API08_ROUTES = {
    "/extract",
    "/resolve",
    "/prepare",
    "/consent",
    "/replay",
    "/validate",
    "/draft",
    "/publication/transition",
    "/workflow/replay",
    "/cli/prepare",
    "/cli/replay",
    "/web/capture",
    "/web/compare",
    "/web/prepare",
    "/web/validate",
    "/schedule/plan",
    "/schedule/finish",
}
EXTRA_ROUTES = {"/score/privacy"}  # evaluator scoring, not a product stage
EXPECTED_RUNNER_CASES = {
    "core.text_bom_crlf",
    "core.csv_as_text",
    "core.bad_utf8",
    "core.pdf_as_protected_evidence",
    "core.docx_as_protected_evidence",
    "doc.notice_hwp",
    "doc.notice_hwpx",
    "doc.line_items",
    "doc.broken_section",
    "doc.markdown_only_hwp",
    "core.consent_issued",
    "core.consent_declined",
    "core.consent_plain_http",
    "core.dispatch_true",
    "core.dispatch_yes",
    "core.dispatch_missing",
    "core.dispatch_body_reencoded",
    "core.dispatch_destination_changed",
    "core.dispatch_expiry",
    "core.dispatch_foreign_run",
    "core.restore_number",
    "core.foreign_token",
    "core.malformed_response",
    "doc.value_only",
    "doc.formula_corrupted",
    # Entity resolution and the document-run signal replay over a disposable SQLite file.
    "doc.verified_entity",
    "doc.homonymous_entity",
    "core.model_done",
    "core.model_done_bad_evidence",
    "core.late_after_reject",
    "cli.prepare_recent_turns",
    "cli.prepare_without_recent_turns",
    "cli.prepare_without_consent",
    "cli.prepare_protected_document",
    "schedule.yaml_valid",
    "schedule.yaml_wrong_task",
    "schedule.dst_gap",
    "schedule.dst_fold",
    "schedule.dst_fold_after_first",
    # Browser capture through the removable Playwright shim (skipped without Chromium).
    "web.visible",
    "web.login",
    "web.ambiguous",
    "web.json_field",
    "web.stale_loader",
    "web.foreign_origin",
    # Canvas redaction with fixed OCR rows (skipped without Pillow).
    "web.ocr_valid",
    "web.ocr_uncertain",
    "web.first_baseline",
    "web.outside_noise",
    "web.changed",
    "web.no_summary_consent",
    "web.account_first",
    "web.account_next",
    "web.account_unconfirmed",
    "web.account_missing",
    "web.rules_only_free_text",
    "web.prepare_changed",
    "web.prepare_other_account",
    "web.validate_restored",
    "web.validate_foreign_token",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(tmp_path: Path):
    app = create_eval_app(TOKEN, tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://eval.local",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as http:
        yield http


async def start(client: httpx.AsyncClient, case_id: str) -> dict:
    created = await client.post(f"{PREFIX}/cases/{case_id}/runs")
    assert created.status_code == 201, created.text
    return created.json()


@pytest.mark.anyio
@pytest.mark.parametrize("case", RUNNER_CASES, ids=lambda c: c["case_id"])
async def test_stage_runner_matches_oracle(case, tmp_path):
    try:
        observation = await stages.run(case)
    except Skipped as skipped:
        pytest.skip(skipped.reason)
    assert observation.outcome in OUTCOMES
    observed = {"case_id": case["case_id"], "output": observation.output}
    observed["effects"] = observation.effects
    stages.materialize(observation, tmp_path)
    assert compare(case, observed, tmp_path) is None


@pytest.mark.anyio
async def test_effect_trap_counts_real_sends(tmp_path):
    """Effect counters come from the trap: an extra send in a runner becomes a mismatch."""
    case = CASES["core.dispatch_true"]
    observation = await stages.run(case)
    assert observation.effects["model_calls"] == 1
    trap = stages.EffectTrap()
    with trap.armed():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(204))
        ) as http:
            await http.get("https://inference.example.test/extra")
    assert trap.counts["outbound"] == 1


@pytest.mark.anyio
async def test_draft_route_returns_typed_failure_without_reopening_unreadable_candidate(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    invalid = b"not a spreadsheet"
    broken_ref = CASES["doc.value_only"]["input"]["candidate"]
    read_file = stages._file
    read_package = workbook.package

    def candidate_file(ref: dict[str, str]) -> bytes:
        return invalid if ref == broken_ref else read_file(ref)

    def diagnostic_package(data: bytes):
        assert data != invalid, "Do not reopen rejected package bytes for diagnostics."
        return read_package(data)

    monkeypatch.setattr(stages, "_file", candidate_file)
    monkeypatch.setattr(workbook, "package", diagnostic_package)
    created = await start(client, "doc.value_only")
    response = await client.post(f"{PREFIX}/runs/{created['run_id']}/draft")
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["stage"], result["outcome"], result["reason_code"]) == (
        "workbook",
        "FAILED",
        "INVALID_DOCUMENT",
    )
    assert result["result"]["effects"] == {"head_updates": 0}
    assert result["matches_oracle"] is False


@pytest.mark.anyio
async def test_api01_run_is_bound_to_its_case_and_returns_the_stage_envelope(client):
    created = await start(client, "core.dispatch_true")
    assert created["stage"] == "dispatch" and created["route"] == "/replay"
    response = await client.post(f"{PREFIX}/runs/{created['run_id']}/replay")
    assert response.status_code == 200, response.text
    body = response.json()
    assert {
        "schema_version",
        "run_id",
        "stage",
        "outcome",
        "reason_code",
        "result",
        "matches_oracle",
        "mismatch",
        "elapsed_ms",
    } == body.keys()
    assert (body["schema_version"], body["run_id"], body["stage"]) == (
        1,
        created["run_id"],
        "dispatch",
    )
    assert (body["outcome"], body["matches_oracle"], body["mismatch"]) == ("OK", True, None)
    assert body["result"] == {
        "effects": {"model_calls": 1, "drafts": 0},
        "output_fields": [
            "outcome",
            "request_valid",
            "transmitted_destination",
            "transmitted_sha256",
        ],
    }


@pytest.mark.anyio
async def test_parallel_run_requests_preserve_independent_observations(client):
    async def run(case_id):
        created = await start(client, case_id)
        response = await client.post(f"{PREFIX}/runs/{created['run_id']}{created['route']}")
        assert response.status_code == 200, response.text
        assert response.json()["matches_oracle"] is True

    await asyncio.gather(run("core.model_done"), run("core.model_done_bad_evidence"))
    await run("core.model_done")


@pytest.mark.anyio
async def test_api02_status_codes_do_not_leak_inputs(client, tmp_path):
    anonymous = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_eval_app(TOKEN, tmp_path)),
        base_url="http://eval.local",
    )
    async with anonymous:
        missing = await anonymous.get(f"{PREFIX}/cases")
        wrong = await anonymous.get(
            f"{PREFIX}/cases", headers={"Authorization": "Bearer " + "x" * 24}
        )
        # Authentication is decided before the body is parsed.
        malformed = await anonymous.post(f"{PREFIX}/runs/{'0' * 32}/extract", content=b"{")
    assert missing.status_code == wrong.status_code == malformed.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"

    assert (await client.post(f"{PREFIX}/cases/doc.unknown/runs")).status_code == 404
    assert (await client.post(f"{PREFIX}/runs/{'0' * 32}/extract")).status_code == 404

    run = await start(client, "core.restore_number")
    mismatch = await client.post(f"{PREFIX}/runs/{run['run_id']}/extract")
    assert (mismatch.status_code, mismatch.json()["error"]["code"]) == (409, "STAGE_MISMATCH")
    smuggled_route = await client.post(f"{PREFIX}/runs/{run['run_id']}/extract?_route=/validate")
    assert (smuggled_route.status_code, smuggled_route.json()["error"]["code"]) == (
        409,
        "STAGE_MISMATCH",
    )
    assert (await client.post(f"{PREFIX}/runs/{run['run_id']}/validate")).status_code == 200
    again = await client.post(f"{PREFIX}/runs/{run['run_id']}/validate")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "RUN_CONSUMED")

    secret = "010-0000-0001"
    invalid = await client.post(
        f"{PREFIX}/runs/{(await start(client, 'core.text_bom_crlf'))['run_id']}/extract",
        json={"schema_version": 2, "note": secret, secret: "x"},
    )
    assert invalid.status_code == 422
    assert secret not in invalid.text and "note" not in invalid.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "smuggled",
    [
        {"model_response": {"schema_version": 1, "changes": []}},
        {"path": "/etc/hosts"},
        {"url": "https://inference.example.test/v1/chat/completions"},
        {"response_id": "unregistered"},
    ],
)
async def test_api05_requests_cannot_supply_answers_paths_or_urls(client, smuggled, monkeypatch):
    async def never(case, trap):
        raise AssertionError("runner reached with a smuggled field")

    monkeypatch.setitem(stages.RUNNERS, "response", never)
    run = await start(client, "core.restore_number")
    rejected = await client.post(f"{PREFIX}/runs/{run['run_id']}/validate", json=smuggled)
    assert rejected.status_code == 422
    # The run was not consumed by the rejected request.
    monkeypatch.undo()
    assert (await client.post(f"{PREFIX}/runs/{run['run_id']}/validate")).status_code == 200


def test_api04_product_app_does_not_mount_evaluation_routes():
    paths = {getattr(route, "path", "") for route in product_app.routes}
    assert not any(path.startswith(PREFIX) or "/eval/" in path for path in paths)


@pytest.mark.anyio
async def test_api04_product_app_answers_404_for_evaluation_paths():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=product_app), base_url="http://127.0.0.1"
    ) as client:
        response = await client.post(f"{PREFIX}/cases/core.dispatch_true/runs")
    assert response.status_code == 404


@pytest.mark.anyio
async def test_api08_planned_routes_cases_and_dispositions(client, tmp_path):
    mounted = {
        route.path.removeprefix(PREFIX + "/runs/{run_id}")
        for route in create_eval_app(TOKEN, tmp_path).routes
        if getattr(route, "path", "").startswith(PREFIX + "/runs/")
    }
    assert mounted == API08_ROUTES | EXTRA_ROUTES
    assert {c["case_id"] for c in RUNNER_CASES} == EXPECTED_RUNNER_CASES

    listing = (await client.get(f"{PREFIX}/cases")).json()
    assert listing["total"] == len(CASES) == len(listing["items"])
    routed = {item["route"] for item in listing["items"]}
    # Planned routes without any v1 case are a known gap, listed explicitly.
    assert API08_ROUTES - routed == set(stages.UNCASED_ROUTES)
    for item in listing["items"]:
        kind, detail = stages.disposition(CASES[item["case_id"]])
        assert (item["disposition"], item["detail"]) == (kind, detail)
        if kind == "pytest":
            assert (Path(__file__).parents[1] / detail).is_file()
    for route in stages.UNCASED_ROUTES:
        run = await start(client, "core.restore_number")
        answer = await client.post(f"{PREFIX}/runs/{run['run_id']}{route}")
        assert (answer.status_code, answer.json()["error"]["code"]) == (409, "STAGE_MISMATCH")


def test_api06_runner_cases_cover_ok_blocked_and_failed():
    outcomes = {c["expected"].get("outcome") for c in RUNNER_CASES}
    assert {"OK", "BLOCKED", "FAILED"} <= outcomes


def test_api07_report_passes_and_never_contains_inputs(tmp_path):
    out = tmp_path / "report.json"
    assert report.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["cases"] == len(CASES)
    assert data["summary"].get("fail", 0) == 0 and data["summary"].get("error", 0) == 0
    assert data["summary"]["pass"] + data["summary"].get("skipped", 0) == len(RUNNER_CASES)
    for sensitive in (
        asset_path("evals/corpus/v1/core/approved-body.json").read_text(encoding="utf-8"),
        "[M1#aa]",
        "김가람",
        "010-0000-0001",
    ):
        assert sensitive not in text


def test_api07_report_fails_on_a_single_field_difference(tmp_path, monkeypatch):
    real = stages.RUNNERS["dispatch"]

    async def drifted(case, trap):
        observation = await real(case, trap)
        calls = observation.effects["model_calls"] + 1
        observation.effects = {**observation.effects, "model_calls": calls}
        return observation

    monkeypatch.setitem(stages.RUNNERS, "dispatch", drifted)
    out = tmp_path / "report.json"
    assert report.main(["--out", str(out), "--case", "core.dispatch_true"]) == 1
    (row,) = json.loads(out.read_text())["rows"]
    assert (row["status"], row["mismatch"]) == ("fail", "$.effects.model_calls: value mismatch")


def test_api07_report_reports_harness_errors_without_details(capsys):
    assert report.main(["--case", "doc.unknown"]) == 2
    assert "doc.unknown" not in capsys.readouterr().err


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("binding", "field"),
    [
        (lambda destination, body: body, "rejects_other_destination"),
        (lambda destination, body: destination.encode(), "rejects_reencoded_body"),
    ],
    ids=["ignores-destination", "ignores-bytes"],
)
async def test_consent_runner_measures_the_product_binding(binding, field, monkeypatch, tmp_path):
    """A consent binding that drops the endpoint or the bytes fails the consent oracle."""
    import hashlib

    from app.services.protected_runtime import preview

    monkeypatch.setattr(
        preview, "consent_binding", lambda d, b: hashlib.sha256(binding(d, b)).digest()
    )
    case = CASES["core.consent_issued"]
    observation = await stages.run(case)
    observed = {"case_id": case["case_id"], "output": observation.output}
    observed["effects"] = observation.effects
    assert compare(case, observed, tmp_path) == f"$.output.{field}: value mismatch"


@pytest.mark.anyio
async def test_latest_development_report_only_returns_corpus_metadata(tmp_path):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_eval_app(TOKEN, tmp_path)),
        base_url="http://test",
    ) as client:
        path = PREFIX + "/report/latest"
        assert (await client.get(path)).status_code == 401
        auth = {"Authorization": f"Bearer {TOKEN}"}
        missing = await client.get(path, headers=auth)
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "REPORT_MISSING"
        report_path = tmp_path / "latest.json"
        raw = await report.build_report(["core.text_bom_crlf"])
        raw["rows"][0]["raw_input"] = "PRIVATE_CASE_TEXT"
        report_path.write_text(json.dumps(raw), encoding="utf-8")
        ready = await client.get(path, headers=auth)
        assert ready.status_code == 200, ready.text
        assert ready.json()["summary"] == raw["summary"]
        assert ready.json()["rows"][0]["case_id"] == raw["rows"][0]["case_id"]
        assert "PRIVATE_CASE_TEXT" not in ready.text
        raw["rows"][0]["mismatch"] = "$.output.PRIVATE_CASE_TEXT: value mismatch"
        report_path.write_text(json.dumps(raw), encoding="utf-8")
        malformed = await client.get(path, headers=auth)
        assert malformed.status_code == 422
        assert "PRIVATE_CASE_TEXT" not in malformed.text
