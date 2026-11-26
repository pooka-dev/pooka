"""Read and patch one explicitly selected existing XLSX cell without rewriting other parts."""

import hashlib
import io
import json
import math
import posixpath
import re
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import lxml.etree as ET

from app.core.exceptions import BadRequestError
from app.schemas.documents import Scalar, Target

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
ADDRESS = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,6})$")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def invalid(reason: str) -> BadRequestError:
    return BadRequestError(message=reason, code="INVALID_DOCUMENT")


@contextmanager
def package(data: bytes) -> Generator[ZipFile]:
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            items = archive.infolist()
            if (
                len(items) > 2000
                or len({i.filename for i in items}) != len(items)
                or sum(i.file_size for i in items) > 48 * 1024**2
                or any(i.file_size > 12 * 1024**2 or i.flag_bits & 1 for i in items)
            ):
                raise invalid("Unsupported archive size or ambiguous package entries.")
            yield archive
    except (
        BadZipFile,
        KeyError,
        ValueError,
        IndexError,
        ET.XMLSyntaxError,
        NotImplementedError,
    ) as exc:
        raise invalid("Invalid document package or unsupported workbook structure.") from exc


def xml(archive: ZipFile, name: str) -> Any:
    parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    root = ET.fromstring(archive.read(name), parser=parser)
    if root.getroottree().docinfo.doctype:
        raise invalid("Document type declarations are unsupported.")
    return root


def coordinate(address: str) -> tuple[int, int]:
    match = ADDRESS.fullmatch(address)
    if not match:
        raise invalid("Expected a single A1 cell reference.")
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - 64
    row = int(match[2])
    if column > 16384 or row > 1048576:
        raise invalid("Cell reference is outside the worksheet.")
    return row, column


def includes(address: str, region: str) -> bool:
    bounds = region.replace("$", "").split(":")
    low, high = coordinate(bounds[0]), coordinate(bounds[-1])
    row, col = coordinate(address)
    return low[0] <= row <= high[0] and low[1] <= col <= high[1]


def _sheet(archive: ZipFile, name: str) -> tuple[str, Any]:
    if any("vbaproject" in n.lower() or "_xmlsignatures/" in n.lower() for n in archive.namelist()):
        raise invalid("Signed or macro-enabled workbooks require manual editing.")
    book = xml(archive, "xl/workbook.xml")
    found = [s for s in book.iter(MAIN + "sheet") if s.get("name") == name]
    if len(found) != 1:
        raise invalid("Worksheet not found or ambiguous.")
    relations = xml(archive, "xl/_rels/workbook.xml.rels")
    paths = [
        r.get("Target", "")
        for r in relations.iter(PKG + "Relationship")
        if r.get("Id") == found[0].get(REL + "id")
        and r.get("TargetMode", "Internal") == "Internal"
        and r.get("Type", "").endswith("/worksheet")
    ]
    if len(paths) != 1:
        raise invalid("Worksheet is unavailable.")
    path = posixpath.normpath(posixpath.join("xl", paths[0])).lstrip("/")
    if not path.startswith("xl/worksheets/"):
        raise invalid("Invalid worksheet location.")
    return path, xml(archive, path)


def _editable(sheet: Any, address: str) -> Any:
    coordinate(address)
    if sheet.find(MAIN + "sheetProtection") is not None:
        raise invalid("Protected worksheets require manual editing.")
    for merge in sheet.iter(MAIN + "mergeCell"):
        region = merge.get("ref", "")
        if includes(address, region) and address != region.split(":")[0]:
            raise invalid("Only a merged cell's anchor is editable.")
    for formula in sheet.iter(MAIN + "f"):
        if formula.get("ref") and includes(address, formula.get("ref")):
            raise invalid("Formula ranges cannot be edited.")
    cells = sheet.findall(f"{MAIN}sheetData/{MAIN}row/{MAIN}c[@r='{address}']")
    if len(cells) != 1:
        raise invalid("Select one existing worksheet cell.")
    cell = cells[0]
    if cell.find(MAIN + "f") is not None or cell.get("cm") or cell.get("vm"):
        raise invalid("Formula and metadata-backed cells cannot be edited.")
    if any(child.tag not in {MAIN + "v", MAIN + "is"} for child in cell):
        raise invalid("Unsupported worksheet cell contents.")
    return cell


