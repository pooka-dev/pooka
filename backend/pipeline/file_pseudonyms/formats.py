"""Bounded parsers for UTF-8 text and a deliberately narrow set of XML packages."""

from __future__ import annotations

import csv
import io
import re
from bisect import bisect_right
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF32_BE, BOM_UTF32_LE
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import accumulate
from pathlib import PurePosixPath
from typing import NamedTuple, Protocol
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError

import lxml.etree as etree

from pipeline.file_pseudonyms.errors import FileProtectionError as FileProtectionError
from pipeline.file_pseudonyms.errors import unsupported as _unsupported
from pipeline.file_pseudonyms.excel_parts import (
    ABS_PATH_FIELD,
    CALC_CHAIN,
    CALC_MIME,
    CALC_REL,
    HYPERLINK_REL,
    PRINTER,
    SHEET_METADATA,
    SHEET_RELS,
    X15AC,
    EditorPathValues,
    check_worksheet_without_relationships,
    prepare_xlsx,
    validate_sheet_metadata_cell,
)
from pipeline.file_pseudonyms.known_values import Separators
from pipeline.file_pseudonyms.office_links import LinkTransform

from . import (
    excel_catalogue,
    excel_numbers,
    excel_sheet,
    excel_syntax,
    excel_theme,
    hwpx_resave,
    word_catalogue,
    word_styles,
)

MAX_BYTES = 4 * 1024 * 1024
_MAX_EXPANDED = 16 * 1024 * 1024
_MAX_ENTRIES = 128
_TEXT = {".md", ".txt", ".csv"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_WORD_HYPHENS = {_W + "softHyphen": "", _W + "noBreakHyphen": "-"}
_WORD_BREAKS = {_W + name for name in ("tab", "ptab", "br", "cr", "sym")}
_X = excel_catalogue.X
_EXCEL_HEADERS = {
    _X + name
    for name in ("oddHeader", "evenHeader", "firstHeader", "oddFooter", "evenFooter", "firstFooter")
}
_EXCEL_HEADER_MARKER = re.compile(r"&|_[xX][0-9a-fA-F]{4}_")
_EXCEL_HEADER_CODE = re.compile(
    r'&(?:(?P<section>[LCR])|(?P<ampersand>&)|"(?P<font>[^"&\x00-\x1f]+)"'
    r"|(?P<number>[0-9]{1,3}(?![0-9]))|(?:[PN])?(?P<offset>[+-][0-9]+)"
    r"|K(?P<color>[0-9]{2}(?:\.?[+-](?:0[0-9]{2}|100)|[+-][0-9]{2})(?![0-9])|[0-9a-fA-F]{6})"
    r"|[PNDTFZAGBIUSEXYOH])"
)
_EXCEL_HEADER_WHITESPACE = {"_x0009_": "\t", "_x000a_": "\n", "_x000d_": "\r"}
_EXCEL_TEXT_CONTROL = re.compile(r"_[xX][0-9a-fA-F]{4}_|[\r\n\t]")


def _excel_text_separators(text: str) -> Separators:
    return tuple(
        match.span()
        for match in _EXCEL_TEXT_CONTROL.finditer(text)
        if match[0] in "\r\n\t" or match[0].lower() in _EXCEL_HEADER_WHITESPACE
    )


_EXCEL_HEADER_FONTS = {
    "-",
    "calibri",
    "cambria",
    "aptos",
    "arial",
    "times new roman",
    "verdana",
    "georgia",
    "tahoma",
    "segoe ui",
    "courier new",
    "맑은 고딕",
    "malgun gothic",
    "굴림",
    "gulim",
    "굴림체",
    "돋움",
    "dotum",
    "돋움체",
    "바탕",
    "batang",
    "바탕체",
    "궁서",
    "gungsuh",
    "나눔고딕",
    "nanumgothic",
    "나눔명조",
    "noto sans kr",
    "noto serif kr",
    "함초롬바탕",
    "함초롬돋움",
}
_EXCEL_HEADER_FONT_STYLES = {
    "regular",
    "bold",
    "italic",
    "bold italic",
    "semibold",
    "light",
    "medium",
    "black",
    "보통",
    "굵게",
    "기울임꼴",
    "굵은 기울임꼴",
}
_EXCEL_HEADER_MAX_CHARS = 255
_INVALID_XML_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_HWP = "http://www.hancom.co.kr/hwpml/2011/"
_HH = "{" + _HWP + "head}"
_OOXML = "http://schemas.openxmlformats.org/"
_OFFICE_REL = _OOXML + "officeDocument/2006/relationships"
_PACKAGE_REL = _OOXML + "package/2006/relationships"
_CONTENT_TYPES = _OOXML + "package/2006/content-types"
_CORE_NS = _OOXML + "package/2006/metadata/core-properties"
_DC = "http://purl.org/dc/elements/1.1/"
_CORE_PART = "docProps/core.xml"
_CORE_AUTHOR_FIELDS = ("{" + _DC + "}creator", "{" + _CORE_NS + "}lastModifiedBy")
_APP_PART = "docProps/app.xml"
_EXTENDED_PROPS = "{" + _OOXML + "officeDocument/2006/extended-properties}"
_APPLICATION_FIELDS = {_EXTENDED_PROPS + field for field in ("Application", "AppVersion")}
OFFICE_GENERATORS = {
    "microsoft office",
    "microsoft excel",
    "microsoft word",
    "microsoft powerpoint",
    "microsoft macintosh excel",
    "microsoft macintosh word",
    "microsoft macintosh powerpoint",
    "officecli",
    "apache poi",
    "openpyxl",
    "xlsxwriter",
    "python-docx",
    "libreoffice",
    "npoi",
    "epplus",
    "closedxml",
    "aspose",
    "hancom office",
    "한컴오피스",
}
_CUSTOM_PROPS = _OOXML + "officeDocument/2006/custom-properties"
_MARKUP_COMPAT = _OOXML + "markup-compatibility/2006"
_MS_OFFICE = "http://schemas.microsoft.com/office/"
_WORD_2010 = _MS_OFFICE + "word/2010/wordml"
_WORD_2012 = _MS_OFFICE + "word/2012/wordml"
_WORD_PEOPLE = "word/people.xml"
_WORD_PEOPLE_REL = _MS_OFFICE + "2011/relationships/people"
_WORD_PEOPLE_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml"
_WORD_PRESENCE_PROVIDERS = {"None", "Windows Live", "AD", "PeoplePicker"}
_XL_AC = _MS_OFFICE + "spreadsheetml/2009/9/ac"
_XL_REVISION = _MS_OFFICE + "spreadsheetml/2014/revision"
_XL_REVISION_2 = _MS_OFFICE + "spreadsheetml/2015/revision2"
_XL_REVISION_3 = _MS_OFFICE + "spreadsheetml/2016/revision3"
_XLSX_METADATA_REL = _OFFICE_REL + "/sheetMetadata"
_XLSX_METADATA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml"
)
_XLSX_LABEL = "docMetadata/LabelInfo.xml"
_XLSX_LABEL_REL = _MS_OFFICE + "2020/02/relationships/classificationlabels"
_XLSX_LABEL_TYPE = "application/vnd.ms-office.classificationlabels+xml"
_XLSX_LABEL_NS = "{" + _MS_OFFICE + "2020/mipLabelMetadata}"
_XLSX_DYNAMIC_NS = _MS_OFFICE + "spreadsheetml/2017/dynamicarray"
_XLSX_DYNAMIC = "{" + _XLSX_DYNAMIC_NS + "}dynamicArrayProperties"
_XLSX_THUMB_REL = _PACKAGE_REL + "/metadata/thumbnail"
_XLSX_THUMB_TYPES = {
    "emf": "image/x-emf",
    "jpeg": "image/jpeg",
    "jpg": "image/jpeg",
    "png": "image/png",
    "wmf": "image/x-wmf",
}
_XLSX_OPTIONAL_PARTS = {
    **{
        f"docProps/thumbnail.{ext}": ("_rels/.rels", _XLSX_THUMB_REL, mime)
        for ext, mime in _XLSX_THUMB_TYPES.items()
    },
    SHEET_METADATA: ("xl/_rels/workbook.xml.rels", _XLSX_METADATA_REL, _XLSX_METADATA_TYPE),
    _XLSX_LABEL: ("_rels/.rels", _XLSX_LABEL_REL, _XLSX_LABEL_TYPE),
}
_XLSX_OPTIONAL_RELS = {rel.casefold() for _, rel, _ in _XLSX_OPTIONAL_PARTS.values()}
_XLSX_OPTIONAL_TYPES = {mime.casefold() for _, _, mime in _XLSX_OPTIONAL_PARTS.values()}
_XLSX_DYNAMIC_TYPE_FLAGS = {
    "copy",
    "pasteAll",
    "pasteFormulas",
    "pasteValues",
    "pasteFormats",
    "merge",
    "splitFirst",
    "splitAll",
    "rowColShift",
    "clearFormats",
    "clearComments",
    "assign",
    "coerce",
    "adjust",
}
_XML_BOOL = {"0", "1", "false", "true"}
_XML_FALSE = {"0", "false"}
_EXCEL_AUX_NS = _MS_OFFICE + "excel/2006/main"
_DCMI_TYPE_NS = "http://purl.org/dc/dcmitype/"
_DRAW = "{" + _OOXML + "drawingml/2006/main}"
_OPF = "http://www.idpf.org/2007/opf/"
_OCF = "urn:oasis:names:tc:opendocument:xmlns:container"
_ODF_MANIFEST_NS = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
_ODF_MANIFEST = "{" + _ODF_MANIFEST_NS + "}"
_HWPX_PACKAGE = "Contents/content.hpf"
_HWPX_CONTAINER = "META-INF/container.xml"
_HWPX_MANIFEST = "META-INF/manifest.xml"
_HWPX_PREVIEW_IMAGE = "Preview/PrvImage.png"
_HWPX_PREVIEW_TEXT = "Preview/PrvText.txt"
_DISCARDED_PARTS = {".docx": _WORD_PEOPLE, ".hwpx": _HWPX_PREVIEW_IMAGE}
_XSI = "http://www.w3.org/2001/XMLSchema-instance"
_DC_TERMS = "http://purl.org/dc/terms/"
_NAMESPACES = {
    _W[1:-1]: {"w"},
    _X[1:-1]: {"x", "s"},
    _DRAW[1:-1]: {"a"},
    _OFFICE_REL: {"r"},
    _PACKAGE_REL: {"pr"},
    _CONTENT_TYPES: {"ct"},
    _CORE_NS: {"cp"},
    _OOXML + "officeDocument/2006/extended-properties": {"ap", "ep"},
    _CUSTOM_PROPS: {"op"},
    _OOXML + "officeDocument/2006/docPropsVTypes": {"vt"},
    _OOXML + "officeDocument/2006/math": {"m"},
    _MARKUP_COMPAT: {"mc"},
    _OOXML + "drawingml/2006/wordprocessingDrawing": {"wp"},
    _OOXML + "drawingml/2006/picture": {"pic"},
    "http://schemas.microsoft.com/office/word/2006/wordml": {"wne"},
    _WORD_2010: {"w14"},
    _WORD_2012: {"w15"},
    "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing": {"wp14"},
    "http://schemas.microsoft.com/office/word/2010/wordprocessingShape": {"wps"},
    "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup": {"wpg"},
    "http://schemas.microsoft.com/office/word/2010/wordprocessingInk": {"wpi"},
    "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas": {"wpc"},
    "urn:schemas-microsoft-com:office:office": {"o"},
    "urn:schemas-microsoft-com:office:word": {"w10"},
    "urn:schemas-microsoft-com:vml": {"v"},
    "http://purl.org/dc/elements/1.1/": {"dc"},
    _DC_TERMS: {"dcterms"},
    _XSI: {"xsi"},
    "http://www.w3.org/XML/1998/namespace": {"xml"},
    _HWP + "head": {"hh"},
    _HWP + "paragraph": {"hp"},
    _HWP + "core": {"hc"},
    _HWP + "section": {"hs"},
    _HWP + "version": {"hv"},
    _HWP + "app": {"ha"},
    "http://www.hancom.co.kr/schema/2011/hpf": {"hpf"},
    _OPF: {"opf"},
    _OCF: {"ocf"},
}
_EXTENSION_PREFIXES = {
    _XL_AC: "x14ac",
    X15AC: "x15ac",
    _MS_OFFICE + "spreadsheetml/2009/9/main": "x14",
    _MS_OFFICE + "spreadsheetml/2010/11/main": "x15",
    _MS_OFFICE + "spreadsheetml/2015/02/main": "x16r2",
    _XL_REVISION: "xr",
    _XL_REVISION_2: "xr2",
    _XL_REVISION_3: "xr3",
    _MS_OFFICE + "spreadsheetml/2016/revision6": "xr6",
    _MS_OFFICE + "spreadsheetml/2016/revision10": "xr10",
    _MS_OFFICE + "word/2015/wordml/symex": "w16se",
    _MS_OFFICE + "word/2016/wordml/cid": "w16cid",
    _MS_OFFICE + "word/2018/wordml": "w16",
    _MS_OFFICE + "word/2018/wordml/cex": "w16cex",
    _MS_OFFICE + "word/2020/wordml/sdtdatahash": "w16sdtdh",
    _MS_OFFICE + "word/2023/wordml/word16du": "w16du",
    _MS_OFFICE + "word/2024/wordml/sdtformatlock": "w16sdtfl",
    "http://www.hancom.co.kr/hwpml/2016/paragraph": "hp10",
    _HWP + "history": "hhs",
    _HWP + "master-page": "hm",
    "http://www.hancom.co.kr/hwpml/2016/ooxmlchart": "ooxmlchart",
    "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar": "hwpunitchar",
    "http://www.idpf.org/2007/ops": "epub",
    "urn:oasis:names:tc:opendocument:xmlns:config:1.0": "config",
}
_PREFIXES = _NAMESPACES | {uri: {prefix} for uri, prefix in _EXTENSION_PREFIXES.items()}
_EXTENSION_ATTRIBUTES = {
    _XL_AC: {"dyDescent", "knownFonts"},
    _XL_REVISION: {"uid"},
    _XL_REVISION_2: {"uid"},
    _XL_REVISION_3: {"uid"},
}
_RELATIONSHIP_TYPES = {
    _OFFICE_REL + "/" + kind
    for kind in (
        "officeDocument",
        "styles",
        "settings",
        "webSettings",
        "fontTable",
        "numbering",
        "theme",
        "worksheet",
        "sharedStrings",
        "extended-properties",
        "custom-properties",
        "header",
        "footer",
        "comments",
        "footnotes",
        "endnotes",
    )
} | {_PACKAGE_REL + "/metadata/core-properties", "officeDocument", _XLSX_METADATA_REL}
_CONTENT_TYPE_VALUES = {
    "application/vnd.openxmlformats-officedocument." + kind + "+xml"
    for kind in (
        "spreadsheetml.sheet.main",
        "spreadsheetml.worksheet",
        "spreadsheetml.sharedStrings",
        "spreadsheetml.styles",
        "wordprocessingml.document.main",
        "wordprocessingml.styles",
        "wordprocessingml.settings",
        "wordprocessingml.webSettings",
        "wordprocessingml.fontTable",
        "wordprocessingml.numbering",
        "wordprocessingml.header",
        "wordprocessingml.footer",
        "wordprocessingml.comments",
        "wordprocessingml.footnotes",
        "wordprocessingml.endnotes",
        "theme",
        "extended-properties",
        "custom-properties",
    )
} | {
    "application/vnd.openxmlformats-package.core-properties+xml",
    "application/vnd.openxmlformats-package.relationships+xml",
    "application/xml",
    _XLSX_METADATA_TYPE,
}
_ID = re.compile(r"(?:r(?:Id)?[0-9]{1,8}|R[0-9a-fA-F]{16})")
_INTEGER = re.compile(r"-?[0-9]{1,10}")
_EXCEL_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,14})")
_HEX_COLOR = re.compile(r"[0-9a-fA-F]{6}")
_GUID = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")
_LABEL_GUID = re.compile(r"(?=([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32}))")
_EXCEL_SEQUENCE_UID = re.compile(r"\{00000000-([0-9a-fA-F]{4})-0000-0000-000000000000\}")
_EXCEL_UID_ELEMENTS = {
    "{" + _XL_REVISION + "}uid": {_X + local for local in ("worksheet", "sheet", "dataValidation")},
    "{" + _XL_REVISION_2 + "}uid": {_X + "workbookView"},
    "{" + _XL_REVISION_3 + "}uid": {_X + "definedName"},
}
_STANDARD_FONTS = excel_theme.STANDARD_FONTS
_THEME_FONT_SCRIPTS = {
    "Arab",
    "Beng",
    "Ethi",
    "Gujr",
    "Hang",
    "Hans",
    "Hant",
    "Hebr",
    "Jpan",
    "Khmr",
    "Knda",
    "Thai",
}
_WORD_DIMENSIONS = {
    _W + "pgSz": {"w", "h"},
    _W + "pgMar": {"top", "right", "bottom", "left", "header", "footer", "gutter"},
    _W + "spacing": {"before", "after", "line"},
    _W + "ind": {"left", "right", "start", "end", "hanging", "firstLine"},
}
_HWP_NUMERIC_ATTRIBUTES = {
    _HH + "charPr": {"height"},
    _HH + "lineSpacing": {"value"},
    _HP + "secPr": {"spaceColumns"},
    _HP + "pagePr": {"width", "height"},
    _HP + "margin": {"header", "footer", "left", "right", "top", "bottom"},
    _HP + "noteSpacing": {"betweenNotes", "belowLine", "aboveLine"},
    _HP + "noteLine": {"length"},
    _HP + "sz": {"width"},
    _HP + "outMargin": {"bottom"},
    _HP + "inMargin": {"left", "right"},
    _HP + "cellSz": {"width"},
}
_STYLE_ENUMS = {
    (_DRAW + "schemeClr", "val"): {
        "phClr",
        "bg1",
        "tx1",
        "bg2",
        "tx2",
        "dk1",
        "lt1",
        "dk2",
        "lt2",
        "hlink",
        "folHlink",
        *(f"accent{i}" for i in range(1, 7)),
    },
    (_X + "patternFill", "patternType"): {
        "none",
        "solid",
        "gray125",
        "gray0625",
        "mediumGray",
        "darkGray",
        "lightGray",
        "darkHorizontal",
        "darkVertical",
        "darkDown",
        "darkUp",
        "darkGrid",
        "darkTrellis",
        "lightHorizontal",
        "lightVertical",
        "lightDown",
        "lightUp",
        "lightGrid",
        "lightTrellis",
    },
    (_HH + "font", "face"): word_catalogue.HWP_FONTS,
    (_HH + "fontface", "lang"): {"HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER"},
    (_HH + "borderFill", "centerLine"): {"NONE"},
    (_HH + "charPr", "symMark"): {"NONE"},
    (_HH + "align", "horizontal"): {
        "JUSTIFY",
        "LEFT",
        "RIGHT",
        "CENTER",
        "DISTRIBUTE",
        "DISTRIBUTE_SPACE",
    },
    (_HH + "heading", "type"): {"NONE", "OUTLINE", "NUMBER", "BULLET"},
    (_HH + "style", "type"): {"PARA", "CHAR"},
    (_HH + "compatibleDocument", "targetProgram"): {"HWP2018"},
    (_HP + "pagePr", "gutterType"): {"LEFT_ONLY"},
    (_HP + "placement", "place"): {"EACH_COLUMN"},
    (_HP + "tbl", "dropcapstyle"): {"None"},
    (_HP + "pos", "vertRelTo"): {"PARA"},
    **{
        (_HH + name, "type"): {"NONE"}
        for name in ("slash", "backSlash", "leftBorder", "rightBorder", "topBorder", "bottomBorder")
    },
}
_PARTS = {
    ".docx": (
        "word/document.xml",
        r"(?:word/(?:document|styles|numbering|fontTable|settings|webSettings|footnotes|endnotes|"
        r"comments|header[0-9]+|footer[0-9]+|theme/theme[0-9]+)\.xml|"
        r"word/_rels/(?:document|header[0-9]+|footer[0-9]+|footnotes|endnotes|comments)\.xml\.rels)",
    ),
    ".xlsx": (
        "xl/workbook.xml",
        r"(?:xl/(?:workbook|styles|sharedStrings|calcChain|theme/theme[0-9]+|worksheets/sheet[0-9]+)\.xml|"
        r"xl/(?:_rels/workbook|worksheets/_rels/sheet[0-9]+)\.xml\.rels|"
        r"xl/printerSettings/printerSettings[0-9]{1,8}\.bin)",
    ),
    ".hwpx": (
        "Contents/content.hpf",
        r"(?:mimetype|version\.xml|settings\.xml|META-INF/(?:container|manifest)\.xml|"
        r"Contents/(?:content\.hpf|(?:header|section[0-9]+)\.xml)|Preview/PrvText\.txt)",
    ),
}
_REQUIRED_ROOTS = {
    "word/document.xml": _W + "document",
    "xl/workbook.xml": _X + "workbook",
    _WORD_PEOPLE: "{" + _WORD_2012 + "}people",
    _HWPX_PACKAGE: "{" + _OPF + "}package",
    _HWPX_CONTAINER: "{" + _OCF + "}container",
    "[Content_Types].xml": "{" + _CONTENT_TYPES + "}Types",
    "_rels/.rels": "{" + _PACKAGE_REL + "}Relationships",
    _CORE_PART: "{" + _CORE_NS + "}coreProperties",
}
_OPC = r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml)"
_UNSAFE_TAGS = {
    "AlternateContent",
    "altChunk",
    "binaryData",
    "drawing",
    "embeddedObject",
    "field",
    "fldChar",
    "fldSimple",
    "formula",
    "instrText",
    "ole",
    "oleObject",
    "script",
    "externalReference",
    "pic",
    "video",
    "control",
    "chart",
}
# References and namespace-bearing attributes are checked as references below, not edited.
_REFERENCE_ATTRS = {"href", "full-path", "Target", "PartName", "media-type", "Type", "ContentType"}
_CONTENT = {
    _W + "t",
    _W + "delText",
    _X + "t",
    _HP + "t",
}
_TEXT_NAMES = {
    "title",
    "subject",
    "creator",
    "description",
    "keywords",
    "lastModifiedBy",
    "Company",
    "Manager",
}
_GROUPS = {
    _W + "p": {_W + "t", _W + "delText", *_WORD_HYPHENS, *_WORD_BREAKS},
    _X + "si": {_X + "t"},
    _X + "is": {_X + "t"},
    _HP + "p": {_HP + "t"},
}

