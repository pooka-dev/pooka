"""Row grounding by the approved identifier column, entity resolution and run signals."""

import io
import re
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from app.core.exceptions import AlreadyExistsError, ValidationError
from app.schemas.documents import BoundRow, CellChange, EntityBinding, Evidence, Target
from app.services.documents import workflow
from app.services.documents.entities import RegistryRow, identifier_key, resolve_entity
from app.services.documents.facade import _bind_rows, _grounding
from app.services.documents.ooxml import inspect_targets
from app.services.documents.sources import _row_keys, source_ir

BACKEND = Path(__file__).resolve().parents[1]
BOOK = (BACKEND / "tests/fixtures/documents/master.xlsx").read_bytes()
LINE_ITEMS = (BACKEND / "evals/corpus/v1/documents/line-items.hwpx").read_bytes()
NOTICE = (BACKEND / "tests/fixtures/documents/notice.hwpx").read_bytes()
REGISTRY = [RegistryRow("V-099", "가상거래처"), RegistryRow("V-001", "가상거래처")]


def target(
    row_key: str | None = None, field_hint: str | None = "견적액", issue: str | None = None
) -> Target:
    return Target.model_validate(
        {
            "target_ref": "t",
            "sheet": "Sheet1",
            "cell": "B4",
            "expected_value": 12000,
            "field_hint": field_hint,
            "formatted_value": "12,000",
            "row_key": row_key,
            "row_key_issue": issue,
        }
    )


def quote(
    text: str, row_key: str | None, header: str | None = "견적액", issue: str | None = None
) -> Evidence:
    return Evidence.model_validate(
        {
            "evidence_ref": uuid4().hex,
            "text": text,
            "location": "t",
            "column_header": header,
            "row_key": row_key,
            "row_key_issue": issue,
        }
    )


def change(value: int, basis: str = "direct") -> CellChange:
    return CellChange.model_validate(
        {"op": "set_cell_value", "target_ref": "t", "evidence_refs": ["e"], "value": value}
        | {"basis": basis}
    )


EMPTY, NOT_APPROVED = "ROW_KEY_EMPTY", "ROW_KEY_NOT_APPROVED"
UNAPPROVED = target(issue=NOT_APPROVED)


@pytest.mark.parametrize(
    ("cell", "evidence", "expected"),
    [
        (target("V-001"), [quote("17000", "V-001")], ("verified", [])),
        (target("V-001"), [quote("17000", " V-001 ")], ("verified", [])),
        (target("V-001"), [quote("17000", "V-003")], ("unsupported", ["ROW_KEY_MISMATCH"])),
        (target("V-001"), [quote("17000", "v-001")], ("unsupported", ["ROW_KEY_MISMATCH"])),
        (UNAPPROVED, [quote("17000", "V-001")], ("unverified_row", [NOT_APPROVED])),
        (target("V-001"), [quote("17000", None, issue=EMPTY)], ("unverified_row", [EMPTY])),
        (
            UNAPPROVED,
            [quote("17000", None, issue=EMPTY)],
            ("unverified_row", [EMPTY, NOT_APPROVED]),
        ),
        (
            UNAPPROVED,
            [quote("17000", "V-001"), quote("17,000", "V-003")],
            ("unsupported", ["ROW_KEY_MISMATCH"]),
        ),
        (
            target("V-001"),
            [quote("17000", "V-001"), quote("17000", None, issue=EMPTY)],
            ("unverified_row", [EMPTY]),
        ),
        (
            target("V-001"),
            [quote("17000", None, issue="ROW_KEY_NO_COLUMN")],
            ("unverified_row", ["ROW_KEY_NO_COLUMN"]),
        ),
        (
            target("V-001"),
            [quote("17000", "V-001", header="수량")],
            ("unsupported", ["COLUMN_HEADER_MISMATCH"]),
        ),
        (
            target("V-001"),
            [quote("17000", "V-003", header="할인액")],
            ("unsupported", ["COLUMN_HEADER_MISMATCH", "ROW_KEY_MISMATCH"]),
        ),
        (
            target("V-001"),
            [quote("17000", "V-001", header=None)],
            ("unverified_column", ["COLUMN_HEADER_MISSING"]),
        ),
        (
            target("V-001", field_hint=None),
            [quote("17000", "V-001", header="수량")],
            ("unverified_column", ["COLUMN_HEADER_MISSING"]),
        ),
        (
            target("V-001", field_hint=None),
            [quote("17000", None, header=None, issue=EMPTY)],
            ("unverified_row", ["COLUMN_HEADER_MISSING", EMPTY]),
        ),
        (target("V-001"), [quote("14700", "V-001")], ("unsupported", [])),
        # A stale approval or an ambiguous identifier column waits for review, never drafts.
        (
            target(issue="ROW_KEY_STALE_BINDING"),
            [quote("17000", "V-001")],
            ("unsupported", ["ROW_KEY_STALE_BINDING"]),
        ),
        (
            target("V-001"),
            [quote("17000", None, issue="ROW_KEY_AMBIGUOUS_COLUMN")],
            ("unsupported", ["ROW_KEY_AMBIGUOUS_COLUMN"]),
        ),
        # Without any approved binding rows are not compared, and no per-change row warning.
        (target(), [quote("17000", None)], ("unbound", [])),
        (
            target(),
            [quote("17000", None, header=None)],
            ("unverified_column", ["COLUMN_HEADER_MISSING"]),
        ),
    ],
)
def test_grounding_compares_value_column_and_row_identifier(cell, evidence, expected):
    assert _grounding(change(17000), cell, evidence) == expected


