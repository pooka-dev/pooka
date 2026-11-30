"""Hancom package records emitted by the desktop editor."""

import hashlib
import re
from collections.abc import Callable

import lxml.etree as etree

from .errors import FileProtectionError
from .word_catalogue import OPF, P, calendar_date

RDF_PART = "META-INF/container.rdf"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
PKG = "http://www.hancom.co.kr/hwpml/2016/meta/pkg#"
SCRIPTS = {
    "Scripts/headerScripts.js": (
        "headersc",
        "f23abe459e32a899af2081e05752afe193fb00489405be94799b3658b7d5688f",
    ),
    "Scripts/sourceScripts.js": (
        "sourcesc",
        "b183762f7dbf29e929380375746fa20260925f89cbfa284a29cf7ab611b8f77a",
    ),
}


def require(condition: bool) -> None:
    if not condition:
        raise FileProtectionError("검사할 수 없는 한컴 재저장 부품입니다.")


def empty_content(node: etree._Element) -> bool:
    return not (node.text or "").strip() and not (node.tail or "").strip()


def validate_rdf(root: etree._Element, names: set[str]) -> None:
    rdf, pkg = "{" + RDF + "}", "{" + PKG + "}"
    require(root.tag == rdf + "RDF" and not root.attrib and empty_content(root))
    for description in root:
        about = description.get(rdf + "about")
        require(
            description.tag == rdf + "Description"
            and set(description.attrib) == {rdf + "about"}
            and (about == "" or about in names)
            and empty_content(description)
            and len(description) == 1
        )
        child = description[0]
        resource = child.get(rdf + "resource")
        require(set(child.attrib) == {rdf + "resource"} and not len(child) and empty_content(child))
        if child.tag == pkg + "hasPart":
            require(about == "" and resource in names)
        elif child.tag == rdf + "type":
            require(
                (about == "" and resource == PKG + "Document")
                or (about == "Contents/header.xml" and resource == PKG + "HeaderFile")
                or (
                    bool(re.fullmatch(r"Contents/section[0-9]+\.xml", about or ""))
                    and resource == PKG + "SectionFile"
                )
            )
        else:
            require(False)


def strip_scripts(
    package: etree._Element, names: set[str], read: Callable[[str], bytes]
) -> set[str]:
    present = names.intersection(SCRIPTS)
    if not present:
        return present
    require(present == set(SCRIPTS))
    manifests, spines = package.findall(OPF + "manifest"), package.findall(OPF + "spine")
    require(len(manifests) == len(spines) == 1)
    for path, (identifier, digest) in SCRIPTS.items():
        require(hashlib.sha256(read(path)).hexdigest() == digest)
        items = [n for n in manifests[0] if n.get("href") == path or n.get("id") == identifier]
        refs = [n for n in spines[0] if n.get("idref") == identifier]
        require(len(items) == len(refs) == 1)
        item, ref = items[0], refs[0]
        require(
            item.tag == OPF + "item"
            and dict(item.attrib)
            == {
                "id": identifier,
                "href": path,
                "media-type": "application/x-javascript ;charset=utf-16",
            }
            and ref.tag == OPF + "itemref"
            and dict(ref.attrib) == {"idref": identifier, "linear": "yes"}
            and all(not len(n) and empty_content(n) for n in (item, ref))
        )
        manifests[0].remove(item)
        spines[0].remove(ref)
    return present


def strip_layout_cache(section: etree._Element) -> None:
    fields = {
        "textpos",
        "vertpos",
        "vertsize",
        "textheight",
        "baseline",
        "spacing",
        "horzpos",
        "horzsize",
        "flags",
    }
    for cache in list(section.iter(P + "linesegarray")):
        require(cache.getparent().tag == P + "p" and not cache.attrib and empty_content(cache))
        for line in cache:
            require(
                line.tag == P + "lineseg"
                and not len(line)
                and empty_content(line)
                and set(line.attrib) == fields
                and all(
                    re.fullmatch(r"-?[0-9]{1,10}", v) and -(2**31) <= int(v) < 2**32
                    for v in line.attrib.values()
                )
            )
        cache.getparent().remove(cache)


