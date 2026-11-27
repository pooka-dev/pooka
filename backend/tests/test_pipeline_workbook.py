"""Independent workbook contract and version gate."""

from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import lxml.etree as ET
import pytest

from app.core.exceptions import BadRequestError
from app.services.documents.ooxml import WorkbookAdapter
from pipeline import workbook
from pipeline.contracts import Scalar, Target
from pipeline.contracts.workbook import WorkbookError

FIXTURES = Path(__file__).parent / "fixtures" / "documents"


def test_workbook_copy_policy_rejects_stale_and_duplicate_targets() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    target = workbook.inspect_targets(data, [("Sheet1", "B4")])[0]
    candidate = workbook.patch_many(data, [(target, 15000)])

    workbook.verify_copy(data, candidate, [(target, 15000)])
    stale = target.model_copy(update={"expected_value": "12000"})
    with pytest.raises(WorkbookError, match="previous cell value or type"):
        workbook.verify_copy(data, candidate, [(stale, 15000)])
    with pytest.raises(WorkbookError, match="Duplicate requested target"):
        workbook.verify_copy(data, candidate, [(target, 15000), (target, 15000)])


@pytest.mark.parametrize("version", [True, 2])
def test_workbook_adapter_rejects_unsupported_version(monkeypatch, version: int) -> None:
    monkeypatch.setattr(workbook, "schema_version", version)
    with pytest.raises(ValueError, match="Unsupported workbook stage version"):
        WorkbookAdapter(workbook)


def rewrite_cell(data: bytes, address: str, edit: Callable[[ET._Element], None]) -> bytes:
    part = "xl/worksheets/sheet1.xml"
    output = BytesIO()
    with ZipFile(BytesIO(data)) as before, ZipFile(output, "w") as after:
        after.comment = before.comment
        for entry in before.infolist():
            contents = before.read(entry)
            if entry.filename == part:
                sheet = ET.fromstring(contents)
                cell = sheet.find(f".//{workbook.MAIN}c[@r='{address}']")
                edit(cell)
                contents = ET.tostring(sheet, encoding="utf-8", xml_declaration=True)
            after.writestr(entry, contents)
    return output.getvalue()


def test_verify_copy_rejects_excess_precision_even_when_the_parsed_float_rounds() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    target = workbook.inspect_targets(data, [("Sheet1", "B4")])[0]

    def change(cell: ET._Element) -> None:
        cell.find(workbook.MAIN + "v").text = "1.5000000000000001"

    candidate = rewrite_cell(data, "B4", change)
    assert workbook.inspect_targets(candidate, [("Sheet1", "B4")])[0].expected_value == 1.5
    with pytest.raises(WorkbookError, match="15 significant digits"):
        workbook.verify_copy(data, candidate, [(target, 1.5)])


def test_verify_copy_rejects_rich_text_in_the_edited_cell() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    target = workbook.inspect_targets(data, [("Sheet1", "A4")])[0]
    draft = workbook.patch_many(data, [(target, "new text")])

    def rich_text(cell: ET._Element) -> None:
        inline = cell[0]
        text = inline[0]
        run = ET.SubElement(inline, workbook.MAIN + "r")
        run.append(text)

    candidate = rewrite_cell(draft, "A4", rich_text)
    with pytest.raises(WorkbookError, match="Rich-text cells"):
        workbook.verify_copy(data, candidate, [(target, "new text")])


def test_replacement_workbook_cannot_change_the_selected_cell_in_place() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    target = workbook.inspect_targets(data, [("Sheet1", "B4")])[0]

    class ChangesTarget:
        schema_version = 1
        inspect_targets = staticmethod(workbook.inspect_targets)

        def patch_many(self, data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes:
            selected, _ = updates.pop()
            replacement = workbook.inspect_targets(data, [("Sheet1", "A4")])[0]
            selected.cell = replacement.cell
            selected.expected_value = replacement.expected_value
            return workbook.patch_many(data, [(selected, "different cell")])

    with pytest.raises(BadRequestError, match="did not preserve the requested value") as failure:
        WorkbookAdapter(ChangesTarget()).patch_many(data, [(target, 15000)])
    assert failure.value.code == "INVALID_DOCUMENT"
    assert target.cell == "B4" and target.expected_value == 12000


@pytest.mark.parametrize("change", [{"cell": "C4"}, {"expected_value": 12000.0}])
def test_replacement_targets_cannot_change_cell_or_value_type(change: dict) -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()

    class DifferentTarget:
        schema_version = 1
        patch_many = staticmethod(workbook.patch_many)

        def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
            target = workbook.inspect_targets(data, addresses)[0]
            return [target.model_copy(update=change)]

    with pytest.raises(BadRequestError, match="returned different targets") as failure:
        WorkbookAdapter(DifferentTarget()).inspect_targets(data, [("Sheet1", "B4")])
    assert failure.value.code == "INVALID_DOCUMENT"


def test_replacement_target_references_are_owned_by_the_app() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()

    class ProviderReference:
        schema_version = 1
        patch_many = staticmethod(workbook.patch_many)

        def inspect_targets(self, data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
            target = workbook.inspect_targets(data, addresses)[0]
            return [target.model_copy(update={"target_ref": "provider-reference"})]

    adapter = WorkbookAdapter(ProviderReference())
    first = adapter.inspect_targets(data, [("Sheet1", "B4")])[0]
    second = adapter.inspect_targets(data, [("Sheet1", "B4")])[0]
    assert first.target_ref not in {"provider-reference", second.target_ref}


def test_worksheet_preserves_document_nodes_outside_the_root() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    part = "xl/worksheets/sheet1.xml"
    marker = b'<?fixture original="yes"?>'

    def with_marker(source: bytes, content: bytes) -> bytes:
        output = BytesIO()
        with ZipFile(BytesIO(source)) as before, ZipFile(output, "w") as after:
            for entry in before.infolist():
                value = before.read(entry)
                if entry.filename == part:
                    value += content
                after.writestr(entry, value)
        return output.getvalue()

    original = with_marker(data, marker)
    target = workbook.inspect_targets(original, [("Sheet1", "B4")])[0]
    patched = workbook.patch_many(original, [(target, 15000)])

    with ZipFile(BytesIO(patched)) as archive:
        assert marker in archive.read(part)
    altered = with_marker(patched, b'<?fixture extra="yes"?>')
    with pytest.raises(WorkbookError, match="outside the selected values changed"):
        workbook.verify_copy(original, altered, [(target, 15000)])


def test_workbook_rejects_a_part_shared_by_multiple_sheets() -> None:
    data = (FIXTURES / "master.xlsx").read_bytes()
    output = BytesIO()
    with ZipFile(BytesIO(data)) as before, ZipFile(output, "w") as after:
        for entry in before.infolist():
            value = before.read(entry)
            if entry.filename == "xl/workbook.xml":
                book = ET.fromstring(value)
                sheet = book.find(f"{workbook.MAIN}sheets/{workbook.MAIN}sheet")
                fields = dict(sheet.attrib)
                fields.update(name="Alias", sheetId="99")
                ET.SubElement(sheet.getparent(), sheet.tag, **fields)
                value = ET.tostring(book, encoding="utf-8", xml_declaration=True)
            after.writestr(entry, value)
    with pytest.raises(WorkbookError, match="Multiple worksheets reference"):
        workbook.inspect_targets(output.getvalue(), [("Sheet1", "B4")])
