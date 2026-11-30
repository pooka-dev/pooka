"""Typed structure inspected in Transitional SpreadsheetML packages."""

import re
from collections import Counter
from collections.abc import Callable
from decimal import Decimal
from functools import partial

from lxml import etree

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_MS = "http://schemas.microsoft.com/office/spreadsheetml/"
_X14 = "{" + _MS + "2009/9/main}"
_X15 = "{" + _MS + "2010/11/main}"
CALC_FEATURES_NS = _MS + "2018/calcfeatures"
_CALC_FEATURES = "{" + CALC_FEATURES_NS + "}"
_XR = "{" + _MS + "2014/revision}"
_XR6 = "{" + _MS + "2016/revision6}"
_UID_LAST_SAVE = "{" + _MS + "2016/revision10}uidLastSave"
_NIL_GUID = "{00000000-0000-0000-0000-000000000000}"
REVISION_TAG = _XR + "revisionPtr"
_DOCUMENT_ID = re.compile(
    r"(?:8_|13_ncr:1_)(\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\})"
)
_SHEET_PART = re.compile(r"xl/worksheets/sheet[0-9]+\.xml")
_DIGITS = re.compile(r"[0-9]{1,20}")
_SIGNED = re.compile(r"-?[0-9]{1,10}")
_BUILD = re.compile(r"[0-9]{1,5}")
_ARGB = re.compile(r"[0-9A-Fa-f]{8}")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?")
_CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
_MAX_DOUBLE = Decimal("1.7976931348623157e308")

_UINT32 = 2**32 - 1
_MAX_ROW = 1048576
_MAX_COLUMN = 16384
_BOOLEAN = frozenset({"0", "1", "true", "false"})
_SLICER_URI = "{EB79DEF2-80B8-43E5-95BD-54CBDDF9020C}"
_SLICER_STYLES = frozenset(
    f"SlicerStyle{family}{index}"
    for family, count in (("Light", 6), ("Other", 2), ("Dark", 6))
    for index in range(1, count + 1)
)

Validator = Callable[[str], str | None]
AttributeRules = dict[str, Validator]
ElementPath = tuple[str, ...]


def _literal(values: frozenset[str], value: str) -> str | None:
    return value if value in values else None


def _pattern(pattern: re.Pattern[str], value: str) -> str | None:
    return value if pattern.fullmatch(value) else None


def _uint(value: str, maximum: int, minimum: int = 0) -> str | None:
    if _DIGITS.fullmatch(value) is None:
        return None
    number = int(value)
    return str(number) if minimum <= number <= maximum else None


def _int32(value: str) -> str | None:
    if _SIGNED.fullmatch(value) is None:
        return None
    number = int(value)
    return str(number) if -(2**31) <= number < 2**31 else None


def exact_decimal(value: str, maximum: Decimal = _MAX_DOUBLE) -> str | None:
    if len(value) > 64 or _DECIMAL.fullmatch(value) is None:
        return None
    number = Decimal(value)
    if abs(number.adjusted()) > 324 or number.copy_abs() > maximum:
        return None
    if number.is_zero():
        return "0"
    integer, dot, fraction = format(number, "f").partition(".")
    fraction = fraction.rstrip("0")
    return integer + dot + fraction if fraction else integer


def _positive_decimal(value: str, maximum: Decimal) -> str | None:
    result = exact_decimal(value, maximum)
    return result if result is not None and Decimal(result) >= 0 else None


def _default_column_width(value: str) -> str | None:
    result = _positive_decimal(value, Decimal(65536))
    return None if result == "65536" else result


def _address(value: str) -> tuple[int, int] | None:
    if match := _CELL.fullmatch(value):
        column = 0
        for letter in match[1]:
            column = column * 26 + ord(letter) - ord("A") + 1
        row = int(match[2])
        if column <= _MAX_COLUMN and row <= _MAX_ROW:
            return column, row
    return None


def _cell_ref(value: str) -> str | None:
    return value if _address(value) is not None else None


def _range_ref(value: str) -> str | None:
    first, separator, last = value.partition(":")
    start = _address(first)
    end = _address(last) if separator else start
    if start is not None and end is not None and start[0] <= end[0] and start[1] <= end[1]:
        return value
    return None


def _qpath(*tags: str) -> ElementPath:
    return tuple(tag if tag.startswith("{") else X + tag for tag in tags)


_BOOL = partial(_literal, _BOOLEAN)
_U32 = partial(_uint, maximum=_UINT32)
_COLUMN = partial(_uint, minimum=1, maximum=_MAX_COLUMN)
_COLOR = {
    "rgb": partial(_pattern, _ARGB),
    "theme": partial(_uint, maximum=11),
    "indexed": partial(_uint, maximum=65),
    "auto": _BOOL,
    "tint": partial(exact_decimal, maximum=Decimal(1)),
}
_WORKBOOK = _qpath("workbook")
_STYLES = _qpath("styleSheet")
_WORKSHEET = _qpath("worksheet")
_ROW = _WORKSHEET + _qpath("sheetData", "row")
_CELL_PATH = (*_ROW, X + "c")
_REVISION = (*_WORKBOOK, REVISION_TAG)
_SLICER = _STYLES + _qpath("extLst", "ext", _X14 + "slicerStyles")
_CALC_FEATURE = _WORKBOOK + _qpath(
    "extLst", "ext", _CALC_FEATURES + "calcFeatures", _CALC_FEATURES + "feature"
)