Edits = list[tuple[int, int, str]]
Span = tuple[int, int]
ScanHeader = Callable[[str], Iterable[Span]]


class EditorMetadata(NamedTuple):
    removed_parts: list[str]
    removed_authors: list[str]
    account_ids: list[str]
    core_authors: list[str]
    application: str
    path_values: EditorPathValues | None
    revision_ids: tuple[str, ...] = ()
    company: str = ""


ObserveEditorMetadata = Callable[[EditorMetadata], None]
RewriteIds = Callable[[str, set[str]], dict[str, str]]


class Transform(Protocol):
    def __call__(
        self,
        text: str,
        mutable: bool,
        /,
        *,
        run_boundaries: tuple[int, ...] = (),
        view_boundaries: tuple[int, ...] = (),
        raw_spans: Sequence[Span] = (),
        path_value: bool = True,
        number_token: bool = False,
        whole_value_views: tuple[str, ...] | None = None,
        separators: Separators = (),
        residue_only: bool = False,
        force_token: bool = False,
        hwpx_id: str = "",
    ) -> Edits: ...


class InspectStructure(Protocol):
    def __call__(
        self,
        text: str,
        *,
        sequence: str | None = None,
        term_only: bool = False,
        value: bool = False,
        unrecognized: bool = False,
        exact: bool = False,
        path_value: bool = False,
        sensitive: bool = False,
        fixed_value: bool = False,
    ) -> None: ...


def _apply(text: str, edits: Edits) -> str:
    parts = []
    cursor = 0
    for start, end, replacement in edits:
        parts.extend((text[cursor:start], replacement))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def _text(data: bytes, suffix: str, transform: Transform) -> bytes:
    bom = data.startswith(BOM_UTF8)
    text = data.decode("utf-8-sig")
    if any(ord(char) < 32 and char not in "\r\n\t" for char in text):
        raise _unsupported()
    if suffix != ".csv":
        result = _apply(text, transform(text, True))
    else:
        # Transform the original records in place when CSV grammar remains valid. That keeps
        # quoting, untouched formulas, line endings and the header's physical layout intact.
        fields = list(csv.reader(io.StringIO(text, newline=""), strict=True))
        result = _apply(text, transform(text, True))
        changed_fields = list(csv.reader(io.StringIO(result, newline=""), strict=True))
        if len(fields) != len(changed_fields) or any(
            len(old) != len(new)
            or any(
                a != b
                and b.lstrip().startswith(("=", "+", "-", "@"))
                and (not a.lstrip().startswith(("-", "+")) or a.lstrip()[:1] != b.lstrip()[:1])
                for a, b in zip(old, new, strict=True)
            )
            for old, new in zip(fields, changed_fields, strict=True)
        ):
            raise _unsupported()
    return (BOM_UTF8 if bom else b"") + result.encode("utf-8")


_UTF16_BOMS = ((BOM_UTF16_LE, "utf-16-le"), (BOM_UTF16_BE, "utf-16-be"))
_PREVIEW_BOMS = (BOM_UTF8, BOM_UTF16_LE, BOM_UTF16_BE, BOM_UTF32_LE, BOM_UTF32_BE)


def _decode_preview(data: bytes) -> tuple[bytes, str, str]:
    if data.startswith((BOM_UTF32_LE, BOM_UTF32_BE)):
        raise FileProtectionError("미리보기 텍스트의 UTF-32 인코딩은 지원하지 않습니다.")
    for bom, encoding in ((BOM_UTF8, "utf-8"), *_UTF16_BOMS):
        if data.startswith(bom):
            content = data[len(bom) :]
            if content.startswith(_PREVIEW_BOMS):
                raise _unsupported()
            text = content.decode(encoding)
            if not _valid_preview(text):
                raise _unsupported()
            return bom, encoding, text
    if b"\x00" not in data:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if not _valid_preview(text):
                raise _unsupported()
            return b"", "utf-8", text

    candidates = []
    for lane, (_, encoding) in enumerate(_UTF16_BOMS):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if _valid_preview(text):
            zeroes = data[1 - lane :: 2].count(0)
            hangul = sum("\uac00" <= char <= "\ud7a3" for char in text)
            candidates.append(((zeroes, hangul), encoding, text))
    candidates.sort(reverse=True)
    if not candidates or (len(candidates) > 1 and candidates[0][0] == candidates[1][0]):
        raise _unsupported()
    _, encoding, text = candidates[0]
    return b"", encoding, text


def _inspect_preview_views(
    data: bytes, bom: bytes, text: str, inspect: Callable[[str], None]
) -> None:
    seen = {text}
    sources = (data, data[len(bom) :]) if bom else (data,)
    for raw in sources:
        for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
            other = raw.decode(encoding, errors="replace").removeprefix("\ufeff")
            if other not in seen:
                inspect(other)
                seen.add(other)


def _valid_preview(text: str) -> bool:
    return not text.startswith("\ufeff") and all(
        (ord(char) >= 32 or char in "\r\n\t") and char not in "\ufffe\uffff" for char in text
    )