def test_grounding_of_a_derived_value_is_unsupported():
    evidence = [quote("17000", "V-001")]
    assert _grounding(change(17000, "derived"), target("V-001"), evidence) == ("unsupported", [])


def line_items(replace: dict[str, str] | None = None, id_column: str | None = "거래처코드"):
    """The corpus notice, optionally with section text replaced (review probe variants)."""
    data = LINE_ITEMS
    if replace:
        out = io.BytesIO()
        with ZipFile(io.BytesIO(LINE_ITEMS)) as zin, ZipFile(out, "w") as zout:
            for item in zin.infolist():
                content = zin.read(item)
                if item.filename == "Contents/section0.xml":
                    text = content.decode()
                    for old, new in replace.items():
                        assert old in text, old
                        text = text.replace(old, new, 1)
                    content = text.encode()
                zout.writestr(item, content)
        data = out.getvalue()
    units = source_ir(uuid4(), "hwpx", data, None, id_column=id_column).units
    return {u.location.split(" / ")[1]: u for u in units if "table" in u.location}


def at(units, row: int, col: int):
    return units[f"table 1 (row {row}, col {col})"]


@pytest.mark.parametrize("header", ["수량", "단가", "공급가", "할인액"])
def test_a_same_row_value_from_another_column_waits_for_review(header):
    """Review probe_column: headers outside the known list are still compared with the field."""
    units = line_items({">수량<": f">{header}<"})
    unit = at(units, 2, 3)
    assert (unit.column_header, unit.row_key) == (header, "V-001")
    proposed = change(int(unit.text))
    assert _grounding(proposed, target("V-001"), [unit]) == (
        "unsupported",
        ["COLUMN_HEADER_MISMATCH"],
    )


def test_a_table_without_any_recognized_header_has_no_column_header():
    units = line_items(
        {">거래처<": ">구분<", ">견적액<": ">비고<", ">수량<": ">메모<"}, id_column=None
    )
    assert at(units, 2, 2).column_header is None and at(units, 3, 3).column_header is None
    assert _grounding(change(17000), target(), [at(units, 2, 2)]) == (
        "unverified_column",
        ["COLUMN_HEADER_MISSING"],
    )


@pytest.mark.parametrize(
    ("anchors", "expected"),
    [
        ([(2, 1)], ("verified", [])),  # the vendor-name cell of the same row
        ([(2, 4)], ("verified", [])),  # the identifier cell of the same row
        ([(3, 1)], ("unsupported", ["ROW_KEY_MISMATCH"])),  # another vendor's row
        ([(2, 3)], ("unsupported", [])),  # a second number in the same row
    ],
)
def test_cited_row_anchors_only_take_part_in_the_row_check(anchors, expected):
    """Review probe_anchor: only the unit carrying the value is compared with the field."""
    units = line_items()
    cited = [at(units, row, col) for row, col in anchors] + [at(units, 2, 2)]
    assert _grounding(change(17000), target("V-001"), cited) == expected


def test_source_row_keys_use_only_the_single_approved_identifier_column():
    units = source_ir(uuid4(), "hwpx", LINE_ITEMS, None, id_column=" 거래처코드 ").units
    keys = {u.text: u.row_key for u in units if "row 3" in u.location}
    assert keys == {"다른거래처": "V-002", "14700": "V-002", "15000": "V-002", "V-002": "V-002"}
    header_or_text = [u for u in units if "row 1," in u.location or "table" not in u.location]
    assert all(u.row_key is None for u in header_or_text)
    assert {u.row_key_issue for u in units if "table" not in u.location} == {"ROW_KEY_NO_COLUMN"}
    unbound = source_ir(uuid4(), "hwpx", LINE_ITEMS, None).units
    assert all(u.row_key is None and u.row_key_issue is None for u in unbound)
    # The notice has no such column: every key stays missing instead of guessing a column.
    missing = source_ir(uuid4(), "hwpx", NOTICE, None, id_column="거래처코드").units
    assert {(u.row_key, u.row_key_issue) for u in missing} == {(None, "ROW_KEY_NO_COLUMN")}
    blank = (BACKEND / "evals/corpus/v1/documents/line-items-blank-code.hwpx").read_bytes()
    empty = source_ir(uuid4(), "hwpx", blank, None, id_column="거래처코드").units
    assert {(u.row_key, u.row_key_issue) for u in empty if "row 2," in u.location} == {
        (None, "ROW_KEY_EMPTY")
    }