_ATTRIBUTES: dict[ElementPath, AttributeRules] = {
    _WORKBOOK + _qpath("fileVersion"): {"rupBuild": partial(_pattern, _BUILD)},
    _WORKBOOK + _qpath("workbookPr"): {"defaultThemeVersion": _U32},
    _WORKBOOK + _qpath("bookViews", "workbookView"): {
        "windowWidth": partial(_uint, maximum=2**31 - 1),
        "windowHeight": partial(_uint, maximum=2**31 - 1),
        "tabRatio": partial(_uint, maximum=1000),
        "xWindow": _int32,
        "yWindow": _int32,
    },
    _WORKBOOK + _qpath("calcPr"): {
        "calcId": _U32,
        "calcMode": partial(_literal, frozenset({"manual", "auto", "autoNoTable"})),
        "refMode": partial(_literal, frozenset({"A1", "R1C1"})),
        "fullCalcOnLoad": _BOOL,
    },
    _REVISION: {
        "revIDLastSave": partial(_uint, maximum=2**64 - 1),
        _XR6 + "coauthVersionLast": _U32,
        _XR6 + "coauthVersionMax": _U32,
        _UID_LAST_SAVE: partial(_literal, frozenset({_NIL_GUID})),
    },
    _STYLES + _qpath("numFmts", "numFmt"): {"numFmtId": _U32},
    _STYLES + _qpath("cellXfs", "xf"): {"numFmtId": _U32},
    _STYLES + _qpath("cellStyleXfs", "xf"): {"numFmtId": _U32},
    _STYLES + _qpath("fonts", "font", "color"): _COLOR,
    **{
        _STYLES + _qpath("fills", "fill", "patternFill", name): _COLOR
        for name in ("fgColor", "bgColor")
    },
    _WORKSHEET + _qpath("sheetPr", "tabColor"): _COLOR,
    _WORKSHEET + _qpath("dimension"): {"ref": _range_ref},
    _WORKSHEET + _qpath("cols", "col"): {
        "min": _COLUMN,
        "max": _COLUMN,
        "width": partial(_positive_decimal, maximum=Decimal(255)),
    },
    _WORKSHEET + _qpath("sheetFormatPr"): {
        "baseColWidth": partial(_uint, maximum=255),
        "defaultColWidth": _default_column_width,
        "defaultRowHeight": partial(_positive_decimal, maximum=Decimal("409.5")),
    },
    _WORKSHEET + _qpath("sheetViews", "sheetView", "selection"): {"activeCell": _cell_ref},
    _ROW: {"ht": partial(_positive_decimal, maximum=Decimal("409.5"))},
    _CELL_PATH: {
        "r": _cell_ref,
        "s": partial(_uint, maximum=65490),
        "t": partial(_literal, frozenset({"b", "d", "e", "inlineStr", "n", "s", "str"})),
    },
}
_BUILTIN_NAMES: dict[ElementPath, dict[str, frozenset[str]]] = {
    _STYLES + _qpath("tableStyles"): {"defaultPivotStyle": frozenset({"PivotStyleLight16"})},
    _SLICER: {"defaultSlicerStyle": _SLICER_STYLES},
    _CALC_FEATURE: {
        "name": frozenset(
            {"microsoft.com:RD", "microsoft.com:FV", "microsoft.com:Single", "Microsoft.com:LET_WF"}
        ),
    },
}
_EXTENSIONS = {
    _WORKBOOK: {
        "{140A7094-0E35-4892-8432-C4D2E57EDEB5}": _X15 + "workbookPr",
        "{B58B0392-4F1F-4190-BB64-5DF3571DCE5F}": _CALC_FEATURES + "calcFeatures",
    },
    _STYLES: {
        _SLICER_URI: _X14 + "slicerStyles",
        "{9260A510-F301-46A8-8635-F512D64BE5F5}": _X15 + "timelineStyles",
    },
    _WORKSHEET: {"{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}": _X14 + "dataValidations"},
}
_EXT_PATH = _qpath("extLst", "ext")
_TAGS = (
    {path[-1] for path in (*_ATTRIBUTES, *_BUILTIN_NAMES)}
    | {tag for extensions in _EXTENSIONS.values() for tag in extensions.values()}
    | {X + "ext"}
)
_PART_ROOT = {"xl/workbook.xml": _WORKBOOK[0], "xl/styles.xml": _STYLES[0]}