def _parts(
    data: bytes,
    suffix: str,
    transform: Transform,
    inspect_structure: InspectStructure,
    *,
    replace_header: Callable[[str], str],
    observe_editor_metadata: ObserveEditorMetadata | None,
    inspect_preview: Callable[[str], None] | None,
    remove_xlsx_printer_settings: bool,
    xlsx_comment: Callable[[bytes], bytes] | None,
    require_hwpx_id_map: bool,
    omit_excel_revision: bool,
    transform_number: excel_numbers.NumberTransform | None,
    read_office_comment: Callable[[bytes], bytes] | None,
    write_office_comment: Callable[[bytes], bytes] | None,
    remove_hwpx_preview_text: bool,
    transform_link: LinkTransform | None,
    rewrite_ids: RewriteIds | None,
    id_residue: Callable[[str], bool] | None,
) -> bytes:
    required, part_pattern = _PARTS[suffix]
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        comment = (
            source.comment if read_office_comment is None else read_office_comment(source.comment)
        )

        def read_part(name: str) -> bytes:
            try:
                return source.read(name)
            except (BadZipFile, OSError, RuntimeError, ZlibError) as error:
                raise _unsupported(name if suffix == ".xlsx" else None) from error

        items = source.infolist()
        names = {part.filename for part in items}
        if (
            len(items) > _MAX_ENTRIES
            or len(names) != len(items)
            or required not in names
            or sum(part.file_size for part in items) > _MAX_EXPANDED
        ):
            raise _unsupported()
        if suffix != ".hwpx" and not {"[Content_Types].xml", "_rels/.rels"} <= names:
            raise _unsupported()
        if suffix == ".hwpx" and not {"mimetype", _HWPX_CONTAINER} <= names:
            raise _unsupported()
        discarded = _DISCARDED_PARTS.get(suffix)
        xlsx_parts = names & _XLSX_OPTIONAL_PARTS.keys() if suffix == ".xlsx" else set()
        checked_items = []
        for part in items:
            name = part.filename
            if (
                part.is_dir()
                and suffix == ".hwpx"
                and name in {"META-INF/", "Contents/", "Preview/"}
            ):
                continue
            if (
                part.flag_bits & 1
                or (
                    suffix == ".xlsx"
                    and part.orig_filename != name
                    and (
                        name in xlsx_parts or PRINTER.fullmatch(name) or SHEET_RELS.fullmatch(name)
                    )
                )
                or part.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                or part.external_attr >> 28 == 0xA
                or not (
                    name == discarded
                    or (suffix == ".docx" and name in _WORD_OPTIONAL)
                    or (suffix == ".hwpx" and name in {hwpx_resave.RDF_PART, *hwpx_resave.SCRIPTS})
                    or name in xlsx_parts
                    or re.fullmatch(part_pattern, name)
                    or (suffix != ".hwpx" and re.fullmatch(_OPC, name))
                )
            ):
                if suffix == ".xlsx" and (
                    name == CALC_CHAIN or PRINTER.fullmatch(name) or SHEET_RELS.fullmatch(name)
                ):
                    raise _unsupported(name)
                raise _unsupported()
            checked_items.append(part)

        roots: dict[str, etree._Element] = {}
        removed_parts: list[str] = []
        removed_authors: list[str] = []
        account_ids: list[str] = []
        updated: dict[str, bytes | None] = {}
        path_values = None
        revision_ids: tuple[str, ...] = ()
        preview_ids: set[str] = set()
        xlsx_optional = _XlsxOptionalParts()
        xlsx_removed = xlsx_parts - {SHEET_METADATA}
        if xlsx_parts:
            xlsx_optional = _prepare_xlsx_optional_parts(read_part, names, roots, xlsx_parts)
            removed_parts.extend(sorted(xlsx_removed))
            names.difference_update(xlsx_removed)
        if discarded not in names:
            discarded = None
        if suffix == ".xlsx":

            def read_xlsx_part(name: str) -> bytes:
                # Resave validation consumes the already-cleaned package declarations.
                root = roots.get(name)
                return read_part(name) if root is None else etree.tostring(root, encoding="UTF-8")

            resave = prepare_xlsx(
                read_xlsx_part,
                names,
                _ID,
                remove_printers=remove_xlsx_printer_settings,
                allow_external_hyperlinks=transform_link is not None,
            )
            updated = resave.updated
            # Resave edits take precedence over cached XML used by the optional-part checks.
            for name in updated:
                roots.pop(name, None)
            removed_parts.extend(resave.removed)
            path_values = resave.path_values
            names.difference_update(name for name, value in updated.items() if value is None)
        if suffix == ".docx" and discarded is not None:
            roots, removed_authors, account_ids = _remove_word_people(source, names)
            removed_parts.append(discarded)

        def root_for(part_name: str) -> etree._Element:
            if part_name not in roots:
                roots[part_name] = _parse_xml(
                    updated.get(part_name) or read_part(part_name), part_name
                )
            return roots[part_name]

        if suffix == ".docx":
            word_removed = _strip_word_optional(names, root_for)
            removed_parts.extend(sorted(word_removed))
            names.difference_update(word_removed)
        excel = None
        if suffix == ".docx" and "word/settings.xml" in names:
            name = "word/settings.xml"
            settings = roots[name] = _parse_xml(read_part(name), name)
            revision_ids = _remove_word_document_ids(settings, inspect_structure)
            if revision_ids:
                removed_parts.append("word/settings.xml#docId")
        if suffix == ".xlsx":
            workbook = roots[required] = _parse_xml(
                updated.get(required) or read_part(required), required
            )
            rels_name = "xl/_rels/workbook.xml.rels"
            relations = None
            if rels_name in names:
                relations = roots.get(rels_name)
                if relations is None:
                    relations = roots[rels_name] = _parse_xml(
                        updated.get(rels_name) or read_part(rels_name), rels_name
                    )
            excel = _ExcelPackage(workbook, relations, names)
            # Validate the record before registering its identifiers as forced terms.
            if omit_excel_revision and (
                identifiers := _remove_excel_revision(workbook, inspect_structure)
            ):
                removed_parts.append("xl/workbook.xml#revisionPtr")
                revision_ids = identifiers
            if "xl/sharedStrings.xml" in names:
                shared = roots["xl/sharedStrings.xml"] = _parse_xml(
                    read_part("xl/sharedStrings.xml"), "xl/sharedStrings.xml"
                )
                if shared.tag != _X + "sst":
                    raise _unsupported()
                excel.shared_root = shared
                excel.original_shared_text = excel_sheet.shared_text(shared)
        if suffix == ".hwpx":
            checked_items.sort(key=lambda item: item.filename != "mimetype")
            roots[_HWPX_PACKAGE] = _parse_xml(source.read(_HWPX_PACKAGE), _HWPX_PACKAGE)
            scripts = hwpx_resave.strip_scripts(roots[_HWPX_PACKAGE], names, read_part)
            names.difference_update(scripts)
            removed_parts.extend(sorted(scripts))
            removed = _remove_hwpx_author_metadata(roots[_HWPX_PACKAGE])
            removed_parts.extend(removed)
            removed_authors.extend(value for values in removed.values() for value in values)
            if discarded is not None:
                if not read_part(discarded).startswith(b"\x89PNG\r\n\x1a\n"):
                    raise _unsupported()
                preview_id = _remove_hwpx_preview(source, names, roots, discarded, {"image/png"})
                if preview_id is not None:
                    preview_ids.add(preview_id)
                removed_parts.append(discarded)
            if remove_hwpx_preview_text and _HWPX_PREVIEW_TEXT in names:
                preview_id = _remove_hwpx_preview(
                    source, names, roots, _HWPX_PREVIEW_TEXT, {"text/plain"}
                )
                if preview_id is not None:
                    preview_ids.add(preview_id)
                names.remove(_HWPX_PREVIEW_TEXT)
                removed_parts.append(_HWPX_PREVIEW_TEXT)
        if discarded is not None:
            names.remove(discarded)
        company = ""
        core_authors: list[str] = []
        if _CORE_PART in names:
            properties = roots[_CORE_PART] = _parse_xml(read_part(_CORE_PART), _CORE_PART)
            core_authors = _core_author_values(properties)
        if suffix == ".docx" and _APP_PART in names:
            properties = roots[_APP_PART] = _parse_xml(read_part(_APP_PART), _APP_PART)
            if properties.tag == _EXTENDED_PROPS + "Properties":
                for local in ("Company", "Manager"):
                    fields = properties.findall(_EXTENDED_PROPS + local)
                    if len(fields) > 1:
                        raise _unsupported()
                    if fields:
                        node = fields[0]
                        _require_metadata_leaf(node, set(), allow_text=True)
                        if node.text and node.text.strip():
                            if local == "Company":
                                company = node.text
                            else:
                                removed_authors.append(node.text)
                        properties.remove(node)
                        removed_parts.append(_APP_PART + "#" + local)
        if (removed_parts or core_authors) and observe_editor_metadata is not None:
            application = ""
            if _APP_PART in names and (core_authors or removed_authors):
                if _APP_PART not in roots:
                    roots[_APP_PART] = _parse_xml(read_part(_APP_PART), _APP_PART)
                properties = roots[_APP_PART]
                application = _application_value(properties)
            observe_editor_metadata(
                EditorMetadata(
                    removed_parts,
                    removed_authors,
                    account_ids,
                    core_authors,
                    application,
                    path_values,
                    revision_ids,
                    company,
                )
            )
        if suffix == ".xlsx" and xlsx_comment is not None:
            target.comment = xlsx_comment(comment)

        styles_root = None
        if suffix == ".xlsx" and "xl/styles.xml" in names:
            styles_root = roots["xl/styles.xml"] = _parse_xml(
                read_part("xl/styles.xml"), "xl/styles.xml"
            )
        grouped_styles = _grouped_integer_styles(styles_root) if styles_root is not None else set()
        format_refs = excel_catalogue.FormatReferences(styles_root)
        references = word_catalogue.References()

        labels = excel_numbers.IdentifierLabel.NONE
        if suffix == ".docx" and {"word/styles.xml", "word/_rels/document.xml.rels"} <= names:
            references.styles = word_styles.declared(
                root_for("word/styles.xml"),
                root_for("word/_rels/document.xml.rels"),
                root_for("[Content_Types].xml"),
            )
        generated_fields = []
        sections = []
        for name in sorted(names):
            if word_catalogue.is_story(name):
                story = root_for(name)
                labels |= word_catalogue.story_labels(story)
                if suffix == ".hwpx":
                    hwpx_resave.strip_layout_cache(story)
                    sections.append(story)
                    references.load_tables(story)
                    section = word_catalogue.Part.for_xml(name, references)
                    for node in story.iter(
                        _HP + "p", _HP + "equation", _HP + "footNote", _HP + "tbl"
                    ):
                        for key, parser in section.attributes(node).items():
                            if (
                                parser is word_catalogue.generated_id
                                or parser is word_catalogue.table_id
                            ) and key in node.attrib:
                                generated_fields.append((node, key))
        if suffix == ".hwpx":
            if id_residue is None:
                _inspect_hwpx_table_ids(generated_fields, references, inspect_structure)
            target.comment = hwpx_resave.rewrite_ids(
                generated_fields,
                comment,
                transform,
                require_map=require_hwpx_id_map,
                id_residue=id_residue,
            )
            references.tables.clear()
            for story in sections:
                references.load_tables(story)
            if id_residue is not None:
                _inspect_hwpx_table_ids(generated_fields, references, inspect_structure)
        if (
            suffix == ".hwpx"
            and "Contents/header.xml" in names
            and references.uses_header(roots[_HWPX_PACKAGE])
        ):
            references.load(root_for("Contents/header.xml"))
        if (
            suffix == ".docx"
            and {"word/numbering.xml", "word/_rels/document.xml.rels"} <= names
            and references.uses_numbering(
                root_for("word/_rels/document.xml.rels"), root_for("[Content_Types].xml")
            )
        ):
            references.numbering_bound = True
            references.load(root_for("word/numbering.xml"))
        if rewrite_ids is not None and suffix in {".docx", ".xlsx"}:
            _rewrite_ooxml_ids(suffix, names, root_for, references, rewrite_ids)
        excel_parts = {}
        for part in checked_items:
            name = part.filename
            if name == discarded or name in xlsx_removed:
                inspect_structure(name)
                continue
            if name not in names:
                continue
            inspect_structure(name)
            if name == _HWPX_PREVIEW_TEXT:
                raw = read_part(name)
                bom, encoding, preview = _decode_preview(raw)
                if inspect_preview is not None:
                    _inspect_preview_views(raw, bom, preview, inspect_preview)
                    if not raw:
                        inspect_preview("")
                changed = bom + _apply(preview, transform(preview, True)).encode(encoding)
                target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
                continue
            if name == "mimetype":
                raw = read_part(name)
                if raw != b"application/hwp+zip":
                    raise _unsupported()
                inspect_structure("application/hwp+zip")
                target.writestr(ZipInfo(name), raw, ZIP_STORED)
                continue
            root = roots.get(name)
            if root is None:
                root = _parse_xml(updated.get(name) or read_part(name), name)
            if suffix == ".hwpx" and any(
                value.strip().rsplit("/", 1)[-1] == "PrvImage.png"
                or (preview_ids and any(ref.lstrip("#") in preview_ids for ref in value.split()))
                for node in root.iter()
                for value in node.attrib.values()
            ):
                raise _unsupported()
            if suffix == ".docx" and any(
                node.get("Type") == _WORD_PEOPLE_REL or node.get("ContentType") == _WORD_PEOPLE_TYPE
                for node in root.iter()
            ):
                raise _unsupported()
            if suffix == ".xlsx":
                _check_xlsx_optional_references(root, name, xlsx_optional)
                if xlsx_optional.label_ids:
                    xlsx_optional.check_label_ids(etree.tostring(root, encoding="UTF-8"), root)
            if name == SHEET_METADATA:
                for node in root.iter():
                    inspect_structure(etree.QName(node).localname)
                    for key, value in node.attrib.items():
                        inspect_structure(key)
                        inspect_structure(value, value=True)
                excel_parts[name] = root
                continue
            links = (
                _external_links(name, root, names, root_for)
                if transform_link is not None and name.endswith(".rels")
                else set()
            )
            changed = _xml(
                root,
                name,
                names,
                transform,
                inspect_structure,
                grouped_styles,
                format_refs,
                references,
                labels,
                replace_header=replace_header,
                inspect_target_mode=suffix != ".xlsx",
                transform_number=transform_number,
                excel=excel,
                links=links,
                transform_link=transform_link,
            )
            if excel is None:
                target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
            else:
                excel_parts[name] = root
        if excel is not None:
            excel.finalize()
            for name, root in excel_parts.items():
                changed = _serialize_xml(root)
                xlsx_optional.check_label_ids(changed, root)
                target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
        if write_office_comment is not None:
            target.comment = write_office_comment(target.comment)
            if len(target.comment) > 65535:
                raise FileProtectionError("가명 사본의 ZIP 주석 한도를 초과했습니다.")
    return output.getvalue()


def _inspect_hwpx_table_ids(
    fields: list[tuple[etree._Element, str]],
    references: word_catalogue.References,
    inspect: InspectStructure,
) -> None:
    for node, key in fields:
        if node.tag == _HP + "tbl":
            views = word_catalogue.table_id(node.get(key))
            if not views or not references.valid(word_catalogue.table_id, views[-1]):
                raise FileProtectionError("검사할 수 없는 문서 구조 속성입니다.")
            for value in views:
                inspect(value, term_only=True, value=True, path_value=True)


def _rewrite_ooxml_ids(
    suffix: str,
    names: set[str],
    root_for: Callable[[str], etree._Element],
    references: word_catalogue.References,
    rewrite_ids: RewriteIds,
) -> None:
    relationship = "{" + _PACKAGE_REL + "}Relationship"
    relationship_attribute = "{" + _OFFICE_REL + "}"
    for name in sorted(part for part in names if part.endswith(".rels")):
        root = root_for(name)
        if root.tag != "{" + _PACKAGE_REL + "}Relationships":
            continue
        fields = [
            node for node in root if node.tag == relationship and _ID.fullmatch(node.get("Id", ""))
        ]
        ids = {node.attrib["Id"] for node in fields}
        replacements = rewrite_ids(name, ids)
        if not replacements:
            continue
        if len(fields) != len(root) or len(ids) != len(fields):
            raise _unsupported(name)
        if name != "_rels/.rels":
            part = name.replace("/_rels/", "/").removesuffix(".rels")
            if part == name or part not in names:
                raise _unsupported(name)
            for node in root_for(part).iter():
                for key, value in node.attrib.items():
                    if value in replacements:
                        if not key.startswith(relationship_attribute):
                            raise _unsupported(name)
                        node.set(key, replacements[value])
                    elif key.startswith(relationship_attribute) and value in replacements.values():
                        # Do not bind a previously dangling reference to a newly generated ID.
                        raise _unsupported(name)
        for node in fields:
            if node.attrib["Id"] in replacements:
                node.set("Id", replacements[node.attrib["Id"]])

    if suffix != ".docx":
        return
    fields_by_kind: dict[str, list[tuple[etree._Element, str, str]]] = {}
    for name in sorted(
        part for part in names if part.startswith("word/") and part.endswith(".xml")
    ):
        catalogue = word_catalogue.Part.for_xml(name, references)
        if catalogue is None:
            continue
        for node in root_for(name).iter():
            for key, parser in catalogue.attributes(node).items():
                if key in node.attrib and (kind := word_catalogue.generated_word_id(parser, key)):
                    value = node.attrib[key]
                    catalogue.views(parser, value)
                    fields_by_kind.setdefault(kind, []).append((node, key, value))
    for kind, fields in fields_by_kind.items():
        ids = {value for _, _, value in fields}
        replacements = rewrite_ids(kind, ids)
        if replacements and len(ids) != len({value.upper() for value in ids}):
            raise _unsupported()
        for node, key, value in fields:
            if value in replacements:
                node.set(key, replacements[value])


def _reference(value: str, attribute: str, name: str, names: set[str]) -> bool:
    if attribute not in {"href", "full-path", "Target", "PartName"}:
        # Structural MIME and relationship type values may use standard namespace URLs.
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+./:@_-]{0,199}", value):
            raise _unsupported()
        return False
    if not re.fullmatch(r"/?[A-Za-z0-9_./\[\]-]+", value) or ".." in PurePosixPath(value).parts:
        raise _unsupported()
    parent = PurePosixPath(name).parent
    if parent.name == "_rels":
        parent = parent.parent
    candidates = {value.lstrip("/"), str(parent / value)}
    if name == _HWPX_PACKAGE:
        candidates.add("Contents/" + value)
    targets = names.intersection(candidates)
    if CALC_CHAIN in targets and (name, attribute) not in {
        ("[Content_Types].xml", "PartName"),
        ("xl/_rels/workbook.xml.rels", "Target"),
    }:
        raise _unsupported(CALC_CHAIN)
    if SHEET_METADATA in targets and (name, attribute) not in {
        ("[Content_Types].xml", "PartName"),
        ("xl/_rels/workbook.xml.rels", "Target"),
    }:
        raise _unsupported(SHEET_METADATA)
    if not targets or any(SHEET_RELS.fullmatch(target) for target in targets):
        raise _unsupported()
    return True


def _structural_value(node: etree._Element, key: str, value: str) -> bool:
    tag = node.tag
    if tag == "{" + _PACKAGE_REL + "}Relationship":
        return (key == "Type" and value in _RELATIONSHIP_TYPES) or (
            key == "Id" and _ID.fullmatch(value) is not None
        )
    if tag in {"{" + _CONTENT_TYPES + "}" + local for local in ("Default", "Override")}:
        return (key == "ContentType" and value in _CONTENT_TYPE_VALUES) or (
            tag.endswith("}Default") and key == "Extension" and value in {"xml", "rels"}
        )
    if tag == "{" + _OCF + "}rootfile":
        return key == "media-type" and value in {
            "application/hwpml-package+xml",
            "application/hwp+zip",
        }
    if key == "{" + _OFFICE_REL + "}id":
        return _ID.fullmatch(value) is not None
    if key == "{" + _MARKUP_COMPAT + "}Ignorable":
        return all(
            prefix in _PREFIXES.get(node.nsmap.get(prefix) or "", ()) for prefix in value.split()
        )
    if tag in _EXCEL_UID_ELEMENTS.get(key, ()):
        return _GUID.fullmatch(value) is not None
    if tag in {_X + "row", _X + "sheetFormatPr"} and key == "{" + _XL_AC + "}dyDescent":
        return re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})?", value) is not None
    if tag == _X + "fonts" and key == "{" + _XL_AC + "}knownFonts":
        return value in {"0", "1", "false", "true"}
    parent = node.getparent()
    if key == "{" + _XSI + "}type" and tag in {
        "{" + _DC_TERMS + "}created",
        "{" + _DC_TERMS + "}modified",
    }:
        prefix, separator, local = value.partition(":")
        return bool(separator and local == "W3CDTF" and node.nsmap.get(prefix) == _DC_TERMS)
    if tag == "{" + _CUSTOM_PROPS + "}property" and key == "fmtid":
        return value.upper() == "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}"
    if tag in {_DRAW + "sysClr", _DRAW + "srgbClr"} and key == (
        "lastClr" if tag.endswith("sysClr") else "val"
    ):
        return _HEX_COLOR.fullmatch(value) is not None
    if (tag, key) in {
        (_DRAW + "latin", "typeface"),
        (_X + "name", "val"),
        (_W + "font", _W + "name"),
    }:
        return value in _STANDARD_FONTS
    if (
        tag in {_DRAW + part for part in ("ea", "cs", "font")}
        and parent is not None
        and parent.tag in {_DRAW + "majorFont", _DRAW + "minorFont"}
    ):
        return (key == "typeface" and value in _STANDARD_FONTS) or (
            tag == _DRAW + "font" and key == "script" and value in _THEME_FONT_SCRIPTS
        )
    if tag == _W + "rFonts" and key in {_W + part for part in ("ascii", "hAnsi", "eastAsia", "cs")}:
        return value in _STANDARD_FONTS
    if (tag, key) == (_DRAW + "ln", "w") or key in _HWP_NUMERIC_ATTRIBUTES.get(tag, ()):
        return _INTEGER.fullmatch(value) is not None
    if key.startswith(_W):
        attribute = key[len(_W) :]
        if attribute in _WORD_DIMENSIONS.get(tag, ()):
            return _INTEGER.fullmatch(value) is not None
        if (tag, attribute) == (_W + "compatSetting", "uri"):
            return value == "http://schemas.microsoft.com/office/word"
        if tag in {_W + "themeFontLang", _W + "lang"} and attribute in {"val", "eastAsia", "bidi"}:
            return re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", value) is not None
    return value in _STYLE_ENUMS.get((tag, key), ())


