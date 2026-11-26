"""Build local evidence with real offsets or HWPX table coordinates."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from app.core.exceptions import BadRequestError
from app.schemas.documents import Evidence, SourceIR
from app.services.documents.entities import identifier_key, label_key
from app.services.documents.ooxml import digest, package, xml
from app.services.protected_runtime.privacy import HEADERS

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


@dataclass
class _Cell:
    """One table cell: its paragraph units and spans. Coordinates are 0-based as in HWPX."""

    units: list[Evidence] = field(default_factory=list)
    rows: int = 1
    cols: int = 1

    @property
    def text(self) -> str:
        return " ".join(unit.text.strip() for unit in self.units if unit.text.strip())


def _is_header(text: str, id_key: str | None) -> bool:
    key = label_key(text)
    return key is not None and (key in HEADERS or key in FIELD_HEADERS or key == id_key)


def _known(cell: _Cell, id_key: str | None) -> str | None:
    """The first paragraph, or else the whole cell, that is a recognized header, as written."""
    return next(
        (text for text in [*(u.text for u in cell.units), cell.text] if _is_header(text, id_key)),
        None,
    )


def _identify(units: list[Evidence], key: str | None, issue: str | None) -> None:
    for unit in units:
        unit.row_key = key
        unit.row_key_issue = issue if key is None else None


def _covering(cells: dict[tuple[int, int], _Cell], row: int, col: int) -> _Cell | None:
    """The cell whose spans cover a grid position, e.g. an identifier merged over two rows."""
    return next(
        (
            cell
            for (r, c), cell in cells.items()
            if r <= row < r + cell.rows and c <= col < c + cell.cols
        ),
        None,
    )


def _unclear(cells: dict[tuple[int, int], _Cell], id_key: str | None) -> None:
    """A table whose layout is not recognized: every cell is a header, so no value grounds."""
    for cell in cells.values():
        for unit in cell.units:
            unit.cell_role = "header"
            if id_key is not None:
                unit.row_key, unit.row_key_issue = None, "ROW_KEY_NO_COLUMN"


def _grid(
    section: int, table: int, cells: dict[tuple[int, int], _Cell], first: int, id_key: str | None
) -> None:
    """A table with header rows on top. Every data cell gets its column's full header path.

    The header block starts at the top, includes the first row with a recognized header, and
    grows over row spans and directly following recognized header rows (two-level headers such as
    `변경 전 | 변경 후` over `견적액 | 수량`). Identifier cells are carried down their row span.
    """
    known = {pos for pos, cell in cells.items() if _known(cell, id_key)}
    end = first + 1
    while True:
        grown = max([end, *(row + cell.rows for (row, _), cell in cells.items() if row < end)])
        if grown < 3 and any(row == grown for row, _ in known):
            grown += 1
        if grown == end:
            break
        end = grown
    header = sorted((pos, cell) for pos, cell in cells.items() if pos[0] < end)

    def over(col: int) -> list[_Cell]:
        return [c for (_, start), c in header if start <= col < start + c.cols and c.text]

    starts = {col for _, col in cells}
    paths = {col: [c.text for c in over(col)] for col in starts}
    leaves = Counter(label_key(path[-1]) for path in paths.values() if path)
    id_columns = [col for col in starts if any(label_key(c.text) == id_key for c in over(col))]
    records = sorted({row for row, _ in cells if row >= end})
    keys: dict[int, str | None] = {}
    if len(id_columns) == 1:
        for row in records:
            held = _covering(cells, row, id_columns[0])
            keys[row] = (held.text or None) if held else None
    shared = Counter(identifier_key(key) for key in keys.values() if key)
    for (row, col), cell in cells.items():
        record = row >= end
        path = paths[col] if record else []
        recognized = next((t for c in over(col) if (t := _known(c, id_key))), None)
        for unit in cell.units:
            unit.cell_role = "data" if record else "header"
            if record:
                unit.header_path = path
                unit.column_header = recognized or (path[-1] if path else None)
                unit.header_ambiguous = bool(path) and leaves[label_key(path[-1])] > 1
                unit.record_ref = f"{section}:{table}:{row + 1}"
        if id_key is None:
            continue
        if len(id_columns) != 1:
            issue = "ROW_KEY_AMBIGUOUS_COLUMN" if id_columns else "ROW_KEY_NO_COLUMN"
            _identify(cell.units, None, issue)
            continue
        key = keys.get(row) if record else None
        _identify(cell.units, key, "ROW_KEY_EMPTY")
        if key and shared[identifier_key(key)] > 1:
            # 변경 전 / 변경 후 as two rows of one vendor: the identifier cannot pick the record.
            for unit in cell.units:
                unit.row_key_issue = "ROW_KEY_AMBIGUOUS_RECORD"


def _is_form(cells: dict[tuple[int, int], _Cell], id_key: str | None) -> bool:
    """Exactly two columns, labels down the first, one value column without a header over it."""
    if any(cell.cols > 1 or col > 1 for (_, col), cell in cells.items()):
        return False
    labels = [cell for (_, col), cell in cells.items() if col == 0 and _known(cell, id_key)]
    first_value = cells.get((0, 1))
    return len(labels) >= 2 and not (first_value and _known(first_value, id_key))


def _form(
    section: int, table: int, cells: dict[tuple[int, int], _Cell], id_key: str | None
) -> None:
    """A key/value form: labels in the first column, values in the second, one record."""
    labels = {row: cell for (row, col), cell in cells.items() if col == 0 and cell.text}
    keys = {row: label_key(cell.text) for row, cell in labels.items()}
    counts = Counter(keys.values())
    id_rows = [row for row, key in keys.items() if id_key is not None and key == id_key]
    identifier: str | None = None
    if len(id_rows) == 1 and (value := cells.get((id_rows[0], 1))):
        identifier = value.text or None
    for (row, col), cell in cells.items():
        value = col == 1 and row in labels
        for unit in cell.units:
            unit.cell_role = "data" if value else "header"
            if value:
                unit.header_path = [labels[row].text]
                unit.column_header = _known(labels[row], id_key) or labels[row].text
                unit.header_ambiguous = counts[keys[row]] > 1
                unit.record_ref = f"{section}:{table}"
        if id_key is not None:
            issue = {0: "ROW_KEY_NO_COLUMN", 1: "ROW_KEY_EMPTY"}.get(
                len(id_rows), "ROW_KEY_AMBIGUOUS_COLUMN"
            )
            _identify(cell.units, identifier, issue)


def _table(
    section: int,
    table: int,
    cells: dict[tuple[int, int], _Cell],
    id_key: str | None,
    nested: bool,
) -> None:
    """Assign headers, records and approved row identifiers to the units of one table.

    Only two layouts ground a value: header rows on top of a grid, or a two-column form. The
    layout is unclear, and a value from the table waits for review, for labels down the first
    column of a wider table (a transposed comparison, a four-column form), for a recognized
    header below the first three rows, and for a table without headers nested in another table.
    """
    known = [pos for pos, cell in cells.items() if _known(cell, id_key)]
    first = min((row for row, _ in known if row < 3), default=None)
    labels_down = sum(1 for _, col in known if col == 0)
    if _is_form(cells, id_key):
        _form(section, table, cells, id_key)
    elif labels_down >= 2 or (first is None and (known or nested)):
        _unclear(cells, id_key)
    elif first is not None:
        _grid(section, table, cells, first, id_key)
    else:
        # No recognized header: rows are still records, but no value has a header.
        for (row, _), cell in cells.items():
            for unit in cell.units:
                unit.cell_role = "data"
                unit.record_ref = f"{section}:{table}:{row + 1}"
            if id_key is not None:
                _identify(cell.units, None, "ROW_KEY_NO_COLUMN")


def _hwpx(data: bytes, diagnostics: list[str], id_column: str | None = None) -> list[Evidence]:
    units: list[Evidence] = []
    text_size = 0
    id_key = label_key(id_column)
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
            grid: dict[int, dict[tuple[int, int], _Cell]] = defaultdict(dict)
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
                            _span(span, "rowSpan"),
                            _span(span, "colSpan"),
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
                    table_no, column_no, row_no, row_span, col_span = col_ref
                    held = grid[table_no].setdefault((row_no, column_no), _Cell())
                    held.units.append(unit)
                    held.rows, held.cols = row_span, col_span
            nested = {
                n
                for element, n in tables.items()
                if next(element.iterancestors(f"{{{HP}}}tbl"), None) is not None
            }
            for table_no, cells_of_table in grid.items():
                _table(section + 1, table_no, cells_of_table, id_key, table_no in nested)
    _repeated_tables(units)
    return units


def _repeated_tables(units: list[Evidence]) -> None:
    """Two tables with the same field for the same identifier (변경 전 견적 / 변경 후 견적
    captions outside the tables) make that field ambiguous for the identifier."""
    tables: dict[tuple[str | None, str | None], set[str]] = defaultdict(set)
    data = [
        u for u in units if u.cell_role == "data" and u.header_path and u.row_key and u.record_ref
    ]
    for unit in data:
        key = (label_key(unit.header_path[-1]), identifier_key(unit.row_key))
        tables[key].add(":".join((unit.record_ref or "").split(":")[:2]))
    for unit in data:
        if len(tables[(label_key(unit.header_path[-1]), identifier_key(unit.row_key))]) > 1:
            unit.header_ambiguous = True


def _span(span: Any, name: str) -> int:
    try:
        return max(1, int(span.get(name, "1"))) if span is not None else 1
    except ValueError:
        return 1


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
