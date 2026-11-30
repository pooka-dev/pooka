"""Count Office package hits without emitting protected values."""

import importlib
import io
import re
import sys
from collections.abc import Collection, Iterable, Sequence
from pathlib import Path
from types import ModuleType
from zipfile import ZipFile

from lxml import etree

_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HANCOM = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_EXCEL = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_TEXT_GROUPS = {_WORD + "p", _HANCOM + "p", _EXCEL + "si", _EXCEL + "is"}
_WORD_CONTROLS = {_WORD + key for key in ("tab", "ptab", "br", "cr", "sym")}
_HANCOM_CONTROLS = {
    _HANCOM + key for key in ("tab", "lineBreak", "fieldBegin", "fieldEnd")
}
_TEXT_NODES = {_WORD + "t", _WORD + "delText", _HANCOM + "t", _EXCEL + "t"}
_EXCEL_CONTROL = re.compile(r"_[xX]000[9aAdD]_|[\t\r\n]")
_EXCEL_HEADER = re.compile(
    r'&&|&"[^"]*"|&K(?:[0-9A-Fa-f]{6}|[0-9]{2}[+-][0-9]{2})'
    r"|&(?:[0-9]+|[+-][0-9]+)|&[A-Z]"
)
_TOKEN = re.compile(r"\[FILE_PII_(?:XLSX[DN]_)?[a-f0-9]{32}\]")


def audit_matcher(stage: Path | None):
    if stage is None:
        return None
    # Use the same matcher for both measurements without selecting it in the stable product.
    package = ModuleType("_pooka_office_audit_veilkit")
    package.__path__ = [str(stage / "veilkit")]
    sys.modules[package.__name__] = package
    return importlib.import_module(f"{package.__name__}.known_values").KnownValueMatcher


def _excel_views(text: str, *, header: bool = False) -> tuple[str, str]:
    if header:
        text = _EXCEL_HEADER.sub(
            lambda match: (
                "&"
                if match[0] == "&&"
                else "\t"
                if match[0]
                in {
                    "&L",
                    "&C",
                    "&R",
                    "&P",
                    "&N",
                    "&D",
                    "&T",
                    "&F",
                    "&Z",
                    "&A",
                    "&G",
                }
                else ""
            ),
            text,
        )
    return _EXCEL_CONTROL.sub("", text), _EXCEL_CONTROL.sub(" ", text)


def _paragraph_views(group) -> tuple[str, str, set]:
    joined = []
    separated = []
    handled = set()
    field = None
    for node in group.iterdescendants():
        if (
            next((n for n in node.iterancestors() if n.tag in _TEXT_GROUPS), None)
            is not group
        ):
            continue
        if node.tag in _WORD_CONTROLS | _HANCOM_CONTROLS:
            separated.append(" ")
            if node.tag in _HANCOM_CONTROLS and node.getparent().tag == _HANCOM + "t":
                joined.append(node.tail or "")
                separated.append(node.tail or "")
        elif node.tag in _TEXT_NODES:
            handled.add(node)
            if node.tag.startswith(_WORD):
                active = next(node.iterancestors(_WORD + "fldSimple"), None)
                if active is not field:
                    separated.append(" ")
                    field = active
            joined.append(node.text or "")
            separated.append(node.text or "")
        elif node.tag == _WORD + "noBreakHyphen":
            joined.append("-")
            separated.append("-")
    if group.tag in {_EXCEL + "si", _EXCEL + "is"}:
        compact, visible = _excel_views("".join(joined))
        return compact, visible, handled
    return "".join(joined), "".join(separated), handled


def logical_hits(data: bytes, values: Iterable[str], matcher) -> dict[str, int]:
    counts = {"joined_text": 0, "separated_text": 0, "attributes": 0}
    if not values or matcher is None:
        return counts
    match = matcher(values).residues

    def hits(value: str) -> int:
        return sum(len(match(gap)) for gap in _TOKEN.split(value))

    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name == "Preview/PrvText.txt":
                raw = archive.read(name)
                encoding = (
                    "utf-16"
                    if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
                    else "utf-8-sig"
                )
                preview = raw.decode(encoding)
                counts["joined_text"] += hits(preview)
                counts["separated_text"] += hits(preview)
                continue
            if not name.endswith((".xml", ".rels", ".hpf", ".rdf")):
                continue
            root = etree.fromstring(
                archive.read(name),
                etree.XMLParser(no_network=True, resolve_entities=False),
            )
            handled = set()
            for group in root.iter(*_TEXT_GROUPS):
                joined, separated, nodes = _paragraph_views(group)
                handled.update(nodes)
                counts["joined_text"] += hits(joined)
                counts["separated_text"] += hits(separated)
            for node in root.iter():
                counts["attributes"] += sum(
                    hits(value) for value in node.attrib.values()
                )
                if node not in handled and node.text and node.text.strip():
                    if node.tag.startswith(_EXCEL):
                        joined, separated = _excel_views(
                            node.text,
                            header=bool(
                                re.fullmatch(
                                    r"(?:odd|even|first)(?:Header|Footer)",
                                    etree.QName(node).localname,
                                )
                            ),
                        )
                    else:
                        joined = separated = node.text
                    counts["joined_text"] += hits(joined)
                    counts["separated_text"] += hits(separated)
                if node.tag not in _HANCOM_CONTROLS and node.tail and node.tail.strip():
                    count = hits(node.tail)
                    counts["joined_text"] += count
                    counts["separated_text"] += count
    return counts


def literal_hits(
    data: bytes, groups: Sequence[Collection[str]], tokens: Iterable[str]
) -> dict[str, list[int]]:
    with ZipFile(io.BytesIO(data)) as archive:
        payloads = [archive.comment]
        for info in archive.infolist():
            payloads.extend(
                (info.filename.encode(), info.extra, info.comment, archive.read(info))
            )
    codecs = ("utf-8", "utf-16-le", "utf-16-be")
    # Opaque token IDs can coincidentally contain short protected values.
    patterns = b"|".join(
        re.escape(token.encode(codec)) for token in tokens for codec in codecs
    )
    if patterns:
        split = re.compile(patterns).split
        payloads = [piece for payload in payloads for piece in split(payload) if piece]
    counts: dict[str, list[int]] = {}
    for codec in codecs:
        counts[codec] = []
        for group in groups:
            encoded = [term.encode(codec) for term in group]
            counts[codec].append(
                sum(any(value in piece for piece in payloads) for value in encoded)
            )
    return counts