def _inspect_cell_value(
    node: etree._Element,
    text: str,
    transform: Transform,
    inspect_structure: InspectStructure,
    grouped_styles: set[str],
) -> bool:
    parent = node.getparent()
    if node.tag != _X + "v" or parent is None or parent.tag != _X + "c":
        return False
    cell_type = parent.get("t", "n")
    if (cell_type == "s" and re.fullmatch(r"[0-9]{1,7}", text)) or (
        cell_type == "b" and text in {"0", "1"}
    ):
        inspect_structure(text)
    elif cell_type == "n" and parent.get("s") in grouped_styles and _EXCEL_INTEGER.fullmatch(text):
        # Check the raw number for identifiers and the displayed number for NER.
        inspect_structure(text)
        transform(f"{int(text):,}", False)
    else:
        editable = cell_type == "str" and parent.find(_X + "f") is None
        if edits := transform(text, editable, separators=_excel_text_separators(text)):
            node.text = _apply(text, edits)
    return True


def _inspect_numeric_cell(
    node: etree._Element,
    grouped_styles: set[str],
    format_refs: excel_catalogue.FormatReferences,
    transform_number: excel_numbers.NumberTransform | None,
    column_style: str | None,
    excel: _ExcelPackage,
    part: str,
    labels: excel_numbers.IdentifierLabel,
    *,
    surrogate: bool,
) -> None:
    parent = node.getparent()
    if len(node) or len(parent.findall(_X + "v")) != 1 or parent.find(_X + "is") is not None:
        raise FileProtectionError("검사할 수 없는 SpreadsheetML 숫자 셀입니다.")
    if node.text is None:
        return
    canonical = excel_catalogue.exact_decimal(node.text)
    if canonical is None or node.attrib:
        raise FileProtectionError("검사할 수 없는 SpreadsheetML 숫자 셀입니다.")
    if transform_number is None:
        return
    cache = not surrogate and parent.find(_X + "f") is not None
    if cache:
        excel.cached_values.append(node)
    style = parent.get("s")
    styles = (
        (style,)
        if style is not None
        else ("0", parent.getparent().get("s", "0"), column_style or "0")
    )
    codes = format_refs.display_codes(styles)

    def views(raw: str, normalized: str) -> excel_numbers.NumericCell:
        return excel_numbers.cell_views(
            raw,
            normalized,
            codes,
            grouped=style in grouped_styles,
            editable=_standalone_cell_value(node, parent),
            explicit="t" in parent.attrib,
            labels=labels,
            cache=cache,
        )

    number = views(node.text, canonical)
    if (action := transform_number(number)) and (action.clear_cache or action.token):
        excel.recalculate = True
        if action.clear_cache:
            excel.protected_caches.append((part, parent))
        if action.token:
            sheet = excel.worksheets[part]
            if (
                action.protected is not None
                and sheet.positions.get(parent) in sheet.sum_inputs
                and len(parent) == 1
                and all(
                    (fmt := excel_syntax.format_text(code)) and fmt.ordinary_display
                    for code in codes
                )
            ):
                replacement = excel_sheet.SURROGATE_VALUE
                if canonical != replacement and not action.protected(
                    views(replacement, replacement)
                ):
                    sheet.surrogates[parent] = action.token
            parent.set("t", "str")
            node.text = action.token


def _inspect_text_cache(
    node: etree._Element,
    transform_number: excel_numbers.NumberTransform,
    excel: _ExcelPackage,
    part: str,
    labels: excel_numbers.IdentifierLabel,
) -> None:
    if len(node) or node.attrib:
        raise _unsupported()
    excel.cached_values.append(node)
    if not node.text:
        return
    alternatives, identifier = excel_numbers.identifier_views(node.text.strip(), labels=labels)
    action = transform_number(
        excel_numbers.NumericCell(
            node.text, alternatives, (node.text,), identifier, False, False, False, True
        )
    )
    if action and action.clear_cache:
        excel.recalculate = True
        excel.protected_caches.append((part, node.getparent()))


def _standalone_cell_value(node: etree._Element, cell: etree._Element) -> bool:
    return (
        not node.attrib
        and len(node) == 0
        and all(child is node or child.tag == _X + "extLst" for child in cell)
    )


def _inspect_number_token(
    node: etree._Element, cell: etree._Element, transform: Transform, explicit: bool
) -> None:
    if not _standalone_cell_value(node, cell):
        transform(node.text, False)
        return
    if edits := transform(node.text, True, number_token=True):
        value = _apply(node.text, edits)
        if excel_catalogue.exact_decimal(value) is None:
            raise FileProtectionError("검사할 수 없는 SpreadsheetML 숫자 복원 값입니다.")
        node.text = value
        if explicit:
            cell.set("t", "n")
        else:
            del cell.attrib["t"]


def _inspect_typed_value(
    value: str,
    inspect_structure: InspectStructure,
    *,
    exact: bool = False,
    labels: excel_numbers.IdentifierLabel = excel_numbers.IdentifierLabel.NONE,
) -> None:
    alternatives, identifier = excel_numbers.identifier_views(value, labels=labels)
    inspect_structure(value, value=True, sensitive=identifier, exact=exact, path_value=True)
    for alternate in alternatives:
        inspect_structure(alternate, value=True, exact=exact, path_value=True)


def _inspect_word_value(
    node: etree._Element,
    key: str,
    value: str,
    inspect_structure: InspectStructure,
    labels: excel_numbers.IdentifierLabel,
) -> None:
    _inspect_typed_value(value, inspect_structure, labels=labels)
    digits = value.removeprefix("-")
    if not digits.isascii() or not digits.isdecimal():
        return
    limit = word_catalogue.measurement_limit(node, key)
    if word_catalogue.calendar_date(value) or word_catalogue.calendar_date(digits.lstrip("0")):
        raise FileProtectionError("문서 구조 속성에 날짜 형태의 값이 있습니다.")
    if len(digits) >= 9 or (limit is not None and int(digits) > limit):
        inspect_structure(value, unrecognized=True, value=True, path_value=True)


def _inspect_structural_guid(value: str, inspect_structure: InspectStructure) -> None:
    views = [value, value[1:-1].replace("-", "")]
    if sequence := _EXCEL_SEQUENCE_UID.fullmatch(value):
        views.append(sequence[1])
    for view in views:
        inspect_structure(view, term_only=True, value=True, path_value=True)


def _inspect_tint(value: str, inspect_structure: InspectStructure) -> None:
    whole, _, fraction = value.partition(".")
    if not re.fullmatch(r"[0-9]{9,64}", fraction):
        _inspect_typed_value(value, inspect_structure)
        return
    inspect_structure(value, term_only=True, value=True, path_value=True)
    _inspect_typed_value(whole, inspect_structure)
    if len(fraction) == 13 or (
        fraction.startswith(("0", "82"))
        and len(fraction) <= 13
        and excel_numbers.identifier_views(fraction)[1]
    ):
        _inspect_typed_value(fraction, inspect_structure)


class _ExcelPackage:
    def __init__(
        self, workbook: etree._Element, relations: etree._Element | None, parts: set[str]
    ) -> None:
        self.workbook = workbook
        self.sheets = {
            node.attrib["name"].casefold()
            for node in workbook.iterfind(f"{_X}sheets/{_X}sheet")
            if "name" in node.attrib
        }
        self.names = {
            node.attrib["name"].casefold()
            for node in workbook.iterfind(f"{_X}definedNames/{_X}definedName")
            if "name" in node.attrib
            and node.text
            and excel_syntax.formula_text(node.text, self.sheets, set()) is not None
        }
        self.sheet_parts = _worksheet_parts(workbook, relations, parts)
        self.shared_strings_bound = _bound_shared_strings(relations)
        self.worksheets: dict[str, excel_sheet.Worksheet] = {}
        self.shared_root: etree._Element | None = None
        self.original_shared_text: tuple[str, ...] = ()
        self.cached_values: list[etree._Element] = []
        self.protected_caches: list[tuple[str, etree._Element]] = []
        self.recalculate = False

    def finalize(self) -> None:
        if not self.recalculate:
            return
        shared_strings = (
            excel_sheet.shared_text(self.shared_root)
            if self.protected_caches and self.shared_strings_bound
            else ()
        )
        for part, cell in self.protected_caches:
            formulas = cell.findall(_X + "f")
            parsed = None
            if len(formulas) == 1 and formulas[0].text:
                parsed = excel_syntax.formula_text(formulas[0].text, self.sheets, self.names)
            if parsed is None or not excel_sheet.dependencies_masked(
                part,
                parsed,
                worksheets=self.worksheets,
                sheet_parts=self.sheet_parts,
                sheets=self.sheets,
                defined_names=self.names,
                shared_strings=shared_strings,
            ):
                raise FileProtectionError(
                    "수식 캐시의 보호값을 만드는 입력을 안전하게 가릴 수 없습니다."
                )
        for cache in self.cached_values:
            parent = cache.getparent()
            parent.remove(cache)
        for worksheet in self.worksheets.values():
            for cell, token in worksheet.surrogates.items():
                excel_sheet.write_surrogate(cell, token)
        props = self.workbook.findall(_X + "calcPr")
        if len(props) > 1:
            raise _unsupported()
        if props:
            calculation = props[0]
        else:
            calculation = etree.Element(_X + "calcPr")
            successors = {
                _X + name
                for name in (
                    "oleSize",
                    "customWorkbookViews",
                    "pivotCaches",
                    "smartTagPr",
                    "smartTagTypes",
                    "webPublishing",
                    "fileRecoveryPr",
                    "webPublishObjects",
                    "extLst",
                )
            }
            after = next((node for node in self.workbook if node.tag in successors), None)
            if after is None:
                self.workbook.append(calculation)
            else:
                after.addprevious(calculation)
        calculation.set("fullCalcOnLoad", "1")


def _worksheet_parts(
    workbook: etree._Element, relations: etree._Element | None, parts: set[str]
) -> dict[str, str]:
    targets: dict[str, str] = {}
    if relations is None or relations.tag != "{" + _PACKAGE_REL + "}Relationships":
        return targets
    ids = set()
    for relation in relations.findall("{" + _PACKAGE_REL + "}Relationship"):
        identifier = relation.get("Id", "")
        if identifier in ids:
            return {}
        ids.add(identifier)
        if (
            _ID.fullmatch(identifier) is None
            or relation.get("Type") != _OFFICE_REL + "/worksheet"
            or relation.get("TargetMode", "Internal") != "Internal"
        ):
            continue
        target = relation.get("Target", "")
        target = target[1:] if target.startswith("/") else "xl/" + target
        if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", target) and target in parts:
            targets[identifier] = target
    sheets = {}
    used_parts = set()
    for node in workbook.iterfind(f"{_X}sheets/{_X}sheet"):
        name = node.get("name", "").casefold()
        part = targets.get(node.get("{" + _OFFICE_REL + "}id", ""))
        if not name or part is None or name in sheets or part in used_parts:
            return {}
        sheets[name] = part
        used_parts.add(part)
    return sheets


def _bound_shared_strings(relations: etree._Element | None) -> bool:
    if relations is None or relations.tag != "{" + _PACKAGE_REL + "}Relationships":
        return False
    candidates = [
        relation
        for relation in relations.findall("{" + _PACKAGE_REL + "}Relationship")
        if relation.get("Type") == _OFFICE_REL + "/sharedStrings"
    ]
    if len(candidates) != 1:
        return False
    relation = candidates[0]
    return relation.get("TargetMode", "Internal") == "Internal" and relation.get("Target") in {
        "sharedStrings.xml",
        "/xl/sharedStrings.xml",
    }


def _inspect_formula(
    text: str,
    excel: _ExcelPackage,
    transform: Transform,
    inspect_structure: InspectStructure,
    *,
    allow_union: bool = False,
) -> None:
    parsed = excel_syntax.formula_text(text, excel.sheets, excel.names, allow_union=allow_union)
    if parsed is None:
        raise _unsupported()
    for literal in parsed.literals:
        if literal:
            transform(literal, False)
            _inspect_typed_value(literal, inspect_structure)
    for number in parsed.numbers:
        canonical = excel_catalogue.exact_decimal(number)
        if canonical is None:
            raise _unsupported()
        _inspect_typed_value(number, inspect_structure)
        if canonical != number:
            _inspect_typed_value(canonical, inspect_structure)


def _inspect_number_format(
    code: str, transform: Transform, inspect_structure: InspectStructure
) -> None:
    parsed = excel_syntax.format_text(code)
    if parsed is None:
        transform(code, False)
        return
    inspect_structure(code, term_only=True, value=True)
    for literal in parsed.literals:
        transform(literal, False)
        _inspect_typed_value(literal, inspect_structure)


def _serialize_xml(root: etree._Element) -> bytes:
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def _worksheet_column_styles(root: etree._Element) -> dict[int, str]:
    result: dict[int, str] = {}
    for col in root.iterfind(f"{_X}cols/{_X}col"):
        if (style := col.get("style")) is None:
            continue
        columns = excel_catalogue.column_style_range(col)
        if columns is None or any(column in result for column in columns):
            raise FileProtectionError("검사할 수 없는 SpreadsheetML 열 스타일입니다.")
        result.update(dict.fromkeys(columns, style))
    return result


def _remove_word_document_ids(
    settings: etree._Element, inspect_structure: InspectStructure
) -> tuple[str, ...]:
    ids = []
    for uri in (word_catalogue.W14, word_catalogue.W15):
        nodes = list(settings.iter(uri + "docId"))
        if not nodes:
            continue
        node = nodes[0]
        value = node.get(uri + "val", "")
        views = (
            word_catalogue.guid(value)
            if uri == word_catalogue.W15
            else word_catalogue.paragraph_id(value)
        )
        if (
            len(nodes) != 1
            or settings.tag != _W + "settings"
            or node.getparent() is not settings
            or len(node)
            or len(node.attrib) != 1
            or (node.text or "").strip()
            or (node.tail or "").strip()
            or not views
            or (uri == word_catalogue.W14 and int(value, 16) == 0)
        ):
            raise _unsupported("word/settings.xml")
        for view in views:
            inspect_structure(view, term_only=True, value=True, path_value=True)
        ids.append(value)
        if uri == word_catalogue.W15:
            guid = value[1:-1]
            first, *_, last = guid.split("-")
            ids.extend((guid, guid.replace("-", ""), first, last))
        settings.remove(node)
    return tuple(ids)


def _remove_excel_revision(
    workbook: etree._Element, inspect_structure: InspectStructure
) -> tuple[str, ...]:
    revisions = workbook.findall(excel_catalogue.REVISION_TAG)
    if not revisions:
        return ()
    revision = revisions[0]
    identifiers = excel_catalogue.revision_identifiers(revision)
    if len(revisions) != 1 or identifiers is None:
        raise FileProtectionError("검사할 수 없는 SpreadsheetML 저장 식별자입니다.")
    path = excel_catalogue.catalogue_path("xl/workbook.xml", revision)
    refs = excel_catalogue.FormatReferences(None)
    for key, value in revision.attrib.items():
        if key == "documentId":
            continue
        views = excel_catalogue.typed_attribute(path, revision, key, value, refs)
        if not views:
            raise FileProtectionError("검사할 수 없는 SpreadsheetML 저장 식별자입니다.")
        for view in views:
            if excel_catalogue.is_revision_attribute_name(path, key):
                inspect_structure(view, term_only=True)
            else:
                _inspect_typed_value(view, inspect_structure)
    # MS-XLSX §2.4.72 requires non-Excel writers to omit this runtime metadata.
    workbook.remove(revision)
    return identifiers


