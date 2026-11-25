"""Confront the shipped offline evaluators with known good and defective outcomes."""

import json
import re
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from evals import document_matrix, protected_documents
from evals.corpus_io import CORPUS, asset_path, read_json

CORE = {case["case_id"]: case for case in read_json(CORPUS / "core/cases.json")}
DOCUMENTS = {case["case_id"]: case for case in read_json(CORPUS / "documents/cases.json")}


class MissedOccurrence(AssertionError):
    """The evaluator reported no errors despite a missed or overmasked occurrence."""


class UndetectedFormulaChange(AssertionError):
    """The evaluator accepted the file containing the known C4 mutation."""


occurrence_bug = pytest.mark.xfail(
    strict=True, raises=MissedOccurrence, reason="PII-02: equal strings scored at one position"
)


def measure_spans(
    case: dict[str, Any],
    masked_spans: list[list[int]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int | float, int | float]:
    text = asset_path(case["input"]["file"]["$file"]).read_text()
    labels = case["upstream_fixture"]
    # The evaluator reads lists of strings, one entry per labelled occurrence.
    row = {
        "text": text,
        "sensitive": [text[a:b] for a, b in labels["sensitive"]],
        "public": [text[a:b] for a, b in labels["public"]],
    }
    (tmp_path / "protected_document_cases.json").write_text(
        json.dumps({"mask": [row], "alias": []})
    )
    monkeypatch.setattr(protected_documents, "__file__", str(tmp_path / "protected_documents.py"))
    # Supply reproducible NER output at the detector boundary. The evaluator runs the real vault.
    detector = Mock(return_value=[(a, b, "PER") for a, b in masked_spans])
    monkeypatch.setattr(protected_documents, "active_profile", lambda: (tmp_path, "fixture"))
    monkeypatch.setattr(protected_documents, "ner_spans", detector)

    result = protected_documents.measure(with_ner=True)

    detector.assert_called_once_with(text)
    expected = case["expected"]
    assert (result["roundtrips"], result["roundtrip_failures"]) == (1, 0)
    assert result["pii_spans"] == expected["sensitive_count"]
    assert result["public_values"] == expected["public_count"]
    return result["missed_spans"], result["masked_public"]


@pytest.mark.parametrize(
    "key",
    [
        "core.all_spans",
        pytest.param("core.second_name_visible", marks=occurrence_bug),
        pytest.param("core.partial_second_name", marks=occurrence_bug),
        pytest.param("core.first_public_masked", marks=occurrence_bug),
    ],
)
def test_privacy_measure_scores_each_occurrence(
    key: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = CORE[key]
    observed = measure_spans(case, case["input"]["masked_spans"], tmp_path, monkeypatch)
    expected = case["expected"]
    wanted = (expected["missed"], expected["overmasked"])
    if wanted in {(1, 0), (0, 1)} and observed == (0, 0):
        raise MissedOccurrence(f"{key}: expected (missed, overmasked)={wanted}, got {observed}")
    assert observed == wanted


def test_privacy_measure_detects_completely_inverted_mask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = CORE["core.all_spans"]
    # Both names remain visible and both public words are masked.
    assert measure_spans(case, case["upstream_fixture"]["public"], tmp_path, monkeypatch) == (2, 2)


async def measure_workbook(
    case: dict[str, Any], candidate: bytes, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    original = asset_path(case["input"]["original"]["$file"]).read_bytes()
    (change,) = case["input"]["allowed_changes"]
    # Replay the pinned pair at the matrix's generated-input and candidate-output boundaries.
    monkeypatch.setattr(document_matrix, "NOTICE_CASES", [])
    monkeypatch.setattr(
        document_matrix, "BOOK_CASES", [("n", str(change["previous"]), change["value"])]
    )
    monkeypatch.setattr(document_matrix, "variant", Mock(return_value=original))
    producer = Mock(return_value=candidate)
    monkeypatch.setattr(document_matrix, "patch", producer)
    # The matrix also checks one binary HWP. Supply its structured companion without native kordoc.
    structured = asset_path(DOCUMENTS["doc.notice_hwpx"]["input"]["source"]["$file"]).read_bytes()
    monkeypatch.setattr(document_matrix, "hwp_table_source", AsyncMock(return_value=structured))

    result = await document_matrix.measure()

    producer.assert_called_once()
    source, target, value = producer.call_args.args
    assert source == original
    assert (target.sheet, target.cell, target.expected_value, value) == (
        change["sheet"],
        change["cell"],
        change["previous"],
        change["value"],
    )
    assert result["workbook_cases"] == 1
    return result["failures"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "key",
    [
        "doc.value_only",
        pytest.param(
            "doc.formula_corrupted",
            marks=pytest.mark.xfail(
                strict=True, raises=UndetectedFormulaChange, reason="XLS-08: C4 change unreported"
            ),
        ),
    ],
)
async def test_document_matrix_scores_workbook_pair(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = DOCUMENTS[key]
    candidate = asset_path(case["input"]["candidate"]["$file"]).read_bytes()
    failures = await measure_workbook(case, candidate, monkeypatch)
    violations = case["expected"]["violations"]
    if violations and failures == []:
        raise UndetectedFormulaChange(f"{key}: matrix missed {violations}")
    assert len(failures) == len(violations)
    for failure, violation in zip(failures, violations, strict=True):
        assert re.search(r"\bworkbook-1\b", failure, re.I)
        # Accept either the visible sheet or the OOXML worksheet part, and a relative or absolute address.
        sheet = case["input"]["allowed_changes"][0]["sheet"]
        assert re.search(rf"\b{re.escape(sheet)}\b", failure, re.I) or violation["part"] in failure
        address = re.escape(violation["cell"])
        assert re.search(rf"\b{address}\b", failure.replace("$", ""), re.I)
        assert re.search(r"(?<![A-Z0-9])formulas?(?![A-Z0-9])|<f>|수식", failure, re.I)


@pytest.mark.anyio
async def test_document_matrix_detects_unchanged_target_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = DOCUMENTS["doc.value_only"]
    # Return the original workbook as the candidate. The matrix expects B4=17000 and reads 12000.
    unchanged = asset_path(case["input"]["original"]["$file"]).read_bytes()
    (failure,) = await measure_workbook(case, unchanged, monkeypatch)
    assert re.search(r"\bworkbook-1\b", failure, re.I)
    assert re.search(r"\b(value|type)\b|셀 값|타입", failure, re.I)
