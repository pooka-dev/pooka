"""Bounded parsers for UTF-8 text and a deliberately narrow set of XML packages."""

import csv
import io
import re
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF32_BE, BOM_UTF32_LE
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Protocol
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

import lxml.etree as etree

MAX_BYTES = 4 * 1024 * 1024
_MAX_EXPANDED = 16 * 1024 * 1024
_MAX_ENTRIES = 128
_TEXT = {".md", ".txt", ".csv"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_WORD_HYPHENS = {_W + "softHyphen": "", _W + "noBreakHyphen": "-"}
_WORD_BREAKS = {_W + name for name in ("tab", "ptab", "br", "cr", "sym")}
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_HWP = "http://www.hancom.co.kr/hwpml/2011/"
_HH = "{" + _HWP + "head}"
_OOXML = "http://schemas.openxmlformats.org/"
_OFFICE_REL = _OOXML + "officeDocument/2006/relationships"
_PACKAGE_REL = _OOXML + "package/2006/relationships"
_CONTENT_TYPES = _OOXML + "package/2006/content-types"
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
    _OOXML + "package/2006/metadata/core-properties": {"cp"},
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
} | {_PACKAGE_REL + "/metadata/core-properties", "officeDocument"}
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
}
_ID = re.compile(r"(?:r(?:Id)?[0-9]{1,8}|R[0-9a-fA-F]{16})")
_INTEGER = re.compile(r"-?[0-9]{1,10}")
_EXCEL_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,14})")
_HEX_COLOR = re.compile(r"[0-9a-fA-F]{6}")
_HEX_ID = re.compile(r"[0-9a-fA-F]{8}")
_GUID = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")
_EXCEL_SEQUENCE_UID = re.compile(r"\{00000000-([0-9a-fA-F]{4})-0000-0000-000000000000\}")
_EXCEL_UID_ELEMENTS = {
    "{" + _XL_REVISION + "}uid": {_X + local for local in ("worksheet", "sheet", "dataValidation")},
    "{" + _XL_REVISION_2 + "}uid": {_X + "workbookView"},
    "{" + _XL_REVISION_3 + "}uid": {_X + "definedName"},
}
_STANDARD_FONTS = {
    "Aptos",
    "Aptos Display",
    "Aptos Narrow",
    "Arial",
    "Arial Unicode MS",
    "Calibri",
    "Calibri Light",
    "Cambria",
    "Cordia New",
    "DaunPenh",
    "Malgun Gothic",
    "Microsoft JhengHei",
    "Microsoft YaHei",
    "MS PGothic",
    "MS PMincho",
    "Nyala",
    "Shruti",
    "SimSun",
    "Times New Roman",
    "Traditional Arabic",
    "Tunga",
    "Vrinda",
    "Yu Gothic",
    "Yu Mincho",
    "HY중고딕",
    "맑은 고딕",
    "宋体",
    "隶书",
    "微軟正黑體",
    "\uff2d\uff33 \uff30ゴシック",
}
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
    _W + "pgSz": {"w", "h", "code"},
    _W + "pgMar": {"top", "right", "bottom", "left", "header", "footer", "gutter"},
    _W + "spacing": {"before", "after", "line"},
    _W + "ind": {"left", "right", "start", "end", "hanging", "firstLine"},
}
_HWP_NUMERIC_ATTRIBUTES = {
    _HH + "charPr": {"height"},
    _HH + "paraHead": {"charPrIDRef"},
    _HH + "lineSpacing": {"value"},
    _HH + "style": {"langID"},
    _HP + "secPr": {"spaceColumns"},
    _HP + "pagePr": {"width", "height"},
    _HP + "margin": {"header", "footer", "left", "right", "top", "bottom"},
    _HP + "noteSpacing": {"betweenNotes", "belowLine", "aboveLine"},
    _HP + "noteLine": {"length"},
    _HP + "tbl": {"id"},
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
    (_HH + "font", "face"): {"HY견고딕", "함초롬돋움", "함초롬바탕", "맑은 고딕"},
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
        r"(?:xl/(?:workbook|styles|sharedStrings|theme/theme[0-9]+|worksheets/sheet[0-9]+)\.xml|"
        r"xl/_rels/workbook\.xml\.rels)",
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
    _X + "oddHeader",
    _X + "evenHeader",
    _X + "firstHeader",
    _X + "oddFooter",
    _X + "evenFooter",
    _X + "firstFooter",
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
Transform = Callable[[str, bool], Edits]
ObserveRemovals = Callable[[dict[str, tuple[str, ...]]], None]


class InspectStructure(Protocol):
    def __call__(
        self,
        text: str,
        *,
        sequence: str | None = None,
        value: bool = False,
        unrecognized: bool = False,
    ) -> None: ...


class FileProtectionError(ValueError):
    """This input cannot safely be masked or restored."""


def _unsupported() -> FileProtectionError:
    return FileProtectionError("지원하지 않거나 검사할 수 없는 파일 구성이 있습니다.")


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
    observe_removals: ObserveRemovals | None,
    inspect_preview: Callable[[str], None] | None,
) -> bytes:
    required, part_pattern = _PARTS[suffix]
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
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
                or part.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                or part.external_attr >> 28 == 0xA
                or not (
                    name == discarded
                    or re.fullmatch(part_pattern, name)
                    or (suffix != ".hwpx" and re.fullmatch(_OPC, name))
                )
            ):
                raise _unsupported()
            checked_items.append(part)

        roots: dict[str, etree._Element] = {}
        removed: dict[str, tuple[str, ...]] = {}
        preview_id = None
        if discarded not in names:
            discarded = None
        if suffix == ".docx" and discarded is not None:
            roots, removed[discarded] = _remove_word_people(source, names)
        if suffix == ".hwpx":
            checked_items.sort(key=lambda item: item.filename != "mimetype")
            roots[_HWPX_PACKAGE] = _parse_xml(source.read(_HWPX_PACKAGE), _HWPX_PACKAGE)
            removed = _remove_hwpx_author_metadata(roots[_HWPX_PACKAGE])
            if discarded is not None:
                preview_id = _remove_hwpx_preview_image(source, names, roots)
                removed[discarded] = ()
        if discarded is not None:
            names.remove(discarded)
        if removed and observe_removals is not None:
            observe_removals(removed)

        grouped_styles = (
            _grouped_integer_styles(source.read("xl/styles.xml"))
            if suffix == ".xlsx" and "xl/styles.xml" in names
            else set()
        )
        for part in checked_items:
            name = part.filename
            inspect_structure(name)
            if name == discarded:
                continue
            if name == _HWPX_PREVIEW_TEXT:
                raw = source.read(part)
                bom, encoding, preview = _decode_preview(raw)
                if inspect_preview is not None:
                    _inspect_preview_views(raw, bom, preview, inspect_preview)
                changed = bom + _apply(preview, transform(preview, True)).encode(encoding)
                target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
                continue
            if name == "mimetype":
                raw = source.read(part)
                if raw != b"application/hwp+zip":
                    raise _unsupported()
                inspect_structure("application/hwp+zip")
                target.writestr(ZipInfo(name), raw, ZIP_STORED)
                continue
            root = roots.get(name)
            if root is None:
                root = _parse_xml(source.read(part), name)
            if suffix == ".hwpx" and any(
                value.strip().rsplit("/", 1)[-1] == "PrvImage.png"
                or (
                    preview_id is not None
                    and any(ref.lstrip("#") == preview_id for ref in value.split())
                )
                for node in root.iter()
                for value in node.attrib.values()
            ):
                raise _unsupported()
            if suffix == ".docx" and any(
                node.get("Type") == _WORD_PEOPLE_REL or node.get("ContentType") == _WORD_PEOPLE_TYPE
                for node in root.iter()
            ):
                raise _unsupported()
            changed = _xml(
                root,
                name,
                names,
                transform,
                inspect_structure,
                grouped_styles,
                inspect_target_mode=suffix != ".xlsx",
            )
            target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
    return output.getvalue()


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
    if not names.intersection(candidates):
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
    if tag == _W + "p" and key in {"{" + _WORD_2010 + "}paraId", "{" + _WORD_2010 + "}textId"}:
        return _HEX_ID.fullmatch(value) is not None
    parent = node.getparent()
    if parent is not None and parent.tag == _W + "settings":
        if (tag, key) == ("{" + _WORD_2010 + "}docId", "{" + _WORD_2010 + "}val"):
            return _HEX_ID.fullmatch(value) is not None and 0 < int(value, 16) < 0x80000000
        if (tag, key) == ("{" + _WORD_2012 + "}docId", "{" + _WORD_2012 + "}val"):
            return _GUID.fullmatch(value) is not None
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
        if attribute.startswith("rsid"):
            return _HEX_ID.fullmatch(value) is not None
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
        if edits := transform(text, editable):
            node.text = _apply(text, edits)
    return True