def _text(element: Any) -> str:
    return "".join(
        "".join(t.itertext())
        for t in element.findall(MAIN + "t") + element.findall(MAIN + "r/" + MAIN + "t")
    )


def value_of(archive: ZipFile, cell: Any, *, editable: bool = False) -> Scalar:
    kind = cell.get("t", "n")
    value = cell.findtext(MAIN + "v")
    if kind == "inlineStr":
        inline = cell.find(MAIN + "is")
        if editable and inline is not None and any(child.tag != MAIN + "t" for child in inline):
            raise invalid("Rich-text cells require manual editing to preserve inline formatting.")
        return _text(inline) if inline is not None else ""
    if value is None:
        return None
    if kind == "s":
        if not value.isdecimal():
            raise invalid("Invalid shared string reference.")
        shared = xml(archive, "xl/sharedStrings.xml").findall(MAIN + "si")[int(value)]
        if editable and any(child.tag != MAIN + "t" for child in shared):
            raise invalid("Rich-text cells require manual editing to preserve inline formatting.")
        return _text(shared)
    if kind == "str":
        return value
    if kind == "b" and value in {"0", "1"}:
        return value == "1"
    if kind == "n":
        number = float(value)
        if not math.isfinite(number):
            raise invalid("Non-finite cell values are unsupported.")
        return int(value) if re.fullmatch(r"[+-]?\d+", value) else number
    raise invalid("Unsupported cell type.")


