"""Word style declarations and references shared by the story and definition parts."""

import re
from collections import Counter

import lxml.etree as etree

from .errors import FileProtectionError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
_BUILTIN_NAMES = {
    "Normal",
    "Normal Table",
    "Default Paragraph Font",
    "Header",
    "Footer",
    "header",
    "footer",
    "Title",
    "Subtitle",
    "Strong",
    "Emphasis",
    "List Paragraph",
    "Table Grid",
    "No Spacing",
    *(f"heading {n}" for n in range(1, 10)),
    *(f"Heading {n}" for n in range(1, 10)),
}
_TABLE_STYLES = {
    "Light Shading",
    "Light List",
    "Light Grid",
    "Medium Shading 1",
    "Medium Shading 2",
    "Medium List 1",
    "Medium List 2",
    "Medium Grid 1",
    "Medium Grid 2",
    "Medium Grid 3",
    "Dark List",
    "Colorful Shading",
    "Colorful List",
    "Colorful Grid",
    "Grid Table 1 Light",
    "Grid Table 2",
    "Grid Table 3",
    "Grid Table 4",
    "Grid Table 5 Dark",
    "Grid Table 6 Colorful",
    "Grid Table 7 Colorful",
    "List Table 1 Light",
    "List Table 2",
    "List Table 3",
    "List Table 4",
    "List Table 5 Dark",
    "List Table 6 Colorful",
    "List Table 7 Colorful",
}
_BUILTIN_NAMES.update(_TABLE_STYLES)
_BUILTIN_NAMES.update(f"{name} Accent {n}" for name in _TABLE_STYLES for n in range(1, 7))
_BUILTIN_IDS = {name.replace(" ", "") for name in _BUILTIN_NAMES} | {"TableNormal", "NoList"}
_REFS = {
    "pStyle": {"pPr", "lvl"},
    "rStyle": {"rPr"},
    "tblStyle": {"tblPr"},
    "basedOn": {"style"},
    "next": {"style"},
    "link": {"style"},
    "numStyleLink": {"abstractNum"},
    "styleLink": {"abstractNum"},
}


def declared(styles: etree._Element, rels: etree._Element, types: etree._Element) -> Counter[str]:
    pr = "{http://schemas.openxmlformats.org/package/2006/relationships}"
    ct = "{http://schemas.openxmlformats.org/package/2006/content-types}"
    edges = rels.findall(pr + "Relationship")
    links = [n for n in edges if n.get("Type") == _REL]
    overrides = [
        n for n in types.findall(ct + "Override") if n.get("PartName") == "/word/styles.xml"
    ]
    if not (
        styles.tag == W + "styles"
        and rels.tag == pr + "Relationships"
        and len(links) == len(overrides) == 1
        and overrides[0].get("ContentType") == _MIME
        and links[0].get("Target") in {"styles.xml", "/word/styles.xml"}
        and links[0].get("TargetMode", "Internal") == "Internal"
        and links[0].get("Id")
        and sum(n.get("Id") == links[0].get("Id") for n in edges) == 1
    ):
        return Counter()
    return Counter(
        n.get(W + "styleId") for n in styles.findall(W + "style") if W + "styleId" in n.attrib
    )


def attribute(name: str, node: etree._Element, key: str) -> str | None:
    if not node.tag.startswith(W) or node.getparent() is None:
        return None
    local = node.tag[len(W) :]
    if name == "word/styles.xml":
        path = tuple(n.tag for n in node.iterancestors())
        if path == (W + "styles",) and local == "style" and key == W + "styleId":
            return "id"
        if (path == (W + "style", W + "styles") and local == "name" and key == W + "val") or (
            path == (W + "latentStyles", W + "styles")
            and local == "lsdException"
            and key == W + "name"
        ):
            return "name"
        if (
            local in {"basedOn", "next", "link"}
            and path == (W + "style", W + "styles")
            and key == W + "val"
        ):
            return "id"
    if key != W + "val" or local not in _REFS:
        return None
    parent = node.getparent()
    if parent.tag not in {W + t for t in _REFS[local]}:
        return None
    ancestry = tuple(reversed([n.tag for n in node.iterancestors()]))
    if (
        name == "word/numbering.xml"
        and ancestry[:2] == (W + "numbering", W + "abstractNum")
        and ancestry[2:] in ((), (W + "lvl",), (W + "lvl", W + "rPr"), (W + "lvl", W + "pPr"))
    ):
        return "id"
    if (
        name == "word/styles.xml"
        and ancestry[:2] == (W + "styles", W + "style")
        and local in {"pStyle", "rStyle", "tblStyle"}
        and ancestry[2:-1] in ((), (W + "tblStylePr",))
    ):
        return "id"
    if local not in {"pStyle", "rStyle", "tblStyle"}:
        return None
    story = re.fullmatch(
        r"word/(document|header[0-9]+|footer[0-9]+|comments|footnotes|endnotes)\.xml", name
    )
    if not story:
        return None
    root = re.sub(r"\d+$", "", story[1])
    if ancestry[0] != W + {"header": "hdr", "footer": "ftr"}.get(root, root):
        return None
    container = {"pStyle": "p", "rStyle": "r", "tblStyle": "tbl"}[local]
    properties = parent.tag
    if ancestry[-4:] == (W + container, properties, properties + "Change", properties):
        return "id"
    return "id" if len(ancestry) >= 3 and ancestry[-2] == W + container else None


def check_id(value: str, declarations: Counter[str]) -> bool:
    if len(value) > 253 or not value or declarations[value] != 1:
        raise FileProtectionError("스타일 선언 또는 참조를 확인할 수 없습니다.")
    return value in _BUILTIN_IDS


def builtin_name(value: str) -> bool:
    return value in _BUILTIN_NAMES