class FormatReferences:
    def __init__(self, root: etree._Element | None) -> None:
        self.cell_formats = 0
        self.custom_formats: Counter[str] = Counter()
        self._format_codes: dict[str, str] = {}
        self._cell_xfs: tuple[etree._Element, ...] = ()
        self._base_xfs: tuple[etree._Element, ...] = ()
        if root is not None and root.tag == X + "styleSheet":
            cell_formats = root.findall(X + "cellXfs")
            if len(cell_formats) == 1 and all(child.tag == X + "xf" for child in cell_formats[0]):
                self.cell_formats = len(cell_formats[0])
                self._cell_xfs = tuple(cell_formats[0])
            base_formats = root.findall(X + "cellStyleXfs")
            if len(base_formats) == 1 and all(child.tag == X + "xf" for child in base_formats[0]):
                self._base_xfs = tuple(base_formats[0])
            for node in root.iterfind(f"{X}numFmts/{X}numFmt"):
                if (canonical := _U32(node.get("numFmtId", ""))) is not None:
                    self.custom_formats[canonical] += 1
                    self._format_codes[canonical] = node.get("formatCode", "")

    def display_codes(self, style_ids: tuple[str, ...]) -> tuple[str, ...]:
        codes: dict[str, None] = {}
        for style in style_ids:
            index = _uint(style, len(self._cell_xfs) - 1)
            if index is None:
                continue
            xf = self._cell_xfs[int(index)]
            base = _uint(xf.get("xfId", ""), len(self._base_xfs) - 1)
            formats = (xf,) if base is None else (xf, self._base_xfs[int(base)])
            for fmt in formats:
                if (key := _U32(fmt.get("numFmtId", ""))) is not None and key in self._format_codes:
                    codes[self._format_codes[key]] = None
        return tuple(codes)


def catalogue_path(part: str, node: etree._Element) -> ElementPath:
    if node.tag not in _TAGS:
        return ()
    root_tag = X + "worksheet" if _SHEET_PART.fullmatch(part) else _PART_ROOT.get(part)
    if root_tag is None:
        return ()
    ancestors = [item.tag for item in node.iterancestors()]
    path = (*reversed(ancestors), node.tag)
    return path if path[0] == root_tag else ()


def is_worksheet_cell(path: ElementPath) -> bool:
    return path == _CELL_PATH


def cell_column(address: str) -> int | None:
    return parsed[0] if (parsed := _address(address)) is not None else None


def column_style_range(node: etree._Element) -> range | None:
    start = _COLUMN(node.get("min", ""))
    end = _COLUMN(node.get("max", ""))
    if start is None or end is None or int(start) > int(end):
        return None
    return range(int(start), int(end) + 1)


def is_number_format(path: ElementPath) -> bool:
    return path == _STYLES + _qpath("numFmts", "numFmt")


def is_revision_attribute_name(path: ElementPath, key: str) -> bool:
    return path == _REVISION and key == _UID_LAST_SAVE


def is_extension_element(path: ElementPath) -> bool:
    return path == _CALC_FEATURE or (
        len(path) == 4 and path[1:3] == _EXT_PATH and path[-1] in _EXTENSIONS[path[:1]].values()
    )


def extension_shape(path: ElementPath, node: etree._Element) -> bool | None:
    if path[1:] != _EXT_PATH:
        return None
    extensions = _EXTENSIONS[path[:1]]
    child = extensions.get(node.get("uri", "").upper())
    children = [item.tag for item in node]
    if child is None and not any(tag in extensions.values() for tag in children):
        return None
    return child is not None and children == [child]


def revision_identifiers(node: etree._Element) -> tuple[str, ...] | None:
    document_id = node.get("documentId", "")
    match = _DOCUMENT_ID.fullmatch(document_id)
    if (
        match is None
        or len(node)
        or (node.text and node.text.strip())
        or (node.tail and node.tail.strip())
        or "revIDLastSave" not in node.attrib
        or set(node.attrib) - {"documentId", *_ATTRIBUTES[_REVISION]}
    ):
        return None
    identifier = match[1][1:-1]
    first, *_, last = identifier.split("-")
    return (document_id, identifier, identifier.replace("-", ""), first, last)


def typed_attribute(
    path: ElementPath, node: etree._Element, key: str, value: str, refs: FormatReferences
) -> tuple[str, ...] | None:
    """Return the inspection views, an empty tuple for invalid values, or None."""
    if value in _BUILTIN_NAMES.get(path, {}).get(key, ()):
        if path == _SLICER and node.getparent().get("uri", "").upper() != _SLICER_URI:
            return ()
        return (value,)
    validator = _ATTRIBUTES.get(path, {}).get(key)
    if validator is None:
        return None
    canonical = validator(value)
    if canonical is None:
        return ()
    if key == "numFmtId":
        if node.tag == X + "numFmt":
            if refs.custom_formats[canonical] != 1:
                return ()
        elif int(canonical) >= 164 and refs.custom_formats[canonical] != 1:
            return ()
    if path == _CELL_PATH:
        if key == "s" and int(canonical) >= refs.cell_formats:
            return ()
        if key == "r" and (row_ref := node.getparent().get("r")) is not None:
            row = _uint(row_ref, _MAX_ROW, minimum=1)
            address = _address(canonical)
            if address is None or row != str(address[1]):
                return ()
    if node.tag == X + "col":
        left = _COLUMN(node.get("min", ""))
        right = _COLUMN(node.get("max", ""))
        if left is None or right is None or int(left) > int(right):
            return ()
    return (value,) if canonical == value else (value, canonical)
