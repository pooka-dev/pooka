"""Shared stage contracts in ``pipeline.contracts`` (TDD CTR-01, CTR-03, CTR-07) and snapshots."""

import ast
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

import app.schemas.documents as product_documents
from pipeline import contracts
from pipeline.contracts import (
    ModelProposal,
    Observation,
    Proposal,
    ReviewedChange,
    RunCreated,
    Skipped,
    SourceIR,
    StageRequest,
    StageResult,
)
from pipeline.contracts import schema as snapshots
from pipeline.contracts.schema.__main__ import main as schema_main

BACKEND = Path(__file__).resolve().parents[1]
SOURCE_ID = "6f1c2b8e-3d4a-4b5c-9e7f-0a1b2c3d4e5f"
VERSION_ID = "0b8a7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
TOKEN = {"kind": "token", "token": "[N1#a7]", "as_type": "number"}


# Complete samples: every field is present, so a round trip must reproduce them exactly.
def evidence(**fields: Any) -> dict[str, Any]:
    return {
        "evidence_ref": "E1",
        "text": "가상거래처 공급가 15000",
        "location": "section 0 / table 0 (row 3, col 2)",
        "exact": True,
        "column_header": "공급가",
        "row_key": "V-001",
        "row_key_issue": None,
        "header_path": ["변경 후", "공급가"],
        "header_ambiguous": False,
        "record_ref": "1:1:3",
        "cell_role": "data",
    } | fields


def target(**fields: Any) -> dict[str, Any]:
    return {
        "target_ref": "T1",
        "sheet": "Sheet1",
        "cell": "B4",
        "expected_value": 12000,
        "field_hint": None,
        "formatted_value": "12,000",
        "has_formula": False,
        "row_key": "V-001",
        "row_key_issue": None,
        "column_header": "견적액(천원)",
    } | fields


def source_ir(**fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "source_id": SOURCE_ID,
        "source_version_id": VERSION_ID,
        "source_kind": "hwpx",
        "source_url": None,
        "fingerprint": "sha256:" + "0" * 64,
        "extraction_status": "complete",
        "units": [evidence(), target()],
        "diagnostics": [],
    } | fields


def change(**fields: Any) -> dict[str, Any]:
    return {
        "op": "set_cell_value",
        "target_ref": "T1",
        "evidence_refs": ["E1"],
        "basis": "direct",
        "value": 15000,
    } | fields