def _parse_xml(raw: bytes, name: str) -> etree._Element:
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    root = etree.fromstring(raw, parser)
    expected = _REQUIRED_ROOTS.get(name)
    if root.getroottree().docinfo.doctype or (expected is not None and root.tag != expected):
        raise _unsupported()
    return root


def _core_author_values(properties: etree._Element) -> list[str]:
    authors = []
    for node in properties.iter(*_CORE_AUTHOR_FIELDS):
        if node.getparent() is not properties or len(node):
            raise _unsupported()
        if value := (node.text or "").strip():
            authors.append(value)
    return authors


def _application_value(properties: etree._Element) -> str:
    if properties.tag == _EXTENDED_PROPS + "Properties":
        fields = properties.findall(_EXTENDED_PROPS + "Application")
        if len(fields) == 1 and not len(fields[0]):
            return fields[0].text or ""
    return ""


def _standard_application(text: str) -> bool:
    product, separator, version = normalize("NFKC", text).casefold().partition("/")
    return " ".join(product.split()) in OFFICE_GENERATORS and (
        not separator or re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", version.strip()) is not None
    )


def _require_metadata_leaf(
    node: etree._Element, attributes: set[str], *, allow_text: bool = False
) -> None:
    if (
        len(node)
        or set(node.attrib) - attributes
        or (not allow_text and (node.text or "").strip())
        or (node.tail or "").strip()
        or any(parent.get(_XML_BASE) is not None for parent in node.iterancestors())
    ):
        raise _unsupported()


class _XlsxOptionalParts(NamedTuple):
    cell_metadata_id: str | None = None
    dynamic_cell_metadata: bool | None = None
    label_ids: frozenset[str] = frozenset()

    def check_label_ids(self, xml: bytes, root: etree._Element) -> None:
        if not self.label_ids:
            return
        for view in (xml.decode("utf-8"), "".join(root.itertext())):
            if any(
                match[1].replace("-", "") in self.label_ids
                for match in _LABEL_GUID.finditer(view.casefold())
            ):
                raise _unsupported()


def _optional_relationship(
    root: etree._Element, targets: set[str], relation_type: str
) -> etree._Element:
    candidates = [
        entry
        for entry in root
        if entry.get("Type") == relation_type or entry.get("Target") in targets
    ]
    if root.tag != "{" + _PACKAGE_REL + "}Relationships" or len(candidates) != 1:
        raise _unsupported()
    relationship = candidates[0]
    _require_metadata_leaf(relationship, {"Type", "Target", "TargetMode", "Id"})
    rel_id = relationship.get("Id", "")
    if (
        relationship.tag != "{" + _PACKAGE_REL + "}Relationship"
        or relationship.get("Type") != relation_type
        or relationship.get("Target") not in targets
        or relationship.get("TargetMode", "Internal") != "Internal"
        or not _ID.fullmatch(rel_id)
        or any(entry is not relationship and entry.get("Id") == rel_id for entry in root.iter())
    ):
        raise _unsupported()
    return relationship


def _optional_declarations(
    root: etree._Element, name: str, content_type: str, extension: str | None
) -> list[etree._Element]:
    part_name = "/" + name
    candidates = [
        entry
        for entry in root
        if entry.get("PartName") == part_name
        or (extension is None and entry.get("ContentType") == content_type)
        or (extension is not None and entry.get("Extension", "").casefold() == extension)
    ]
    if not candidates or len(candidates) != len({entry.tag for entry in candidates}):
        raise _unsupported()
    content_ns = "{" + _CONTENT_TYPES + "}"
    for declaration in candidates:
        if declaration.tag == content_ns + "Default" and extension is not None:
            _require_metadata_leaf(declaration, {"Extension", "ContentType"})
            if declaration.get("Extension") != extension:
                raise _unsupported()
        elif declaration.tag == content_ns + "Override":
            _require_metadata_leaf(declaration, {"PartName", "ContentType"})
            if declaration.get("PartName") != part_name:
                raise _unsupported()
        else:
            raise _unsupported()
        if declaration.get("ContentType") != content_type:
            raise _unsupported()
    return candidates


def _xlsx_thumbnail_matches(raw: bytes, extension: str) -> bool:
    match extension:
        case "png":
            return raw.startswith(b"\x89PNG\r\n\x1a\n")
        case "jpeg" | "jpg":
            return raw.startswith(b"\xff\xd8\xff") and raw.rstrip(b"\0").endswith(b"\xff\xd9")
        case "emf":
            return len(raw) >= 88 and raw[:4] == b"\x01\x00\x00\x00" and raw[40:44] == b" EMF"
        case "wmf":
            header = raw[22:] if raw.startswith(b"\xd7\xcd\xc6\x9a") else raw
            return len(header) >= 18 and header[:4] in {b"\x01\x00\x09\x00", b"\x02\x00\x09\x00"}
    return False


def _xlsx_metadata_children(
    element: etree._Element, attributes: dict[str, str], *children: str
) -> list[etree._Element]:
    if (
        dict(element.attrib) != attributes
        or (element.text or "").strip()
        or (element.tail or "").strip()
        or tuple(child.tag for child in element) != children
    ):
        raise _unsupported()
    return list(element)


def _xlsx_dynamic_cell_metadata(root: etree._Element) -> bool | None:
    if root.tag != _X + "metadata":
        raise _unsupported()
    if len(root) == 0:
        _xlsx_metadata_children(root, {})
        return None
    types, future, records = _xlsx_metadata_children(
        root, {}, _X + "metadataTypes", _X + "futureMetadata", _X + "cellMetadata"
    )
    (metadata_type,) = _xlsx_metadata_children(types, {"count": "1"}, _X + "metadataType")
    required = {"name": "XLDAPR", "minSupportedVersion": "120000", "cellMeta": "1"}
    attributes = dict(metadata_type.attrib)
    if any(attributes.pop(key, None) != value for key, value in required.items()) or any(
        key not in _XLSX_DYNAMIC_TYPE_FLAGS or value not in _XML_BOOL
        for key, value in attributes.items()
    ):
        raise _unsupported()
    _require_metadata_leaf(metadata_type, set(metadata_type.attrib))
    (future_record,) = _xlsx_metadata_children(future, {"name": "XLDAPR", "count": "1"}, _X + "bk")
    (extensions,) = _xlsx_metadata_children(future_record, {}, _X + "extLst")
    (extension,) = _xlsx_metadata_children(extensions, {}, _X + "ext")
    (properties,) = _xlsx_metadata_children(
        extension, {"uri": "{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}"}, _XLSX_DYNAMIC
    )
    _require_metadata_leaf(properties, {"fDynamic", "fCollapsed"})
    dynamic, collapsed = properties.get("fDynamic"), properties.get("fCollapsed")
    if (
        dynamic not in _XML_BOOL
        or collapsed not in _XML_BOOL
        or (dynamic in _XML_FALSE and collapsed not in _XML_FALSE)
    ):
        raise _unsupported()
    (record,) = _xlsx_metadata_children(records, {"count": "1"}, _X + "bk")
    (reference,) = _xlsx_metadata_children(record, {}, _X + "rc")
    _xlsx_metadata_children(reference, {"t": "1", "v": "0"})
    return dynamic not in _XML_FALSE


def _canonical_xlsx_metadata(root: etree._Element) -> etree._Element:
    nsmap = {None: _X[1:-1], "xda": _XLSX_DYNAMIC_NS} if len(root) else {None: _X[1:-1]}
    output = etree.Element(root.tag, nsmap=nsmap)
    nodes = {root: output}
    for node in root.iterdescendants():
        nodes[node] = etree.SubElement(
            nodes[node.getparent()], node.tag, attrib=dict(sorted(node.attrib.items()))
        )
    return output


def _xlsx_inactive_label_ids(root: etree._Element) -> frozenset[str]:
    if root.tag != _XLSX_LABEL_NS + "labelList" or root.attrib or (root.text or "").strip():
        raise _unsupported()
    identifiers = set()
    for label in root:
        if label.tag != _XLSX_LABEL_NS + "label":
            raise _unsupported()
        _require_metadata_leaf(label, {"id", "siteId", "enabled", "method", "removed"})
        if (
            label.get("enabled") not in _XML_FALSE
            or label.get("method") not in {"Standard", "Privileged"}
            or label.get("removed") not in _XML_BOOL
        ):
            raise _unsupported()
        for field in ("id", "siteId"):
            value = label.get(field, "")
            if not _GUID.fullmatch(value):
                raise _unsupported()
            identifiers.add(value[1:-1].replace("-", "").casefold())
    return frozenset(identifiers)


def _prepare_xlsx_optional_parts(
    read: Callable[[str], bytes],
    names: set[str],
    roots: dict[str, etree._Element],
    parts: set[str],
) -> _XlsxOptionalParts:
    if len(parts - {SHEET_METADATA, _XLSX_LABEL}) > 1:
        raise _unsupported()
    types = roots["[Content_Types].xml"] = _parse_xml(
        read("[Content_Types].xml"), "[Content_Types].xml"
    )
    cell_metadata_id = None
    dynamic_cell_metadata = None
    label_ids: frozenset[str] = frozenset()
    for name in sorted(parts):
        rels_name, relation_type, content_type = _XLSX_OPTIONAL_PARTS[name]
        if rels_name not in names:
            raise _unsupported()
        if rels_name not in roots:
            roots[rels_name] = _parse_xml(read(rels_name), rels_name)
        rels = roots[rels_name]
        relative = name.removeprefix("xl/") if name == SHEET_METADATA else name
        relationship = _optional_relationship(rels, {relative, "/" + name}, relation_type)
        extension = name.rsplit(".", 1)[1] if relation_type == _XLSX_THUMB_REL else None
        declarations = _optional_declarations(types, name, content_type, extension)
        raw = read(name)
        if name == SHEET_METADATA:
            cell_metadata_id = relationship.attrib["Id"]
            metadata = _parse_xml(raw, name)
            dynamic_cell_metadata = _xlsx_dynamic_cell_metadata(metadata)
            roots[name] = _canonical_xlsx_metadata(metadata)
            continue
        if name == _XLSX_LABEL:
            label_ids = _xlsx_inactive_label_ids(_parse_xml(raw, name))
        elif extension is None or not _xlsx_thumbnail_matches(raw, extension):
            raise _unsupported()
        rels.remove(relationship)
        for declaration in declarations:
            types.remove(declaration)
    return _XlsxOptionalParts(cell_metadata_id, dynamic_cell_metadata, label_ids)


def _check_xlsx_optional_references(
    root: etree._Element, name: str, optional: _XlsxOptionalParts
) -> None:
    if name.endswith(".rels"):
        workbook_rels = _XLSX_OPTIONAL_PARTS[SHEET_METADATA][0]
        for node in root.iter():
            relation = node.get("Type", "")
            target = node.get("Target", "")
            if (
                name == workbook_rels
                and optional.cell_metadata_id is not None
                and node.get("Id") == optional.cell_metadata_id
                and node.getparent() is root
                and node.tag == "{" + _PACKAGE_REL + "}Relationship"
                and relation == _XLSX_METADATA_REL
                and target in {"metadata.xml", "/" + SHEET_METADATA}
            ):
                continue
            if relation.casefold() in _XLSX_OPTIONAL_RELS or (
                optional.cell_metadata_id is not None
                and PurePosixPath(target).name.casefold() == "metadata.xml"
            ):
                raise _unsupported()
    elif name == "[Content_Types].xml":
        image_defaults: set[str] = set()
        for node in root.iter():
            extension = node.get("Extension", "").casefold()
            mime = node.get("ContentType", "").casefold()
            if (
                node.tag == "{" + _CONTENT_TYPES + "}Default"
                and set(node.attrib) == {"Extension", "ContentType"}
                and _XLSX_THUMB_TYPES.get(extension) == mime
            ):
                _require_metadata_leaf(node, {"Extension", "ContentType"})
                if extension in image_defaults:
                    raise _unsupported()
                image_defaults.add(extension)
            elif (
                optional.cell_metadata_id is not None
                and node.getparent() is root
                and node.tag == "{" + _CONTENT_TYPES + "}Override"
                and dict(node.attrib)
                == {
                    "PartName": "/" + SHEET_METADATA,
                    "ContentType": _XLSX_METADATA_TYPE,
                }
            ):
                continue
            elif mime in _XLSX_OPTIONAL_TYPES or extension in _XLSX_THUMB_TYPES:
                raise _unsupported()
    elif name == "xl/workbook.xml" and optional.cell_metadata_id is not None:
        if any(
            key.startswith("{" + _OFFICE_REL + "}") and optional.cell_metadata_id in value.split()
            for node in root.iter()
            for key, value in node.attrib.items()
        ):
            raise _unsupported()
    elif name == "docProps/custom.xml":
        if any(
            normalize("NFKC", node.get("name", "")).strip().casefold().startswith("msip_label_")
            for node in root.iter()
        ):
            raise _unsupported()
    elif name.startswith("xl/worksheets/"):
        metadata_cells: set[str] = set()
        for cell in root.iter():
            metadata_attrs = {key for key in cell.attrib if key.rsplit("}", 1)[-1] in {"cm", "vm"}}
            if not metadata_attrs:
                continue
            if optional.dynamic_cell_metadata is None or metadata_attrs != {"cm"}:
                raise _unsupported(SHEET_METADATA)
            validate_sheet_metadata_cell(cell, dynamic=optional.dynamic_cell_metadata)
            metadata_cells.add(cell.attrib["r"])
        if metadata_cells:
            remaining_addresses = metadata_cells.copy()
            for cell in root.iter(_X + "c"):
                address = cell.get("r")
                if address in remaining_addresses:
                    remaining_addresses.remove(address)
                elif address in metadata_cells:
                    raise _unsupported(SHEET_METADATA)


_EFFECTS = "word/stylesWithEffects.xml"
_BIB_SOURCE = "customXml/item1.xml"
_BIB_PROPS = "customXml/itemProps1.xml"
_BIB_RELS = "customXml/_rels/item1.xml.rels"
_BIB_PARTS = {_BIB_SOURCE, _BIB_PROPS, _BIB_RELS}
_WORD_OPTIONAL = {_EFFECTS, *_BIB_PARTS}


def _strip_word_optional(names: set[str], root_for: Callable[[str], etree._Element]) -> set[str]:
    removed = names & _WORD_OPTIONAL
    if not removed:
        return removed
    rel_name = "word/_rels/document.xml.rels"
    if rel_name not in names:
        raise _unsupported()
    rels = root_for(rel_name)
    types = root_for("[Content_Types].xml")
    document = root_for("word/document.xml")

    def remove_link(target: str, kind: str) -> None:
        edge = _optional_relationship(rels, {target}, kind)
        if any(
            key.startswith("{" + _OFFICE_REL + "}") and edge.get("Id") in value.split()
            for node in document.iter()
            for key, value in node.attrib.items()
        ):
            raise _unsupported()
        rels.remove(edge)

    if _EFFECTS in removed:
        if (
            "word/styles.xml" not in names
            or root_for(_EFFECTS).tag != _W + "styles"
            or root_for("word/styles.xml").tag != _W + "styles"
        ):
            raise _unsupported()
        _optional_relationship(rels, {"styles.xml", "/word/styles.xml"}, _OFFICE_REL + "/styles")
        _optional_declarations(
            types,
            "word/styles.xml",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml",
            None,
        )
        remove_link(
            "stylesWithEffects.xml",
            "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects",
        )
        for entry in _optional_declarations(
            types, _EFFECTS, "application/vnd.ms-word.stylesWithEffects+xml", None
        ):
            types.remove(entry)
    if _BIB_PARTS & removed:
        if not removed >= _BIB_PARTS:
            raise _unsupported()
        bib = _OOXML + "officeDocument/2006/bibliography"
        ds = "{" + _OFFICE_REL.rsplit("/", 1)[0] + "/customXml}"
        item = root_for(_BIB_SOURCE)
        _require_metadata_leaf(item, {"SelectedStyle", "StyleName"})
        if item.tag != "{" + bib + "}Sources" or dict(item.attrib) != {
            "SelectedStyle": r"\APA.XSL",
            "StyleName": "APA",
        }:
            raise _unsupported()
        props = root_for(_BIB_PROPS)
        if not (
            props.tag == ds + "datastoreItem"
            and set(props.attrib) == {ds + "itemID"}
            and re.fullmatch(
                r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}",
                props.get(ds + "itemID", ""),
            )
            and len(props) == 1
            and props[0].tag == ds + "schemaRefs"
            and not props[0].attrib
            and len(props[0]) == 1
            and props[0][0].tag == ds + "schemaRef"
            and not len(props[0][0])
            and dict(props[0][0].attrib) == {ds + "uri": bib}
            and all(not t.strip() for t in props.itertext())
        ):
            raise _unsupported()
        for name in names:
            if word_catalogue.is_story(name) and any(
                etree.QName(n).localname == "dataBinding" for n in root_for(name).iter()
            ):
                raise _unsupported()
        links = root_for(_BIB_RELS)
        if len(links) != 1 or links.attrib or (links.text or "").strip():
            raise _unsupported()
        _optional_relationship(links, {"itemProps1.xml"}, _OFFICE_REL + "/customXmlProps")
        remove_link("../customXml/item1.xml", _OFFICE_REL + "/customXml")
        for entry in _optional_declarations(
            types,
            _BIB_PROPS,
            "application/vnd.openxmlformats-officedocument.customXmlProperties+xml",
            None,
        ):
            types.remove(entry)
    return removed