def test_two_columns_with_the_approved_header_are_ambiguous():
    """Review probe_null: a second 거래처코드 column sends the quote to review."""
    units = line_items({">거래처<": ">거래처코드<"})
    quote_r3 = at(units, 3, 2)
    assert (quote_r3.row_key, quote_r3.row_key_issue) == (None, "ROW_KEY_AMBIGUOUS_COLUMN")
    assert _grounding(change(14700), target("V-001"), [quote_r3]) == (
        "unsupported",
        ["ROW_KEY_AMBIGUOUS_COLUMN"],
    )

    def cell(text: str) -> list[Evidence]:
        return [Evidence(evidence_ref=uuid4().hex, text=text, location="t")]

    # (table, 0-based row, 0-based column): table 1 has "거래처코드" and "거래처 코드".
    grid = {
        (1, 0, 0): cell("거래처코드"),
        (1, 0, 1): cell("거래처 코드"),
        (1, 1, 0): cell("V-001"),
        (1, 1, 1): cell("V-002"),
        (2, 0, 0): cell("거래처코드"),
        (2, 1, 0): cell("V-003"),
        (2, 2, 0): cell("  "),
    }
    _row_keys(grid, "거래처코드")
    assert [grid[(1, 1, c)][0].row_key for c in (0, 1)] == [None, None]
    assert grid[(1, 1, 0)][0].row_key_issue == "ROW_KEY_AMBIGUOUS_COLUMN"
    assert grid[(2, 1, 0)][0].row_key == "V-003" and grid[(2, 2, 0)][0].row_key is None
    assert grid[(2, 2, 0)][0].row_key_issue == "ROW_KEY_EMPTY"


def bound(label: str = "가상거래처", entity_id: str = "V-001", cell: str = "A4") -> BoundRow:
    return BoundRow(sheet="Sheet1", cell=cell, label=label, entity_id=entity_id)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([bound()], ("V-001", None)),
        ([bound(label=" 가상 거래처 ")], ("V-001", None)),
        ([bound(label="다른거래처")], (None, "ROW_KEY_STALE_BINDING")),
        ([bound(entity_id="   ")], (None, NOT_APPROVED)),
        ([bound(cell="A3")], (None, NOT_APPROVED)),
        ([], (None, NOT_APPROVED)),
    ],
)
def test_target_row_key_requires_a_current_approved_label(rows, expected):
    (cell,) = inspect_targets(BOOK, [("Sheet1", "B4")])
    _bind_rows(BOOK, [cell], EntityBinding(source_id_column="거래처코드", rows=rows))
    assert (cell.row_key, cell.row_key_issue) == expected


def test_a_stale_approved_label_sends_the_wrong_vendor_quote_to_review():
    """Review probe_null: the user approved A4 as 다른거래처 → V-002, the row now holds 가상거래처."""
    quote_r3 = at(line_items(), 3, 2)
    (cell,) = inspect_targets(BOOK, [("Sheet1", "B4")])
    stale = [bound(label="다른거래처", entity_id="V-002")]
    _bind_rows(BOOK, [cell], EntityBinding(source_id_column="거래처코드", rows=stale))
    assert _grounding(change(14700), cell, [quote_r3]) == (
        "unsupported",
        ["ROW_KEY_STALE_BINDING"],
    )