def proposal(*changes: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {"schema_version": 1, "changes": list(changes) or [change()]} | fields


def reviewed(**fields: Any) -> dict[str, Any]:
    return (
        change(origin="model", row_key="V-001", grounding="verified", grounding_issues=[]) | fields
    )


def run_created(**fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run_id": "0" * 32,
        "case_id": "core.dispatch_true",
        "stage": "dispatch",
        "route": "/replay",
    } | fields


def stage_result(**fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "run_id": "0" * 32,
        "stage": "dispatch",
        "outcome": "OK",
        "reason_code": None,
        "result": {"effects": {"model_calls": 1, "drafts": 0}, "output_fields": ["outcome"]},
    } | fields


def error(**fields: Any) -> dict[str, Any]:
    return {"error": {"code": "NOT_FOUND", "message": "Unknown run.", "details": {}} | fields}


SAMPLES: dict[str, Callable[..., dict[str, Any]]] = {
    "SourceIR": source_ir,
    "ModelProposal": lambda **f: proposal(change(), change(target_ref="T2", value=TOKEN), **f),
    "Proposal": proposal,
    "ReviewedChange": reviewed,
    "StageRequest": lambda **f: {"schema_version": 1} | f,
    "RunCreated": run_created,
    "StageResult": stage_result,
    "ErrorResponse": error,
}
VERSIONED = ["SourceIR", "ModelProposal", "Proposal", "StageRequest", "RunCreated", "StageResult"]


def typed(value: Any) -> Any:
    """Tag every JSON leaf with its type, so ``0``, ``false``, ``"0"`` and ``null`` differ."""
    if isinstance(value, dict):
        return {key: typed(item) for key, item in value.items()}
    if isinstance(value, list):
        return [typed(item) for item in value]
    return type(value).__name__, value


def model_of(name: str) -> type[BaseModel]:
    return snapshots.MODELS[name]


def parse(name: str, data: Any) -> BaseModel:
    return model_of(name).model_validate_json(json.dumps(data))


def round_trip(name: str, data: Any) -> Any:
    return json.loads(parse(name, data).model_dump_json())


def accepts(name: str, data: Any) -> bool:
    try:
        parse(name, data)
    except ValidationError:
        return False
    return True


# ------------------------------------------------------------------------------------ CTR-01


def test_samples_cover_every_published_model():
    assert SAMPLES.keys() == snapshots.MODELS.keys()


@pytest.mark.parametrize("name", list(SAMPLES))
def test_ctr01_every_published_model_round_trips_with_its_json_types(name):
    sample = SAMPLES[name]()
    assert typed(round_trip(name, sample)) == typed(sample)


@pytest.mark.parametrize("value", [12000, 0, 1.5, "0012", "12000", "", False, True, None])
def test_ctr01_scalar_values_keep_their_json_type(value):
    cases = {
        "SourceIR": (
            source_ir(units=[target(expected_value=value)]),
            ("units", 0, "expected_value"),
        ),
        "Proposal": (proposal(change(value=value)), ("changes", 0, "value")),
        "ModelProposal": (proposal(change(value=value)), ("changes", 0, "value")),
        "ReviewedChange": (reviewed(value=value), ("value",)),
    }
    for name, (sample, path) in cases.items():
        restored = round_trip(name, sample)
        for key in path:
            restored = restored[key]
        assert typed(restored) == typed(value), name


def test_ctr01_typed_token_stays_an_object_only_in_model_proposals():
    restored = round_trip("ModelProposal", proposal(change(value=TOKEN)))
    assert restored["changes"][0]["value"] == TOKEN
    assert not accepts("Proposal", proposal(change(value=TOKEN)))


def _without(data: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k != key}


@pytest.mark.parametrize(
    ("name", "sample", "path", "default"),
    [
        ("SourceIR", _without(source_ir(), "schema_version"), ("schema_version",), 1),
        ("SourceIR", _without(source_ir(), "source_url"), ("source_url",), None),
        ("SourceIR", source_ir(units=[_without(evidence(), "exact")]), ("units", 0, "exact"), True),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "column_header")]),
            ("units", 0, "column_header"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "row_key")]),
            ("units", 0, "row_key"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(target(), "field_hint")]),
            ("units", 0, "field_hint"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(target(), "has_formula")]),
            ("units", 0, "has_formula"),
            False,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(target(), "row_key")]),
            ("units", 0, "row_key"),
            None,
        ),
        ("Proposal", proposal(_without(change(), "basis")), ("changes", 0, "basis"), "direct"),
        ("ReviewedChange", _without(reviewed(), "origin"), ("origin",), None),
        ("ReviewedChange", _without(reviewed(), "row_key"), ("row_key",), None),
        ("ReviewedChange", _without(reviewed(), "grounding"), ("grounding",), None),
        ("ReviewedChange", _without(reviewed(), "grounding_issues"), ("grounding_issues",), []),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "row_key_issue")]),
            ("units", 0, "row_key_issue"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "header_path")]),
            ("units", 0, "header_path"),
            [],
        ),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "header_ambiguous")]),
            ("units", 0, "header_ambiguous"),
            False,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "record_ref")]),
            ("units", 0, "record_ref"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(evidence(), "cell_role")]),
            ("units", 0, "cell_role"),
            None,
        ),
        (
            "SourceIR",
            source_ir(units=[_without(target(), "column_header")]),
            ("units", 0, "column_header"),
            None,
        ),
        ("StageRequest", {}, ("schema_version",), 1),
        ("RunCreated", _without(run_created(), "schema_version"), ("schema_version",), 1),
        ("StageResult", _without(stage_result(), "schema_version"), ("schema_version",), 1),
    ],
)
def test_ctr01_omitted_optional_fields_take_their_documented_default(name, sample, path, default):
    restored = round_trip(name, sample)
    for key in path:
        restored = restored[key]
    assert typed(restored) == typed(default)


# Required fields that accept an explicit null: omission is an error, null is a value.
REQUIRED_NULLABLE = [
    ("SourceIR", lambda v: source_ir(units=[target(expected_value=v)]), "expected_value"),
    ("SourceIR", lambda v: source_ir(units=[target(formatted_value=v)]), "formatted_value"),
    ("Proposal", lambda v: proposal(change(value=v)), "value"),
    ("StageResult", lambda v: stage_result(reason_code=v), "reason_code"),
    ("StageResult", lambda v: stage_result(result=v), "result"),
]