_LEGACY_ID_PREFIX = b"pooka-hwpx-id-v1:"
_ID_PREFIX = b"pooka-hwpx-id-v2:"
_MARKED_ALIAS = re.compile(r"00[0-9]{5}")
_ID_RECORD = re.compile(rb"([1-9][0-9]{0,4}|00[0-9]{5})=(\[FILE_PII_[a-f0-9]{32}\])")


def valid_id(value: str, *, table: bool = False) -> bool:
    return bool(
        re.fullmatch(r"[0-9]{1,10}", value)
        and int(value) < 2**32
        and (table or not (calendar_date(value) or calendar_date(str(int(value)))))
    )


def rewrite_ids(
    fields: list[tuple[etree._Element, str]],
    comment: bytes,
    transform: Callable,
    *,
    require_map: bool,
    id_residue: Callable[[str], bool] | None = None,
) -> bytes:
    """Store only room tokens in the ZIP comment. Numeric XML keeps valid surrogate IDs."""
    legacy = comment.startswith(_LEGACY_ID_PREFIX)
    if legacy:
        fields = [(node, key) for node, key in fields if node.tag != P + "tbl"]
    table_values = {node.get(key) for node, key in fields if node.tag == P + "tbl"}
    other_values = {node.get(key) for node, key in fields if node.tag != P + "tbl"}
    values = table_values | other_values
    for value in values:
        require(valid_id(value, table=value not in other_values))
    marked = {value for value in values if _MARKED_ALIAS.fullmatch(value)}
    prefix = _LEGACY_ID_PREFIX if legacy else _ID_PREFIX
    if require_map and marked and not comment.startswith(prefix):
        raise FileProtectionError(
            "한컴 ID 복원용 ZIP 주석이 유실되었습니다. 원래 가명 사본이 필요합니다."
        )
    if comment.startswith(prefix):
        seen = set()
        replacements = {}
        unresolved = []
        for record in comment[len(prefix) :].split(b","):
            match = _ID_RECORD.fullmatch(record)
            if match is None:
                raise FileProtectionError("한컴 ID 복원용 ZIP 주석의 레코드 형식이 잘못되었습니다.")
            alias, token = (part.decode("ascii") for part in match.groups())
            require(alias in values and alias not in seen and (legacy == (alias not in marked)))
            seen.add(alias)
            is_table = alias not in other_values
            edits = transform(token, True, hwpx_id="table" if is_table else "generated")
            if edits:
                [(start, end, original)] = edits
                require(start == 0 and end == len(token) and valid_id(original, table=is_table))
                replacements[alias] = original
            else:
                unresolved.append(record)
        if not legacy and seen != marked:
            raise FileProtectionError("한컴 ID 복원용 ZIP 주석이 불완전합니다.")
        for node, key in fields:
            if (original := replacements.get(node.get(key))) is not None:
                node.set(key, original)
        return prefix + b",".join(unresolved) if unresolved else b""

    occupied = {int(value) for value in values}
    aliases = {}
    records = []
    candidate = 1
    for node, key in fields:
        value = node.get(key)
        if (
            int(value) < 65536
            and value not in marked
            and not (id_residue is not None and (id_residue(value) or id_residue(str(int(value)))))
        ):
            continue
        if value not in aliases:
            edits = transform(value, True, raw_spans=[(0, len(value))])
            if not edits:
                continue
            [(start, end, token)] = edits
            require(
                start == 0
                and end == len(value)
                and bool(re.fullmatch(r"\[FILE_PII_[a-f0-9]{32}\]", token))
            )
            while candidate < 100000 and (
                candidate in occupied
                or (
                    id_residue is not None
                    and (id_residue(f"{candidate:07d}") or id_residue(str(candidate)))
                )
            ):
                candidate += 1
            require(candidate < 100000)
            aliases[value] = f"{candidate:07d}"
            records.append(f"{aliases[value]}={token}".encode("ascii"))
            candidate += 1
        node.set(key, aliases[value])
    result = _ID_PREFIX + b",".join(records) if records else b""
    if len(result) > 65535:
        raise FileProtectionError("한컴 ID 복원용 ZIP 주석이 65,535바이트 한도를 초과했습니다.")
    return result
