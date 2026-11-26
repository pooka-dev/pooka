"""Build local evidence with real offsets or HWPX table coordinates."""

import re
from collections import defaultdict
from uuid import UUID, uuid4

from app.core.exceptions import BadRequestError
from app.schemas.documents import Evidence, SourceIR
from app.services.documents.entities import label_key
from app.services.documents.ooxml import digest, package, xml
from app.services.protected_runtime.privacy import HEADERS, canonical_key

SECTION = re.compile(r"Contents/section(\d+)\.xml")
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
FIELD_HEADERS = {
    "id",
    "사번",
    "식별자",
    "품목코드",
    "사업자번호",
    "계약번호",
    "견적액",
    "공급가액",
    "금액",
    "수량",
}


def _unit(text: str, location: str, *, exact: bool = True) -> Evidence:
    return Evidence(evidence_ref=uuid4().hex, text=text, location=location, exact=exact)


def _row_keys(cells: dict[tuple[int, int, int], list[Evidence]], id_column: str) -> None:
    """Give each table-row unit the text of its row's approved identifier cell, if any.

    The identifier column is the single column whose header (one of the first three rows) is the
    approved label. Without a key, `row_key_issue` says why: the cell is empty, the table has no
    such column, or two columns carry the approved header.
    """
    wanted = label_key(id_column)
    for table in {key[0] for key in cells}:
        headers = [
            (column, row)
            for (t, row, column), units in cells.items()
            if t == table and row < 3 and label_key("".join(u.text for u in units)) == wanted
        ]
        in_table = [(row, units) for (t, row, _), units in cells.items() if t == table]
        if len(headers) != 1:
            issue = "ROW_KEY_AMBIGUOUS_COLUMN" if headers else "ROW_KEY_NO_COLUMN"
            for _, units in in_table:
                for unit in units:
                    unit.row_key_issue = issue
            continue
        ((id_column_no, header_row),) = headers
        for row, units in in_table:
            identifier = cells.get((table, row, id_column_no), []) if row > header_row else []
            key = "".join(u.text for u in identifier).strip() or None
            for unit in units:
                unit.row_key = key
                unit.row_key_issue = None if key else "ROW_KEY_EMPTY"


def _is_header(text: str, id_key: str | None) -> bool:
    key = canonical_key(text, "")
    return key in HEADERS or key in FIELD_HEADERS or (id_key is not None and key == id_key)