@pytest.mark.parametrize(("name", "build", "key"), REQUIRED_NULLABLE)
def test_ctr01_required_nullable_fields_take_null_but_not_omission(name, build, key):
    assert accepts(name, build(None))
    sample = build(None)
    holder = sample
    if name == "SourceIR":
        holder = sample["units"][0]
    elif name == "Proposal":
        holder = sample["changes"][0]
    del holder[key]
    assert not accepts(name, sample)


@pytest.mark.parametrize(
    ("name", "sample"),
    [
        ("SourceIR", source_ir(schema_version=None)),
        ("SourceIR", source_ir(units=[evidence(exact=None)])),
        ("SourceIR", source_ir(units=[target(has_formula=None)])),
        ("SourceIR", source_ir(diagnostics=None)),
        ("Proposal", proposal(change(basis=None))),
        ("ModelProposal", proposal(schema_version=None)),
        ("StageRequest", {"schema_version": None}),
        ("RunCreated", run_created(schema_version=None)),
        ("StageResult", stage_result(schema_version=None)),
    ],
)
def test_ctr01_explicit_null_does_not_mean_omitted_for_defaulted_fields(name, sample):
    assert not accepts(name, sample)


# ------------------------------------------------------------------------------------ CTR-03


@pytest.mark.parametrize("version", [0, 2, "1", None])
@pytest.mark.parametrize("name", VERSIONED)
def test_ctr03_unsupported_schema_version_is_rejected(name, version):
    assert not accepts(name, SAMPLES[name](schema_version=version))


@pytest.mark.parametrize("name", ["StageRequest", "RunCreated", "StageResult"])
def test_ctr03_stage_envelopes_accept_only_the_integer_version(name):
    assert not accepts(name, SAMPLES[name](schema_version=True))


@pytest.mark.parametrize(
    ("name", "sample"),
    [(name, build(note="x")) for name, build in SAMPLES.items()]
    + [
        ("SourceIR", source_ir(units=[evidence(note="x")])),
        ("SourceIR", source_ir(units=[target(note="x")])),
        ("Proposal", proposal(change(note="x"))),
        ("ModelProposal", proposal(change(value=TOKEN | {"note": "x"}))),
        ("ErrorResponse", error() | {"note": "x"}),
    ],
)
def test_ctr03_unknown_fields_are_rejected_at_every_level(name, sample):
    assert not accepts(name, sample)