def _parse_xml(raw: bytes, name: str) -> etree._Element:
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    root = etree.fromstring(raw, parser)
    expected = _REQUIRED_ROOTS.get(name)
    if root.getroottree().docinfo.doctype or (expected is not None and root.tag != expected):
        raise _unsupported()
    return root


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


def _remove_word_people(
    source: ZipFile, names: set[str]
) -> tuple[dict[str, etree._Element], tuple[str, ...]]:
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
    values = []
    for person in people:
        if (
            person.tag != word15 + "person"
            or set(person.attrib) != {word15 + "author"}
            or len(person) > 1
            or (person.text or "").strip()
            or (person.tail or "").strip()
        ):
            raise _unsupported()
        values.append(person.get(word15 + "author", ""))
        for presence in person:
            if presence.tag != word15 + "presenceInfo" or set(presence.attrib) != {
                word15 + "providerId",
                word15 + "userId",
            }:
                raise _unsupported()
            _require_metadata_leaf(presence, {word15 + "providerId", word15 + "userId"})
            if presence.get(word15 + "providerId") not in _WORD_PRESENCE_PROVIDERS:
                raise _unsupported()
            values.append(presence.get(word15 + "userId", ""))

    rels.remove(relationship)
    types.remove(override)
    return roots, tuple(values)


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
    root: etree._Element, path: str, path_key: str, mime_key: str, *, manifest_item: bool = False
) -> str | None:
    entries = [node for node in root.findall(path) if node.get(path_key) == _HWPX_PREVIEW_IMAGE]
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
    if entry.get(mime_key) != "image/png":
        raise _unsupported()
    entry.getparent().remove(entry)
    return item_id


