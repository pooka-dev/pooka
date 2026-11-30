"""Worksheet coordinates, identifier labels, and bounded formula dependency proofs."""

import re
from collections.abc import Iterable
from itertools import product

import lxml.etree as etree

from .excel_catalogue import X, cell_coordinates
from .excel_numbers import FILE_TOKEN, NUMBER_TOKEN, IdentifierLabel, identifier_labels
from .excel_syntax import FormulaText, Reference, formula_text

_INDEX = re.compile(r"[0-9]{1,7}")
_MAX_DEPENDENCIES = 4096
_LABEL_DISTANCE = 8
Position = tuple[int, int]
_A1 = r"\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6}"
_SUM_ARGUMENT = rf"{_A1}(?:\s*:\s*{_A1})?"
_LOCAL_SUM = re.compile(
    rf"SUM\(\s*{_SUM_ARGUMENT}(?:\s*,\s*{_SUM_ARGUMENT})*\s*\)", re.IGNORECASE | re.ASCII
)
SURROGATE_VALUE = "1"


def write_surrogate(cell: etree._Element, token: str) -> None:
    cell.set("t", "n")
    value = cell.find(X + "v")
    value.text = SURROGATE_VALUE
    formula = etree.Element(X + "f")
    formula.text = f'COUNTA("{token}")'
    value.addprevious(formula)


def surrogate_token(formula: etree._Element) -> tuple[str, bool] | None:
    text = formula.text or ""
    if not text.startswith('COUNTA("') or not text.endswith('")'):
        return None
    token = text.removeprefix('COUNTA("').removesuffix('")')
    match = NUMBER_TOKEN.fullmatch(token)
    if match is None:
        return None
    cell = formula.getparent()
    if (
        formula.attrib
        or cell.get("t", "n") != "n"
        or [child.tag for child in cell] not in ([X + "f", X + "v"], [X + "f"])
        or cell.findtext(X + "v") not in (None, "", SURROGATE_VALUE)
    ):
        return None
    return token, match[1] == "N"


def _string_runs(element: etree._Element) -> str:
    return "".join(child.text or "" for child in element.iter(X + "t"))


def _string_value(cell: etree._Element, shared_strings: tuple[str, ...]) -> str:
    kind = cell.get("t")
    value = cell.findtext(X + "v", default="")
    if kind == "str":
        return value
    if kind == "s" and _INDEX.fullmatch(value) and int(value) < len(shared_strings):
        return shared_strings[int(value)]
    if kind == "inlineStr":
        inline = cell.find(X + "is")
        if inline is not None:
            return _string_runs(inline)
    return ""


def shared_text(root: etree._Element | None) -> tuple[str, ...]:
    if root is None:
        return ()
    return tuple(_string_runs(node) for node in root.findall(X + "si"))


def _positions(root: etree._Element) -> Iterable[tuple[Position, etree._Element]]:
    row_number = 0
    for row in root.iterfind(f"{X}sheetData/{X}row"):
        declared = row.get("r", "")
        row_number = int(declared) if _INDEX.fullmatch(declared) else row_number + 1
        column = 0
        for cell in row.findall(X + "c"):
            address = cell.get("r")
            if address is None:
                column += 1
                position = (column, row_number)
            else:
                position = cell_coordinates(address)
                if position is None or position[1] != row_number:
                    continue
                column = position[0]
            if 1 <= column <= 16384 and 1 <= row_number <= 1048576:
                yield position, cell


def _sum_inputs(formula: str, budget: int) -> list[Position]:
    if len(formula) > 2048 or not _LOCAL_SUM.fullmatch(formula):
        return []
    ranges = []
    for argument in formula[4:-1].replace("$", "").upper().split(","):
        first, _, last = argument.partition(":")
        start = cell_coordinates(first.strip())
        end = cell_coordinates((last or first).strip())
        if start is None or end is None:
            return []
        columns = range(start[0], end[0] + 1)
        rows = range(start[1], end[1] + 1)
        size = len(columns) * len(rows)
        if not 0 < size <= budget:
            return []
        budget -= size
        ranges.append((columns, rows))
    return [position for columns, rows in ranges for position in product(columns, rows)]


