"""Typed structure inspected in Transitional SpreadsheetML packages."""

import base64
import binascii
import re
from collections import Counter
from collections.abc import Callable
from decimal import Decimal
from functools import partial

import lxml.etree as etree

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_MS = "http://schemas.microsoft.com/office/spreadsheetml/"
_X14 = "{" + _MS + "2009/9/main}"
_X15 = "{" + _MS + "2010/11/main}"
_XM = "{http://schemas.microsoft.com/office/excel/2006/main}"
CALC_FEATURES_NS = _MS + "2018/calcfeatures"
_CALC_FEATURES = "{" + CALC_FEATURES_NS + "}"
_XR = "{" + _MS + "2014/revision}"
_UID = _XR + "uid"
_XR2_UID = "{" + _MS + "2015/revision2}uid"
_XR3_UID = "{" + _MS + "2016/revision3}uid"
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
_GUID = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")
_XML_STRING_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?")
_CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
_MAX_DOUBLE = Decimal("1.7976931348623157e308")

_UINT32 = 2**32 - 1
_MAX_ROW = 1048576
_MAX_COLUMN = 16384
_BOOLEAN = frozenset({"0", "1", "true", "false"})
_HASH_BYTES = {"SHA-1": 20, "SHA-256": 32, "SHA-384": 48, "SHA-512": 64}
_BORDER_STYLE = frozenset(
    {
        "none",
        "thin",
        "medium",
        "dashed",
        "dotted",
        "thick",
        "double",
        "hair",
        "mediumDashed",
        "dashDot",
        "mediumDashDot",
        "dashDotDot",
        "mediumDashDotDot",
        "slantDashDot",
    }
)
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


def _rotation(value: str) -> str | None:
    return "255" if value == "255" else _uint(value, 180)


def _page_scale(value: str) -> str | None:
    scale = _uint(value, 400)
    return scale if scale == "0" or (scale is not None and int(scale) >= 10) else None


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
    return value if _range_corners(value) is not None else None


def _range_corners(value: str) -> tuple[tuple[int, int], tuple[int, int]] | None:
    first, separator, last = value.partition(":")
    start = _address(first)
    end = _address(last) if separator else start
    if start is not None and end is not None and start[0] <= end[0] and start[1] <= end[1]:
        return start, end
    return None


def _ranges(value: str) -> str | None:
    if 0 < len(value) <= 65536 and all(_range_ref(item) is not None for item in value.split(" ")):
        return value
    return None


def _spans(value: str) -> str | None:
    if len(value) > 512:
        return None
    for item in value.split(" "):
        first, separator, last = item.partition(":")
        low, high = _COLUMN(first), _COLUMN(last)
        if not separator or low is None or high is None or int(low) > int(high):
            return None
    return value


def _base64_bytes(value: str) -> bytes | None:
    if not value or len(value) > 172:
        return None
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return None
    return decoded if base64.b64encode(decoded).decode() == value else None


def _hash_value(value: str) -> str | None:
    return (
        value
        if (decoded := _base64_bytes(value)) and len(decoded) in _HASH_BYTES.values()
        else None
    )


