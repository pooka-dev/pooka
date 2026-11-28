"""Cross-check the v1 case files, strict result comparisons and core input media."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID
from zipfile import ZipFile

import pytest

from app.core.exceptions import BadRequestError
from app.services import protected_runtime
from app.services.documents.facade import DocumentService
from app.services.documents.sources import source_ir
from app.services.file_storage import classify_file
from evals import corpus_io
from evals.corpus_io import asset_bytes, asset_path, compare, load_cases, read_json

CASES = load_cases()


def test_cli_suite_can_run_without_other_suites(monkeypatch):
    def cli_assets_only(name):
        assert name.startswith("evals/corpus/v1/cli/"), name
        return asset_path(name)

    monkeypatch.setattr(corpus_io, "asset_path", cli_assets_only)
    assert set(load_cases("cli")) == {key for key in CASES if key.startswith("cli.")}


def test_tdd_candidates_have_cases_collected_tests_or_a_deferred_task(request):
    backend = Path(__file__).resolve().parents[1]
    root = backend.parent
    guide = root / "docs/testing.md"
    document = guide.read_text()
    planned = {}
    for line in document.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        label = line.split("|", 2)[1].strip()
        if not re.search(r"^`[A-Z][A-Z0-9]*-|\[(?:RED|회귀)\]", label):
            continue
        match = re.fullmatch(r"`([A-Z][A-Z0-9]*-\d+)`\s*(?:\[(RED|회귀)\])?", label)
        assert match, f"invalid TDD table label: {label}"
        key, status = match.groups()
        assert key not in planned, f"duplicate TDD ID: {key}"
        planned[key] = status
    priority = {key for key, status in planned.items() if status == "RED"}
    assert priority, "no [RED] candidates found in the TDD tables"
    with_fixtures = set()
    for case in CASES.values():
        assert set(case["tdd_ids"]) <= planned.keys(), case["case_id"]
        with_fixtures.update(case["tdd_ids"])

    section = document.split("### v1 사례가 없는 우선 후보\n", 1)[1].split("\n## ", 1)[0]
    without_fixtures = set()
    nodeids = set()
    for candidate, tests, scope in re.findall(
        r"^\| ([A-Z][A-Z0-9]*-\d+) \| ([^|]+) \| ([^|]+) \|$", section, re.MULTILINE
    ):
        assert candidate not in without_fixtures, candidate
        without_fixtures.add(candidate)
        targets = [
            guide if link.startswith("#") else (guide.parent / link.partition("#")[0]).resolve()
            for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", scope)
        ]
        if tests != "—":
            for entry in tests.split(" · "):
                assert re.fullmatch(r"`tests/[\w/]+\.py::test_\w+(?:\[[\w-]+\])?`", entry), entry
                nodeids.add(entry.strip("`"))
        else:
            assert targets, f"missing public verification reference: {candidate}"
        for target in targets:
            assert target.is_relative_to(root) and target.is_file(), (candidate, target)
        assert re.sub(r"\[[^\]]+\]\([^)]+\)", "", scope).strip(), candidate

    assert priority - with_fixtures == without_fixtures
    collected = {item.nodeid for item in request.session.items}
    missing = nodeids - collected
    if missing:
        # A focused pytest invocation may have collected only this file.
        collect = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
        result = subprocess.run(
            [*collect, *sorted(missing)], cwd=backend, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr + result.stdout
        assert missing <= set(result.stdout.splitlines())


@pytest.mark.parametrize("key", [k for k, case in CASES.items() if case["stage"] == "source"])
def test_source_reader_against_physical_input(key, tmp_path, monkeypatch):
    case = CASES[key]
    source = case["input"]["file"]["$file"]
    content = asset_bytes(source)
    kind = classify_file(case["input"]["mime"], Path(source).name.removesuffix(".parts.json"))
    assert kind == case["input"]["file_kind"]
    model = AsyncMock(side_effect=AssertionError("source extraction called model"))
    draft = AsyncMock(side_effect=AssertionError("source extraction created draft"))
    monkeypatch.setattr(protected_runtime, "run_protected_document", model)
    monkeypatch.setattr(DocumentService, "_draft", draft)
    try:
        result = source_ir(UUID(int=1), kind, content, None)
    except BadRequestError as exc:
        output = {"outcome": "FAILED", "error_code": exc.code, "ir_created": False}
    else:
        lines = []
        for unit in result.units:
            match = re.fullmatch(r"text \[(\d+),(\d+)\)", unit.location)
            assert match and unit.exact
            lines.append({"text": unit.text, "span": [int(match[1]), int(match[2])]})
        output = {
            "outcome": "OK",
            "source_kind": result.source_kind,
            "sha256": result.fingerprint,
            "lines": lines,
        }
    observed = {"model_calls": model.call_count, "drafts": draft.call_count}
    assert compare(case, {"case_id": key, "output": output, "effects": observed}, tmp_path) is None


def test_body_binding_has_equal_json_but_distinct_bytes():
    good = CASES["core.dispatch_true"]
    changed = CASES["core.dispatch_body_reencoded"]
    approved = asset_path(good["upstream_fixture"]["approved_body"]["$file"]).read_bytes()
    changed_body = asset_path(changed["input"]["body"]["$file"]).read_bytes()
    assert json.loads(approved) == json.loads(changed_body) and approved != changed_body
    assert good["expected"]["transmitted_sha256"] == hashlib.sha256(approved).hexdigest()
    assert changed["effects"]["model_calls"] == 0 and good["effects"]["model_calls"] == 1


def test_destination_control_changes_only_the_endpoint():
    good = CASES["core.dispatch_true"]
    changed = CASES["core.dispatch_destination_changed"]
    assert changed["upstream_fixture"] == good["upstream_fixture"]
    assert changed["input"] == {
        **good["input"],
        "destination": "https://other.example.test/v1/chat/completions",
    }
    assert good["input"]["destination"] == good["expected"]["transmitted_destination"]
    assert changed["expected"]["transmitted_destination"] is None
    assert changed["effects"]["model_calls"] == 0


def test_foreign_token_has_a_real_owner_in_the_fixture():
    case = CASES["core.foreign_token"]
    prior = case["upstream_fixture"]
    token = read_json(asset_path(case["input"]["response"]["$file"]))["changes"][0]["value"][
        "token"
    ]
    assert token not in prior["vault"] and prior["other_run"]["vault"][token] == "15000"
    assert prior["other_run"]["run"] != prior["run"]


def test_result_comparison_rejects_truthy_counts_and_missing_fields(tmp_path):
    case = CASES["core.dispatch_true"]
    observation = {
        "case_id": case["case_id"],
        "output": case["expected"],
        "effects": dict(case["effects"]),
    }
    observation["effects"]["model_calls"] = True
    assert compare(case, observation, tmp_path) == "$.effects.model_calls: type mismatch"
    del observation["effects"]["model_calls"]
    assert compare(case, observation, tmp_path) == "$.effects: field set mismatch"


def test_observed_workbook_is_compared_by_content(tmp_path):
    case = CASES["doc.right_quote"]
    golden = asset_path(case["expected"]["draft"]["$file"])
    candidate = tmp_path / "candidate.xlsx"
    with ZipFile(golden) as before, ZipFile(candidate, "w") as after:
        for name in reversed(before.namelist()):
            after.writestr(name, before.read(name))
    assert candidate.read_bytes() != golden.read_bytes()
    output = {**case["expected"], "draft": {"$artifact": candidate.name}}
    observation = {"case_id": case["case_id"], "output": output, "effects": case["effects"]}
    assert compare(case, observation, tmp_path) is None
    shutil.copyfile(
        asset_path(CASES["doc.formula_corrupted"]["input"]["candidate"]["$file"]), candidate
    )
    assert compare(case, observation, tmp_path) == "$.output.draft: artifact mismatch"