@pytest.mark.parametrize(
    "replacement",
    ['<x:c r="A4" t="e"><x:v>#N/A</x:v></x:c>', '<x:c r="A4" t="d"><x:v>2026-11-26</x:v></x:c>'],
)
def test_an_error_or_date_label_cell_is_no_label(replacement):
    """Review probe_label: such a label cell made run creation fail with HTTP 400."""
    out = io.BytesIO()
    with ZipFile(io.BytesIO(BOOK)) as zin, ZipFile(out, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                text, count = re.subn(
                    r'<x:c r="A4"[^>]*?(/>|>.*?</x:c>)', replacement, data.decode(), count=1
                )
                assert count == 1
                data = text.encode()
            zout.writestr(item, data)
    book = out.getvalue()
    (cell,) = inspect_targets(book, [("Sheet1", "B4")])
    _bind_rows(book, [cell], EntityBinding(source_id_column="거래처코드", rows=[bound()]))
    assert (cell.row_key, cell.row_key_issue) == (None, "ROW_KEY_STALE_BINDING")


def test_two_identifiers_for_one_workbook_row_are_rejected():
    (cell,) = inspect_targets(BOOK, [("Sheet1", "B4")])
    rows = [bound(), bound(entity_id="V-002", cell="B4")]
    with pytest.raises(ValidationError):
        _bind_rows(BOOK, [cell], EntityBinding(source_id_column="거래처코드", rows=rows))


def test_verified_identifier_links_one_registry_row():
    result = resolve_entity("가상거래처", "V-001", REGISTRY)
    assert (result.outcome, result.entity_id, result.automatic_links) == ("OK", "V-001", 1)


def test_label_only_match_lists_sorted_candidates_for_review():
    result = resolve_entity("가상 거래처", None, REGISTRY)
    assert (result.outcome, result.entity_id) == ("REVIEW_REQUIRED", None)
    assert result.candidates == ("V-001", "V-099") and result.automatic_links == 0


def test_unknown_verified_identifier_falls_back_to_label_candidates():
    assert resolve_entity("가상거래처", "V-777", REGISTRY).outcome == "REVIEW_REQUIRED"
    distinct = resolve_entity("새거래처", "V-777", REGISTRY)
    assert (distinct.outcome, distinct.candidates, distinct.entity_id) == ("DISTINCT", (), None)


def test_identifier_normalization_keeps_case_and_leading_zeros():
    assert identifier_key("\uff10012") == "0012"  # full-width zero
    assert identifier_key("V-001") != identifier_key("v-001")
    assert identifier_key("  ") is None and identifier_key(None) is None


@pytest.mark.parametrize(
    ("state", "signal", "following"),
    [
        ("READY", "claim", "EXECUTING"),
        ("EXECUTING", "start", "EXECUTING"),
        ("EXECUTING", "result", "EXECUTING"),
        ("EXECUTING", "review", "REVIEW_REQUIRED"),
        ("EXECUTING", "done", "DRAFT_READY"),
        ("EXECUTING", "error", "FAILED"),
        ("EXECUTING", "expired", "READY"),
        ("READY", "verified", "READY"),
        ("DRAFT_READY", "approved", "APPROVED"),
        ("FAILED", "rejected", "REJECTED"),
    ],
)
def test_run_signals_move_between_states(state, signal, following):
    assert workflow.advance(state, signal) == following


@pytest.mark.parametrize(
    ("state", "signal"),
    [
        ("REJECTED", "result"),
        ("APPROVED", "rejected"),
        ("EXECUTING", "claim"),
        ("READY", "approved"),
        ("FAILED", "approved"),
        ("UNKNOWN", "start"),
    ],
)
def test_a_signal_the_state_cannot_take_is_a_version_conflict(state, signal):
    with pytest.raises(AlreadyExistsError):
        workflow.advance(state, signal)


def test_a_signal_mismatch_is_a_report_failure_not_a_harness_error(monkeypatch, tmp_path):
    """Review finding 7: the replay reports the product's signals, so the report row fails."""
    import asyncio
    import json

    from app.services.documents import facade
    from evals import report, stages
    from evals.corpus_io import compare, load_cases

    case = load_cases("core")["core.model_done_bad_evidence"]
    monkeypatch.setattr(facade, "_grounding", lambda *args: ("verified", []))
    observed = asyncio.run(stages.run(case))
    assert observed.reason_code == "SIGNAL_MISMATCH"
    assert observed.output["signals"] == [
        "sent",
        "model_completed",
        "validation_passed",
        "copy_verified",
    ]
    result = {"case_id": case["case_id"], "output": observed.output, "effects": observed.effects}
    assert compare(case, result, tmp_path) is not None
    out = tmp_path / "report.json"
    assert report.main(["--out", str(out), "--case", case["case_id"]]) == 1
    (row,) = json.loads(out.read_text(encoding="utf-8"))["rows"]
    assert (row["status"], row["reason_code"]) == ("fail", "SIGNAL_MISMATCH")


def test_an_unreplayable_signal_list_is_a_failed_observation():
    import asyncio

    from evals import stages
    from evals.corpus_io import load_cases

    case = load_cases("core")["core.model_done"]
    broken = {**case, "input": {"signals": ["sent", "model_completed", "copy_recalled"]}}
    observed = asyncio.run(stages.run(broken))
    assert (observed.outcome, observed.reason_code) == ("FAILED", "UNSUPPORTED_REPLAY")
    assert observed.output["signals"] == ["sent", "model_completed", "copy_recalled"]