def _salt_value(value: str) -> str | None:
    return value if (decoded := _base64_bytes(value)) and 8 <= len(decoded) <= 64 else None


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
_DEFINED_NAME = _WORKBOOK + _qpath("definedNames", "definedName")
_WORKBOOK_SHEET = _WORKBOOK + _qpath("sheets", "sheet")
_STYLES = _qpath("styleSheet")
_CELL_FORMAT = _STYLES + _qpath("cellXfs", "xf")
_BASE_FORMAT = _STYLES + _qpath("cellStyleXfs", "xf")
_STYLE_FORMAT = _STYLES + _qpath("cellStyles", "cellStyle")
_BUILTIN_CELL_STYLES = {
    "0": {"Normal", "표준", "常规", "一般", "標準"},
    "3": {"Comma"},
    "4": {"Currency"},
    "5": {"Percent"},
    "6": {"Comma [0]"},
    "7": {"Currency [0]"},
    "8": {"Hyperlink"},
    "9": {"Followed Hyperlink"},
    "10": {"Note"},
    "11": {"Warning Text"},
    "12": {"Emphasis 1"},
    "13": {"Emphasis 2"},
    "14": {"Emphasis 3"},
    "15": {"Title"},
    **{str(15 + level): {f"Heading {level}", f"Headline {level}"} for level in range(1, 5)},
    "20": {"Input"},
    "21": {"Output"},
    "22": {"Calculation"},
    "23": {"Check Cell"},
    "24": {"Linked Cell"},
    "25": {"Total"},
    "26": {"Good"},
    "27": {"Bad"},
    "28": {"Neutral"},
    **{str(25 + 4 * accent): {f"Accent{accent}"} for accent in range(1, 7)},
    **{
        str(25 + 4 * accent + level): {
            f"{20 * level}% - Accent{accent}",
            f"{20 * level} % - Accent{accent}",
        }
        for accent in range(1, 7)
        for level in range(1, 4)
    },
    "53": {"Explanatory Text"},
}
_WORKSHEET = _qpath("worksheet")
_SHEET_VIEW = _WORKSHEET + _qpath("sheetViews", "sheetView")
_ROW = _WORKSHEET + _qpath("sheetData", "row")
_CELL_PATH = (*_ROW, X + "c")
_CELL_FORMULA = (*_CELL_PATH, X + "f")
_MERGES = _WORKSHEET + _qpath("mergeCells")
_CONDITIONAL = _WORKSHEET + _qpath("conditionalFormatting")
_CONDITIONAL_RULE = (*_CONDITIONAL, X + "cfRule")
_CONDITIONAL_FORMULA = (*_CONDITIONAL_RULE, X + "formula")
_CONDITIONAL_OPERATORS = frozenset(
    {
        "between",
        "notBetween",
        "equal",
        "notEqual",
        "greaterThan",
        "lessThan",
        "greaterThanOrEqual",
        "lessThanOrEqual",
        "containsText",
        "notContains",
        "beginsWith",
        "endsWith",
    }
)
_CONDITIONAL_TYPES = frozenset(
    {
        "cellIs",
        "expression",
        "colorScale",
        "dataBar",
        "iconSet",
        "top10",
        "uniqueValues",
        "duplicateValues",
        "containsText",
        "notContainsText",
        "beginsWith",
        "endsWith",
        "containsBlanks",
        "notContainsBlanks",
        "containsErrors",
        "notContainsErrors",
        "timePeriod",
        "aboveAverage",
    }
)
_REVISION = (*_WORKBOOK, REVISION_TAG)
_SLICER = _STYLES + _qpath("extLst", "ext", _X14 + "slicerStyles")
_CALC_FEATURE = _WORKBOOK + _qpath(
    "extLst", "ext", _CALC_FEATURES + "calcFeatures", _CALC_FEATURES + "feature"
)
_X15_WORKBOOK_PR = _WORKBOOK + _qpath("extLst", "ext", _X15 + "workbookPr")
_WORKBOOK_PROTECTION = _WORKBOOK + _qpath("workbookProtection")
_SHEET_PROTECTION = _WORKSHEET + _qpath("sheetProtection")
_X14_VALIDATION = _WORKSHEET + _qpath(
    "extLst", "ext", _X14 + "dataValidations", _X14 + "dataValidation"
)
_STRUCTURAL_UIDS = {
    _WORKSHEET: _UID,
    _WORKBOOK_SHEET: _UID,
    _WORKSHEET + _qpath("dataValidations", "dataValidation"): _UID,
    _X14_VALIDATION: _UID,
    _STYLE_FORMAT: _UID,
    _WORKBOOK + _qpath("bookViews", "workbookView"): _XR2_UID,
    _DEFINED_NAME: _XR3_UID,
}
_STYLE_INDEX = partial(_uint, maximum=65490)
_OUTLINE = partial(_uint, maximum=7)
_ZOOM = partial(_uint, minimum=10, maximum=400)
_PANE = partial(_literal, frozenset({"bottomLeft", "bottomRight", "topLeft", "topRight"}))
_NONNEGATIVE_DOUBLE = partial(_positive_decimal, maximum=_MAX_DOUBLE)
_STYLE_COUNTS = {
    _STYLES + _qpath(group): X + child
    for group, child in {
        "fonts": "font",
        "cellXfs": "xf",
        "cellStyleXfs": "xf",
        "fills": "fill",
        "borders": "border",
        "dxfs": "dxf",
        "cellStyles": "cellStyle",
    }.items()
}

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
    _WORKBOOK_SHEET: {"sheetId": partial(_uint, minimum=1, maximum=_UINT32)},
    _X15_WORKBOOK_PR: {"chartTrackingRefBase": _BOOL},
    _WORKBOOK_PROTECTION: {
        "workbookHashValue": _hash_value,
        "workbookSaltValue": _salt_value,
        "workbookSpinCount": partial(_uint, maximum=10_000_000),
    },
    _REVISION: {
        "revIDLastSave": partial(_uint, maximum=2**64 - 1),
        _XR6 + "coauthVersionLast": _U32,
        _XR6 + "coauthVersionMax": _U32,
        _UID_LAST_SAVE: partial(_literal, frozenset({_NIL_GUID})),
    },
    _STYLES + _qpath("numFmts", "numFmt"): {"numFmtId": _U32},
    _CELL_FORMAT: dict.fromkeys(("numFmtId", "fillId", "fontId", "borderId", "xfId"), _U32),
    _BASE_FORMAT: dict.fromkeys(("numFmtId", "fillId", "fontId", "borderId"), _U32),
    _STYLE_FORMAT: {"xfId": _U32, "builtinId": _U32},
    **{
        (*base, X + "alignment"): {
            "textRotation": _rotation,
            "horizontal": partial(
                _literal,
                frozenset(
                    {
                        "general",
                        "left",
                        "center",
                        "right",
                        "fill",
                        "justify",
                        "centerContinuous",
                        "distributed",
                    }
                ),
            ),
            "vertical": partial(
                _literal,
                frozenset(
                    {
                        "top",
                        "center",
                        "bottom",
                        "justify",
                        "distributed",
                    }
                ),
            ),
            "indent": _U32,
            "relativeIndent": _int32,
            "readingOrder": partial(_uint, maximum=2),
            **dict.fromkeys(("wrapText", "justifyLastLine", "shrinkToFit"), _BOOL),
        }
        for base in (_CELL_FORMAT, _BASE_FORMAT, _STYLES + _qpath("dxfs", "dxf"))
    },
    **{path: {"count": _U32} for path in _STYLE_COUNTS},
    _STYLES + _qpath("fonts", "font", "color"): _COLOR,
    _STYLES + _qpath("dxfs", "dxf", "font", "color"): _COLOR,
    _STYLES + _qpath("colors", "mruColors", "color"): _COLOR,
    _STYLES + _qpath("colors", "indexedColors", "rgbColor"): {"rgb": partial(_pattern, _ARGB)},
    **{
        _STYLES + _qpath("borders", "border", edge): {"style": partial(_literal, _BORDER_STYLE)}
        for edge in ("left", "right", "top", "bottom")
    },
    **{
        _STYLES + _qpath("borders", "border", edge, "color"): _COLOR
        for edge in ("left", "right", "top", "bottom", "diagonal", "vertical", "horizontal")
    },
    **{
        base + _qpath("fill", "patternFill", name): _COLOR
        for base in (_STYLES + _qpath("fills"), _STYLES + _qpath("dxfs", "dxf"))
        for name in ("fgColor", "bgColor")
    },
    _WORKSHEET + _qpath("sheetPr", "tabColor"): _COLOR,
    _WORKSHEET + _qpath("dimension"): {"ref": _range_ref},
    _WORKSHEET + _qpath("cols", "col"): {
        "min": _COLUMN,
        "max": _COLUMN,
        "width": partial(_positive_decimal, maximum=Decimal(255)),
        "customWidth": _BOOL,
        "hidden": _BOOL,
        "bestFit": _BOOL,
        "phonetic": _BOOL,
        "outlineLevel": _OUTLINE,
        "collapsed": _BOOL,
        "style": _STYLE_INDEX,
    },
    _WORKSHEET + _qpath("sheetFormatPr"): {
        "baseColWidth": partial(_uint, maximum=255),
        "defaultColWidth": _default_column_width,
        "defaultRowHeight": partial(_positive_decimal, maximum=Decimal("409.5")),
        "customHeight": _BOOL,
        "zeroHeight": _BOOL,
        "thickTop": _BOOL,
        "thickBottom": _BOOL,
        "outlineLevelRow": _OUTLINE,
        "outlineLevelCol": _OUTLINE,
    },
    _SHEET_VIEW: {
        **dict.fromkeys(
            (
                "windowProtection",
                "showFormulas",
                "showGridLines",
                "showRowColHeaders",
                "showZeros",
                "rightToLeft",
                "tabSelected",
                "showRuler",
                "showOutlineSymbols",
                "defaultGridColor",
                "showWhiteSpace",
            ),
            _BOOL,
        ),
        **dict.fromkeys(
            ("zoomScale", "zoomScaleNormal", "zoomScaleSheetLayoutView", "zoomScalePageLayoutView"),
            _ZOOM,
        ),
        "workbookViewId": _U32,
        "view": partial(_literal, frozenset({"normal", "pageBreakPreview", "pageLayout"})),
        "topLeftCell": _cell_ref,
        "colorId": partial(_uint, maximum=64),
    },
    (*_SHEET_VIEW, X + "selection"): {
        "activeCell": _cell_ref,
        "sqref": _ranges,
        "pane": _PANE,
        "activeCellId": _U32,
    },
    _MERGES: {"count": _U32},
    (*_MERGES, X + "mergeCell"): {"ref": _range_ref},
    _WORKSHEET + _qpath("pageMargins"): dict.fromkeys(
        ("left", "right", "top", "bottom", "header", "footer"), _NONNEGATIVE_DOUBLE
    ),
    _WORKSHEET + _qpath("pageSetup"): {
        **dict.fromkeys(
            (
                "paperSize",
                "firstPageNumber",
                "fitToWidth",
                "fitToHeight",
                "horizontalDpi",
                "verticalDpi",
                "copies",
            ),
            _U32,
        ),
        **dict.fromkeys(
            ("useFirstPageNumber", "blackAndWhite", "draft", "usePrinterDefaults"), _BOOL
        ),
        "scale": _page_scale,
        "orientation": partial(_literal, frozenset({"default", "portrait", "landscape"})),
    },
    _ROW: {
        "ht": partial(_positive_decimal, maximum=Decimal("409.5")),
        "r": partial(_uint, minimum=1, maximum=_MAX_ROW),
        "s": _STYLE_INDEX,
        "spans": _spans,
        "outlineLevel": _OUTLINE,
        **dict.fromkeys(
            (
                "customFormat",
                "hidden",
                "customHeight",
                "collapsed",
                "thickTop",
                "thickBot",
                "ph",
            ),
            _BOOL,
        ),
    },
    _SHEET_PROTECTION: {
        "hashValue": _hash_value,
        "saltValue": _salt_value,
        "spinCount": partial(_uint, maximum=10_000_000),
    },
    _CELL_PATH: {
        "r": _cell_ref,
        "s": _STYLE_INDEX,
        "t": partial(_literal, frozenset({"b", "d", "e", "inlineStr", "n", "s", "str"})),
    },
    _CELL_FORMULA: {
        "ref": _range_ref,
        "t": partial(_literal, frozenset({"normal", "array", "shared", "dataTable"})),
        "si": _U32,
        "aca": _BOOL,
        "ca": _BOOL,
        "bx": _BOOL,
    },
    _CONDITIONAL: {"sqref": _ranges, "pivot": _BOOL},
    _CONDITIONAL_RULE: {
        "type": partial(_literal, _CONDITIONAL_TYPES),
        "operator": partial(_literal, _CONDITIONAL_OPERATORS),
        "priority": partial(_uint, minimum=1, maximum=2**31 - 1),
        "dxfId": _U32,
        "rank": partial(_uint, minimum=1, maximum=_UINT32),
        "stopIfTrue": _BOOL,
        "percent": _BOOL,
        "bottom": _BOOL,
    },
}
_BUILTIN_NAMES: dict[ElementPath, dict[str, frozenset[str]]] = {
    _STYLES + _qpath("tableStyles"): {"defaultPivotStyle": frozenset({"PivotStyleLight16"})},
    _SLICER: {"defaultSlicerStyle": _SLICER_STYLES},
    _CALC_FEATURE: {
        "name": frozenset(
            {
                "microsoft.com:RD",
                "microsoft.com:FV",
                "microsoft.com:Single",
                "Microsoft.com:LET_WF",
                "microsoft.com:LET_WF",
                "microsoft.com:CNMTM",
                "microsoft.com:LAMBDA_WF",
                "microsoft.com:ARRAYTEXT_WF",
            }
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
    | {path[-1] for path in _STRUCTURAL_UIDS}
    | {tag for extensions in _EXTENSIONS.values() for tag in extensions.values()}
    | {X + "ext", X + "name", X + "definedName", X + "formula"}
)
_PART_ROOT = {"xl/workbook.xml": _WORKBOOK[0], "xl/styles.xml": _STYLES[0]}


class FormatReferences:
    def __init__(self, root: etree._Element | None) -> None:
        self.cell_formats = 0
        self.differential_formats = 0
        self.fills = 0
        self.fonts = 0
        self.borders = 0
        self.custom_formats: Counter[str] = Counter()
        self._format_codes: dict[str, str] = {}
        self._cell_xfs: tuple[etree._Element, ...] = ()
        self._base_xfs: tuple[etree._Element, ...] = ()
        if root is not None and root.tag == X + "styleSheet":
            self.fills = len(root.findall(f"{X}fills/{X}fill"))
            self.fonts = len(root.findall(f"{X}fonts/{X}font"))
            self.borders = len(root.findall(f"{X}borders/{X}border"))
            dxfs = root.findall(X + "dxfs")
            if len(dxfs) == 1 and all(child.tag == X + "dxf" for child in dxfs[0]):
                self.differential_formats = len(dxfs[0])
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

    def valid_style_reference(self, key: str, value: str) -> bool:
        limit = {
            "fillId": self.fills,
            "fontId": self.fonts,
            "borderId": self.borders,
            "xfId": len(self._base_xfs),
        }.get(key)
        return limit is None or int(value) < limit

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


def is_worksheet_formula(path: ElementPath) -> bool:
    return path == _CELL_FORMULA


def is_conditional_formula(path: ElementPath) -> bool:
    return path == _CONDITIONAL_FORMULA


def invalid_conditional_rule(path: ElementPath, node: etree._Element) -> bool:
    if path != _CONDITIONAL_RULE:
        return False
    kind = node.get("type")
    operator = node.get("operator")
    formulas = node.findall(X + "formula")
    if kind not in {"expression", "cellIs", "top10"}:
        return bool(formulas)
    if "priority" not in node.attrib or _ranges(node.getparent().get("sqref", "")) is None:
        return True
    if kind == "top10":
        return operator is not None or "rank" not in node.attrib or bool(len(node))
    if kind == "expression":
        if operator is not None:
            return True
        expected = 1
    else:
        if operator not in _CONDITIONAL_OPERATORS - {
            "containsText",
            "notContains",
            "beginsWith",
            "endsWith",
        }:
            return True
        expected = 2 if operator in {"between", "notBetween"} else 1
    return len(node) != expected or len(formulas) != expected


def is_workbook_sheet(path: ElementPath) -> bool:
    return path == _WORKBOOK_SHEET


def is_defined_name(path: ElementPath) -> bool:
    return path == _DEFINED_NAME


def cell_column(address: str) -> int | None:
    return parsed[0] if (parsed := _address(address)) is not None else None


def cell_coordinates(address: str) -> tuple[int, int] | None:
    return _address(address)


def column_style_range(node: etree._Element) -> range | None:
    start = _COLUMN(node.get("min", ""))
    end = _COLUMN(node.get("max", ""))
    if start is None or end is None or int(start) > int(end):
        return None
    return range(int(start), int(end) + 1)


def is_number_format(path: ElementPath) -> bool:
    return path == _STYLES + _qpath("numFmts", "numFmt")


def is_style_font_name(path: ElementPath) -> bool:
    return path == _STYLES + _qpath("fonts", "font", "name")


def is_revision_attribute_name(path: ElementPath, key: str) -> bool:
    return path == _REVISION and key == _UID_LAST_SAVE


def is_extension_element(path: ElementPath) -> bool:
    return path == _CALC_FEATURE or (
        len(path) == 4 and path[1:3] == _EXT_PATH and path[-1] in _EXTENSIONS[path[:1]].values()
    )


def is_protection_binary(path: ElementPath, key: str) -> bool:
    return path in {_WORKBOOK_PROTECTION, _SHEET_PROTECTION} and key in {
        "workbookHashValue",
        "workbookSaltValue",
        "hashValue",
        "saltValue",
    }


def is_structural_uid(path: ElementPath, key: str) -> bool:
    return _STRUCTURAL_UIDS.get(path) == key


def is_cell_style_name(path: ElementPath, key: str) -> bool:
    return path == _STYLE_FORMAT and key == "name"


def decoded_style_name(value: str) -> str:
    if "_x" not in value:
        return value
    decoded = _XML_STRING_ESCAPE.sub(lambda match: chr(int(match[1], 16)), value)
    return decoded.encode("utf-16-le", errors="surrogatepass").decode("utf-16-le")


def is_excel_aux_element(node: etree._Element) -> bool:
    path = (*reversed([parent.tag for parent in node.iterancestors()]), node.tag)
    return path == (*_X14_VALIDATION, _XM + "sqref") or path in {
        (*_X14_VALIDATION, _X14 + "formula1", _XM + "f"),
        (*_X14_VALIDATION, _X14 + "formula2", _XM + "f"),
    }


def protection_text_views(value: str) -> list[str]:
    decoded = _base64_bytes(value)
    if decoded is None:
        return []
    views = [item.decode() for item in re.findall(rb"[\x20-\x7e]{8,}", decoded)]
    for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
        try:
            payload = decoded.decode(encoding)
        except UnicodeError:
            continue
        if payload.isprintable() and (
            encoding == "utf-8" or b"\0" in decoded or re.search(r"[가-힣]{2,}", payload)
        ):
            views.append(payload)
    return list(dict.fromkeys(views))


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


def _formula_range_contains_owner(kind: str, value: str, node: etree._Element) -> bool:
    owner = node.getparent().get("r", "")
    if kind in {"array", "dataTable"}:
        return value.partition(":")[0] == owner
    if kind != "shared" or _U32(node.get("si", "")) is None:
        return False
    position = _address(owner)
    corners = _range_corners(value)
    if position is None or corners is None:
        return False
    start, end = corners
    return start[0] <= position[0] <= end[0] and start[1] <= position[1] <= end[1]


def typed_attribute(
    path: ElementPath, node: etree._Element, key: str, value: str, refs: FormatReferences
) -> tuple[str, ...] | None:
    """Return the inspection views, an empty tuple for invalid values, or None."""
    if is_structural_uid(path, key):
        return (value,) if _GUID.fullmatch(value) else ()
    if is_cell_style_name(path, key):
        builtin_id = _U32(node.get("builtinId", ""))
        return (value,) if value in _BUILTIN_CELL_STYLES.get(builtin_id or "", ()) else None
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
    if is_protection_binary(path, key) and key.lower().endswith("hashvalue"):
        algorithm = node.get(
            "workbookAlgorithmName" if path == _WORKBOOK_PROTECTION else "algorithmName"
        )
        if (
            algorithm not in _HASH_BYTES
            or len(_base64_bytes(value) or ()) != _HASH_BYTES[algorithm]
        ):
            return ()
    if path in {_CELL_FORMAT, _BASE_FORMAT, _STYLE_FORMAT} and not refs.valid_style_reference(
        key, canonical
    ):
        return ()
    if path == _CONDITIONAL_RULE and key == "dxfId" and int(canonical) >= refs.differential_formats:
        return ()
    if path == _MERGES and int(canonical) != len(node.findall(X + "mergeCell")):
        return ()
    if path == _CELL_FORMULA:
        kind = node.get("t", "normal")
        if key == "si" and kind != "shared":
            return ()
        if key == "ref" and not _formula_range_contains_owner(kind, canonical, node):
            return ()
    if (
        key == "count"
        and (child_tag := _STYLE_COUNTS.get(path))
        and (int(canonical) != len(node) or any(child.tag != child_tag for child in node))
    ):
        return ()
    if (node.tag, key) in {(X + "row", "s"), (X + "col", "style")} and int(
        canonical
    ) >= refs.cell_formats:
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
