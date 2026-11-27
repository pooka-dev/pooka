"""Row grounding by the approved identifier column, entity resolution and run signals."""

import io
import re
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from app.core.exceptions import AlreadyExistsError, ValidationError
from app.schemas.documents import BoundRow, CellChange, EntityBinding, Evidence, Target
from app.services.documents import workflow as run_workflow
from app.services.documents.entities import (
    RegistryRow,
    identifier_key,
    resolve_entity,
)
from app.services.documents.facade import _bind_rows, _grounding
from app.services.documents.ooxml import inspect_targets
from app.services.documents.sources import source_ir
from tests.test_document_workflow import workflow as workflow

BACKEND = Path(__file__).resolve().parents[1]
BOOK = (BACKEND / "tests/fixtures/documents/master.xlsx").read_bytes()
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LINE_ITEMS = (BACKEND / "evals/corpus/v1/documents/line-items.hwpx").read_bytes()
NOTICE = (BACKEND / "tests/fixtures/documents/notice.hwpx").read_bytes()
REGISTRY = [RegistryRow("V-099", "가상거래처"), RegistryRow("V-001", "가상거래처")]


def target(
    row_key: str | None = None,
    field_hint: str | None = "견적액",
    issue: str | None = None,
    column_header: str | None = None,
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
            "column_header": column_header or field_hint,
        }
    )