def _remove_hwpx_preview_image(
    source: ZipFile, names: set[str], roots: dict[str, etree._Element]
) -> str | None:
    if not source.read(_HWPX_PREVIEW_IMAGE).startswith(b"\x89PNG\r\n\x1a\n"):
        raise _unsupported()
    opf = "{" + _OPF + "}"
    ocf = "{" + _OCF + "}"
    odf = _ODF_MANIFEST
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
    _remove_hwpx_preview_reference(container, rootfile_path, "full-path", "media-type")
    roots[_HWPX_CONTAINER] = container
    if _HWPX_MANIFEST in names:
        manifest = _parse_xml(source.read(_HWPX_MANIFEST), _HWPX_MANIFEST)
        if manifest.tag != odf + "manifest":
            raise _unsupported()
        _remove_hwpx_preview_reference(
            manifest, odf + "file-entry", odf + "full-path", odf + "media-type"
        )
        roots[_HWPX_MANIFEST] = manifest
    package = roots[_HWPX_PACKAGE]
    if len(package.findall(opf + "manifest")) != 1:
        raise _unsupported()
    return _remove_hwpx_preview_reference(
        package, f"{opf}manifest/{opf}item", "href", "media-type", manifest_item=True
    )


def _grouped_integer_styles(raw: bytes) -> set[str]:
    root = _parse_xml(raw, "xl/styles.xml")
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


def _replace_group(nodes: list[etree._Element], transform: Transform) -> None:
    # VeilKit's Word adapter treats discretionary hyphens as zero-width, and
    # nonbreaking hyphens as literal hyphens in the logical text.
    runs = []
    for node in nodes:
        if node.tag in _WORD_HYPHENS or node.tag in _WORD_BREAKS:
            if (
                len(node)
                or node.text
                or (node.tail and node.tail.strip())
                or (node.tag in _WORD_HYPHENS and node.attrib)
            ):
                raise _unsupported()
            runs.append(_WORD_HYPHENS.get(node.tag, ""))
        else:
            runs.append(node.text or "")
    original = "".join(runs)
    if not original or not (edits := transform(original, True)):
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