def _agreement_samples() -> list[tuple[str, Any]]:
    samples: list[tuple[str, Any]] = [(name, build()) for name, build in SAMPLES.items()]
    samples += [(name, SAMPLES[name](schema_version=2)) for name in VERSIONED]
    samples += [(name, build(note="x")) for name, build in SAMPLES.items()]
    samples += [
        ("SourceIR", source_ir(source_kind="pdf")),
        ("SourceIR", source_ir(extraction_status="done")),
        ("SourceIR", source_ir(source_id="not-a-uuid")),
        ("SourceIR", source_ir(units=[{}])),
        ("SourceIR", source_ir(units=[_without(evidence(), "location")])),
        ("SourceIR", source_ir(units=[target(expected_value={"amount": 1})])),
        ("SourceIR", source_ir(units=[target(expected_value=[1])])),
        ("SourceIR", source_ir(units=[target(expected_value="x" * 32768)])),
        ("SourceIR", source_ir(units=[target(expected_value="x" * 32767)])),
        ("SourceIR", source_ir(units=[evidence(text=None)])),
        ("SourceIR", source_ir(diagnostics=["partial table", 3])),
        ("Proposal", proposal(changes=[])),
        ("Proposal", proposal(*[change()] * 129)),
        ("Proposal", proposal(*[change()] * 128)),
        ("Proposal", proposal(change(op="delete_cell"))),
        ("Proposal", proposal(change(basis="guess"))),
        ("Proposal", proposal(change(basis="derived"))),
        ("Proposal", proposal(change(target_ref=""))),
        ("Proposal", proposal(change(target_ref="T" * 81))),
        ("Proposal", proposal(change(evidence_refs=[]))),
        ("Proposal", proposal(change(evidence_refs=["E1"] * 17))),
        ("Proposal", proposal(change(value=TOKEN))),
        ("Proposal", proposal(change(value=1.5))),
        ("ModelProposal", proposal(change(value=TOKEN | {"as_type": "date"}))),
        ("ModelProposal", proposal(change(value=TOKEN | {"kind": "text"}))),
        ("ModelProposal", _without(proposal(), "schema_version")),
        ("ReviewedChange", reviewed(grounding="maybe")),
        ("ReviewedChange", reviewed(grounding="unbound")),
        ("ReviewedChange", reviewed(grounding_issues=["ROW_KEY_UNBOUND"])),
        ("ReviewedChange", reviewed(grounding_issues=["ROW_KEY_STALE_BINDING"])),
        ("ReviewedChange", reviewed(grounding_issues=["COLUMN_HEADER_AMBIGUOUS"])),
        ("ReviewedChange", reviewed(grounding_issues=["COLUMN_LAYOUT_UNCLEAR"])),
        ("ReviewedChange", reviewed(grounding_issues=["ROW_KEY_AMBIGUOUS_RECORD"])),
        ("SourceIR", source_ir(units=[evidence(cell_role="label")])),
        ("SourceIR", source_ir(units=[evidence(header_path=["견적액", 3])])),
        ("SourceIR", source_ir(units=[evidence(row_key=None, row_key_issue="ROW_KEY_EMPTY")])),
        ("SourceIR", source_ir(units=[target(row_key_issue="ROW_KEY_MISMATCH")])),
        ("ReviewedChange", reviewed(grounding="unverified_row", origin="user")),
        ("ReviewedChange", reviewed(origin="system")),
        ("StageRequest", {}),
        ("StageRequest", {"schema_version": True}),
        ("StageRequest", {"schema_version": "1"}),
        ("RunCreated", _without(run_created(), "route")),
        ("StageResult", stage_result(outcome="SKIPPED", reason_code="KORDOC_UNAVAILABLE")),
        ("StageResult", stage_result(outcome="PASSED")),
        ("StageResult", stage_result(result=[])),
        ("StageResult", stage_result(reason_code=5)),
        ("StageResult", _without(stage_result(), "outcome")),
        ("ErrorResponse", {"error": {"code": "NOT_FOUND", "message": "Unknown run."}}),
        ("ErrorResponse", error(code=None)),
        ("ErrorResponse", error(details={"errors": [{"in": "body", "type": "extra_forbidden"}]})),
    ]
    return samples


def test_ctr03_json_schema_accepts_and_rejects_the_same_samples_as_the_models():
    jsonschema = pytest.importorskip("jsonschema")
    validator_class = jsonschema.Draft202012Validator
    validators = {
        name: validator_class(
            model.model_json_schema(), format_checker=validator_class.FORMAT_CHECKER
        )
        for name, model in snapshots.MODELS.items()
    }
    disagreements = []
    verdicts = set()
    for index, (name, sample) in enumerate(_agreement_samples()):
        by_model, by_schema = accepts(name, sample), validators[name].is_valid(sample)
        verdicts.add(by_model)
        if by_model != by_schema:
            disagreements.append((index, name, by_model, by_schema))
    assert disagreements == []
    assert verdicts == {True, False}


def test_ctr03_known_lax_inputs_of_the_016_dtos_are_pinned():
    """The moved 016 DTOs keep their product validation, which is laxer than the JSON Schema.

    These inputs pass the models but fail the generated schema. Tightening them (``StrictBool``,
    canonical UUID text, an exact version check) changes product validation and is a separate
    decision; until then this list keeps the gap visible.
    """
    jsonschema = pytest.importorskip("jsonschema")
    validator_class = jsonschema.Draft202012Validator
    lax = [
        ("SourceIR", source_ir(schema_version=True)),
        ("ModelProposal", proposal(schema_version=True)),
        ("Proposal", proposal(schema_version=True)),
        ("SourceIR", source_ir(units=[evidence(exact="true")])),
        ("SourceIR", source_ir(units=[target(has_formula=1)])),
        ("SourceIR", source_ir(source_id=SOURCE_ID.replace("-", ""))),
    ]
    for name, sample in lax:
        validator = validator_class(
            model_of(name).model_json_schema(), format_checker=validator_class.FORMAT_CHECKER
        )
        assert (accepts(name, sample), validator.is_valid(sample)) == (True, False), sample


# -------------------------------------------------------------------- runner-facing contract