def _display(archive: ZipFile, cell: Any, value: Scalar) -> str | None:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    # The IR only claims display strings for formats we can reproduce without Excel's locale.
    formats = {0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00"}
    style = int(cell.get("s", "0"))
    number_format = "General"
    if style or "xl/styles.xml" in archive.namelist():
        styles = xml(archive, "xl/styles.xml")
        xfs = styles.findall(f"{MAIN}cellXfs/{MAIN}xf")
        if style < 0 or style >= len(xfs):
            return None
        fmt_id = int(xfs[style].get("numFmtId", "0"))
        for custom in styles.findall(f"{MAIN}numFmts/{MAIN}numFmt"):
            if int(custom.get("numFmtId", "-1")) == fmt_id:
                formats[fmt_id] = custom.get("formatCode", "")
        number_format = formats.get(fmt_id, "")
    if number_format == "General":
        return str(value)
    if re.fullmatch(r"0{2,20}", number_format) and isinstance(value, int) and value >= 0:
        return str(value).zfill(len(number_format))
    if number_format in {"0", "0.00", "#,##0", "#,##0.00"}:
        from decimal import ROUND_HALF_UP, Decimal

        places = 2 if "." in number_format else 0
        grouping = "," if "," in number_format else ""
        decimal = Decimal(str(value))
        if len(decimal.as_tuple().digits) + abs(decimal.adjusted()) + places > 25:
            return None
        rounded = decimal.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        return format(rounded, f"{grouping}.{places}f")
    return None


# Only known, non-identifying column labels can enter the model's target descriptions.
FIELD_LABELS = {
    "견적액",
    "금액",
    "단가",
    "수량",
    "상태",
    "담당자",
    "거래처",
    "거래처명",
    "연락처",
    "품명",
    "납기일",
    "주소",
    "계좌번호",
    "성명",
    "이름",
    "사업자번호",
    "공급가액",
    "부가세",
}


def _top_rows(archive: ZipFile, root: Any) -> dict[int, dict[str, str]]:
    """Text of the string cells in rows 1-3 by column letters: the candidate header rows."""
    rows: dict[int, dict[str, str]] = {1: {}, 2: {}, 3: {}}
    for node in root.iterfind(f"{MAIN}sheetData/{MAIN}row/{MAIN}c"):
        match = ADDRESS.fullmatch(node.get("r", ""))
        if not match or int(match[2]) not in rows or node.find(MAIN + "f") is not None:
            continue
        if node.get("t") not in {"s", "inlineStr", "str"}:
            continue
        try:
            text = value_of(archive, node)
        except BadRequestError:
            continue
        if isinstance(text, str) and text.strip():
            rows[int(match[2])][match[1]] = text.strip()
    return rows


def _column_header(top: dict[int, dict[str, str]], column: str, row: int) -> str | None:
    """The target column's header as written, for local grounding only (never sent to a model).

    The header row is the nearest of rows 1-3 above the target that holds a known label; without
    one, the nearest string cell above the target in those rows.
    """
    above = [r for r in (3, 2, 1) if r < row]
    known = [r for r in above if any(text in FIELD_LABELS for text in top[r].values())]
    if known:
        return top[known[0]].get(column)
    return next((top[r][column] for r in above if column in top[r]), None)


def inspect_targets(data: bytes, addresses: list[tuple[str, str]]) -> list[Target]:
    if len(set(addresses)) != len(addresses):
        raise invalid("Select each worksheet cell only once.")
    result = []
    sheets: dict[str, Any] = {}
    tops: dict[str, dict[int, dict[str, str]]] = {}
    with package(data) as archive:
        for sheet, address in addresses:
            if sheet not in sheets:
                _, sheets[sheet] = _sheet(archive, sheet)
                tops[sheet] = _top_rows(archive, sheets[sheet])
            root = sheets[sheet]
            cell = _editable(root, address)
            value = value_of(archive, cell, editable=True)
            row, _ = coordinate(address)
            column = address.rstrip("0123456789")
            hint = None
            for header_row in range(1, min(4, row)):
                node = root.find(f"{MAIN}sheetData/{MAIN}row/{MAIN}c[@r='{column}{header_row}']")
                if (
                    node is not None
                    and node.find(MAIN + "f") is None
                    and node.get("t") in {"s", "inlineStr", "str"}
                ):
                    header = value_of(archive, node)
                    if isinstance(header, str) and header.strip() in FIELD_LABELS:
                        hint = header.strip()
            result.append(
                Target(
                    target_ref=uuid4().hex,
                    sheet=sheet,
                    cell=address,
                    expected_value=value,
                    formatted_value=_display(archive, cell, value),
                    field_hint=hint,
                    column_header=_column_header(tops[sheet], column, row),
                )
            )
    return result


def inspect_target(data: bytes, sheet: str, address: str) -> Target:
    return inspect_targets(data, [(sheet, address)])[0]


def cell_labels(data: bytes, addresses: list[tuple[str, str]]) -> dict[tuple[str, str], str | None]:
    """Read row labels such as a vendor name.

    Missing, formula, empty, boolean, error and date cells are None: none of them is a label.
    """
    labels: dict[tuple[str, str], str | None] = {}
    sheets: dict[str, Any] = {}
    with package(data) as archive:
        for sheet, address in addresses:
            coordinate(address)
            if sheet not in sheets:
                _, sheets[sheet] = _sheet(archive, sheet)
            found = sheets[sheet].findall(f"{MAIN}sheetData/{MAIN}row/{MAIN}c[@r='{address}']")
            value: Scalar = None
            if len(found) == 1 and found[0].find(MAIN + "f") is None:
                try:
                    value = value_of(archive, found[0])
                except BadRequestError:  # `t="e"`, `t="d"` or another unsupported cell type
                    value = None
            labels[(sheet, address)] = (
                None if value is None or isinstance(value, bool) else str(value).strip() or None
            )
    return labels


def inspect_headers(
    data: bytes, selections: list[Target]
) -> dict[tuple[str, str], dict[int, tuple[str, str]]]:
    """Compare visible header labels in order. Only a digest is persisted as the schema."""
    wanted: dict[str, set[str]] = {}
    for target in selections:
        wanted.setdefault(target.sheet, set()).add(target.cell.rstrip("0123456789"))
    result: dict[tuple[str, str], dict[int, tuple[str, str]]] = {}
    with package(data) as archive:
        shared = None
        for sheet, columns in wanted.items():
            _, root = _sheet(archive, sheet)
            for row in range(1, 4):
                labels = []
                selected = {}
                for cell in root.findall(f"{MAIN}sheetData/{MAIN}row[@r='{row}']/{MAIN}c"):
                    kind = cell.get("t")
                    if kind not in {"inlineStr", "s", "str"} or cell.find(MAIN + "f") is not None:
                        continue
                    if kind == "s":
                        if shared is None:
                            shared = xml(archive, "xl/sharedStrings.xml").findall(MAIN + "si")
                        index = cell.findtext(MAIN + "v") or ""
                        if not index.isdecimal():
                            raise invalid("Invalid header string reference.")
                        label = _text(shared[int(index)])
                    else:
                        label = value_of(archive, cell)
                    if not isinstance(label, str) or not label.strip():
                        continue
                    address = cell.get("r", "")
                    labels.append((address, label))
                    column = address.rstrip("0123456789")
                    if column in columns and len(label) <= 256:
                        selected[column] = label
                signature = digest(json.dumps([sheet, row, labels], ensure_ascii=False).encode())
                for column, label in selected.items():
                    result.setdefault((sheet, column), {})[row] = (label, signature)
    return result


def same_value(left: Scalar, right: Scalar) -> bool:
    if type(left) in {float, int} and type(right) in {float, int}:
        return left == right
    return type(left) is type(right) and left == right


def _set_value(cell: Any, value: Scalar) -> None:
    # Removing just the allowed value leaves style, neighboring formulas, merges and extensions intact.
    for child in list(cell):
        cell.remove(child)
    cell.attrib.pop("t", None)
    if isinstance(value, str):
        cell.set("t", "inlineStr")
        inline = ET.SubElement(cell, MAIN + "is")
        literal = ET.SubElement(inline, MAIN + "t")
        literal.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        literal.text = value
    elif isinstance(value, bool):
        cell.set("t", "b")
        ET.SubElement(cell, MAIN + "v").text = "1" if value else "0"
    elif value is not None:
        from decimal import Decimal

        digits = Decimal(str(value)).as_tuple().digits
        if len("".join(map(str, digits)).rstrip("0")) > 15:
            raise invalid("The new number exceeds Excel's 15 significant digits.")
        ET.SubElement(cell, MAIN + "v").text = str(value)


def _verify_copy(
    original: bytes, result: bytes, edited_parts: dict[str, list[tuple[Target, Scalar]]]
) -> None:
    with package(original) as before, package(result) as after:
        if before.namelist() != after.namelist():
            raise invalid("The workbook package structure changed.")
        for name in before.namelist():
            if name not in edited_parts:
                if before.read(name) != after.read(name):
                    raise invalid("An unselected workbook part changed.")
                continue
            old, new = xml(before, name), xml(after, name)
            for target, value in edited_parts[name]:
                a = _editable(old, target.cell)
                b = _editable(new, target.cell)
                if not same_value(value_of(after, b), value):
                    raise invalid("The workbook did not preserve the requested value.")
                # Remove only the allowed value representation before comparing both full sheets.
                for cell in (a, b):
                    cell.attrib.pop("t", None)
                    for child in list(cell):
                        cell.remove(child)
            if ET.tostring(old, method="c14n") != ET.tostring(new, method="c14n"):
                raise invalid("Workbook content outside the selected values changed.")


def patch_many(data: bytes, updates: list[tuple[Target, Scalar]]) -> bytes:
    with package(data) as archive:
        sheets: dict[str, str] = {}
        parts: dict[str, Any] = {}
        edited_parts: dict[str, list[tuple[Target, Scalar]]] = {}
        seen: set[tuple[str, str]] = set()
        for target, value in updates:
            address = (target.sheet, target.cell)
            if address in seen:
                raise invalid("Duplicate requested target.")
            seen.add(address)
            if target.sheet not in sheets:
                path, root = _sheet(archive, target.sheet)
                sheets[target.sheet] = path
                parts[path] = root
            path = sheets[target.sheet]
            cell = _editable(parts[path], target.cell)
            if not same_value(value_of(archive, cell, editable=True), target.expected_value):
                raise invalid("The previous cell value or type has changed.")
            edited_parts.setdefault(path, []).append((target, value))
            _set_value(cell, value)

        output = io.BytesIO()
        with ZipFile(output, "w") as dest:
            dest.comment = archive.comment
            for item in archive.infolist():
                content = (
                    ET.tostring(parts[item.filename], encoding="utf-8", xml_declaration=True)
                    if item.filename in parts
                    else archive.read(item)
                )
                dest.writestr(item, content)
    result = output.getvalue()
    _verify_copy(data, result, edited_parts)
    return result


def patch(data: bytes, target: Target, value: Scalar) -> bytes:
    return patch_many(data, [(target, value)])
