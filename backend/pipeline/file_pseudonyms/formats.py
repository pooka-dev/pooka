"""Bounded parsers for UTF-8 text and a deliberately narrow set of XML packages."""

import csv
import io
import re
from collections.abc import Callable
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

import lxml.etree as etree

MAX_BYTES = 4 * 1024 * 1024
_MAX_EXPANDED = 16 * 1024 * 1024
_MAX_ENTRIES = 128
_TEXT = {".md", ".txt", ".csv"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_WORD_HYPHENS = {_W + "softHyphen": "", _W + "noBreakHyphen": "-"}
_WORD_BREAKS = {_W + name for name in ("tab", "ptab", "br", "cr", "sym")}
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_PARTS = {
    ".docx": (
        "word/document.xml",
        r"(?:word/(?:document|styles|numbering|fontTable|settings|webSettings|footnotes|endnotes|"
        r"comments|header\d+|footer\d+|theme/theme\d+)\.xml|"
        r"word/_rels/(?:document|header\d+|footer\d+|footnotes|endnotes|comments)\.xml\.rels)",
    ),
    ".xlsx": (
        "xl/workbook.xml",
        r"(?:xl/(?:workbook|styles|sharedStrings|theme/theme\d+|worksheets/sheet\d+)\.xml|"
        r"xl/_rels/workbook\.xml\.rels)",
    ),
    ".hwpx": (
        "Contents/content.hpf",
        r"(?:mimetype|version\.xml|settings\.xml|META-INF/(?:container|manifest)\.xml|"
        r"Contents/(?:content\.hpf|(?:header|section\d+)\.xml)|Preview/PrvText\.txt)",
    ),
}
_REQUIRED_ROOTS = {
    "word/document.xml": _W + "document",
    "xl/workbook.xml": _X + "workbook",
    "Contents/content.hpf": "{http://www.idpf.org/2007/opf/}package",
    "META-INF/container.xml": "{urn:oasis:names:tc:opendocument:xmlns:container}container",
    "[Content_Types].xml": "{http://schemas.openxmlformats.org/package/2006/content-types}Types",
    "_rels/.rels": "{http://schemas.openxmlformats.org/package/2006/relationships}Relationships",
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
    bom = data.startswith(b"\xef\xbb\xbf")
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
    return (b"\xef\xbb\xbf" if bom else b"") + result.encode("utf-8")


def _parts(data: bytes, suffix: str, transform: Transform) -> bytes:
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
        if suffix == ".hwpx" and not {"mimetype", "META-INF/container.xml"} <= names:
            raise _unsupported()
        if suffix == ".hwpx":
            items.sort(key=lambda item: item.filename != "mimetype")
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
                    re.fullmatch(part_pattern, name)
                    or (suffix != ".hwpx" and re.fullmatch(_OPC, name))
                )
            ):
                raise _unsupported()
            transform(name, False)
            raw = source.read(part)
            if name == "mimetype":
                if raw != b"application/hwp+zip":
                    raise _unsupported()
                target.writestr(ZipInfo(name), raw, ZIP_STORED)
                continue
            if name == "Preview/PrvText.txt":
                changed = _text(raw, ".txt", transform)
            else:
                changed = _xml(raw, name, names, transform)
            target.writestr(ZipInfo(name), changed, ZIP_DEFLATED)
    return output.getvalue()


def _reference(value: str, attribute: str, name: str, names: set[str]) -> None:
    if attribute not in {"href", "full-path", "Target", "PartName"}:
        # Structural MIME and relationship type values may use standard namespace URLs.
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+./:@_-]{0,199}", value):
            raise _unsupported()
        return
    if not re.fullmatch(r"/?[A-Za-z0-9_./\[\]-]+", value) or ".." in PurePosixPath(value).parts:
        raise _unsupported()
    parent = PurePosixPath(name).parent
    if parent.name == "_rels":
        parent = parent.parent
    candidates = {value.lstrip("/"), str(parent / value)}
    if name == "Contents/content.hpf":
        candidates.add("Contents/" + value)
    if not names.intersection(candidates):
        raise _unsupported()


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


def _xml(raw: bytes, name: str, names: set[str], transform: Transform) -> bytes:
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, remove_comments=True, remove_pis=True
    )
    root = etree.fromstring(raw, parser)
    expected = _REQUIRED_ROOTS.get(name)
    if root.getroottree().docinfo.doctype or (expected is not None and root.tag != expected):
        raise _unsupported()
    handled = set()
    inspected_namespaces = set()
    inspected_names: set[str] = set()

    def inspect_name(localname: str) -> None:
        if localname not in inspected_names:
            transform(localname, False)
            inspected_names.add(localname)

    for node in root.iter():
        for prefix, uri in node.nsmap.items():
            if (prefix, uri) not in inspected_namespaces:
                inspected_namespaces.add((prefix, uri))
                if prefix:
                    transform(prefix, False)
                transform(uri, False)
        value = etree.QName(node)
        inspect_name(value.localname)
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
            attribute = etree.QName(key).localname
            inspect_name(attribute)
            if attribute == "TargetMode":
                if val != "Internal":
                    raise _unsupported()
            elif attribute in _REFERENCE_ATTRS:
                _reference(val, attribute, name, names)
                transform(val, False)
            elif val.strip():
                editable = attribute in {"author", "initials", "descr", "title"}  # user metadata
                if node.tag == _X + "sheet" and attribute == "name":
                    # Sheet names can be referred to by formulas. Refuse a change rather than
                    # introducing dangling references or overlong Excel names.
                    editable = False
                edits = transform(val, editable)
                if edits:
                    node.set(key, _apply(val, edits))
        if node not in handled and node.text and node.text.strip():
            editable_node = node.tag in _CONTENT or (
                name.startswith("docProps/") and value.localname in _TEXT_NAMES
            )
            edits = transform(node.text, editable_node)
            if edits:
                node.text = _apply(node.text, edits)
        if node.tail and node.tail.strip():
            transform(node.tail, False)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def rewrite(data: bytes, suffix: str, transform: Transform) -> bytes:
    suffix = suffix.lower()
    try:
        if suffix in _TEXT:
            return _text(data, suffix, transform)
        if suffix in _PARTS:
            return _parts(data, suffix, transform)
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