class Worksheet:
    def __init__(self, root: etree._Element, shared_strings: tuple[str, ...]) -> None:
        self.positions: dict[etree._Element, Position] = {}
        self.surrogates: dict[etree._Element, str] = {}
        self.sum_inputs: set[Position] = set()
        budget = _MAX_DEPENDENCIES
        self.cells: dict[Position, etree._Element | None] = {}
        self.header_rows: dict[IdentifierLabel, dict[int, int]] = {
            label: {} for label in IdentifierLabel
        }
        self.row_labels: dict[IdentifierLabel, set[Position]] = {
            label: set() for label in IdentifierLabel
        }
        anchors = {}
        for position, cell in _positions(root):
            self.positions[cell] = position
            self.cells[position] = cell if position not in self.cells else None
            formula = cell.findtext(X + "f")
            if budget and formula:
                inputs = _sum_inputs(formula, budget)
                self.sum_inputs.update(inputs)
                budget -= len(inputs)
            flags = identifier_labels(_string_value(cell, shared_strings))
            if flags:
                anchors[position] = flags
        merged = {}
        for item in root.iterfind(f"{X}mergeCells/{X}mergeCell"):
            first, separator, last = item.get("ref", "").partition(":")
            start = cell_coordinates(first)
            end = cell_coordinates(last)
            if (
                separator
                and start is not None
                and start in anchors
                and end is not None
                and start[0] <= end[0]
                and start[1] <= end[1]
            ):
                merged[start] = max(merged.get(start, start[0]), end[0])
        ordered = sorted(anchors.items(), key=lambda item: item[0][1])
        for label, assigned in self.header_rows.items():
            next_column: dict[int, int] = {}
            for (column, row), flags in ordered:
                if label not in flags:
                    continue
                self.row_labels[label].add((column, row))
                last = merged.get((column, row), column)
                expanded = _unassigned_column(column, next_column)
                while expanded <= last:
                    assigned[expanded] = row
                    following = _unassigned_column(expanded + 1, next_column)
                    next_column[expanded] = following
                    expanded = following

    def labels(self, cell: etree._Element) -> IdentifierLabel:
        position = self.positions.get(cell)
        if position is None:
            return IdentifierLabel.NONE
        column, row = position
        labels = IdentifierLabel.NONE
        for label, headers in self.header_rows.items():
            header = headers.get(column)
            if (header is not None and header <= row) or any(
                (nearby, row) in self.row_labels[label]
                for nearby in range(column - _LABEL_DISTANCE, column + _LABEL_DISTANCE + 1)
            ):
                labels |= label
        return labels


def _unassigned_column(column: int, successors: dict[int, int]) -> int:
    while column in successors:
        following = successors[column]
        if following in successors:
            successors[column] = successors[following]
        column = following
    return column


def _dependency_keys(
    reference: Reference, current: str, sheet_parts: dict[str, str]
) -> Iterable[tuple[str, Position]] | None:
    part = current if reference.sheet is None else sheet_parts.get(reference.sheet)
    first = cell_coordinates(reference.first)
    last = cell_coordinates(reference.last)
    if part is None or first is None or last is None:
        return None
    columns = range(first[0], last[0] + 1)
    rows = range(first[1], last[1] + 1)
    if not 0 < len(columns) * len(rows) <= _MAX_DEPENDENCIES:
        return None
    return ((part, position) for position in product(columns, rows))


def dependencies_masked(
    origin: str,
    formula: FormulaText,
    *,
    worksheets: dict[str, Worksheet],
    sheet_parts: dict[str, str],
    sheets: set[str],
    defined_names: set[str],
    shared_strings: tuple[str, ...],
) -> bool:
    visited = set()
    active = set()
    steps = 0

    def prove(part: str, parsed: FormulaText, *, direct: bool, depth: int) -> bool:
        nonlocal steps
        if depth > 64 or not parsed.references:
            return False
        for reference in parsed.references:
            keys = _dependency_keys(reference, part, sheet_parts)
            if keys is None:
                return False
            for key in keys:
                steps += 1
                if steps > _MAX_DEPENDENCIES or key in active:
                    return False
                check = (key, direct)
                if check in visited:
                    continue
                sheet = worksheets.get(key[0])
                if sheet is None or (cell := sheet.cells.get(key[1])) is None:
                    return False
                formulas = cell.findall(X + "f")
                if formulas:
                    if len(formulas) != 1 or not formulas[0].text:
                        return False
                    nested = formula_text(formulas[0].text, sheets, defined_names)
                    active.add(key)
                    if nested is None or not prove(
                        key[0], nested, direct=direct and nested.direct_reference, depth=depth + 1
                    ):
                        return False
                    active.remove(key)
                else:
                    string = _string_value(cell, shared_strings)
                    if FILE_TOKEN.search(string) is None:
                        return False
                    # A direct reference can only return the sanitized text unchanged.
                    if not direct and FILE_TOKEN.sub("", string).strip():
                        return False
                visited.add(check)
        return True

    return origin in sheet_parts.values() and prove(
        origin, formula, direct=formula.direct_reference, depth=0
    )