def _hwpx(data: bytes, diagnostics: list[str], id_column: str | None = None) -> list[Evidence]:
    units: list[Evidence] = []
    text_size = 0
    with package(data) as archive:
        parts = sorted(
            (int(m[1]), name) for name in archive.namelist() if (m := SECTION.fullmatch(name))
        )
        for section, name in parts:
            root = xml(archive, name)
            if "NON_TEXT_CONTENT" not in diagnostics and any(
                next(root.iter(f"{{{HP}}}{tag}"), None) is not None
                for tag in ("pic", "ole", "video", "equation", "chart")
            ):
                diagnostics.append("NON_TEXT_CONTENT")
            paragraphs = root.iter(f"{{{HP}}}p")
            tables = {element: n for n, element in enumerate(root.iter(f"{{{HP}}}tbl"), start=1)}
            columns: dict[tuple[int, int], list[tuple[int, Evidence]]] = defaultdict(list)
            grid: dict[tuple[int, int, int], list[Evidence]] = defaultdict(list)
            for index, p in enumerate(paragraphs, start=1):
                runs = p.xpath("./hp:run/hp:t", namespaces={"hp": HP})
                text = "".join("".join(t.itertext()) for t in runs)
                if not text.strip():
                    continue
                location = [f"section {section + 1}"]
                cells = list(p.iterancestors(f"{{{HP}}}tc"))
                col_ref = None
                for cell in reversed(cells):
                    table = next(cell.iterancestors(f"{{{HP}}}tbl"), None)
                    addr = cell.find(f"{{{HP}}}cellAddr")
                    span = cell.find(f"{{{HP}}}cellSpan")
                    if addr is not None and table in tables:
                        col_ref = (
                            tables[table],
                            int(addr.attrib["colAddr"]),
                            int(addr.attrib["rowAddr"]),
                        )
                        location.append(
                            f"table {tables[table]} (row {int(addr.attrib['rowAddr']) + 1}, col {int(addr.attrib['colAddr']) + 1})"
                        )
                        if span is not None:
                            location.append(
                                f"span {span.get('rowSpan', '1')}x{span.get('colSpan', '1')}"
                            )
                location.append(f"paragraph {index} [0,{len(text)})")
                unit = _unit(text, " / ".join(location))
                units.append(unit)
                text_size += len(unit.text)
                if len(units) > 512 or text_size > 128_000:
                    raise BadRequestError(message="Select a smaller source notice.")
                if col_ref:
                    table_no, column_no, row_no = col_ref
                    columns[(table_no, column_no)].append((row_no, unit))
                    grid[(table_no, row_no, column_no)].append(unit)
            id_key = label_key(id_column)
            # A table's header row is the first of its first three rows with a recognized header.
            header_rows: dict[int, int] = {}
            for (table_no, _), column in columns.items():
                for row, unit in column:
                    if row < 3 and _is_header(unit.text, id_key):
                        header_rows[table_no] = min(header_rows.get(table_no, row), row)
            for (table_no, column_no), column in columns.items():
                header = next(
                    (
                        (row, unit.text)
                        for row, unit in column
                        if row < 3 and _is_header(unit.text, id_key)
                    ),
                    None,
                )
                if header is None and table_no in header_rows:
                    # A column outside the known vocabulary (e.g. 할인액) keeps its header-row
                    # text, so a value from it can be compared with the target's field.
                    row = header_rows[table_no]
                    text = "".join(u.text for u in grid.get((table_no, row, column_no), []))
                    header = (row, text.strip()) if text.strip() else None
                if header:
                    for row, unit in column:
                        if row > header[0]:
                            unit.column_header = header[1]
            if id_column:
                _row_keys(grid, id_column)
    return units


def source_ir(
    file_id: UUID,
    kind: str,
    data: bytes,
    markdown: str | None,
    structured: bytes | None = None,
    *,
    id_column: str | None = None,
) -> SourceIR:
    """Build evidence units. `id_column` is the user-approved identifier column for `row_key`."""
    if kind not in {"text", "hwp", "hwpx"}:
        raise BadRequestError(message="Select a Hancom or UTF-8 notice as evidence.")
    diagnostics: list[str] = []
    structured = data if kind == "hwpx" else structured
    units = _hwpx(structured, diagnostics, id_column) if structured else []
    if not units:
        if kind == "text":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeError as exc:
                raise BadRequestError(message="The notice must use UTF-8.") from exc
        else:
            text = markdown or ""
            diagnostics.append("KORDOC_MARKDOWN_ONLY")
        if len(text) > 128_000:
            raise BadRequestError(message="Select a smaller source notice.")
        for match in re.finditer(r"[^\r\n]+", text):
            if len(units) > 512:
                raise BadRequestError(message="Select a smaller source notice.")
            if match.group().strip():
                units.append(
                    _unit(
                        match.group(),
                        f"{'text' if kind == 'text' else 'extracted Markdown'} [{match.start()},{match.end()})",
                        exact=kind == "text",
                    )
                )
    if not units:
        raise BadRequestError(message="No readable evidence was found.")
    if id_column:
        for unit in units:
            if unit.row_key is None and unit.row_key_issue is None:
                unit.row_key_issue = "ROW_KEY_NO_COLUMN"  # outside any table, or a text line
    if len(units) > 512 or sum(len(u.text) for u in units) > 128_000:
        raise BadRequestError(message="Select a smaller source notice.")
    return SourceIR(
        source_id=file_id,
        source_version_id=file_id,
        source_kind=kind,
        fingerprint=digest(data),
        extraction_status="partial" if diagnostics else "complete",
        units=units,
        diagnostics=diagnostics,
    )
