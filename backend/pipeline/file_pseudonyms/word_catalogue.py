"""Location-bound attribute grammars for transitional WordprocessingML and OWPML."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import lxml.etree as etree

from . import excel_numbers, excel_theme
from .errors import FileProtectionError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
W16SE = "{http://schemas.microsoft.com/office/word/2015/wordml/symex}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
H = "{http://www.hancom.co.kr/hwpml/2011/head}"
P = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
S = "{http://www.hancom.co.kr/hwpml/2011/section}"
APP = "{http://www.hancom.co.kr/hwpml/2011/app}"
OPF = "{http://www.idpf.org/2007/opf/}"
Parser = Callable[[str], tuple[str, ...]]
Path = tuple[str, ...]
HWP_FONTS = {
    "HY중고딕",
    "명조",
    "휴먼명조",
    "HY견명조",
    "한양신명조",
    "KoPub돋움체 Light",
    "HY헤드라인M",
    "나눔고딕",
    "한양중고딕",
    "한컴바탕",
    "한컴돋움",
    "HY견고딕",
    "함초롬돋움",
    "함초롬바탕",
    "맑은 고딕",
}


def enum(*values: str) -> Parser:
    allowed = frozenset(values)
    return lambda value: (value,) if value in allowed else ()


def integer(low: int, high: int) -> Parser:
    def parse(value: str) -> tuple[str, ...]:
        if (
            re.fullmatch(r"-?[0-9]{1,11}", value)
            and low <= int(value) <= high
            and not calendar_date(value)
            and not calendar_date(str(int(value)))
        ):
            return tuple(dict.fromkeys((value, str(int(value)))))
        return ()

    return parse


@dataclass(frozen=True)
class StructuralLiteral:
    """After grammar validation, inspect explicit protected terms without numeric inference."""

    parse: Parser

    def __call__(self, value: str) -> tuple[str, ...]:
        return self.parse(value)


def hex_value(length: int) -> Parser:
    pattern = re.compile(rf"[0-9a-fA-F]{{{length}}}")
    return StructuralLiteral(lambda value: (value,) if pattern.fullmatch(value) else ())


def calendar_date(value: str) -> bool:
    digits = value.removeprefix("-")
    if re.fullmatch(r"[0-9]{6}", digits):
        digits = "20" + digits
    if not re.fullmatch(r"(?:19|20)[0-9]{6}", digits):
        return False
    try:
        date.fromisoformat(digits)
    except ValueError:
        return False
    return True


revision_id = hex_value(8)


@StructuralLiteral
def paragraph_id(value: str) -> tuple[str, ...]:
    return (value,) if revision_id(value) and int(value, 16) < 0x80000000 else ()


def guid(value: str) -> tuple[str, ...]:
    if not re.fullmatch(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}", value):
        return ()
    groups = value[1:-1].split("-")
    return value, "".join(groups), *groups


@StructuralLiteral
def color(value: str) -> tuple[str, ...]:
    return (value,) if value == "auto" else hex_value(6)(value)


@StructuralLiteral
def hwp_rgb(value: str) -> tuple[str, ...]:
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value, value[1:]
    return ()


@StructuralLiteral
def hwp_color(value: str) -> tuple[str, ...]:
    return (value,) if value == "none" else hwp_rgb(value)


@StructuralLiteral
def hwp_brush_color(value: str) -> tuple[str, ...]:
    if re.fullmatch(r"#[0-9a-fA-F]{8}", value):
        return value, value[1:]
    return hwp_color(value)


# Border widths are the discrete Hancom line widths, expressed in millimetres.
border_width = enum(
    *(
        v + " mm"
        for v in [
            "0.1",
            "0.12",
            "0.15",
            "0.2",
            "0.25",
            "0.3",
            "0.4",
            "0.5",
            "0.6",
            "0.7",
            "1.0",
            "1.5",
            "2.0",
            "3.0",
            "4.0",
            "5.0",
        ]
    )
)
boolean = enum("0", "1", "true", "false")
on_off = enum("0", "1", "true", "false", "on", "off")
unsigned = integer(0, 2**32 - 1)
signed = integer(-(2**31), 2**31 - 1)
twips = integer(0, 31680)


def _rules():
    rows: dict[tuple[str, Path], dict[str, Parser]] = {}

    def add(part: str, path: Path, **attributes: Parser):
        rows.setdefault((part, path), {}).update(attributes)

    def word(part: str, path: str, **attributes: Parser):
        add(
            part,
            tuple(W + name for name in path.split("/")),
            **{W + k: v for k, v in attributes.items()},
        )

    doc = "word/document.xml"
    settings = "word/settings.xml"
    styles = "word/styles.xml"
    numbering = "word/numbering.xml"
    fonts = "word/fontTable.xml"
    for path in ("document/body/sectPr", "document/body/p/pPr/sectPr"):
        word(doc, path + "/cols", space=twips, equalWidth=on_off, sep=on_off, num=integer(1, 45))
        word(doc, path + "/docGrid", linePitch=integer(1, 31680))
        word(doc, path + "/pgSz", w=twips, h=twips, orient=enum("portrait", "landscape"))
        word(
            doc,
            path + "/pgMar",
            top=signed,
            bottom=signed,
            left=twips,
            right=twips,
            header=twips,
            footer=twips,
            gutter=twips,
        )
    stories = (
        (doc, "document/body/p"),
        (doc, "document/body/tbl/tr/tc/p"),
        ("word/header*.xml", "hdr/p"),
        ("word/footer*.xml", "ftr/p"),
        ("word/comments.xml", "comments/comment/p"),
        ("word/footnotes.xml", "footnotes/footnote/p"),
        ("word/endnotes.xml", "endnotes/endnote/p"),
    )
    for part, path in stories:
        p = tuple(W + name for name in path.split("/"))
        add(part, (*p, W + "r", W16SE + "symEx"), **{W16SE + "font": _font})
    for part, base in [
        *((part, path + "/r/rPr") for part, path in stories),
        (styles, "styles/style/rPr"),
        (styles, "styles/docDefaults/rPrDefault/rPr"),
        (numbering, "numbering/abstractNum/lvl/rPr"),
    ]:
        for toggle in ("b", "i", "bCs", "iCs"):
            word(part, base + "/" + toggle, val=on_off)
        for size in ("sz", "szCs"):
            word(part, base + "/" + size, val=integer(1, 3276))
        word(part, base + "/color", val=color)
        word(
            part,
            base + "/rFonts",
            **dict.fromkeys(("ascii", "hAnsi", "cs", "eastAsia"), _font),
            **dict.fromkeys(
                ("asciiTheme", "hAnsiTheme", "cstheme", "eastAsiaTheme"),
                enum(
                    "majorEastAsia",
                    "majorBidi",
                    "majorAscii",
                    "majorHAnsi",
                    "minorEastAsia",
                    "minorBidi",
                    "minorAscii",
                    "minorHAnsi",
                ),
            ),
        )
    for part, base in [
        *((part, path + "/pPr") for part, path in stories),
        (styles, "styles/style/pPr"),
        (styles, "styles/docDefaults/pPrDefault/pPr"),
        (numbering, "numbering/abstractNum/lvl/pPr"),
    ]:
        word(
            part,
            base + "/jc",
            val=enum("left", "center", "right", "both", "distribute", "start", "end"),
        )
        word(
            part,
            base + "/spacing",
            before=twips,
            after=twips,
            line=signed,
            lineRule=enum("auto", "exact", "atLeast"),
        )
    word(
        styles,
        "styles/latentStyles",
        count=integer(0, 4095),
        defLockedState=on_off,
        defUIPriority=integer(0, 99),
        defSemiHidden=on_off,
        defUnhideWhenUsed=on_off,
        defQFormat=on_off,
    )
    word(
        styles,
        "styles/latentStyles/lsdException",
        locked=on_off,
        uiPriority=integer(0, 99),
        semiHidden=on_off,
        unhideWhenUsed=on_off,
        qFormat=on_off,
    )
    word(doc, "document/body/p/pPr/numPr/numId", val=num_reference)
    word(numbering, "numbering/abstractNum/lvl", ilvl=integer(0, 8))
    word(numbering, "numbering/abstractNum/lvl/start", val=signed)
    word(numbering, "numbering/abstractNum/nsid", val=hex_value(8))
    word(settings, "settings/rsids/rsid", val=revision_id)
    word(settings, "settings/rsids/rsidRoot", val=revision_id)
    word(
        settings,
        "settings/characterSpacingControl",
        val=enum("doNotCompress", "compressPunctuation", "compressPunctuationAndJapaneseKana"),
    )
    word(
        settings,
        "settings/proofState",
        spelling=enum("clean", "dirty"),
        grammar=enum("clean", "dirty"),
    )
    math_pr = (W + "settings", M + "mathPr")
    add(
        settings,
        (*math_pr, M + "mathFont"),
        **{M + "val": lambda v: (v,) if v == "Cambria Math" else _font(v)},
    )
    for prop, parser in {
        "brkBin": enum("before", "after", "repeat"),
        "brkBinSub": enum("--", "-+", "+-"),
        "smallFrac": on_off,
        "dispDef": on_off,
        "lMargin": twips,
        "rMargin": twips,
        "wrapIndent": twips,
        "defJc": enum("center", "centerGroup", "left", "right"),
        "intLim": enum("subSup", "undOvr"),
        "naryLim": enum("subSup", "undOvr"),
    }.items():
        add(settings, (*math_pr, M + prop), **{M + "val": parser})
    colors = (
        "dark1",
        "light1",
        "dark2",
        "light2",
        "accent1",
        "accent2",
        "accent3",
        "accent4",
        "accent5",
        "accent6",
        "hyperlink",
        "followedHyperlink",
    )
    word(
        settings,
        "settings/clrSchemeMapping",
        **dict.fromkeys(("bg1", "t1", "bg2", "t2", *colors[4:]), enum(*colors)),
    )
    word(settings, "settings/defaultTabStop", val=twips)
    word(settings, "settings/zoom", percent=integer(10, 500))
    add(settings, (W + "settings", W14 + "defaultImageDpi"), **{W14 + "val": integer(0, 65535)})
    for prop in ("optimizeForBrowser", "allowPNG", "relyOnVML"):
        word("word/webSettings.xml", "webSettings/" + prop, val=on_off)
    word(fonts, "fonts/font", name=_font)
    word(fonts, "fonts/font/charset", val=hex_value(2))
    word(
        fonts,
        "fonts/font/family",
        val=enum("auto", "decorative", "modern", "roman", "script", "swiss"),
    )
    word(fonts, "fonts/font/pitch", val=enum("default", "fixed", "variable"))
    word(fonts, "fonts/font/panose1", val=hex_value(20))
    word(
        fonts,
        "fonts/font/sig",
        **{f: hex_value(8) for f in ("usb0", "usb1", "usb2", "usb3", "csb0", "csb1")},
    )

    for side in ("top", "left", "bottom", "right", "between", "bar"):
        word(
            styles,
            "styles/style/pPr/pBdr/" + side,
            color=color,
            themeColor=enum(*colors),
            themeTint=hex_value(2),
            themeShade=hex_value(2),
        )
    word(styles, "styles/style/rsid", val=revision_id)
    for path in ("tblInd", *(f"tblCellMar/{side}" for side in ("top", "left", "bottom", "right"))):
        word(styles, "styles/style/tblPr/" + path, type=enum("dxa", "nil", "pct", "auto"), w=twips)
    word(
        styles,
        "styles/style/pPr/tabs/tab",
        pos=integer(-31680, 31680),
        val=enum("center", "right", "left", "decimal", "bar", "clear", "num"),
    )
    word(
        styles,
        "styles/style/rPr/color",
        themeColor=enum(*colors, "text1", "text2", "background1", "background2"),
        themeShade=hex_value(2),
        themeTint=hex_value(2),
    )
    for setting in (
        "hyphenationZone",
        "drawingGridHorizontalSpacing",
        "drawingGridVerticalSpacing",
    ):
        word(settings, "settings/" + setting, val=twips)
    add(
        settings,
        (
            W + "settings",
            W + "shapeDefaults",
            "{urn:schemas-microsoft-com:office:office}shapedefaults",
        ),
        spidmax=integer(0, 2**31 - 1),
    )
    word(numbering, "numbering/abstractNum/tmpl", val=hex_value(8))
    word(numbering, "numbering/abstractNum/lvl", tplc=hex_value(8))
    word(
        numbering,
        "numbering/abstractNum/multiLevelType",
        val=enum("multilevel", "hybridMultilevel", "singleLevel"),
    )
    word(
        numbering,
        "numbering/abstractNum/lvl/numFmt",
        val=enum(
            "decimal",
            "upperRoman",
            "lowerRoman",
            "upperLetter",
            "lowerLetter",
            "bullet",
            "none",
            "custom",
        ),
    )
    word(fonts, "fonts/font/altName", val=_font)
    for part, path in stories:
        word(
            part,
            path + "/r/ptab",
            relativeTo=enum("margin", "indent"),
            alignment=enum("left", "center", "right"),
            leader=enum("none", "dot", "hyphen", "underscore", "middleDot"),
        )
    head = "Contents/header.xml"
    section = "Contents/section*.xml"
    ref = (H + "head", H + "refList")
    para = (*ref, H + "paraProperties", H + "paraPr")
    char = (*ref, H + "charProperties", H + "charPr")
    add(head, (*ref, H + "styles", H + "style"), langID=_LANG_ID)
    for collection, kind in (("numberings", "numbering"), ("bullets", "bullet")):
        add(head, (*ref, H + collection, H + kind, H + "paraHead"), charPrIDRef=char_reference)
    add(
        head,
        (*para, H + "align"),
        horizontal=enum("JUSTIFY", "LEFT", "RIGHT", "CENTER", "DISTRIBUTE", "DISTRIBUTE_SPACE"),
        vertical=enum("BASELINE", "CENTER", "TOP", "BOTTOM"),
    )
    add(
        head,
        (*para, H + "lineSpacing"),
        value=unsigned,
        unit=enum("HWPUNIT"),
        type=enum("PERCENT", "FIXED", "BETWEENLINES", "AT_LEAST"),
    )
    add(
        head,
        char,
        height=unsigned,
        textColor=hwp_rgb,
        shadeColor=hwp_color,
        useKerning=boolean,
        useFontSpace=boolean,
    )
    add(
        head,
        (*ref, H + "fontfaces", H + "fontface", H + "font"),
        face=_hwp_font,
        isEmbedded=boolean,
    )
    for side in ("leftBorder", "rightBorder", "topBorder", "bottomBorder", "diagonal"):
        add(
            head,
            (*ref, H + "borderFills", H + "borderFill", H + side),
            width=border_width,
            color=hwp_color,
        )
    p = (S + "sec", P + "p")
    add(section, (*p, P + "run"), charPrIDRef=char_reference)
    add(
        section,
        (*p, P + "run", P + "tbl", P + "tr", P + "tc", P + "subList", P + "p", P + "run"),
        charPrIDRef=char_reference,
    )
    page = (*p, P + "run", P + "secPr", P + "pagePr")
    add(section, page, width=unsigned, height=unsigned, landscape=enum("WIDELY", "NARROWLY"))
    add(
        section,
        (*page, P + "margin"),
        **dict.fromkeys(("top", "bottom", "left", "right", "header", "footer", "gutter"), unsigned),
    )
    table = (*p, P + "run", P + "tbl")
    add(section, table, rowCnt=integer(1, 65535), colCnt=integer(1, 65535), repeatHeader=boolean)
    add(section, (*table, P + "sz"), width=unsigned, height=unsigned)
    add(section, (*table, P + "tr", P + "tc", P + "cellSz"), width=unsigned, height=unsigned)
    add(
        "Contents/content.hpf",
        (OPF + "package", OPF + "spine", OPF + "itemref"),
        linear=enum("yes", "no"),
    )
    add("settings.xml", (APP + "HWPApplicationSetting", APP + "CaretPosition"), pos=unsigned)
    add(
        head,
        (*ref, H + "numberings", H + "numbering", H + "paraHead"),
        numFormat=enum(
            "CIRCLED_HANGUL_SYLLABLE",
            "DIGIT",
            "ROMAN_SMALL",
            "CIRCLED_DIGIT",
            "HANGUL_JAMO",
            "HANGUL_SYLLABLE",
        ),
    )
    add(
        head,
        (*ref, H + "bullets", H + "bullet"),
        char=enum("\u00ad", "※", "❍", "❏", "•", "●", "○", "■", "□", "◆", "◇", "▪", "▶", "▷"),
    )
    unit = enum("HWPUNIT")
    core = "{http://www.hancom.co.kr/hwpml/2011/core}"
    add(
        head,
        (*ref, H + "borderFills", H + "borderFill", core + "fillBrush", core + "winBrush"),
        faceColor=hwp_brush_color,
        hatchColor=hwp_brush_color,
    )
    version = "{http://www.hancom.co.kr/hwpml/2011/version}HCFVersion"
    add(
        "version.xml",
        (version,),
        application=enum("Hancom Office Hangul"),
        appVersion=lambda v: (
            (v,)
            if re.fullmatch(
                r"[0-9]{1,2}, [0-9]{1,2}, [0-9]{1,2}, [0-9]{1,5} WIN32LEWindows_[0-9]{1,2}", v
            )
            else ()
        ),
    )
    add(
        head,
        (H + "head", H + "compatibleDocument"),
        targetProgram=enum("HWP201X", "HWP200X", "HWP2018"),
    )
    add(
        head,
        (*ref, H + "fontfaces", H + "fontface", H + "font", H + "typeInfo"),
        familyType=enum("FCAT_GOTHIC", "FCAT_MYUNGJO", "FCAT_UNKNOWN"),
    )
    add(
        head,
        (*char, H + "underline"),
        type=enum("NONE", "BOTTOM", "CENTER", "TOP"),
        shape=enum("SOLID"),
        color=hwp_color,
    )
    add(head, (*char, H + "strikeout"), shape=enum("NONE", "3D", "SOLID"), color=hwp_color)
    add(head, (*char, H + "outline"), type=enum("NONE"))
    add(
        head,
        (*char, H + "shadow"),
        type=enum("NONE"),
        color=hwp_color,
        offsetX=integer(-100, 100),
        offsetY=integer(-100, 100),
    )
    add(
        head,
        (*para, H + "breakSetting"),
        breakLatinWord=enum("KEEP_WORD", "BREAK_WORD"),
        breakNonLatinWord=enum("KEEP_WORD", "BREAK_WORD"),
        lineWrap=enum("BREAK", "SQUEEZE"),
    )
    switch = (*para, P + "switch")
    add(
        head,
        (*switch, P + "case"),
        **{
            P + "required-namespace": enum(
                "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar",
                "http://www.hancom.co.kr/hwpml/2016/paragraph",
                "http://www.hancom.co.kr/hwpml/2021/metatag",
            )
        },
    )
    for path in (para, (*switch, P + "case"), (*switch, P + "default")):
        for side in ("intent", "left", "right", "prev", "next"):
            add(
                head,
                (*path, H + "margin", core + side),
                value=integer(-283464, 283464),
                unit=enum("HWPUNIT", "CHAR") if side == "intent" else unit,
            )
        add(
            head,
            (*path, H + "lineSpacing"),
            value=unsigned,
            unit=unit,
            type=enum("PERCENT", "FIXED", "BETWEENLINES", "AT_LEAST"),
        )
    for path in (p, (*table, P + "tr", P + "tc", P + "subList", P + "p")):
        add(section, path, id=generated_id)
        note = (*path, P + "run", P + "ctrl", P + "footNote")
        add(section, note, instId=generated_id)
        add(section, (*note, P + "subList", P + "p"), id=generated_id)
        add(
            section,
            (*path, P + "run", P + "ctrl", P + "autoNum", P + "autoNumFormat"),
            prefixChar=enum("", "문"),
        )
    sides = dict.fromkeys(("left", "right", "top", "bottom"), integer(0, 283464))
    add(section, (*p, P + "run", P + "secPr", P + "pageBorderFill", P + "offset"), **sides)
    add(section, table, pageBreak=enum("CELL", "TABLE", "NONE"))
    add(section, (*table, P + "tr", P + "tc", P + "cellMargin"), **sides)
    equation = (*p, P + "run", P + "equation")
    add(
        section,
        equation,
        font=enum("HYhwpEQ"),
        id=generated_id,
        dropcapstyle=enum("None"),
        version=enum("Equation Version 60"),
        textColor=hwp_rgb,
    )
    add(section, (*p, P + "run", P + "t", P + "tab"), width=integer(0, 283464))
    for obj in (table, equation):
        add(section, (*obj, P + "outMargin"), **{**sides, "bottom": unsigned})
        add(
            section,
            (*obj, P + "sz"),
            width=integer(0, 283464),
            height=integer(0, 283464),
            widthRelTo=enum("ABSOLUTE"),
            heightRelTo=enum("ABSOLUTE"),
            protect=boolean,
        )
        add(
            section,
            (*obj, P + "pos"),
            horzOffset=integer(-283464, 283464),
            vertOffset=integer(-283464, 283464),
            horzRelTo=enum("COLUMN", "PARA", "PAGE", "PAPER"),
            vertRelTo=enum("PARA", "PAGE", "PAPER"),
        )
    return rows


def _font(value: str) -> tuple[str, ...]:
    if value in {"Symbol", "Wingdings", "Courier New", "宋体"}:
        return (value,)
    return (value,) if excel_theme.known_stock_font(value, excel_theme.STANDARD_FONTS) else ()


def _hwp_font(value: str) -> tuple[str, ...]:
    return (value,) if value in HWP_FONTS else _font(value)


def char_reference(value: str) -> tuple[str, ...]:
    return unsigned(value)


@StructuralLiteral
def table_id(value: str) -> tuple[str, ...]:
    if not re.fullmatch(r"[0-9]{1,10}", value) or int(value) > 2**32 - 1:
        return ()
    canonical = str(int(value))
    return (value,) if value == canonical else (value, canonical)


def generated_id(value: str) -> tuple[str, ...]:
    return table_id(value)


def num_reference(value: str) -> tuple[str, ...]:
    return integer(0, 2**31 - 1)(value)


@dataclass
class References:
    numbering_bound: bool = False
    styles: Counter[str] = field(default_factory=Counter)
    chars: Counter[str] = field(default_factory=Counter)
    nums: Counter[str] = field(default_factory=Counter)
    abstracts: Counter[str] = field(default_factory=Counter)
    tables: Counter[str] = field(default_factory=Counter)
    links: dict[str, str] = field(default_factory=dict)

    @staticmethod
    def uses_header(package: etree._Element) -> bool:
        manifests = package.findall(OPF + "manifest")
        if len(manifests) != 1:
            return False
        items = manifests[0].findall(OPF + "item")
        headers = [
            item for item in items if item.get("href") in {"Contents/header.xml", "header.xml"}
        ]
        if len(headers) != 1 or headers[0].get("media-type") != "application/xml":
            return False
        identifier = headers[0].get("id")
        return bool(identifier and sum(item.get("id") == identifier for item in items) == 1)

    @staticmethod
    def uses_numbering(rels: etree._Element, types: etree._Element) -> bool:
        package = "{http://schemas.openxmlformats.org/package/2006/relationships}"
        if rels.tag != package + "Relationships":
            return False
        edges = rels.findall(package + "Relationship")
        numbering = [
            edge
            for edge in edges
            if edge.get("Type")
            == "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"
        ]
        overrides = [
            item
            for item in types.findall(
                "{http://schemas.openxmlformats.org/package/2006/content-types}Override"
            )
            if item.get("PartName") == "/word/numbering.xml"
        ]
        if len(numbering) != 1 or len(overrides) != 1:
            return False
        edge = numbering[0]
        return bool(
            edge.get("Id")
            and sum(candidate.get("Id") == edge.get("Id") for candidate in edges) == 1
            and edge.get("Target") in {"numbering.xml", "/word/numbering.xml"}
            and edge.get("TargetMode", "Internal") == "Internal"
            and overrides[0].get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
        )

    def load_tables(self, section: etree._Element) -> None:
        if section.tag != S + "sec":
            raise FileProtectionError("검사할 수 없는 한컴 본문 부품입니다.")
        for table in section.iter(P + "tbl"):
            if values := table_id(table.get("id", "")):
                self.tables[values[-1]] += 1

    def load(self, root: etree._Element) -> None:
        if root.tag == H + "head":
            for node in root.iterfind(f"{H}refList/{H}charProperties/{H}charPr"):
                values = unsigned(node.get("id", ""))
                if values:
                    self.chars[values[-1]] += 1
        elif root.tag == W + "numbering":
            for node in root.findall(W + "abstractNum"):
                values = num_reference(node.get(W + "abstractNumId", ""))
                if values:
                    self.abstracts[values[-1]] += 1
            for node in root.findall(W + "num"):
                values = num_reference(node.get(W + "numId", ""))
                if values:
                    self.nums[values[-1]] += 1
                    targets = node.findall(W + "abstractNumId")
                    if len(targets) == 1 and (
                        target := num_reference(targets[0].get(W + "val", ""))
                    ):
                        self.links[values[-1]] = target[-1]

    def valid(self, parser: Parser, canonical: str) -> bool:
        if parser is table_id:
            return self.tables[canonical] == 1
        if parser is char_reference:
            return self.chars[canonical] == 1
        if parser is num_reference and canonical != "0":
            return self.nums[canonical] == 1 and self.abstracts[self.links.get(canonical, "")] == 1
        return True


_NO_CHAR_STYLE = StructuralLiteral(enum("4294967295"))
_PAPER_CODE = enum(*(str(code) for code in range(1, 119) if code not in {48, 49}))
_LANG_ID = integer(0, 65535)
_PARAGRAPH_IDS = {W14 + "paraId": paragraph_id, W14 + "textId": paragraph_id}
_FIXED_HCF_COMPONENTS = {
    "xmlVersion": frozenset({"1.2", "1.4", "1.5"}),
    "buildNumber": frozenset({"0", "1"}),
}


def fixed_hcf_component(part: str, node: etree._Element, key: str, value: str) -> bool:
    return (
        part == "version.xml"
        and node.tag == "{http://www.hancom.co.kr/hwpml/2011/version}HCFVersion"
        and node.getparent() is None
        and node.get("application") == "Hancom Office Hangul"
        and value in _FIXED_HCF_COMPONENTS.get(key, ())
    )


def generated_word_id(parser: Parser, key: str) -> str | None:
    if parser is revision_id:
        return "word-rsid"
    if parser is paragraph_id:
        return "word-para-id" if key == W14 + "paraId" else "word-text-id"
    return None


def fixed_font(parser: Parser) -> bool:
    return parser is _font or parser is _hwp_font


_HWP_STYLE_PAIRS = {
    ("바탕글", "Normal"),
    ("본문", "Body"),
    ("쪽 번호", "Page Number"),
    ("머리말", "Header"),
    ("각주", "Footnote"),
    ("미주", "Endnote"),
    ("메모", "Memo"),
    ("차례 제목", "TOC Heading"),
    ("캡션", "Caption"),
    *((f"개요 {i}", f"Outline {i}") for i in range(1, 11)),
    *((f"차례 {i}", f"TOC {i}") for i in range(1, 4)),
}
_ROWS = _rules()
_PARTS = {part for part, _ in _ROWS}
_TAGS = {path[-1] for _, path in _ROWS}
_REGISTERED_PAIRS = {(path[-1], key) for (_, path), attrs in _ROWS.items() for key in attrs}


def registered_pair(tag: str, key: str) -> bool:
    return (tag, key) in _REGISTERED_PAIRS


_STORY = re.compile(
    r"word/(?:document|header[0-9]+|footer[0-9]+|comments|footnotes|endnotes)\.xml|Contents/section[0-9]+\.xml"
)


def is_story(name: str) -> bool:
    return _STORY.fullmatch(name) is not None


def story_labels(root: etree._Element) -> excel_numbers.IdentifierLabel:
    runs = [node.text or "" for node in root.iter(W + "t", W + "delText", P + "t")]
    return excel_numbers.identifier_labels("".join(runs)) | excel_numbers.identifier_labels(
        " ".join(runs)
    )


# Values outside these ordinary layout bounds also receive full text detection.
_MEASUREMENT_LIMITS = {
    (element, prefix + key): limit
    for prefix, element, keys, limit in (
        (W, W + "pgMar", "top bottom left right header footer gutter", 31680),
        (W, W + "pgSz", "w h", 31680),
        (W, W + "spacing", "before after line", 31680),
        (W, W + "ind", "left right start end hanging firstLine", 31680),
        ("", H + "charPr", "height", 409600),
        ("", P + "pagePr", "width height", 283464),
        ("", P + "sz", "width height", 283464),
        ("", P + "cellSz", "width height", 283464),
        ("", P + "margin", "top bottom left right header footer gutter", 283464),
        ("", P + "outMargin", "top bottom left right", 283464),
        ("", P + "inMargin", "top bottom left right", 283464),
        ("", P + "secPr", "spaceColumns", 283464),
        ("", P + "noteSpacing", "betweenNotes belowLine aboveLine", 283464),
    )
    for key in keys.split()
}


def measurement_limit(node: etree._Element, key: str) -> int | None:
    if node.tag == H + "lineSpacing" and key == "value":
        return 158400 if node.get("type") in {"FIXED", "BETWEENLINES", "AT_LEAST"} else 500
    return _MEASUREMENT_LIMITS.get((node.tag, key))


_WORD_STORIES = {
    "word/document.xml",
    "word/header*.xml",
    "word/footer*.xml",
    "word/comments.xml",
    "word/footnotes.xml",
    "word/endnotes.xml",
}

_RSID_ATTRS = {
    W + element: {W + key: revision_id for key in keys}
    for element, keys in {
        "p": ("rsidR", "rsidRPr", "rsidDel", "rsidP", "rsidRDefault"),
        "r": ("rsidR", "rsidRPr", "rsidDel"),
        "tr": ("rsidR", "rsidRPr", "rsidDel", "rsidTr"),
        "sectPr": ("rsidR", "rsidRPr", "rsidDel", "rsidSect"),
    }.items()
}


@dataclass
class Part:
    name: str
    references: References

    @classmethod
    def for_xml(cls, name: str, references: References):
        if re.fullmatch(r"Contents/section[0-9]+\.xml", name):
            name = "Contents/section*.xml"
        elif match := re.fullmatch(r"word/(header|footer)[0-9]+\.xml", name):
            name = f"word/{match[1]}*.xml"
        if name not in _PARTS:
            return None
        return cls(name, references)

    def attributes(self, node: etree._Element):
        if node.tag not in _TAGS and node.tag not in _RSID_ATTRS:
            return {}
        path = (*reversed([p.tag for p in node.iterancestors()]), node.tag)
        rows = _ROWS.get((self.name, path), {})
        if self.name == "version.xml" and node.get("application") != "Hancom Office Hangul":
            return {}
        if (
            node.tag == H + "style"
            and "langID" in rows
            and (node.get("name"), node.get("engName")) in _HWP_STYLE_PAIRS
        ):
            rows = rows | {"name": enum(node.get("name")), "engName": enum(node.get("engName"))}
        if H + "paraPr" in path and P + "case" in path and node.tag != P + "case":
            case = next(i for i in node.iterancestors() if i.tag == P + "case")
            if (
                case.get(P + "required-namespace")
                != "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar"
            ):
                rows = {}
        if self.name.startswith("word/") and node.tag in _RSID_ATTRS:
            rows = rows | _RSID_ATTRS[node.tag]
        if node.tag == W + "p" and self.name in _WORD_STORIES:
            rows = rows | _PARAGRAPH_IDS
        elif node.tag == W + "pgSz" and self.name in _WORD_STORIES:
            rows = rows | {W + "code": _PAPER_CODE}
        elif (
            node.tag == H + "paraHead"
            and "charPrIDRef" in rows
            and node.get("charPrIDRef") == "4294967295"
        ):
            rows = rows | {"charPrIDRef": _NO_CHAR_STYLE}
        elif node.tag == P + "tbl" and self.name == "Contents/section*.xml":
            rows = rows | {"id": table_id}
        if node.tag in (H + "paraHead", H + "style"):
            key = "charPrIDRef" if node.tag == H + "paraHead" else "langID"
            if key in node.attrib and key not in rows:
                raise FileProtectionError(f"검사할 수 없는 한컴 헤더 속성입니다. [{self.name}]")
        if W + "count" in rows and (count := node.get(W + "count")) is not None:
            parsed = rows[W + "count"](count)
            if not parsed or len(node.findall(W + "lsdException")) > int(parsed[-1]):
                raise FileProtectionError("검사할 수 없는 잠재 스타일 개수입니다.")
        return rows

    def views(self, parser: Parser, value: str) -> tuple[str, ...]:
        result = parser(value)
        if not result or not self.references.valid(parser, result[-1]):
            raise FileProtectionError(f"검사할 수 없는 문서 구조 속성입니다. [{self.name}]")
        return result