def _xml(
    root: etree._Element,
    name: str,
    names: set[str],
    transform: Transform,
    inspect_structure: InspectStructure,
    grouped_styles: set[str],
    *,
    inspect_target_mode: bool,
) -> bytes:
    handled = set()
    inspected_namespaces = set()
    inspected_names: set[tuple[str | None, str]] = set()
    is_hwpx_manifest = name == _HWPX_MANIFEST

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
                if prefix:
                    if prefix in _PREFIXES.get(uri, ()) or (
                        known_manifest_ns and prefix in {"odf", "manifest"}
                    ):
                        inspect_structure(prefix)
                    else:
                        inspect_structure(prefix, unrecognized=True)
                if uri in _PREFIXES or known_manifest_ns:
                    inspect_structure(uri)
                else:
                    inspect_structure(uri, unrecognized=True)
        value = etree.QName(node)
        inspect_name(value)
        if value.localname in _UNSAFE_TAGS:
            raise _unsupported()
        if (
            node.tag == _X + "f"
            and node.text
            and (
                not re.fullmatch(r"[A-Z0-9$.(),+*/: %^=<>-]{1,256}", node.text, re.IGNORECASE)
                or any(
                    word in node.text.upper() for word in ("HYPERLINK", "WEBSERVICE", "RTD", "DDE")
                )
            )
        ):
            raise _unsupported()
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
        for key, val in node.attrib.items():
            qname = etree.QName(key)
            attribute = qname.localname
            inspect_name(qname)
            if attribute == "TargetMode":
                if val != "Internal":
                    raise _unsupported()
                if inspect_target_mode:
                    inspect_structure(val, value=True)
            elif (
                (attribute in _REFERENCE_ATTRS and _reference(val, attribute, name, names))
                or _structural_value(node, key, val)
                or _is_hwpx_preview_type(node, name, key, val)
            ):
                if node.tag in _EXCEL_UID_ELEMENTS.get(key, ()) and (
                    sequence := _EXCEL_SEQUENCE_UID.fullmatch(val)
                ):
                    # Excel pads local sequence IDs with zeros that trigger PII rules.
                    inspect_structure(val, sequence=sequence[1], value=True)
                else:
                    inspect_structure(val, value=val not in _STYLE_ENUMS.get((node.tag, key), ()))
            elif val.strip():
                editable = attribute in {"author", "initials", "descr", "title"}  # user metadata
                edits = transform(val, editable)
                if edits:
                    node.set(key, _apply(val, edits))
        if (
            node not in handled
            and node.text
            and node.text.strip()
            and not _inspect_cell_value(
                node, node.text, transform, inspect_structure, grouped_styles
            )
        ):
            editable_node = node.tag in _CONTENT or (
                name.startswith("docProps/") and value.localname in _TEXT_NAMES
            )
            edits = transform(node.text, editable_node)
            if edits:
                node.text = _apply(node.text, edits)
        if node.tail and node.tail.strip():
            transform(node.tail, False)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def rewrite(
    data: bytes,
    suffix: str,
    transform: Transform,
    *,
    inspect_structure: InspectStructure | None = None,
    observe_removals: ObserveRemovals | None = None,
    inspect_preview: Callable[[str], None] | None = None,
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
                value: bool = False,
                unrecognized: bool = False,
            ) -> None:
                if inspect_structure is None:
                    transform(text, False)
                else:
                    inspect_structure(
                        text, sequence=sequence, value=value, unrecognized=unrecognized
                    )

            return _parts(data, suffix, transform, inspect, observe_removals, inspect_preview)
    except (
        UnicodeError,
        etree.LxmlError,
        csv.Error,
        BadZipFile,
        OSError,
        RuntimeError,
        TypeError,
    ) as exc:
        raise _unsupported() from exc
    raise _unsupported()