def _safe_word_field(
    name: str, node: etree._Element, references: word_catalogue.References
) -> bool:
    if node.tag == _W + "fldSimple":
        return bool(
            word_catalogue.is_story(name)
            and name.startswith("word/")
            and node.getparent() is not None
            and node.getparent().tag == _W + "p"
            and set(node.attrib) == {_W + "instr"}
            and re.fullmatch(
                r" *(?:PAGE|NUMPAGES|FILENAME)(?: +\\\* +MERGEFORMAT)? *",
                node.get(_W + "instr", ""),
            )
            and len(node)
            and all(
                r.tag == _W + "r"
                and len(r.findall(_W + "t")) == 1
                and all(c.tag in {_W + "t", _W + "rPr"} for c in r)
                for r in node
            )
        )
    if (
        node.tag != "{" + _MARKUP_COMPAT + "}AlternateContent"
        or name != "word/numbering.xml"
        or not references.numbering_bound
    ):
        return False
    mc = "{" + _MARKUP_COMPAT + "}"
    return (
        tuple(n.tag for n in node.iterancestors())
        == (_W + "lvl", _W + "abstractNum", _W + "numbering")
        and not node.attrib
        and len(node) == 2
        and all(not (n.text or "").strip() and not (n.tail or "").strip() for n in node.iter())
        and node[0].tag == mc + "Choice"
        and dict(node[0].attrib) == {"Requires": "w14"}
        and node[0].nsmap.get("w14") == _WORD_2010
        and node[1].tag == mc + "Fallback"
        and not node[1].attrib
        and all(len(n) == 1 and n[0].tag == _W + "numFmt" and not len(n[0]) for n in node)
        and set(node[0][0].attrib) == {_W + "val", _W + "format"}
        and node[0][0].get(_W + "val") == "custom"
        and dict(node[1][0].attrib) == {_W + "val": "decimal"}
    )


def _remove_word_people(
    source: ZipFile, names: set[str]
) -> tuple[dict[str, etree._Element], list[str], list[str]]:
    rels_name = "word/_rels/document.xml.rels"
    types_name = "[Content_Types].xml"
    document_name = "word/document.xml"
    if rels_name not in names:
        raise _unsupported()
    roots = {
        name: _parse_xml(source.read(name), name) for name in (rels_name, types_name, document_name)
    }
    rels = roots[rels_name]
    types = roots[types_name]
    targets = {"people.xml", "/" + _WORD_PEOPLE}
    relationships = [
        entry
        for entry in rels
        if entry.get("Type") == _WORD_PEOPLE_REL or entry.get("Target") in targets
    ]
    overrides = [
        entry
        for entry in types
        if entry.get("ContentType") == _WORD_PEOPLE_TYPE
        or entry.get("PartName") == "/" + _WORD_PEOPLE
    ]
    if (
        rels.tag != "{" + _PACKAGE_REL + "}Relationships"
        or len(relationships) != 1
        or len(overrides) != 1
    ):
        raise _unsupported()

    relationship, override = relationships[0], overrides[0]
    _require_metadata_leaf(relationship, {"Type", "Target", "TargetMode", "Id"})
    _require_metadata_leaf(override, {"PartName", "ContentType"})
    rel_id = relationship.get("Id", "")
    if (
        relationship.tag != "{" + _PACKAGE_REL + "}Relationship"
        or relationship.get("Type") != _WORD_PEOPLE_REL
        or relationship.get("Target") not in targets
        or relationship.get("TargetMode", "Internal") != "Internal"
        or not _ID.fullmatch(rel_id)
        or any(entry is not relationship and entry.get("Id") == rel_id for entry in rels.iter())
        or override.tag != "{" + _CONTENT_TYPES + "}Override"
        or override.get("PartName") != "/" + _WORD_PEOPLE
        or override.get("ContentType") != _WORD_PEOPLE_TYPE
    ):
        raise _unsupported()
    # The people relationship is implicit. An explicit use cannot survive its removal.
    if any(
        key.startswith("{" + _OFFICE_REL + "}") and rel_id in value.split()
        for element in roots[document_name].iter()
        for key, value in element.attrib.items()
    ):
        raise _unsupported()

    people = _parse_xml(source.read(_WORD_PEOPLE), _WORD_PEOPLE)
    word15 = "{" + _WORD_2012 + "}"
    ignorable = "{" + _MARKUP_COMPAT + "}Ignorable"
    prefixes = people.get(ignorable, "").split()
    if (
        set(people.attrib) - {ignorable}
        or (people.text or "").strip()
        or (ignorable in people.attrib and not prefixes)
        or any(
            not re.fullmatch(r"(?:w14|w15|w16(?:se|cid|cex|sdtdh|du|sdtfl)?|wp14)", prefix)
            or prefix not in _PREFIXES.get(people.nsmap.get(prefix, ""), ())
            for prefix in prefixes
        )
    ):
        raise _unsupported()
    authors = []
    account_ids = []
    for person in people:
        if (
            person.tag != word15 + "person"
            or set(person.attrib) != {word15 + "author"}
            or len(person) > 1
            or (person.text or "").strip()
            or (person.tail or "").strip()
        ):
            raise _unsupported()
        authors.append(person.get(word15 + "author", ""))
        for presence in person:
            if presence.tag != word15 + "presenceInfo" or set(presence.attrib) != {
                word15 + "providerId",
                word15 + "userId",
            }:
                raise _unsupported()
            _require_metadata_leaf(presence, {word15 + "providerId", word15 + "userId"})
            if presence.get(word15 + "providerId") not in _WORD_PRESENCE_PROVIDERS:
                raise _unsupported()
            account_ids.append(presence.get(word15 + "userId", ""))

    rels.remove(relationship)
    types.remove(override)
    return roots, authors, account_ids


def _remove_hwpx_author_metadata(package: etree._Element) -> dict[str, tuple[str, ...]]:
    opf = "{" + _OPF + "}"
    metadata = package.findall(opf + "metadata")
    entries = [
        entry
        for parent in metadata
        for entry in parent.findall(opf + "meta")
        if entry.get("name") in {"creator", "lastsaveby"}
    ]
    if not entries:
        return {}
    if len(metadata) != 1 or len({entry.get("name") for entry in entries}) != len(entries):
        raise _unsupported()
    removed = {}
    for entry in entries:
        _require_metadata_leaf(entry, {"name", "content"}, allow_text=True)
        if (entry.text or "").strip() and entry.get("content") not in {None, "text"}:
            raise _unsupported()
        content = entry.get("content", "")
        value = entry.text if entry.text is not None else "" if content == "text" else content
        removed[f"{_HWPX_PACKAGE}:{entry.get('name')}"] = (value,)
        metadata[0].remove(entry)
    return removed


def _remove_hwpx_preview_reference(
    root: etree._Element,
    path: str,
    path_key: str,
    mime_key: str,
    preview: str,
    mime_types: set[str],
    *,
    manifest_item: bool = False,
) -> str | None:
    entries = [node for node in root.findall(path) if node.get(path_key) == preview]
    if not entries:
        return None
    if len(entries) != 1:
        raise _unsupported()
    entry = entries[0]
    attributes = {path_key, mime_key}
    item_id = None
    if manifest_item:
        attributes.update({"id", "isEmbeded"})
        item_id = entry.get("id", "")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}", item_id) or entry.get(
            "isEmbeded"
        ) not in {None, "0", "1", "true", "false"}:
            raise _unsupported()
    _require_metadata_leaf(entry, attributes)
    if entry.get(mime_key) not in mime_types:
        raise _unsupported()
    entry.getparent().remove(entry)
    return item_id


def _remove_hwpx_preview(
    source: ZipFile,
    names: set[str],
    roots: dict[str, etree._Element],
    preview: str,
    mime_types: set[str],
) -> str | None:
    opf = "{" + _OPF + "}"
    ocf = "{" + _OCF + "}"
    odf = _ODF_MANIFEST
    container = roots.get(_HWPX_CONTAINER)
    if container is None:
        container = _parse_xml(source.read(_HWPX_CONTAINER), _HWPX_CONTAINER)
    rootfiles = container.findall(ocf + "rootfiles")
    rootfile_path = f"{ocf}rootfiles/{ocf}rootfile"
    if (
        len(rootfiles) != 1
        or sum(
            entry.get("full-path") == _HWPX_PACKAGE
            and entry.get("media-type") == "application/hwpml-package+xml"
            for entry in container.findall(rootfile_path)
        )
        != 1
    ):
        raise _unsupported()
    _remove_hwpx_preview_reference(
        container, rootfile_path, "full-path", "media-type", preview, mime_types
    )
    roots[_HWPX_CONTAINER] = container
    if _HWPX_MANIFEST in names:
        manifest = roots.get(_HWPX_MANIFEST)
        if manifest is None:
            manifest = _parse_xml(source.read(_HWPX_MANIFEST), _HWPX_MANIFEST)
        if manifest.tag != odf + "manifest":
            raise _unsupported()
        _remove_hwpx_preview_reference(
            manifest, odf + "file-entry", odf + "full-path", odf + "media-type", preview, mime_types
        )
        roots[_HWPX_MANIFEST] = manifest
    package = roots[_HWPX_PACKAGE]
    if len(package.findall(opf + "manifest")) != 1:
        raise _unsupported()
    return _remove_hwpx_preview_reference(
        package,
        f"{opf}manifest/{opf}item",
        "href",
        "media-type",
        preview,
        mime_types,
        manifest_item=True,
    )


def _grouped_integer_styles(root: etree._Element) -> set[str]:
    formats = root.findall(_X + "cellXfs")
    if (
        root.tag != _X + "styleSheet"
        or len(formats) != 1
        or any(
            re.fullmatch(r"\+?0*3", item.get("numFmtId", "").strip())
            for item in root.iterfind(f"{_X}numFmts/{_X}numFmt")
        )
    ):
        return set()
    # Excel's built-in number format 3 displays a grouped integer as #,##0.
    return {
        str(index)
        for index, style in enumerate(formats[0])
        if style.tag == _X + "xf"
        and style.get("numFmtId") == "3"
        and style.get("applyNumberFormat") in {"1", "true"}
    }


_HWP_CONTROLS = frozenset(_HP + name for name in ("tab", "lineBreak", "fieldBegin", "fieldEnd"))


def _inspect_hwpx_control_text(paragraph: etree._Element, transform: Transform) -> None:
    chunks = []
    separators = []
    offset = 0
    for node in paragraph.iterdescendants(_HP + "t", *_HWP_CONTROLS):
        if next(node.iterancestors(_HP + "p"), None) is not paragraph:
            continue
        if node.tag in _HWP_CONTROLS:
            separators.append((offset, offset))
            text = node.tail if node.getparent().tag == _HP + "t" else None
        else:
            text = node.text
        if text:
            chunks.append(text)
            offset += len(text)
    if separators:
        transform("".join(chunks), False, separators=tuple(separators), residue_only=True)


def _replace_group(nodes: list[etree._Element], transform: Transform) -> None:
    # VeilKit's Word adapter treats discretionary hyphens as zero-width, and
    # nonbreaking hyphens as literal hyphens in the logical text.
    runs = []
    run_boundaries = []
    view_boundaries = []
    previous_run = None
    field = None
    separators = []
    filename_spans = []
    phonetic = False
    offset = 0
    for node in nodes:
        if node.tag in _WORD_BREAKS:
            separators.append((offset, offset))
        elif node.tag in {_W + "t", _W + "delText"}:
            current_field = next(node.iterancestors(_W + "fldSimple"), None)
            if current_field is not field:
                separators.append((offset, offset))
                field = current_field
        if node.tag in _WORD_HYPHENS or node.tag in _WORD_BREAKS:
            if (
                len(node)
                or node.text
                or (node.tail and node.tail.strip())
                or (node.tag in _WORD_HYPHENS and node.attrib)
            ):
                raise _unsupported()
            text = _WORD_HYPHENS.get(node.tag, "")
        else:
            text = node.text or ""
        is_phonetic = node.tag == _X + "t" and node.getparent().tag == _X + "rPh"
        if offset and (phonetic or is_phonetic):
            run_boundaries.append(offset)
            if phonetic != is_phonetic:
                view_boundaries.append(offset)
                separators.append((offset, offset))
        if node.tag == _W + "t":
            run = node.getparent()
            if (
                previous_run is not None
                and run is not previous_run
                and any(r.attrib or r.find(_W + "rPr") is not None for r in (run, previous_run))
            ):
                run_boundaries.append(offset)
            previous_run = run
        if node.tag == _W + "ptab" and offset:
            run_boundaries.append(offset)
        if (
            node.tag == _W + "t"
            and text
            and any(
                field.get(_W + "instr", "").strip().split()[:1] == ["FILENAME"]
                for field in node.iterancestors(_W + "fldSimple")
            )
        ):
            filename_spans.append((offset, offset + len(text)))
            run_boundaries.extend((offset, offset + len(text)))
        phonetic = is_phonetic
        runs.append(text)
        offset += len(text)
    original = "".join(runs)
    # Phonetic text is a separate view of the base text. Scan both views as well as their join.
    if nodes and nodes[0].tag == _X + "t":
        separators.extend(_excel_text_separators(original))
    if not original or not (
        edits := transform(
            original,
            True,
            raw_spans=filename_spans,
            run_boundaries=tuple(sorted({b for b in run_boundaries if 0 < b < offset})),
            view_boundaries=tuple(dict.fromkeys(view_boundaries)),
            separators=tuple(sorted(set(separators))),
        )
    ):
        return
    # A replacement belongs to the first run it intersects. Untouched text keeps its
    # original run allocation; continuation runs only lose the matched characters.
    index = 0
    offset = 0
    for node, text in zip(nodes, runs, strict=True):
        if node.tag in _WORD_BREAKS:
            # Keep scanning across these markers, but reject a replacement that
            # would move text across a tab, line break or visible symbol.
            if index < len(edits) and edits[index][0] < offset < edits[index][1]:
                raise _unsupported()
            continue
        if node.tag == _W + "softHyphen":
            if index < len(edits) and edits[index][0] < offset < edits[index][1]:
                node.getparent().remove(node)
            continue
        limit = offset + len(text)
        cursor = offset
        pieces = []
        while index < len(edits) and edits[index][0] < limit:
            start, end, replacement = edits[index]
            if start >= offset:
                pieces.extend((original[cursor:start], replacement))
            cursor = max(cursor, end)
            if end > limit:
                break
            index += 1
        pieces.append(original[cursor:limit])
        replacement = "".join(pieces)
        if replacement != text:
            if node.tag == _W + "noBreakHyphen":
                if not replacement:
                    node.getparent().remove(node)
                    offset = limit
                    continue
                node.tag = _W + "t"
            node.text = replacement or None
            if (
                node.tag == _W + "t"
                and replacement
                and (replacement[0].isspace() or replacement[-1].isspace())
            ):
                node.set(_XML_SPACE, "preserve")
        offset = limit


class _HeaderRun(NamedTuple):
    text: str
    start: int


def _excel_header_codes(text: str) -> Iterator[re.Match[str]]:
    if (
        _INVALID_XML_TEXT.search(text)
        or len(text.encode("utf-16-le")) > 2 * _EXCEL_HEADER_MAX_CHARS
    ):
        raise _unsupported()
    cursor = 0
    while marker := _EXCEL_HEADER_MARKER.search(text, cursor):
        if marker[0] == "&":
            code = _EXCEL_HEADER_CODE.match(text, marker.start())
            if code is None or (code["number"] and not 1 <= int(code["number"]) <= 409):
                raise _unsupported()
        elif marker[0].lower() in _EXCEL_HEADER_WHITESPACE:
            code = marker
        else:
            raise _unsupported()
        yield code
        cursor = code.end()