def test_observation_accepts_only_stage_outcomes():
    assert Observation("REVIEW_REQUIRED", {}, {}).reason_code is None
    with pytest.raises(ValueError, match="unsupported stage outcome"):
        Observation("SKIPPED", {}, {})


def test_skipped_carries_a_stable_reason_code():
    with pytest.raises(Skipped) as raised:
        raise Skipped("KORDOC_UNAVAILABLE")
    assert raised.value.reason == str(raised.value) == "KORDOC_UNAVAILABLE"


def test_stage_result_round_trips_the_skipped_outcome_without_a_result():
    skipped = StageResult(
        run_id="r", stage="extract", outcome="SKIPPED", reason_code="X", result=None
    )
    assert json.loads(skipped.model_dump_json()) == {
        "schema_version": 1,
        "run_id": "r",
        "stage": "extract",
        "outcome": "SKIPPED",
        "reason_code": "X",
        "result": None,
    }
    assert RunCreated.model_validate(run_created()).route == "/replay"
    assert StageRequest().schema_version == 1


def test_product_schema_module_re_exports_the_contract_models():
    for name in (
        "Contract",
        "Evidence",
        "Target",
        "SourceIR",
        "ChangeFields",
        "CellChange",
        "ReviewedChange",
        "TypedToken",
        "ModelChange",
        "ModelProposal",
        "Proposal",
        "Scalar",
        "Reference",
        "Grounding",
    ):
        assert getattr(product_documents, name) is getattr(contracts, name), name
    assert issubclass(product_documents.RunRead, contracts.Contract)
    assert (ModelProposal, Proposal, ReviewedChange, SourceIR) == (
        product_documents.ModelProposal,
        product_documents.Proposal,
        product_documents.ReviewedChange,
        product_documents.SourceIR,
    )


# ------------------------------------------------------------------------- schema snapshots


def test_committed_schema_snapshots_match_the_models():
    assert snapshots.drift() == [], "run `python -m pipeline.contracts.schema --write` in backend/"


def test_schema_entry_point_reports_and_repairs_drift(tmp_path, monkeypatch, capsys):
    for path in snapshots.DIRECTORY.glob("*.json"):
        shutil.copy(path, tmp_path / path.name)
    (tmp_path / "Proposal.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "SourceIR.json").unlink()
    (tmp_path / "Retired.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(snapshots, "DIRECTORY", tmp_path)

    assert schema_main([]) == 1
    reported = capsys.readouterr().err
    assert all(name in reported for name in ("Proposal.json", "SourceIR.json", "Retired.json"))
    assert schema_main(["--write"]) == 0
    assert schema_main([]) == 0
    assert not (tmp_path / "Retired.json").exists()
    assert sorted(p.name for p in tmp_path.glob("*.json")) == sorted(snapshots.expected())


# ------------------------------------------------------------------------------------ CTR-07

FORBIDDEN_ROOTS = {"app", "fastapi", "starlette", "sqlalchemy", "alembic", "evals", "cli"}


def test_ctr07_contracts_import_without_the_product_app(tmp_path):
    probe = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import pipeline.contracts, pipeline.contracts.schema\n"
        "pipeline.contracts.SourceIR.model_json_schema()\n"
        "print(json.dumps(sorted({name.split('.')[0] for name in sys.modules})))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-I", "-c", probe, str(BACKEND)],
        capture_output=True,
        check=True,
        cwd=tmp_path,
        text=True,
        timeout=60,
    )
    loaded = set(json.loads(completed.stdout))
    assert "pipeline" in loaded and "pydantic" in loaded
    assert loaded & FORBIDDEN_ROOTS == set()


def test_ctr07_pipeline_sources_import_only_declared_dependencies():
    common = set(sys.stdlib_module_names) | {"pipeline"}
    third_party = {
        "contracts": {"pydantic"},
        "workbook": {"lxml", "pydantic"},
        "file_pseudonyms": {"lxml"},
        "proposal": set(),
        "privacy": {"ahocorasick", "rapidfuzz", "regex"},
    }
    offenders = []
    root = BACKEND / "pipeline"
    for path in sorted(root.rglob("*.py")):
        package = path.relative_to(root).parts[0]
        allowed = common | third_party.get(package, set())
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = {node.module.split(".")[0]}
            else:
                continue
            offenders += [(path.relative_to(BACKEND).as_posix(), root) for root in roots - allowed]
    assert offenders == []
