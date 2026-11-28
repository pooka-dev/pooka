"""Repeatable local regression matrix built from the repository's synthetic document pair."""

import asyncio
import io
import json
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import lxml.etree as etree

from app.core.exceptions import BadRequestError
from app.schemas.documents import Evidence
from app.services.documents.ooxml import inspect_target, patch
from app.services.documents.sources import HP, source_ir
from app.services.kordoc import hwp_table_source
from app.services.protected_runtime.privacy import DocumentVault
from evals.corpus_io import workbook_difference

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/documents"
NS = {"hp": HP}
SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# header, cell content, expected protection after the actual document reader assigns the header
NOTICE_CASES = [
    ("거래처", "한빛 실험상사", True),
    ("담당자", "가 나 다", True),
    ("연락처", "０１０－００００－０００１", True),  # noqa: RUF001 — intentional NFKC fixture
    ("주소", "가상시 예시로 2", True),
    ("성명", "라 마 바", True),
    ("품목코드", "TEST-ITEM-003", False),
    ("수량", "17", False),
    ("견적액", "15,800", False),
    ("금액", "53000", False),
]

# Excel XML cell type, initial value, proposed value
BOOK_CASES = [
    ("n", "12000", 15000),
    ("n", "12.25", 13.75),
    ("b", "1", False),
    ("str", "작업 중", "확인 완료"),
    ("str", "000078", "=00123"),
]


def variant(template: bytes, part: str, change: Callable) -> bytes:
    result = io.BytesIO()
    with ZipFile(io.BytesIO(template)) as source, ZipFile(result, "w") as target:
        for item in source.infolist():
            content = source.read(item)
            if item.filename == part:
                root = etree.fromstring(content)
                change(root)
                content = etree.tostring(root, encoding="utf-8")
            target.writestr(item, content)
    return result.getvalue()


def notice(template: bytes, header: str, value: str, index: int) -> bytes:
    def edit(root):
        table = root.find(".//hp:tbl", NS)
        rows = table.findall("hp:tr", NS)
        rows[0][0].find(".//hp:t", NS).text = header
        rows[1][0].find(".//hp:t", NS).text = value
        if index % 2:
            # Swap two real columns, including their coordinates and headers.
            for row in rows:
                a, b = row[:2]
                a.find("hp:cellAddr", NS).set("colAddr", "1")
                b.find("hp:cellAddr", NS).set("colAddr", "0")
                row.insert(0, b)
        if index == 6:
            # Put the target after a prior data row to exercise actual coordinates.
            extra = deepcopy(rows[1])
            for cell in extra:
                cell.find(".//hp:t", NS).text = "예시"
            for cell in rows[1]:
                cell.find("hp:cellAddr", NS).set("rowAddr", "2")
            table.insert(table.index(rows[1]), extra)
            table.set("rowCnt", "3")

    return variant(template, "Contents/section0.xml", edit)


def _without_target_value(data: bytes) -> bytes:
    root = etree.fromstring(data)
    ns = f"{{{SHEET}}}"
    cell = root.find(f"{ns}sheetData/{ns}row/{ns}c[@r='B4']")
    if cell is not None:
        # Preserve the address, style and every child outside the allowed value representation.
        kind = cell.attrib.pop("t", None)
        child = cell.find(ns + ("is" if kind == "inlineStr" else "v"))
        if child is not None:
            cell.remove(child)
    # Inclusive C14N keeps namespace bindings referenced by OOXML compatibility attributes.
    return etree.tostring(root.getroottree(), method="c14n", with_comments=True)


async def measure() -> dict:
    failures = []
    template = (FIXTURES / "notice.hwpx").read_bytes()
    for index, (header, value, protected) in enumerate(NOTICE_CASES):
        document = notice(template, header, value, index)
        ir = source_ir(uuid4(), "hwpx", document, None)
        row, col = (3 if index == 6 else 2), (2 if index % 2 else 1)
        correct = [
            u
            for u in ir.units
            if isinstance(u, Evidence)
            and u.text == value
            and f"(row {row}, col {col})" in u.location
            and u.column_header == header
        ]
        with DocumentVault() as vault:
            if len(correct) != 1 or (vault.mask(value, header=header) != value) != protected:
                failures.append(f"notice-{index + 1}: header, coordinate or protection")
    hwp = (FIXTURES / "notice.hwp").read_bytes()
    structured = await hwp_table_source(hwp)
    if not structured:
        raise RuntimeError("Install kordoc with make kordoc to evaluate the HWP 5 case.")
    binary_ir = source_ir(uuid4(), "hwp", hwp, None, structured)
    if not any(
        isinstance(u, Evidence) and u.text == "15000" and "(row 2, col 2)" in u.location
        for u in binary_ir.units
    ):
        failures.append("binary HWP 5: numeric evidence location")

    template = (FIXTURES / "master.xlsx").read_bytes()
    for index, (data_type, before, after) in enumerate(BOOK_CASES):

        def edit(root, data_type=data_type, before=before):
            cell = root.find(f".//{{{SHEET}}}c[@r='B4']")
            cell.set("t", data_type)
            cell.find(f"{{{SHEET}}}v").text = before

        file = variant(template, "xl/worksheets/sheet1.xml", edit)
        target = inspect_target(file, "Sheet1", "B4")
        proposed = patch(file, target, after)
        result = inspect_target(proposed, "Sheet1", "B4")
        if type(after) is not type(result.expected_value) or result.expected_value != after:
            failures.append(f"workbook-{index + 1}: value or type")
        with (
            ZipFile(io.BytesIO(file)) as original,
            ZipFile(io.BytesIO(proposed)) as candidate,
        ):
            mismatch = workbook_difference(
                original, candidate, canonicalize_sheet1=_without_target_value
            )
        if mismatch is not None:
            failures.append(f"workbook-{index + 1}: {mismatch}")
        try:
            inspect_target(proposed, "Sheet1", "C4")
        except BadRequestError:
            pass  # The adjacent Excel formula must still be ineligible for a value edit.
        else:
            failures.append(f"workbook-{index + 1}: neighboring formula is editable")

    return {
        "notice_cases": len(NOTICE_CASES) + 1,
        "workbook_cases": len(BOOK_CASES),
        "failures": failures,
    }


if __name__ == "__main__":
    result = asyncio.run(measure())
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(bool(result["failures"]))