def _inspect_header_font(
    font: str, transform: Transform, inspect_structure: InspectStructure
) -> None:
    name, comma, style = font.partition(",")
    if (
        not name.strip()
        or (comma and (not style.strip() or "," in style))
        or _EXCEL_HEADER_MARKER.search(font)
    ):
        raise _unsupported()
    for value, allowed in ((name, _EXCEL_HEADER_FONTS), (style, _EXCEL_HEADER_FONT_STYLES)):
        if value:
            if normalize("NFKC", value).strip().casefold() in allowed:
                inspect_structure(value, value=True)
            else:
                transform(value, False)


def _apply_header_edits(
    text: str, edits: Edits, codes: list[re.Match[str]], skip_edit: Callable[[], None] | None
) -> str:
    expected = [code[0] for code in codes]

    def apply(candidates: Edits) -> str:
        result = _apply(text, candidates)
        # A restored digit could extend a preceding size or page-offset code.
        if [code[0] for code in _excel_header_codes(result)] != expected:
            raise _unsupported()
        return result

    try:
        return apply(edits)
    except FileProtectionError:
        if skip_edit is None:
            raise

    accepted: Edits = []
    result = text
    for edit in edits:
        try:
            result = apply([*accepted, edit])
        except FileProtectionError:
            skip_edit()
        else:
            accepted.append(edit)
    return result


def _replace_excel_header(
    text: str,
    transform: Transform,
    inspect_structure: InspectStructure,
    scan_header: ScanHeader | None,
    skip_edit: Callable[[], None] | None,
) -> str:
    codes = list(_excel_header_codes(text))
    raw_spans = list(scan_header(text)) if scan_header is not None else []
    if any(start < code.end() and code.start() < end for start, end in raw_spans for code in codes):
        raise FileProtectionError("머리말 또는 바닥말 코드에 안전하게 가릴 수 없는 값이 있습니다.")

    sections: dict[str, list[_HeaderRun]] = {}
    field_offsets: dict[str, list[int]] = {}
    section = "C"
    cursor = 0
    for code in codes:
        if cursor < code.start():
            sections.setdefault(section, []).append(_HeaderRun(text[cursor : code.start()], cursor))
        cursor = code.end()
        if code.re is _EXCEL_HEADER_MARKER:
            char = _EXCEL_HEADER_WHITESPACE[code[0].lower()]
        elif code["ampersand"]:
            char = "&"
        else:
            if code["section"]:
                section = code["section"]
            elif code[0] in {"&P", "&N", "&D", "&T", "&F", "&Z", "&A", "&G"}:
                field_offsets.setdefault(section, []).append(code.start())
            if font := code["font"]:
                _inspect_header_font(font, transform, inspect_structure)
            elif number := code["number"] or code["offset"] or code["color"]:
                inspect_structure(number, value=True)
            continue
        sections.setdefault(section, []).append(_HeaderRun(char, code.start()))
    if cursor < len(text):
        sections.setdefault(section, []).append(_HeaderRun(text[cursor:], cursor))

    edits = []
    for section, runs in sections.items():
        logical = "".join(run.text for run in runs)
        run_ends = tuple(accumulate(len(run.text) for run in runs))
        offsets = [
            run.start - (end - len(run.text)) for run, end in zip(runs, run_ends, strict=True)
        ]
        logical_raw_spans = [
            (start - offset, end - offset)
            for run, offset in zip(runs, offsets, strict=True)
            for start, end in raw_spans
            if run.start <= start < run.start + len(run.text)
        ]
        field_positions = [
            sum(len(run.text) for run in runs if run.start < start)
            for start in field_offsets.get(section, [])
        ]
        separators = (*_excel_text_separators(logical), *((pos, pos) for pos in field_positions))
        for start, end, replacement in transform(
            logical,
            True,
            run_boundaries=run_ends[:-1],
            raw_spans=logical_raw_spans,
            separators=tuple(sorted(set(separators))),
        ):
            index = bisect_right(run_ends, start)
            if end > run_ends[index]:
                raise _unsupported()
            offset = offsets[index]
            edits.append((start + offset, end + offset, replacement))

    return _apply_header_edits(text, sorted(edits), codes, skip_edit) if edits else text


def _is_sheet_header(node: etree._Element, root: etree._Element) -> bool:
    if root.tag != _X + "worksheet" or len(node):
        return False
    ancestry = tuple(parent.tag for parent in node.iterancestors())
    return ancestry in {
        (_X + "headerFooter", _X + "worksheet"),
        (_X + "headerFooter", _X + "customSheetView", _X + "customSheetViews", _X + "worksheet"),
    }


def _is_custom_sheet_view(node: etree._Element, root: etree._Element) -> bool:
    parent = node.getparent()
    return (
        node.tag == _X + "customSheetView"
        and root.tag == _X + "worksheet"
        and parent is not None
        and parent.tag == _X + "customSheetViews"
        and parent.getparent() is root
    )


def _is_hwpx_preview_type(node: etree._Element, name: str, key: str, value: str) -> bool:
    if value != "text/plain":
        return False
    if name == _HWPX_CONTAINER and node.tag == "{" + _OCF + "}rootfile":
        return key == "media-type" and node.get("full-path") == _HWPX_PREVIEW_TEXT
    if name == _HWPX_MANIFEST and node.tag == _ODF_MANIFEST + "file-entry":
        return (
            key == _ODF_MANIFEST + "media-type"
            and node.get(_ODF_MANIFEST + "full-path") == _HWPX_PREVIEW_TEXT
        )
    return False


def _exact_editor_attribute(node: etree._Element, part: str, key: str) -> bool:
    tag = node.tag
    if part == "[Content_Types].xml":
        return key in {"PartName", "ContentType"} and tag in {
            "{" + _CONTENT_TYPES + "}Override",
            "{" + _CONTENT_TYPES + "}Default",
        }
    if part.endswith(".rels"):
        return tag == "{" + _PACKAGE_REL + "}Relationship" and key in {"Target", "Type"}
    if part == "word/settings.xml":
        return tag == _W + "compatSetting" and key == _W + "uri"
    return (
        tag == _DRAW + "theme"
        and key == "name"
        and node.getparent() is None
        and re.fullmatch(r"(?:xl|word)/theme/theme[0-9]+\.xml", part) is not None
    )


def _external_links(
    name: str,
    root: etree._Element,
    names: set[str],
    root_for: Callable[[str], etree._Element],
) -> set[etree._Element]:
    links = {node for node in root if node.get("TargetMode") == "External"}
    if not links:
        return links
    relation = "{" + _PACKAGE_REL + "}Relationship"
    word = name.startswith("word/_rels/")
    if not (word or SHEET_RELS.fullmatch(name)):
        raise _unsupported(name)
    source_part = name.replace("/_rels/", "/").removesuffix(".rels")
    if (
        source_part not in names
        or root.tag != "{" + _PACKAGE_REL + "}Relationships"
        or root.attrib
        or (root.text or "").strip()
    ):
        raise _unsupported(name)
    ids = [node.get("Id", "") for node in root]
    if len(set(ids)) != len(ids):
        raise _unsupported(name)
    uses: dict[str, set[str]] = {}
    if word:
        for node in root_for(source_part).iter():
            if ident := node.get("{" + _OFFICE_REL + "}id"):
                uses.setdefault(ident, set()).add(node.tag)
    for node in links:
        ident = node.get("Id", "")
        if (
            node.tag != relation
            or set(node.attrib) != {"Id", "Target", "Type", "TargetMode"}
            or not _ID.fullmatch(ident)
            or node.get("Type") != HYPERLINK_REL
            or len(node)
            or (node.text or "").strip()
            or (node.tail or "").strip()
            or (word and uses.get(ident) != {_W + "hyperlink"})
        ):
            raise _unsupported(name)
    return links


