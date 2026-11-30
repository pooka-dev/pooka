"""Allowlisted Excel DrawingML theme coordinates and fixed metadata."""

import re
from collections.abc import Callable
from functools import partial

import lxml.etree as etree

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
THEME_NS = "http://schemas.microsoft.com/office/thememl/2012/main"
THEME_FAMILY = "{" + THEME_NS + "}themeFamily"
_THEME_URI = "{05A4C25C-085E-4340-85A3-A5531E510DB2}"
_THEME_PART = re.compile(r"xl/theme/theme[0-9]+\.xml")
_INTEGER = re.compile(r"-?[0-9]{1,14}")
_PANOSE = re.compile(r"[0-9a-fA-F]{20}")
_GUID = re.compile(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}")
_ANGLE = 21600000
_COORDINATE = 27273042316900
_THEME_NAMES = {
    "Office",
    "Office Theme",
    "Office 2007 - 2010",
    "Office Theme 2007 - 2010",
    "Office 2013 - 2022",
    "Office 2013 - 2022 Theme",
    "Office テーマ",
    "Office 主题",
    "Office 主题\u200b\u200b",
}
_FONT_SCHEME_NAMES = _THEME_NAMES | {"Franklin Gothic"}
STANDARD_FONTS = {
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
_FONT_NAMES = {
    "Arial",
    "Arial Unicode MS",
    "Arial Black",
    "Calibri",
    "Calibri Light",
    "Cambria",
    "Century Gothic",
    "Consolas",
    "Corbel",
    "Constantia",
    "Candara",
    "Tahoma",
    "Verdana",
    "Franklin Gothic Book",
    "Franklin Gothic Medium",
    "Franklin Gothic Demi",
    "Georgia",
    "Trebuchet MS",
    "Tw Cen MT",
    "Times New Roman",
    "Garamond",
    "Book Antiqua",
    "Apple SD Gothic Neo",
    "AppleGothic",
    "Hiragino Kaku Gothic Pro W3",
    "Hiragino Kaku Gothic ProN W3",
    "Hiragino Mincho ProN W3",
    "Osaka",
    "Batang",
    "Dotum",
    "Gulim",
    "Malgun Gothic",
    "Meiryo",
    "Meiryo UI",
    "Microsoft JhengHei",
    "Microsoft YaHei",
    "PMingLiU",
    "MingLiU",
    "MingLiU-ExtB",
    "MS Gothic",
    "MS Mincho",
    "MS PGothic",
    "MS PMincho",
    "Yu Gothic",
    "Yu Mincho",
    "SimSun",
    "NSimSun",
    "SimHei",
    "KaiTi",
    "FangSong",
    "DengXian",
    "Hiragino Sans",
    "HGｺﾞｼｯｸE",
    "HGPｺﾞｼｯｸE",
    "游ゴシック",
    "游明朝",
    "游ゴシック Light",
    "游明朝 Demibold",
    "\uff2d\uff33 \uff30ゴシック",
    "\uff2d\uff33 \uff30明朝",
    "\uff2d\uff33 ゴシック",
    "\uff2d\uff33 明朝",
    "メイリオ",
    "맑은 고딕",
    "굴림",
    "바탕",
    "돋움",
    "宋体",
    "新宋体",
    "黑体",
    "微軟正黑體",
    "Mangal",
    "Gautami",
    "Latha",
    "Raavi",
    "Vrinda",
    "Shruti",
    "Tunga",
    "Sylfaen",
    "Estrangelo Edessa",
    "Euphemia",
    "Iskoola Pota",
    "Nyala",
    "Kartika",
    "Plantagenet Cherokee",
    "DaunPenh",
    "Mongolian Baiti",
    "Microsoft Himalaya",
    "Microsoft Yi Baiti",
    "Impact",
    "DokChampa",
    "MV Boli",
    "Segoe UI",
    "Segoe UI Light",
    "Leelawadee UI",
    "Nirmala UI",
    "Kalinga",
    "Utsaah",
    "Vijaya",
    "Aharoni",
    "David",
    "Arial Hebrew",
    "Sakkal Majalla",
    "Traditional Arabic",
    "Cordia New",
    "Browallia New",
    "Angsana New",
    "Arial Narrow",
    "Arial CE",
    "Times New Roman CE",
    "Ebrima",
    "Microsoft Uighur",
    "MoolBoran",
    "Javanese Text",
    "Myanmar Text",
    "Phagspa",
    "Microsoft Tai Le",
    "Microsoft New Tai Lue",
    "新細明體",
    "等线",
    "等线 Light",
    "LilyUPC",
    "Yu Gothic Light",
    "HG創英角ｺﾞｼｯｸUB",
    "华文楷体",
    "微软雅黑",
    "微软雅黑 Light",
    "細明體",
    "HG教科書体",
    "Malgun Gothic Semilight",
    "ArialMT",
    "Roboto",
    "Microsoft YaHei Light",
}
_SCRIPTS = {
    "Arab",
    "Hebr",
    "Hans",
    "Hant",
    "Jpan",
    "Hang",
    "Thai",
    "Ethi",
    "Beng",
    "Gujr",
    "Khmr",
    "Knda",
    "Guru",
    "Cans",
    "Cher",
    "Deva",
    "Geor",
    "Mlym",
    "Orya",
    "Taml",
    "Telu",
    "Tibt",
    "Thaa",
    "Sinh",
    "Mong",
    "Viet",
    "Uigh",
    "Yiii",
    "Laoo",
    "Syrc",
    "Armn",
    "Java",
    "Bugi",
    "Bopo",
    "Bamu",
    "Nkoo",
    "Olck",
    "Osma",
    "Phag",
    "Sylo",
    "Syrn",
    "Syrj",
    "Syre",
    "Sora",
    "Tfng",
    "Newa",
    "Mymr",
    "Kali",
    "Lisu",
    "Lana",
    "Tale",
    "Talu",
    "Tavt",
    "Copt",
    "Brah",
}
_ALIGNMENT = {"tl", "t", "tr", "l", "ctr", "r", "bl", "b", "br"}

_APP = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
_VT = "{http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes}"
_APPLICATIONS = {"Microsoft Excel", "Microsoft Macintosh Excel", "Microsoft Office Excel"}
_HEADING_NAMES = {
    "Worksheets",
    "Named Ranges",
    "Charts",
    "ワークシート",
    "名前付き範囲",
    "グラフ",
    "Feuilles de calcul",
    "Arbeitsblätter",
    "工作表",
    "워크시트",
}


def _path(*names: str) -> tuple[str, ...]:
    return tuple(name if name.startswith("{") else A + name for name in names)


def _int(low: int, high: int, value: str) -> str | None:
    if _INTEGER.fullmatch(value) and low <= int(value) <= high:
        return str(int(value))
    return None


def _pick(choices: set[str], value: str) -> str | None:
    return value if value in choices else None


def _pattern(pattern: re.Pattern[str], value: str) -> str | None:
    return value if pattern.fullmatch(value) is not None else None


_BOOL = partial(_pick, {"0", "1", "true", "false"})
_POSITIVE = partial(_int, 0, _COORDINATE)
_FIXED_PERCENT = partial(_int, 0, 100000)
_SIGNED_PERCENT = partial(_int, -(2**31), 2**31 - 1)
_THEME = _path("theme")
_ELEMENTS = _THEME + _path("themeElements")
_FONT = _ELEMENTS + _path("fontScheme")
_FORMAT = _ELEMENTS + _path("fmtScheme")
_OBJECT_DEFAULTS = tuple(_THEME + _path("objectDefaults", kind) for kind in ("spDef", "lnDef"))
_EFFECT_STYLE = _FORMAT + _path("effectStyleLst", "effectStyle")
_SHADOW = _EFFECT_STYLE + _path("effectLst", "outerShdw")
_LINES = (
    _FORMAT + _path("lnStyleLst", "ln"),
    *(base + _path("spPr", "ln") for base in _OBJECT_DEFAULTS),
)
_EXTENSION = _THEME + _path("extLst", "ext")
_FAMILY = (*_EXTENSION, THEME_FAMILY)
_GRADIENTS = tuple(
    base + _path("gradFill")
    for base in (_FORMAT + _path("bgFillStyleLst"), _FORMAT + _path("fillStyleLst"), *_LINES)
)
_COLORS = (
    *(base + _path("gsLst", "gs") for base in _GRADIENTS),
    _FORMAT + _path("fillStyleLst", "solidFill"),
    _FORMAT + _path("bgFillStyleLst", "solidFill"),
    *(base + _path("solidFill") for base in _LINES),
    _SHADOW,
)
_ATTRS: dict[tuple[str, ...], dict[str, Callable[[str], str | None]]] = {
    _FAMILY: {"id": partial(_pattern, _GUID), "vid": partial(_pattern, _GUID)},
    **{base: {"algn": partial(_pick, {"ctr", "in"})} for base in _LINES},
    **{base + _path("miter"): {"lim": partial(_int, 0, 2**31 - 1)} for base in _LINES},
    **{
        base + _path("bodyPr"): {
            **dict.fromkeys(("lIns", "tIns", "rIns", "bIns"), _POSITIVE),
            "vertOverflow": partial(_pick, {"overflow", "ellipsis", "clip"}),
            "wrap": partial(_pick, {"none", "square"}),
            "upright": _BOOL,
        }
        for base in _OBJECT_DEFAULTS
    },
    _SHADOW: {
        "blurRad": _POSITIVE,
        "dist": _POSITIVE,
        "dir": partial(_int, 0, _ANGLE - 1),
        "algn": partial(_pick, _ALIGNMENT),
        "rotWithShape": _BOOL,
    },
    _EFFECT_STYLE + _path("scene3d", "lightRig", "rot"): {
        attr: partial(_int, -_ANGLE, _ANGLE) for attr in ("lat", "lon", "rev")
    },
    _EFFECT_STYLE + _path("sp3d", "bevelT"): dict.fromkeys(("w", "h"), _POSITIVE),
    **{base: {"rotWithShape": _BOOL} for base in _GRADIENTS},
    **{
        base + _path("lin"): {"ang": partial(_int, 0, _ANGLE - 1), "scaled": _BOOL}
        for base in _GRADIENTS
    },
    **{base + _path("gsLst", "gs"): {"pos": _FIXED_PERCENT} for base in _GRADIENTS},
    **{
        base + _path("path", "fillToRect"): dict.fromkeys("ltrb", _SIGNED_PERCENT)
        for base in _GRADIENTS
    },
    **{
        base + _path(color, mod): {"val": validator}
        for base in _COLORS
        for color in ("schemeClr", "srgbClr")
        for mod, validator in (
            ("lumMod", partial(_int, 0, 2**31 - 1)),
            ("satMod", partial(_int, 0, 2**31 - 1)),
            ("tint", _FIXED_PERCENT),
            ("shade", _FIXED_PERCENT),
            ("alpha", _FIXED_PERCENT),
        )
    },
    **{
        _FONT + _path(family, kind): {"panose": partial(_pattern, _PANOSE)}
        for family in ("majorFont", "minorFont")
        for kind in ("latin", "ea", "cs")
    },
}
_FONT_PATHS = {
    _FONT + _path(family, kind)
    for family in ("majorFont", "minorFont")
    for kind in ("latin", "ea", "cs", "font")
}
_TOKENS = {*_ATTRS, *_FONT_PATHS, _THEME, _FONT, _FAMILY, _EXTENSION}
_TAGS = {path[-1] for path in _TOKENS}


def is_theme(part: str) -> bool:
    return _THEME_PART.fullmatch(part) is not None


def theme_path(node: etree._Element) -> tuple[str, ...]:
    if node.tag in _TAGS:
        return (*reversed([parent.tag for parent in node.iterancestors()]), node.tag)
    return ()


def invalid_theme_extension(path: tuple[str, ...], node: etree._Element) -> bool:
    if path != _EXTENSION:
        return False
    known_uri = node.get("uri", "").upper() == _THEME_URI
    children = [child.tag for child in node]
    return (known_uri or THEME_FAMILY in children) and (not known_uri or children != [THEME_FAMILY])


def known_theme_name(path: tuple[str, ...]) -> bool:
    return path == _FAMILY


def known_stock_font(value: str, previously_known_fonts: set[str]) -> bool:
    return value in previously_known_fonts or value in _FONT_NAMES


def typed_theme_attribute(
    path: tuple[str, ...],
    key: str,
    value: str,
    previously_known_fonts: set[str],
    *,
    strict_fonts: bool = False,
) -> tuple[str, ...] | None:
    if path == _EXTENSION and key == "uri" and value.upper() == _THEME_URI:
        return (value,)
    if key == "name":
        if path in {_THEME, _FAMILY} and value in _THEME_NAMES:
            return (value,)
        if path == _FONT and value in _FONT_SCHEME_NAMES:
            return (value,)
    if path in _FONT_PATHS and key == "typeface":
        if known_stock_font(value, previously_known_fonts):
            return (value,)
        if strict_fonts:
            return (value,) if value == "" and path[-1] in {A + "ea", A + "cs"} else ()
    if path in _FONT_PATHS and path[-1] == A + "font" and key == "script":
        return (value,) if value in _SCRIPTS else None
    validator = _ATTRS.get(path, {}).get(key)
    if validator is None:
        return None
    canonical = validator(value)
    if canonical is None:
        return ()
    return (value,) if canonical == value else (value, canonical)


def known_app_text(node: etree._Element) -> bool:
    parent = node.getparent()
    if (
        node.tag == _APP + "Application"
        and parent is not None
        and parent.tag == _APP + "Properties"
        and parent.getparent() is None
    ):
        return node.text in _APPLICATIONS
    if node.tag != _VT + "lpstr" or node.text not in _HEADING_NAMES:
        return False
    ancestors = tuple(item.tag for item in node.iterancestors())
    if ancestors != (_VT + "variant", _VT + "vector", _APP + "HeadingPairs", _APP + "Properties"):
        return False
    sibling = parent.getnext()
    vector = parent.getparent()
    return (
        vector.get("baseType") == "variant"
        and len(vector) <= 64
        and vector.index(parent) % 2 == 0
        and len(parent) == 1
        and sibling is not None
        and sibling.tag == _VT + "variant"
        and len(sibling) == 1
        and sibling[0].tag == _VT + "i4"
        and _int(0, 65534, sibling[0].text or "") is not None
    )


def is_sheet_title(node: etree._Element) -> bool:
    return node.tag == _VT + "lpstr" and tuple(parent.tag for parent in node.iterancestors()) == (
        _VT + "vector",
        _APP + "TitlesOfParts",
        _APP + "Properties",
    )