def quote(
    text: str, row_key: str | None, header: str | None = "견적액", issue: str | None = None
) -> Evidence:
    """A table data cell under `header` (no record reference: records are tested separately)."""
    return Evidence.model_validate(
        {
            "evidence_ref": uuid4().hex,
            "text": text,
            "location": "t",
            "column_header": header,
            "row_key": row_key,
            "row_key_issue": issue,
            "header_path": [header] if header else [],
            "cell_role": "data",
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


def _cell(spec, row: int, col: int) -> str:
    """A cell is a text, paragraph texts, {"p": [...], "cs": n, "rs": n} or {"t": grid}."""
    spec = spec if isinstance(spec, dict) else {"p": [spec] if isinstance(spec, str) else spec}
    content = _table(spec["t"]) if "t" in spec else ""
    content += "".join(
        f"<hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p>" for text in spec.get("p", []) if text
    )
    return (
        f"<hp:tc><hp:subList>{content}</hp:subList>"
        f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
        f'<hp:cellSpan colSpan="{spec.get("cs", 1)}" rowSpan="{spec.get("rs", 1)}"/></hp:tc>'
    )


def _table(grid: list[list]) -> str:
    rows = "".join(
        "<hp:tr>"
        + "".join(_cell(spec, r, c) for c, spec in enumerate(row) if spec is not None)
        + "</hp:tr>"
        for r, row in enumerate(grid)
    )
    return f"<hp:p><hp:run><hp:tbl>{rows}</hp:tbl></hp:run></hp:p>"


def notice(*blocks: list[list] | str) -> bytes:
    """A synthetic HWPX notice from cell grids and caption paragraphs.

    `None` marks a cell covered by a merge; a `{"t": grid}` cell holds a nested table.
    """
    body = "".join(
        f"<hp:p><hp:run><hp:t>{block}</hp:t></hp:run></hp:p>"
        if isinstance(block, str)
        else _table(block)
        for block in blocks
    )
    section = (
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        f'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">{body}</hs:sec>'
    )
    out = io.BytesIO()
    with ZipFile(io.BytesIO(LINE_ITEMS)) as zin, ZipFile(out, "w") as zout:
        for item in zin.infolist():
            content = zin.read(item)
            zout.writestr(
                item, section.encode() if item.filename == "Contents/section0.xml" else content
            )
    return out.getvalue()


def located(data: bytes, id_column: str | None = None) -> dict[str, Evidence]:
    """Units by their innermost table coordinate; a multi-paragraph cell keeps its last one."""
    units = source_ir(uuid4(), "hwpx", data, None, id_column=id_column).units
    return {
        [part for part in u.location.split(" / ") if part.startswith("table")][-1]: u
        for u in units
        if "table" in u.location
    }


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

    # Two tables: "거래처코드" and "거래처 코드" collide; the second has one id column.
    data = notice(
        [["거래처코드", "거래처 코드", "견적액"], ["V-001", "V-002", "17000"]],
        [["거래처코드", "견적액"], ["V-003", "14700"], ["", "13300"]],
    )
    units = located(data, "거래처코드")
    assert units["table 1 (row 2, col 3)"].row_key_issue == "ROW_KEY_AMBIGUOUS_COLUMN"
    assert units["table 2 (row 2, col 2)"].row_key == "V-003"
    assert units["table 2 (row 3, col 2)"].row_key_issue == "ROW_KEY_EMPTY"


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
    assert run_workflow.advance(state, signal) == following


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
        run_workflow.advance(state, signal)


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


# ----------------------------------------------------------- header paths (re-review findings)

GROUPED = [
    [
        {"p": ["거래처"], "rs": 2},
        {"p": ["변경 전"], "cs": 2},
        None,
        {"p": ["변경 후"], "cs": 2},
        None,
        {"p": ["거래처코드"], "rs": 2},
    ],
    [None, "견적액", "수량", "견적액", "수량", None],
    ["가상거래처", "9000", "3", "17000", "3", "V-001"],
]


@pytest.mark.parametrize(
    ("grid", "value", "cell", "path", "expected"),
    [
        # 변경 전 / 변경 후 groups over 견적액 | 수량: two columns share the leaf 견적액.
        (GROUPED, 9000, "row 3, col 2", ["변경 전", "견적액"], ["COLUMN_HEADER_AMBIGUOUS"]),
        (GROUPED, 17000, "row 3, col 4", ["변경 후", "견적액"], ["COLUMN_HEADER_AMBIGUOUS"]),
        # The same groups without row spans: the group row above the first known row counts.
        (
            [
                [{"p": ["변경 전"], "cs": 2}, None, {"p": ["변경 후"], "cs": 2}, None],
                ["견적액", "수량", "견적액", "수량"],
                ["9000", "3", "17000", "3"],
            ],
            9000,
            "row 3, col 1",
            ["변경 전", "견적액"],
            ["COLUMN_HEADER_AMBIGUOUS"],
        ),
        # A two-paragraph header cell is one header: "변경 전 견적액" is not 견적액.
        (
            [
                ["거래처", ["변경 전", "견적액"], ["변경 후", "견적액"]],
                ["가상거래처", "9000", "17000"],
            ],
            9000,
            "row 2, col 2",
            ["변경 전 견적액"],
            ["COLUMN_HEADER_MISMATCH"],
        ),
        # One leaf header over two value columns is ambiguous as well.
        (
            [["거래처", {"p": ["견적액"], "cs": 2}, None], ["가상거래처", "9000", "17000"]],
            17000,
            "row 2, col 3",
            ["견적액"],
            ["COLUMN_HEADER_AMBIGUOUS"],
        ),
    ],
)
def test_header_paths_send_ambiguous_or_grouped_columns_to_review(
    grid, value, cell, path, expected
):
    units = located(notice(grid), "거래처코드")
    unit = units[f"table 1 ({cell})"]
    assert unit.header_path == path
    assert _grounding(change(value), target("V-001"), [unit]) == ("unsupported", expected)


def test_a_group_header_over_a_single_value_column_still_drafts():
    grid = [[{"p": ["변경 후"], "cs": 2}, None], ["견적액", "수량"], ["17000", "3"]]
    unit = located(notice(grid))["table 1 (row 3, col 1)"]
    assert (unit.header_path, unit.header_ambiguous) == (["변경 후", "견적액"], False)
    assert _grounding(change(17000), target(), [unit]) == ("unbound", [])


def test_cited_cells_from_different_records_of_one_table_wait_for_review():
    """Re-review finding 5: a value from an empty-id row anchored by the target row's cells."""
    data = notice(
        [
            ["거래처", "견적액", "거래처코드"],
            ["가상거래처", "17000", "V-001"],
            ["무코드거래처", "13300", ""],
            ["동액거래처", "17000", "V-003"],
        ]
    )
    units = located(data, "거래처코드")
    name, code = units["table 1 (row 2, col 1)"], units["table 1 (row 2, col 3)"]
    empty = units["table 1 (row 3, col 2)"]
    assert (empty.record_ref, name.record_ref) == ("1:1:3", "1:1:2")
    assert _grounding(change(13300), target("V-001"), [empty]) == (
        "unverified_row",
        ["ROW_KEY_EMPTY"],
    )
    assert _grounding(change(13300), target("V-001"), [empty, name, code]) == (
        "unsupported",
        ["ROW_KEY_MISMATCH"],
    )
    # The header cell is no record: citing it next to the right quote is fine.
    header, quote_v001 = units["table 1 (row 1, col 2)"], units["table 1 (row 2, col 2)"]
    assert header.record_ref is None
    assert _grounding(change(17000), target("V-001"), [header, quote_v001, name]) == (
        "verified",
        [],
    )


def test_a_key_value_form_takes_its_row_labels_as_headers():
    """Re-review finding 6: labels down the first column; the whole table is one record."""
    form = [["거래처", "가상거래처"], ["견적액", "17000"], ["거래처코드", "V-001"]]
    units = located(notice(form), "거래처코드")
    value, name = units["table 1 (row 2, col 2)"], units["table 1 (row 1, col 2)"]
    assert (value.header_path, value.column_header, value.record_ref) == (
        ["견적액"],
        "견적액",
        "1:1",
    )
    assert {u.row_key for u in units.values()} == {"V-001"}
    assert _grounding(change(17000), target("V-001"), [value, name]) == ("verified", [])
    assert _grounding(
        change(17000), target(), [located(notice(form))["table 1 (row 2, col 2)"]]
    ) == (
        "unbound",
        [],
    )
    twice = [["견적액", "9000"], ["견적액", "17000"], ["거래처", "가상거래처"]]
    repeated = located(notice(twice))["table 1 (row 2, col 2)"]
    assert repeated.header_ambiguous
    assert _grounding(change(17000), target(), [repeated]) == (
        "unsupported",
        ["COLUMN_HEADER_AMBIGUOUS"],
    )


@pytest.mark.parametrize(
    "header",
    [
        "견적액(원)",
        "견적액 (원)",
        "견적액(천원)",
        "견적액(단위: 천원)",
        "견적액 [USD]",
        "견적액(변경 전)",
        "견적액(구)",
        "견적액(전년도)",
        # Synonyms are not matched either (no language-specific dictionary).
        "견적 금액",
    ],
)
def test_a_bracketed_qualifier_or_unit_is_part_of_the_header(header):
    """Round-2 finding 2: a suffix may be a unit or a version; it never maps onto 견적액."""
    grid = [["거래처", header, "거래처코드"], ["가상거래처", "17000", "V-001"]]
    unit = located(notice(grid), "거래처코드")["table 1 (row 2, col 2)"]
    assert unit.header_path == [header]
    assert _grounding(change(17000), target("V-001"), [unit]) == (
        "unsupported",
        ["COLUMN_HEADER_MISMATCH"],
    )
    same = target("V-001", field_hint=None, column_header=header)
    assert _grounding(change(17000), same, [unit]) == ("verified", [])


def workbook_with_header(header: str) -> bytes:
    out = io.BytesIO()
    with ZipFile(io.BytesIO(BOOK)) as zin, ZipFile(out, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                assert data.count("<x:v>견적액</x:v>".encode()) == 1
                data = data.replace("<x:v>견적액</x:v>".encode(), f"<x:v>{header}</x:v>".encode())
            zout.writestr(item, data)
    return out.getvalue()


@pytest.mark.parametrize(
    ("workbook", "notice_header", "expected"),
    [
        ("견적액(천원)", "견적액(원)", ("unsupported", ["COLUMN_HEADER_MISMATCH"])),
        ("견적액(달러)", "견적액(원)", ("unsupported", ["COLUMN_HEADER_MISMATCH"])),
        ("견적액(달러)", "견적액", ("unsupported", ["COLUMN_HEADER_MISMATCH"])),
        ("견적액(원)", "견적액(원)", ("verified", [])),
    ],
)
def test_the_workbook_header_is_compared_as_written(workbook, notice_header, expected):
    """Round-2 finding 3: the model-facing `field_hint` keeps known labels only (unchanged),
    while the local `column_header` keeps the unit, so 천원 never grounds a value in 원."""
    (cell,) = inspect_targets(workbook_with_header(workbook), [("Sheet1", "B4")])
    assert (cell.field_hint, cell.column_header) == (None, workbook)
    cell.row_key = "V-001"
    grid = [["거래처", notice_header, "거래처코드"], ["가상거래처", "12000000", "V-001"]]
    unit = located(notice(grid), "거래처코드")["table 1 (row 2, col 2)"]
    assert _grounding(change(12000000), cell, [unit]) == expected


def test_a_known_workbook_label_is_still_the_hint():
    (cell,) = inspect_targets(BOOK, [("Sheet1", "B4")])
    assert (cell.field_hint, cell.column_header) == ("견적액", "견적액")


@pytest.fixture
def offline_upload(monkeypatch):
    from app.services import file_upload

    async def extract(data, kind):
        return "합성 견적 공지"

    monkeypatch.setattr(file_upload, "extract_hancom_text", extract)


async def _propose(workflow, data, *, binding=None, value, text):
    client, route, template, *_ = workflow
    uploaded = await client.post(
        "/api/v1/files/upload", files={"file": ("notice.hwpx", data, "application/hwp+zip")}
    )
    assert uploaded.status_code == 201, uploaded.text
    body = {**template, "source_id": uploaded.json()["id"]}
    if binding:
        body["entity_binding"] = binding
    created = await client.post(route, json=body)
    assert created.status_code == 201, created.text
    run = created.json()
    evidence = next(e for e in run["evidence"] if e["text"] == text)
    change_body = {
        "op": "set_cell_value",
        "target_ref": run["targets"][0]["target_ref"],
        "value": value,
        "evidence_refs": [evidence["evidence_ref"]],
    }
    return client, route + "/" + run["id"], run, change_body


@pytest.mark.anyio
async def test_propose_route_sends_an_old_value_column_to_review(workflow, offline_upload):
    """Re-review finding 1 end to end: the 변경 전 quote never becomes a draft."""
    binding = {
        "source_id_column": "거래처코드",
        "rows": [{"sheet": "Sheet1", "cell": "A4", "label": "가상거래처", "entity_id": "V-001"}],
    }
    client, url, run, change_body = await _propose(
        workflow, notice(GROUPED), binding=binding, value=9000, text="9000"
    )
    proposed = await client.post(
        url + "/propose", json={"schema_version": 1, "changes": [change_body]}
    )
    assert proposed.status_code == 200, proposed.text
    body = proposed.json()
    assert (body["status"], body["draft_file_id"]) == ("REVIEW_REQUIRED", None)
    (stored,) = body["changes"]
    assert (stored["grounding"], stored["grounding_issues"]) == (
        "unsupported",
        ["COLUMN_HEADER_AMBIGUOUS"],
    )
    assert "COLUMN_HEADER_AMBIGUOUS" in body["diagnostics"]


@pytest.mark.anyio
async def test_a_run_saved_before_the_unbound_notice_still_shows_it(
    workflow, offline_upload, sqlite_db_path
):
    """Re-review finding 4: the notice follows from an `unbound` change, not only the stored IR."""
    import json
    import sqlite3
    from contextlib import closing
    from uuid import UUID

    client, url, run, change_body = await _propose(workflow, LINE_ITEMS, value=17000, text="17000")
    assert "ROW_KEY_UNBOUND" in run["diagnostics"]
    with closing(sqlite3.connect(sqlite_db_path)) as db, db:
        (raw,) = db.execute(
            "SELECT workbook_ir FROM document_runs WHERE id = ?", (UUID(run["id"]).hex,)
        ).fetchone()
        legacy = json.loads(raw)
        legacy["diagnostics"] = []
        db.execute(
            "UPDATE document_runs SET workbook_ir = ? WHERE id = ?",
            (json.dumps(legacy), UUID(run["id"]).hex),
        )
    assert "ROW_KEY_UNBOUND" not in (await client.get(url)).json()["diagnostics"]
    change_body["evidence_refs"] = [
        next(
            e["evidence_ref"]
            for e in run["evidence"]
            if e["text"] == "17000" and "row 2" in e["location"]
        )
    ]
    proposed = await client.post(
        url + "/propose", json={"schema_version": 1, "changes": [change_body]}
    )
    body = proposed.json()
    assert (body["status"], body["changes"][0]["grounding"]) == ("DRAFT_READY", "unbound")
    assert body["diagnostics"].count("ROW_KEY_UNBOUND") == 1


# ------------------------------------------- wrong values that must wait for review (round 2)

FORM_BEFORE_AFTER = [
    ["항목", "변경 전", "변경 후"],
    ["거래처코드", "V-001", "V-001"],
    ["견적액", "9000", "17000"],
]
TRANSPOSED = [
    ["구분", "가상거래처", "나라상사"],
    ["거래처코드", "V-001", "V-002"],
    ["견적액", "12000", "14700"],
    ["수량", "3", "5"],
]
FOUR_COLUMN_FORM = [
    ["거래처명", "가상거래처", "비고", "-"],
    ["견적액", "12000", "단가", "4000"],
    ["거래처코드", "V-001", "수량", "3"],
]
QUALIFIER = [
    ["거래처", "견적액(변경 전)", "변경 견적액", "거래처코드"],
    ["가상거래처", "9000", "17000", "V-001"],
]
ROW_PAIRS = [
    ["거래처", "구분", "견적액", "거래처코드"],
    ["가상거래처", "변경 전", "9000", "V-001"],
    ["가상거래처", "변경 후", "17000", "V-001"],
]
ROW_PAIRS_MERGED = [
    ["거래처", "구분", "견적액", "거래처코드"],
    [{"p": ["가상거래처"], "rs": 2}, "변경 전", "9000", {"p": ["V-001"], "rs": 2}],
    [None, "변경 후", "17000", None],
]
CAPTIONS_INSIDE = [
    [{"p": ["2026년 견적 변경 내역"], "cs": 3}, None, None],
    [{"p": ["단위: 원"], "cs": 3}, None, None],
    [{"p": ["시행일 2026-12-01"], "cs": 3}, None, None],
    ["거래처", "견적액", "거래처코드"],
    ["가상거래처", "12000", "V-001"],
    ["나라상사", "14700", "V-002"],
]
NESTED_VERSIONS = [
    ["거래처", "견적액", "거래처코드"],
    ["가상거래처", {"t": [["변경 전", "변경 후"], ["9000", "17000"]]}, "V-001"],
]
REPEATED = (
    "1. 변경 전 견적",
    [["거래처", "견적액", "거래처코드"], ["가상거래처", "9000", "V-001"]],
    "2. 변경 후 견적",
    [["거래처", "견적액", "거래처코드"], ["가상거래처", "17000", "V-001"]],
)
# case → (notice blocks, wrong value, its cell, the review cause)
WRONG = {
    "form_before_after": (
        (FORM_BEFORE_AFTER,),
        9000,
        "table 1 (row 3, col 2)",
        "COLUMN_LAYOUT_UNCLEAR",
    ),
    "transposed": ((TRANSPOSED,), 14700, "table 1 (row 3, col 3)", "COLUMN_LAYOUT_UNCLEAR"),
    "four_col_form": ((FOUR_COLUMN_FORM,), 4000, "table 1 (row 2, col 4)", "COLUMN_LAYOUT_UNCLEAR"),
    "qualifier": ((QUALIFIER,), 9000, "table 1 (row 2, col 2)", "COLUMN_HEADER_MISMATCH"),
    "row_pairs": ((ROW_PAIRS,), 9000, "table 1 (row 2, col 3)", "ROW_KEY_AMBIGUOUS_RECORD"),
    "row_pairs_merged": (
        (ROW_PAIRS_MERGED,),
        17000,
        "table 1 (row 3, col 3)",
        "ROW_KEY_AMBIGUOUS_RECORD",
    ),
    "captions_inside": (
        (CAPTIONS_INSIDE,),
        14700,
        "table 1 (row 6, col 2)",
        "COLUMN_LAYOUT_UNCLEAR",
    ),
    "nested_versions": (
        (NESTED_VERSIONS,),
        9000,
        "table 2 (row 2, col 1)",
        "COLUMN_LAYOUT_UNCLEAR",
    ),
    "repeated_tables": (REPEATED, 9000, "table 1 (row 2, col 2)", "COLUMN_HEADER_AMBIGUOUS"),
}


@pytest.mark.parametrize("case", list(WRONG))
def test_a_wrong_value_never_grounds(case):
    blocks, value, cell, cause = WRONG[case]
    unit = located(notice(*blocks), "거래처코드")[cell]
    assert unit.text == str(value)
    grounding, issues = _grounding(change(value), target("V-001"), [unit])
    assert grounding == "unsupported" and cause in issues


def test_the_merged_identifier_is_carried_down_its_row_span():
    units = located(notice(ROW_PAIRS_MERGED), "거래처코드")
    later = units["table 1 (row 3, col 3)"]
    assert (later.row_key, later.row_key_issue) == ("V-001", "ROW_KEY_AMBIGUOUS_RECORD")


def test_a_layout_table_around_a_data_table_still_grounds():
    wrapped = [[{"t": [["거래처", "견적액", "거래처코드"], ["가상거래처", "17000", "V-001"]]}]]
    unit = located(notice(wrapped), "거래처코드")["table 2 (row 2, col 2)"]
    assert _grounding(change(17000), target("V-001"), [unit]) == ("verified", [])


def test_only_a_strict_two_column_form_is_one_record():
    form = [["거래처", "가상거래처"], ["견적액", "17000"], ["거래처코드", "V-001"]]
    assert located(notice(form), "거래처코드")["table 1 (row 2, col 2)"].cell_role == "data"
    titled = [[{"p": ["견적 정보"], "cs": 2}, None], ["견적액", "17000"], ["거래처코드", "V-001"]]
    assert located(notice(titled), "거래처코드")["table 1 (row 2, col 2)"].cell_role == "header"
    for case in ("form_before_after", "transposed", "four_col_form"):
        blocks, _, _, _ = WRONG[case]
        units = located(notice(*blocks), "거래처코드").values()
        assert {u.cell_role for u in units} == {"header"}, case


def test_an_ir_saved_before_header_paths_never_verifies():
    """Round-2 finding 6: a table unit without `header_path` (older IR, kept by correct())."""
    older = Evidence.model_validate(
        {
            "evidence_ref": "old",
            "text": "9000",
            "location": "section 1 / table 1 (row 3, col 2) / paragraph 9 [0,4)",
            "column_header": "견적액",
            "row_key": "V-001",
        }
    )
    assert _grounding(change(9000), target("V-001"), [older]) == (
        "unverified_column",
        ["COLUMN_HEADER_MISSING"],
    )


@pytest.mark.anyio
@pytest.mark.parametrize("case", [*WRONG, "scale"])
async def test_propose_route_never_drafts_a_wrong_value(workflow, offline_upload, case):
    """Every round-2 wrong value, end to end: REVIEW_REQUIRED and no draft."""
    client, route, template, *_ = workflow
    binding = {
        "source_id_column": "거래처코드",
        "rows": [{"sheet": "Sheet1", "cell": "A4", "label": "가상거래처", "entity_id": "V-001"}],
    }
    if case == "scale":
        blocks = ([["거래처", "견적액(원)", "거래처코드"], ["가상거래처", "12000000", "V-001"]],)
        value, cause = 12000000, "COLUMN_HEADER_MISMATCH"
        uploaded = await client.post(
            "/api/v1/files/upload",
            files={"file": ("book.xlsx", workbook_with_header("견적액(천원)"), XLSX_TYPE)},
        )
        template = {**template, "workbook_id": uploaded.json()["id"]}
    else:
        blocks, value, _, cause = WRONG[case]
    data = notice(*blocks)
    client, url, run, body = await _propose(
        (client, route, template), data, binding=binding, value=value, text=str(value)
    )
    proposed = await client.post(url + "/propose", json={"schema_version": 1, "changes": [body]})
    assert proposed.status_code == 200, proposed.text
    result = proposed.json()
    (stored,) = result["changes"]
    assert (result["status"], result["draft_file_id"], stored["grounding"]) == (
        "REVIEW_REQUIRED",
        None,
        "unsupported",
    )
    assert cause in stored["grounding_issues"] and cause in result["diagnostics"]