def _xml(
    root: etree._Element,
    name: str,
    names: set[str],
    transform: Transform,
    inspect_structure: InspectStructure,
    grouped_styles: set[str],
    format_refs: excel_catalogue.FormatReferences,
    references: word_catalogue.References,
    word_labels: excel_numbers.IdentifierLabel,
    *,
    replace_header: Callable[[str], str],
    inspect_target_mode: bool,
    transform_number: excel_numbers.NumberTransform | None,
    excel: _ExcelPackage | None,
    links: set[etree._Element],
    transform_link: LinkTransform | None,
) -> bytes:
    check_worksheet_without_relationships(root, name, names)
    handled = set()
    inspected_namespaces = set()
    inspected_names: set[tuple[str | None, str]] = set()
    is_hwpx_manifest = name == _HWPX_MANIFEST
    is_app_properties = name == _APP_PART and root.tag == _EXTENDED_PROPS + "Properties"
    is_sheet_rels = SHEET_RELS.fullmatch(name) is not None
    is_xlsx = "xl/workbook.xml" in names
    word_part = word_catalogue.Part.for_xml(name, references)
    is_word_theme = re.fullmatch(r"word/theme/theme[0-9]+\.xml", name) is not None
    is_theme = (is_xlsx and excel_theme.is_theme(name)) or is_word_theme
    part_namespaces = {}
    if name == hwpx_resave.RDF_PART:
        hwpx_resave.validate_rdf(root, names)
        part_namespaces.update({hwpx_resave.RDF: "rdf", hwpx_resave.PKG: "ns0"})
    if is_theme:
        part_namespaces[excel_theme.THEME_NS] = "thm15"
        if is_word_theme:
            part_namespaces["http://schemas.microsoft.com/office/drawing/2010/main"] = "a14"
    elif name == "word/settings.xml" and root.tag == _W + "settings":
        part_namespaces[_OOXML + "schemaLibrary/2006/main"] = "sl"
    elif (
        name == _CORE_PART
        and root.tag == "{" + _CORE_NS + "}coreProperties"
        and (is_xlsx or "word/document.xml" in names)
    ):
        part_namespaces[_DCMI_TYPE_NS] = "dcmitype"
    elif is_xlsx and name.startswith("xl/worksheets/"):
        part_namespaces[_EXCEL_AUX_NS] = "xm"
    column_styles = (
        _worksheet_column_styles(root)
        if name.startswith("xl/worksheets/") and root.tag == _X + "worksheet"
        else {}
    )
    worksheet = None
    surrogate_cells = set()
    restored_surrogates = []
    if (
        excel is not None
        and transform_number is not None
        and name.startswith("xl/worksheets/")
        and root.tag == _X + "worksheet"
    ):
        worksheet = excel.worksheets[name] = excel_sheet.Worksheet(root, excel.original_shared_text)

    def inspect_name(qname: etree.QName) -> None:
        key = (qname.namespace, qname.localname)
        if key in inspected_names:
            return
        if qname.localname.isascii() and (
            qname.namespace is None
            or qname.namespace in _NAMESPACES
            or qname.localname in _EXTENSION_ATTRIBUTES.get(qname.namespace or "", ())
            or (
                is_hwpx_manifest
                and qname.namespace == _ODF_MANIFEST_NS
                and qname.localname in {"manifest", "file-entry", "full-path", "media-type"}
            )
        ):
            inspect_structure(qname.localname)
        else:
            inspect_structure(qname.localname, unrecognized=True)
        inspected_names.add(key)

    for node in root.iter():
        for prefix, uri in node.nsmap.items():
            if (prefix, uri) not in inspected_namespaces:
                inspected_namespaces.add((prefix, uri))
                known_manifest_ns = is_hwpx_manifest and uri == _ODF_MANIFEST_NS
                known_calc_ns = (
                    name == "xl/workbook.xml" and uri == excel_catalogue.CALC_FEATURES_NS
                )
                if prefix:
                    if (
                        prefix in _PREFIXES.get(uri, ())
                        or (known_manifest_ns and prefix in {"odf", "manifest"})
                        or (known_calc_ns and prefix == "xcalcf")
                        or prefix == part_namespaces.get(uri)
                    ):
                        inspect_structure(prefix)
                    else:
                        inspect_structure(prefix, unrecognized=True)
                if uri in _PREFIXES or known_manifest_ns or known_calc_ns or uri in part_namespaces:
                    inspect_structure(uri, exact=True)
                else:
                    inspect_structure(uri, unrecognized=True, exact=True)
        value = etree.QName(node)
        path = excel_catalogue.catalogue_path(name, node)
        theme_path = excel_theme.theme_path(node) if is_theme else ()
        if excel_theme.invalid_theme_extension(theme_path, node):
            raise FileProtectionError(f"검사할 수 없는 DrawingML 확장입니다. [{name}]")
        if name.startswith("xl/") and value.localname == "absPath":
            raise _unsupported(ABS_PATH_FIELD if name == "xl/workbook.xml" else name)
        word_attributes = word_part.attributes(node) if word_part else {}
        if (
            word_attributes
            or excel_catalogue.is_extension_element(path)
            or excel_theme.known_theme_name(theme_path)
            or (
                value.namespace == _EXCEL_AUX_NS
                and name.startswith("xl/worksheets/")
                and excel_catalogue.is_excel_aux_element(node)
            )
        ):
            inspect_structure(value.localname)
        else:
            inspect_name(value)
        conditional_formula = excel is not None and excel_catalogue.is_conditional_formula(path)
        if node.tag in {word_catalogue.W14 + "docId", word_catalogue.W15 + "docId"}:
            raise _unsupported(name)
        equation_script = (
            name.startswith("Contents/section")
            and root.tag == word_catalogue.S + "sec"
            and node.tag == _HP + "script"
            and tuple(i.tag for i in node.iterancestors())
            == (_HP + "equation", _HP + "run", _HP + "p", word_catalogue.S + "sec")
            and not node.attrib
            and not len(node)
        )
        if value.localname in _UNSAFE_TAGS and not (
            conditional_formula or equation_script or _safe_word_field(name, node, references)
        ):
            raise _unsupported(
                name
                if name == "xl/workbook.xml" and value.localname == "AlternateContent"
                else None
            )
        worksheet_formula = excel is not None and excel_catalogue.is_worksheet_formula(path)
        if node.tag == _X + "f" and (not worksheet_formula or len(node)):
            raise _unsupported()
        if excel_catalogue.invalid_conditional_rule(path, node) or (
            conditional_formula and (node.attrib or len(node) or not (node.text or "").strip())
        ):
            raise _unsupported(name)
        if node.tag == _HP + "p":
            _inspect_hwpx_control_text(node, transform)
        if nodes_to_group := _GROUPS.get(node.tag):
            nodes = [
                child
                for child in node.iterdescendants()
                if child.tag in nodes_to_group
                and next(
                    (parent for parent in child.iterancestors() if parent.tag == node.tag), None
                )
                is node
            ]
            _replace_group(nodes, transform)
            handled.update(nodes)
        custom_view = name.startswith("xl/worksheets/") and _is_custom_sheet_view(node, root)
        if custom_view and _GUID.fullmatch(node.get("guid", "")) is None:
            raise _unsupported()
        registered_extension = excel_catalogue.extension_shape(path, node)
        if registered_extension is False:
            raise FileProtectionError(f"검사할 수 없는 SpreadsheetML 확장입니다. [{name}]")
        for key, val in node.attrib.items():
            qname = etree.QName(key)
            attribute = qname.localname
            if key in word_attributes or excel_catalogue.is_revision_attribute_name(path, key):
                inspect_structure(attribute)
            else:
                inspect_name(qname)
            exact = _exact_editor_attribute(node, name, key)
            style_attribute = (
                word_styles.attribute(name, node, key)
                if word_part and name.startswith("word/")
                else None
            )
            if (
                node.tag == "{" + _MARKUP_COMPAT + "}Choice"
                and key == "Requires"
                and node.getparent() is not None
                and _safe_word_field(name, node.getparent(), references)
            ):
                inspect_structure(val, value=True)
                continue
            if (
                node.tag == _W + "numFmt"
                and key == _W + "format"
                and node.getparent() is not None
                and node.getparent().tag == "{" + _MARKUP_COMPAT + "}Choice"
                and node.getparent().getparent() is not None
                and _safe_word_field(name, node.getparent().getparent(), references)
            ):
                node.set(key, _apply(val, transform(val, True)))
                continue
            if (
                node.tag == _W + "fldSimple"
                and key == _W + "instr"
                and _safe_word_field(name, node, references)
            ):
                inspect_structure(val, value=True)
                continue
            if style_attribute:
                is_id = style_attribute == "id"
                known = (
                    word_styles.check_id(val, references.styles)
                    if is_id
                    else word_styles.builtin_name(val)
                )
                if known:
                    inspect_structure(val, value=True, fixed_value=True)
                elif edits := transform(val, True, force_token=is_id):
                    node.set(key, _apply(val, edits))
                continue
            if (
                name == "word/document.xml"
                and node.tag == _W + "bookmarkStart"
                and key == _W + "name"
                and node.getparent() is not None
                and node.getparent().tag == _W + "p"
                and re.fullmatch(r"_GoBack|_(?:Toc|Hlk|Ref)[0-9]{9}", val)
            ):
                inspect_structure(val, value=True)
                continue
            if key in word_attributes and word_part:
                parser = word_attributes[key]
                for view in word_part.views(parser, val):
                    if isinstance(parser, word_catalogue.StructuralLiteral):
                        inspect_structure(view, term_only=True, value=True, path_value=True)
                    elif word_catalogue.fixed_font(parser) or node.tag == _W + "ptab":
                        inspect_structure(view, value=True, path_value=True, fixed_value=True)
                    else:
                        _inspect_word_value(node, key, view, inspect_structure, word_labels)
                continue
            if word_catalogue.fixed_hcf_component(name, node, key, val):
                inspect_structure(
                    val, value=True, unrecognized=True, path_value=True, fixed_value=True
                )
                continue
            if name == hwpx_resave.RDF_PART:
                inspect_structure(val, value=True, path_value=True)
                continue
            if (
                name == _HWPX_CONTAINER
                and node.tag == "{" + _OCF + "}rootfile"
                and key == "media-type"
                and node.get("full-path") == hwpx_resave.RDF_PART
            ):
                if (
                    val != "application/rdf+xml"
                    or hwpx_resave.RDF_PART not in names
                    or tuple(i.tag for i in node.iterancestors())
                    != ("{" + _OCF + "}rootfiles", "{" + _OCF + "}container")
                ):
                    raise _unsupported()
                inspect_structure(val, value=True)
                continue
            if (
                is_word_theme
                and key == "name"
                and val in {"Office", "Larissa", "Larissa-Design"}
                and (*reversed([p.tag for p in node.iterancestors()]), node.tag)
                in {
                    (_DRAW + "theme",),
                    *(
                        (_DRAW + "theme", _DRAW + "themeElements", _DRAW + tag)
                        for tag in ("clrScheme", "fontScheme", "fmtScheme")
                    ),
                }
            ):
                inspect_structure(val, value=True)
                continue
            typed_views = excel_catalogue.typed_attribute(path, node, key, val, format_refs)
            if typed_views is None and theme_path:
                typed_views = excel_theme.typed_theme_attribute(
                    theme_path, key, val, _STANDARD_FONTS, strict_fonts=is_word_theme
                )
            if (registered_extension and key == "uri") or (
                key == "val"
                and excel_catalogue.is_style_font_name(path)
                and excel_theme.known_stock_font(val, _STANDARD_FONTS)
            ):
                inspect_structure(val, value=True)
            elif key == "formatCode" and excel_catalogue.is_number_format(path):
                _inspect_number_format(val, transform, inspect_structure)
            elif (
                name == "xl/workbook.xml"
                and excel is not None
                and (
                    (
                        key == "name"
                        and excel_catalogue.is_workbook_sheet(path)
                        and excel_syntax.default_sheet_name(val)
                    )
                    or (
                        key == "name"
                        and excel_catalogue.is_defined_name(path)
                        and excel_syntax.builtin_name(val)
                    )
                )
            ):
                inspect_structure(val, value=True, path_value=True)
            elif typed_views is not None:
                if not typed_views:
                    raise FileProtectionError(
                        f"검사할 수 없는 문서 구조 속성입니다. [{name}]"
                        if is_word_theme
                        else f"검사할 수 없는 SpreadsheetML 구조 속성입니다. [{name}]"
                    )
                if excel_catalogue.is_cell_style_uid(path, key):
                    _inspect_structural_guid(val, inspect_structure)
                elif (
                    is_word_theme and node.tag == excel_theme.THEME_FAMILY and key in {"id", "vid"}
                ):
                    inspect_structure(val, unrecognized=True, value=True, path_value=True)
                    for view in word_catalogue.guid(val):
                        _inspect_typed_value(view, inspect_structure)
                elif excel_catalogue.is_validation_uid(path, key) and (
                    sequence := _EXCEL_SEQUENCE_UID.fullmatch(val)
                ):
                    inspect_structure(val, sequence=sequence[1], value=True, path_value=True)
                else:
                    for view in typed_views:
                        if key == "tint":
                            _inspect_tint(view, inspect_structure)
                        else:
                            _inspect_typed_value(view, inspect_structure, exact=exact)
                if excel_catalogue.is_protection_binary(path, key):
                    for view in excel_catalogue.protection_text_views(val):
                        inspect_structure(view, value=True, unrecognized=True, path_value=True)
            elif custom_view and key == "guid":
                inspect_structure(val, term_only=True, value=True)
            elif node in links and key == "Target" and transform_link is not None:
                node.set(key, transform_link(name, node.attrib["Id"], val))
            elif node in links and key in {"Type", "TargetMode"}:
                inspect_structure(val, exact=True)
            elif attribute == "TargetMode":
                if val != "Internal":
                    raise _unsupported()
                inspect_structure(
                    val, term_only=not (inspect_target_mode or is_sheet_rels), value=True
                )
            elif (
                name == CALC_CHAIN
                or (name == "xl/_rels/workbook.xml.rels" and key == "Type" and val == CALC_REL)
                or (is_sheet_rels and key == "Type" and val == HYPERLINK_REL)
                or (
                    CALC_CHAIN in names
                    and name == "[Content_Types].xml"
                    and node.tag == "{" + _CONTENT_TYPES + "}Override"
                    and key == "ContentType"
                    and val == CALC_MIME
                )
            ):
                inspect_structure(val, exact=exact)
            elif (
                (attribute in _REFERENCE_ATTRS and _reference(val, attribute, name, names))
                or (
                    not word_catalogue.registered_pair(node.tag, key)
                    and _structural_value(node, key, val)
                )
                or _is_hwpx_preview_type(node, name, key, val)
            ):
                if (
                    word_part
                    and _INTEGER.fullmatch(val)
                    and (
                        word_catalogue.measurement_limit(node, key) is not None
                        or (node.tag, key) == (_HP + "noteLine", "length")
                    )
                ):
                    _inspect_word_value(node, key, val, inspect_structure, word_labels)
                    continue
                if node.tag in _EXCEL_UID_ELEMENTS.get(key, ()) and (
                    sequence := _EXCEL_SEQUENCE_UID.fullmatch(val)
                ):
                    # Excel pads local sequence IDs with zeros that trigger PII rules.
                    inspect_structure(val, sequence=sequence[1], value=True)
                else:
                    inspect_structure(
                        val, value=val not in _STYLE_ENUMS.get((node.tag, key), ()), exact=exact
                    )
            elif exact and val.strip():
                inspect_structure(val, unrecognized=True, exact=True, path_value=True)
            elif excel_catalogue.is_cell_style_name(path, key):
                decoded = excel_catalogue.decoded_style_name(val)
                style_views = (decoded,) if decoded != val else ()
                if edits := transform(val, True, whole_value_views=style_views):
                    masked = _apply(val, edits)
                    if len(masked) > 255:
                        raise _unsupported(name)
                    node.set(key, masked)
            elif val.strip():
                if word_part and word_catalogue.measurement_limit(node, key) is not None:
                    _inspect_typed_value(val, inspect_structure, labels=word_labels)
                editable = attribute in {"author", "initials", "descr", "title"} or (
                    node.tag == word_catalogue.H + "style"
                    and "langID" in word_attributes
                    and key in {"name", "engName"}
                )
                edits = transform(val, editable)
                if edits:
                    node.set(key, _apply(val, edits))
        if worksheet_formula and (surrogate := excel_sheet.surrogate_token(node)):
            token, explicit_number = surrogate
            cell = node.getparent()
            if transform_number is not None and (
                cell.findtext(_X + "v") != excel_sheet.SURROGATE_VALUE
                or worksheet is None
                or worksheet.positions.get(cell) not in worksheet.sum_inputs
            ):
                raise _unsupported()
            surrogate_cells.add(cell)
            if edits := transform(token, True, number_token=True):
                raw = _apply(token, edits)
                if excel_catalogue.exact_decimal(raw) is None:
                    raise _unsupported()
                restored_surrogates.append((cell, explicit_number, raw))
            if edits or transform_number is not None:
                excel.recalculate = True
        elif worksheet_formula or conditional_formula:
            if node.text:
                _inspect_formula(node.text, excel, transform, inspect_structure)
        elif (
            excel is not None
            and excel_catalogue.is_defined_name(path)
            and (node.text and excel_syntax.builtin_name(node.get("name", "")))
        ):
            _inspect_formula(node.text, excel, transform, inspect_structure, allow_union=True)
        elif node.tag in _EXCEL_HEADERS:
            if not name.startswith("xl/worksheets/") or not _is_sheet_header(node, root):
                raise _unsupported()
            if node.text:
                node.text = replace_header(node.text)
        elif (
            is_app_properties
            and "word/document.xml" in names
            and node.getparent() is root
            and node.tag
            in {
                _EXTENDED_PROPS + field
                for field in (
                    "Pages",
                    "Words",
                    "Characters",
                    "CharactersWithSpaces",
                    "Lines",
                    "Paragraphs",
                    "TotalTime",
                    "DocSecurity",
                    "AppVersion",
                )
            }
        ):
            if len(node) or node.attrib:
                raise _unsupported()
            text = node.text or ""
            if node.tag == _EXTENDED_PROPS + "AppVersion":
                if not re.fullmatch(r"[0-9]{1,2}\.(?:[0-9]|[0-9]{4})", text):
                    raise _unsupported()
                inspect_structure(
                    text,
                    exact=True,
                    path_value=True,
                    unrecognized=len(text.rpartition(".")[2]) != 4,
                )
            else:
                if not word_catalogue.unsigned(text):
                    raise _unsupported()
                _inspect_word_value(node, "", text, inspect_structure, word_labels)
        elif (
            is_app_properties
            and node.getparent() is root
            and node.tag in _APPLICATION_FIELDS
            and len(node) == 0
            and node.text
            and node.text.strip()
        ):
            known_application = (
                node.tag == _EXTENDED_PROPS + "Application" and _standard_application(node.text)
            )
            inspect_structure(
                node.text, unrecognized=not known_application, exact=True, path_value=True
            )
        elif (
            excel is not None
            and name == "docProps/app.xml"
            and (
                excel_theme.known_app_text(node)
                or (
                    excel_theme.is_sheet_title(node)
                    and (title := node.text)
                    and title.casefold() in excel.sheets
                    and excel_syntax.default_sheet_name(title)
                )
            )
        ):
            inspect_structure(node.text, value=True)
        elif (
            excel is not None
            and node.tag == _X + "v"
            and (cell := node.getparent()) is not None
            and excel_catalogue.is_worksheet_cell(excel_catalogue.catalogue_path(name, cell))
        ):
            if (
                transform_number is None
                and cell not in surrogate_cells
                and cell.find(_X + "f") is not None
            ):
                excel.cached_values.append(node)
            if cell.get("t", "n") == "n":
                column = worksheet.positions.get(cell, (0, 0))[0] if worksheet else 0
                _inspect_numeric_cell(
                    node,
                    grouped_styles,
                    format_refs,
                    transform_number,
                    column_styles.get(column),
                    excel,
                    name,
                    worksheet.labels(cell) if worksheet else excel_numbers.IdentifierLabel.NONE,
                    surrogate=cell in surrogate_cells,
                )
            elif transform_number is not None and cell.find(_X + "f") is not None:
                if cell.get("t") == "str":
                    labels = (
                        worksheet.labels(cell) if worksheet else excel_numbers.IdentifierLabel.NONE
                    )
                    _inspect_text_cache(node, transform_number, excel, name, labels)
                else:
                    excel.cached_values.append(node)
                    if node.text and node.text.strip():
                        _inspect_cell_value(
                            node, node.text, transform, inspect_structure, grouped_styles
                        )
            elif cell.get("t") == "str" and (
                token := excel_numbers.NUMBER_TOKEN.fullmatch(node.text or "")
            ):
                _inspect_number_token(node, cell, transform, explicit=token[1] == "N")
                if transform_number is not None:
                    excel.recalculate = True
            elif node.text and node.text.strip():
                _inspect_cell_value(node, node.text, transform, inspect_structure, grouped_styles)
        elif (
            node not in handled
            and node.text
            and node.text.strip()
            and not _inspect_cell_value(
                node, node.text, transform, inspect_structure, grouped_styles
            )
        ):
            opf_metadata = (
                name == _HWPX_PACKAGE
                and node.getparent() is not None
                and node.getparent().tag == word_catalogue.OPF + "metadata"
                and node.getparent().getparent() is root
            )
            if opf_metadata and node.tag == word_catalogue.OPF + "language":
                if node.text not in {"ko", "en", "ja", "zh"}:
                    raise _unsupported()
                inspect_structure(node.text, value=True)
                if node.tail and node.tail.strip():
                    transform(node.tail, False)
                continue
            editable_node = (
                equation_script
                or (opf_metadata and node.tag == word_catalogue.OPF + "title")
                or node.tag in _CONTENT
                or (name.startswith("docProps/") and value.localname in _TEXT_NAMES)
            )
            edits = transform(node.text, editable_node)
            if edits:
                node.text = _apply(node.text, edits)
        if node.tail and node.tail.strip():
            transform(node.tail, False)
    for cell, explicit_number, raw in restored_surrogates:
        cell.remove(cell.find(_X + "f"))
        value = cell.find(_X + "v")
        if value is None:
            value = etree.SubElement(cell, _X + "v")
        value.text = raw
        if explicit_number:
            cell.set("t", "n")
        else:
            cell.attrib.pop("t", None)
    return _serialize_xml(root)


def rewrite(
    data: bytes,
    suffix: str,
    transform: Transform,
    *,
    inspect_structure: InspectStructure | None = None,
    scan_header: ScanHeader | None = None,
    skip_header_edit: Callable[[], None] | None = None,
    observe_editor_metadata: ObserveEditorMetadata | None = None,
    inspect_preview: Callable[[str], None] | None = None,
    remove_xlsx_printer_settings: bool = True,
    xlsx_comment: Callable[[bytes], bytes] | None = None,
    require_hwpx_id_map: bool = False,
    omit_excel_revision: bool = False,
    transform_number: excel_numbers.NumberTransform | None = None,
    read_office_comment: Callable[[bytes], bytes] | None = None,
    write_office_comment: Callable[[bytes], bytes] | None = None,
    remove_hwpx_preview_text: bool = False,
    transform_link: LinkTransform | None = None,
    rewrite_ids: RewriteIds | None = None,
    id_residue: Callable[[str], bool] | None = None,
) -> bytes:
    suffix = suffix.lower()
    try:
        if suffix in _TEXT:
            return _text(data, suffix, transform)
        if suffix in _PARTS:

            def inspect(
                text: str,
                *,
                sequence: str | None = None,
                term_only: bool = False,
                value: bool = False,
                unrecognized: bool = False,
                exact: bool = False,
                path_value: bool = False,
                sensitive: bool = False,
                fixed_value: bool = False,
            ) -> None:
                if inspect_structure is None:
                    if not term_only:
                        transform(text, False, path_value=path_value)
                else:
                    inspect_structure(
                        text,
                        sequence=sequence,
                        term_only=term_only,
                        value=value,
                        unrecognized=unrecognized,
                        exact=exact,
                        path_value=path_value,
                        sensitive=sensitive,
                        fixed_value=fixed_value,
                    )

            def replace_header(text: str) -> str:
                return _replace_excel_header(
                    text, transform, inspect, scan_header, skip_header_edit
                )

            return _parts(
                data,
                suffix,
                transform,
                inspect,
                replace_header=replace_header,
                observe_editor_metadata=observe_editor_metadata,
                inspect_preview=inspect_preview,
                remove_xlsx_printer_settings=remove_xlsx_printer_settings,
                xlsx_comment=xlsx_comment,
                require_hwpx_id_map=require_hwpx_id_map,
                omit_excel_revision=omit_excel_revision,
                transform_number=transform_number,
                read_office_comment=read_office_comment,
                write_office_comment=write_office_comment,
                remove_hwpx_preview_text=remove_hwpx_preview_text,
                transform_link=transform_link,
                rewrite_ids=rewrite_ids,
                id_residue=id_residue,
            )
    except (
        UnicodeError,
        etree.LxmlError,
        csv.Error,
        BadZipFile,
        OSError,
        ZlibError,
        RuntimeError,
        TypeError,
    ) as exc:
        raise _unsupported() from exc
    raise _unsupported()
