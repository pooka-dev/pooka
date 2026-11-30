"""Native Office package evidence and logical text snapshots for 002."""

import ast
import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

XML_PARTS = (".xml", ".rels", ".hpf")
UNSUPPORTED = "지원하지 않거나 검사할 수 없는 파일 구성이 있습니다."
IMMUTABLE = "안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다."
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
LOGICAL_GROUPS = {"p", "si", "c"}
FORMATS = (
    Path(__file__).resolve().parents[1] / "backend/pipeline/file_pseudonyms/formats.py"
)


def package_policy(path=FORMATS):
    names = {"_PARTS", "_OPC", "_UNSAFE_TAGS"}
    source = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in source.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in names
    }


def local(tag):
    return tag.rsplit("}", 1)[-1]


def native_package(path, policy):
    findings = []
    supported = []
    unexpected = []
    unexpected_constructs = []

    def add(part, feature, detail=UNSUPPORTED, *, field=None):
        findings.append(
            {
                "part": part,
                "feature": feature,
                "detail": f"{detail} [{part + '#' + field if field else part}]",
            }
        )

    suffix = path.suffix.lower()
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith("/"):
                continue
            if re.fullmatch(
                r"xl/calcChain\.xml|xl/printerSettings/[^/]+\.bin|"
                r"word/(?:comments(?:Extended|Ids|Extensible)|people)\.xml|"
                r"Preview/PrvImage\.[^/]+|META-INF/container\.rdf",
                name,
            ):
                add(name, "editor-default ZIP member")
                continue
            if not re.fullmatch(policy["_PARTS"][suffix][1], name) and not (
                suffix != ".hwpx" and re.fullmatch(policy["_OPC"], name)
            ):
                unexpected.append(name)
                continue
            supported.append(name)
            if name.endswith(XML_PARTS):
                root = ElementTree.fromstring(archive.read(name))
                for node in root.iter():
                    tag = local(node.tag)
                    if (
                        name == "xl/workbook.xml"
                        and tag == "AlternateContent"
                        and any(local(child.tag) == "absPath" for child in node.iter())
                    ):
                        add(name, "mc:AlternateContent / absPath", field="absPath")
                    elif tag in policy["_UNSAFE_TAGS"]:
                        unexpected_constructs.append({"part": name, "feature": tag})
                    if node.get("TargetMode") not in (None, "Internal"):
                        unexpected_constructs.append(
                            {"part": name, "feature": "non-internal relationship"}
                        )
            if name == "Preview/PrvText.txt":
                raw = archive.read(name)
                try:
                    raw.decode("utf-8")
                except UnicodeDecodeError:
                    add(name, "preview text encoding outside UTF-8")
                else:
                    if b"\x00" in raw:
                        add(name, "preview text with NUL")
            if name == "Contents/content.hpf":
                root = ElementTree.fromstring(archive.read(name))
                for node in root.iter():
                    field = (node.get("name") or local(node.tag)).casefold()
                    value = node.get("content") or (node.text or "").strip()
                    if field in {"creator", "lastsaveby"} and any(
                        c.isalpha() for c in value
                    ):
                        add(name, field, IMMUTABLE, field=field)
    return {
        "nativeLimitationsInInput": findings,
        "supportedInputParts": supported,
        "unexpectedParts": unexpected,
        "unexpectedXmlConstructs": unexpected_constructs,
    }


def text_snapshot(path):
    def logical(raw):
        root = ElementTree.fromstring(raw)
        chunks = []
        attributes = []

        def visit(node):
            tag = local(node.tag)
            grouped = tag in LOGICAL_GROUPS
            if grouped:
                chunks.append(f"\0{node.tag}\0")
            attributes.extend(
                (node.tag, name, value)
                for name, value in sorted(node.attrib.items())
                if name != XML_SPACE
            )
            if node.text and (node.text.strip() or tag in {"t", "delText"}):
                chunks.append(node.text)
            for child in node:
                visit(child)
                if child.tail and child.tail.strip():
                    chunks.append(child.tail)
            if grouped:
                chunks.append("\0")

        visit(root)
        return "".join(chunks), attributes

    with ZipFile(path) as archive:
        return {
            name: logical(archive.read(name))
            if name.endswith(XML_PARTS)
            else archive.read(name)
            for name in archive.namelist()
            if not name.endswith("/")
        }


def changed_text_parts(source, restored):
    original = text_snapshot(source)
    result = text_snapshot(restored)
    return sorted(
        name
        for name in original.keys() | result.keys()
        if name not in original or name not in result or original[name] != result[name]
    )
