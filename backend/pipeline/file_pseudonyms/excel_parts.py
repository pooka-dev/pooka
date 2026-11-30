"""Validate Excel resave parts before the ordinary XLSX text and structure checks."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from unicodedata import category, normalize
from urllib.parse import unquote, urlsplit

import lxml.etree as etree

from pipeline.file_pseudonyms.errors import unsupported

_OOXML = "http://schemas.openxmlformats.org/"
_X = "{" + _OOXML + "spreadsheetml/2006/main}"
_OFFICE_REL = _OOXML + "officeDocument/2006/relationships/"
_R = "{" + _OFFICE_REL[:-1] + "}"
_PR = "{" + _OOXML + "package/2006/relationships}"
_CT = "{" + _OOXML + "package/2006/content-types}"
_MC = "{" + _OOXML + "markup-compatibility/2006}"
X15AC = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"
_X15 = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/main"
_PATH_REQUIREMENTS = {"x15": _X15, "x15ac": X15AC}
_ABS_PATH = "{" + X15AC + "}absPath"
_WORKBOOK = "xl/workbook.xml"
_WORKBOOK_RELS = "xl/_rels/workbook.xml.rels"
CALC_CHAIN = "xl/calcChain.xml"
SHEET_METADATA = "xl/metadata.xml"
ABS_PATH_FIELD = _WORKBOOK + "#absPath"
MAX_PATH_LENGTH = 1024
PRINTER = re.compile(r"xl/printerSettings/printerSettings[0-9]{1,8}\.bin")
SHEET_RELS = re.compile(r"xl/worksheets/_rels/(sheet[0-9]+\.xml)\.rels")
_SHEET = re.compile(r"xl/worksheets/sheet[0-9]+\.xml")
_TYPES = "[Content_Types].xml"
CALC_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"
_PRINT_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"
CALC_REL = _OFFICE_REL + "calcChain"
HYPERLINK_REL = _OFFICE_REL + "hyperlink"
_PRINTER_REL = _OFFICE_REL + "printerSettings"
_SHEET_REL = _OFFICE_REL + "worksheet"
_CELL_REF = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
_SHEET_ID = re.compile(r"[1-9][0-9]{0,9}")
_BOOL = {"0", "1", "false", "true"}
_TRUE = {"1", "true"}
_MAX_ARRAY_RANGE_CHECKS = 1_000_000
_DYNAMIC_MASTER_ROLES = {(True, False, True), (False, False, False)}
_PAGE_SETUP_ATTRS = {
    "paperSize",
    "paperHeight",
    "paperWidth",
    "scale",
    "firstPageNumber",
    "fitToWidth",
    "fitToHeight",
    "pageOrder",
    "orientation",
    "usePrinterDefaults",
    "blackAndWhite",
    "draft",
    "cellComments",
    "useFirstPageNumber",
    "errors",
    "horizontalDpi",
    "verticalDpi",
    "copies",
    _R + "id",
}
_XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
_SHAREPOINT = re.compile(r"([a-z0-9](?:[a-z0-9-]{0,59}[a-z0-9])?)\.sharepoint\.com")
_SHAREPOINT_DOMAIN_COMPONENTS = frozenset(
    {
        "ac",
        "biz",
        "co",
        "com",
        "de",
        "edu",
        "eu",
        "gov",
        "info",
        "io",
        "jp",
        "kr",
        "mil",
        "my",
        "net",
        "org",
        "sharepoint",
        "uk",
        "us",
    }
)
_NETWORK_DEFAULTS = {"fileserver", "server", "localhost", "share", "shared", "common", "public"}
_ACCOUNT_DIRECTORIES = {"users", "home", "documents and settings"}
_UNC_HOME_SHARES = {"home", "home$", "profiles", "users"}
_FILE_SYSTEM_ROOTS = {"private", "var", "tmp", "srv", "opt", "mnt", "media", "network"}
_WORKSPACE_ROOT_FOLDERS = {
    "work",
    "workspace",
    "workspaces",
    "project",
    "projects",
    "shared",
    "data",
    "temp",
    "dev",
    "src",
    "업무",
    "프로젝트",
    "공유",
    "자료",
}
_SYSTEM_FOLDERS = {
    "users",
    "home",
    "desktop",
    "documents",
    "downloads",
    "onedrive",
    "onedrive - personal",
    "onedrive - 개인",
    "library",
    "appdata",
    "mobile documents",
    "com~apple~clouddocs",
    "icloud drive",
    "pictures",
    "music",
    "videos",
    "public",
    "shared",
    "default",
    "documents and settings",
    "macintosh hd",
    "macintosh hd - data",
    "바탕 화면",
    "바탕화면",
    "문서",
    "다운로드",
    "사진",
    "음악",
    "동영상",
    "공용",
}


@dataclass(frozen=True)
class EditorPathValues:
    paths: tuple[str, ...]
    identities: tuple[str, ...]
    excluded_components: frozenset[str] = frozenset()


@dataclass
class ResaveParts:
    updated: dict[str, bytes | None] = field(default_factory=dict)
    removed: list[str] = field(default_factory=list)
    path_values: EditorPathValues | None = None

    def replace(self, name: str, root: etree._Element) -> None:
        self.updated[name] = etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def _open_part(read: Callable[[str], bytes], name: str, expected: str) -> etree._Element:
    try:
        root = etree.fromstring(
            read(name), etree.XMLParser(resolve_entities=False, no_network=True)
        )
    except (KeyError, etree.LxmlError) as error:
        raise unsupported(name) from error
    if root.tag != expected or root.getroottree().docinfo.doctype:
        raise unsupported(name)
    return root


def _children(node: etree._Element) -> Iterator[etree._Element]:
    return (child for child in node if isinstance(child.tag, str))


def _mixed_text(node: etree._Element) -> bool:
    return bool(
        (node.text or "").strip(" \t\r\n")
        or any((child.tail or "").strip(" \t\r\n") for child in node)
    )


def _simple_namespaces(node: etree._Element, namespace: str) -> bool:
    return set(node.nsmap.values()) == {namespace[1:-1]}


def _path_components(body: str) -> list[str]:
    components = body.removesuffix("/").split("/")
    if any(
        not any(char.isalnum() for char in part)
        or part.strip() != part
        or len(part) > 255
        or any(char in '%:?#\\<>|*"' or category(char).startswith("C") for char in part)
        for part in components
    ):
        raise unsupported(ABS_PATH_FIELD)
    return components


def _uri_path(encoded: str) -> str:
    if re.search(r"[\\?#]|%(?![0-9a-f]{2})|%2f|%5c", encoded, re.IGNORECASE):
        raise unsupported(ABS_PATH_FIELD)
    try:
        return unquote(encoded, errors="strict")
    except UnicodeError as error:
        raise unsupported(ABS_PATH_FIELD) from error


def _cloud_path(url: str) -> tuple[str, list[str], frozenset[str]]:
    try:
        parsed = urlsplit(url)
    except ValueError as error:
        raise unsupported(ABS_PATH_FIELD) from error
    if not parsed.path.startswith("/") or re.search(r"[?#]", url):
        raise unsupported(ABS_PATH_FIELD)
    path = _uri_path(parsed.path)
    components = _path_components(path[1:])
    host = parsed.netloc.casefold()
    excluded_components: frozenset[str] = frozenset()
    if host == "d.docs.live.net" and re.fullmatch(r"[0-9a-f]{16}", components[0], re.IGNORECASE):
        identities = [components[0]]
    elif (
        (tenant := _SHAREPOINT.fullmatch(host))
        and len(components) >= 2
        and components[0] == "personal"
    ):
        identities = [tenant[1].removesuffix("-my"), components[1]]
        excluded_components = _SHAREPOINT_DOMAIN_COMPONENTS
    else:
        raise unsupported(ABS_PATH_FIELD)
    return f"https://{host}{path}", identities, excluded_components


def _local_path(url: str) -> tuple[str, list[str]]:
    path = url
    if url.startswith("file://"):
        path = _uri_path(url[7:])
        if path and not path.startswith("/"):
            path = "//" + path
        if re.match(r"/[a-zA-Z]:/", path):
            path = path[1:]
    elif re.match(r"[A-Za-z]:[/\\]", path) or path.startswith("\\\\"):
        path = path.replace("\\", "/")
    elif "\\" in path:
        raise unsupported(ABS_PATH_FIELD)
    if re.match(r"[a-zA-Z]:/", path):
        body = path[3:]
    elif path.startswith("//"):
        body = path[2:]
    elif path.startswith("/"):
        body = path[1:]
    else:
        raise unsupported(ABS_PATH_FIELD)
    components = _path_components(body)
    keys = [normalize("NFKC", component).casefold() for component in components]
    identities = [
        components[index]
        for index, directory in enumerate(keys[:-1], 1)
        if directory in _ACCOUNT_DIRECTORIES
    ]
    if path.startswith("//"):
        if len(components) < 2:
            raise unsupported(ABS_PATH_FIELD)
        identities.extend(
            part
            for key, part in zip(keys[:2], components[:2], strict=True)
            if key not in (_NETWORK_DEFAULTS | _UNC_HOME_SHARES)
            and any(char.isalpha() for char in part)
        )
        if len(components) > 2 and (
            keys[1] in _UNC_HOME_SHARES
            or re.search(r"[가-힣]{2,}|[^\W\d_]+[ ._-][^\W\d_]+", keys[2])
        ):
            identities.append(components[2])
    elif not identities:
        candidate = 1 if keys[0] == "volumes" else 0
        if (
            candidate < len(keys)
            and keys[candidate] not in _FILE_SYSTEM_ROOTS
            and keys[candidate] not in _WORKSPACE_ROOT_FOLDERS
            and not keys[candidate].isdecimal()
        ):
            identities.append(components[candidate])
    return path, identities


def _path_values(url: str) -> EditorPathValues:
    if (
        len(url) > MAX_PATH_LENGTH
        or url != url.strip()
        or any(category(char).startswith("C") for char in url)
    ):
        raise unsupported(ABS_PATH_FIELD)
    excluded_components: frozenset[str] = frozenset()
    if url.startswith("https://"):
        path, identities, excluded_components = _cloud_path(url)
    else:
        path, identities = _local_path(url)
    accounts = []
    for identity in identities:
        key = normalize("NFKC", identity).casefold()
        if key not in _SYSTEM_FOLDERS:
            accounts.append(identity)
    return EditorPathValues(
        (url, url.rstrip("/\\"), path, path.rstrip("/\\")), tuple(accounts), excluded_components
    )


def _remove_abs_path(root: etree._Element, result: ResaveParts) -> None:
    paths = [
        node
        for node in root.iter()
        if isinstance(node.tag, str) and etree.QName(node).localname == "absPath"
    ]
    if not paths:
        return
    if len(paths) != 1 or paths[0].tag != _ABS_PATH:
        raise unsupported(ABS_PATH_FIELD)
    path = paths[0]
    choice = path.getparent()
    alternate = choice.getparent() if choice is not None else None
    requires = choice.get("Requires", "") if choice is not None else ""
    if (
        choice is None
        or choice.tag != _MC + "Choice"
        or set(choice.attrib) != {"Requires"}
        or requires not in _PATH_REQUIREMENTS
        or choice.nsmap.get(requires) != _PATH_REQUIREMENTS[requires]
        or path.prefix != "x15ac"
        or list(choice) != [path]
        or alternate is None
        or alternate.tag != _MC + "AlternateContent"
        or alternate.getparent() is not root
        or alternate.attrib
        or list(alternate)[:1] != [choice]
        or len(alternate) > 2
        or set(path.attrib) != {"url"}
        or len(path)
    ):
        raise unsupported(ABS_PATH_FIELD)
    if len(alternate) == 2:
        fallback = alternate[1]
        if fallback.tag != _MC + "Fallback" or fallback.attrib or len(fallback):
            raise unsupported(ABS_PATH_FIELD)
    known_namespaces = {**root.nsmap, "mc": _MC[1:-1], **_PATH_REQUIREMENTS}
    if any(
        _mixed_text(node)
        or (node.tail or "").strip()
        or any(known_namespaces.get(prefix) != uri for prefix, uri in node.nsmap.items())
        for node in alternate.iter()
    ):
        raise unsupported(ABS_PATH_FIELD)
    result.path_values = _path_values(path.attrib["url"])
    result.removed.append(ABS_PATH_FIELD)
    root.remove(alternate)
    result.replace(_WORKBOOK, root)


def _relationships(
    root: etree._Element,
    name: str,
    valid_id: re.Pattern[str],
    *,
    strict_namespaces: bool = False,
    allow_external_hyperlinks: bool = False,
) -> dict[str, etree._Element]:
    result = {}
    if (
        root.attrib
        or _mixed_text(root)
        or (strict_namespaces and not _simple_namespaces(root, _PR))
    ):
        raise unsupported(name)
    for node in root:
        if (
            node.tag != _PR + "Relationship"
            or set(node.attrib) - {"Id", "Type", "Target", "TargetMode"}
            or (
                node.get("TargetMode", "Internal") != "Internal"
                and not (
                    allow_external_hyperlinks
                    and node.get("TargetMode") == "External"
                    and node.get("Type") == HYPERLINK_REL
                )
            )
            or not all(node.get(key) for key in ("Id", "Type", "Target"))
            or len(node)
            or _mixed_text(node)
            or (strict_namespaces and not _simple_namespaces(node, _PR))
        ):
            raise unsupported(name)
        ident = node.attrib["Id"]
        if not valid_id.fullmatch(ident) or ident in result:
            raise unsupported(name)
        result[ident] = node
    return result


def _target(
    value: str, prefix: str, pattern: re.Pattern[str], names: set[str], error_part: str
) -> str:
    name = value[1:] if value.startswith("/") else prefix + value
    if not pattern.fullmatch(name) or name not in names:
        raise unsupported(error_part)
    return name


def _sheet_parts(
    book: etree._Element, rels: dict[str, etree._Element], names: set[str], error_part: str
) -> dict[str, str]:
    sheets = book.findall(_X + "sheets")
    if len(sheets) != 1 or book.get(_XML_BASE) is not None or sheets[0].get(_XML_BASE) is not None:
        raise unsupported(error_part)
    result: dict[str, str] = {}
    targets = set()
    for sheet in _children(sheets[0]):
        sheet_id = sheet.get("sheetId", "")
        rel = rels.get(sheet.get(_R + "id", ""))
        if (
            sheet.tag != _X + "sheet"
            or not _SHEET_ID.fullmatch(sheet_id)
            or int(sheet_id) > 0xFFFFFFFF
            or sheet_id in result
            or rel is None
            or rel.attrib["Type"] != _SHEET_REL
            or sheet.get(_XML_BASE) is not None
        ):
            raise unsupported(error_part)
        target = _target(rel.attrib["Target"], "xl/", _SHEET, names, error_part)
        if target in targets:
            raise unsupported(error_part)
        targets.add(target)
        result[sheet_id] = target
    return result


def _cell_coordinates(text: str) -> tuple[int, int] | None:
    match = _CELL_REF.fullmatch(text)
    if match is None or (len(match[1]) == 3 and match[1] > "XFD") or int(match[2]) > 1048576:
        return None
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - ord("A") + 1
    return column, int(match[2])


def _cell_reference(text: str) -> bool:
    return _cell_coordinates(text) is not None


def _internal_hyperlink(node: etree._Element, sheet: etree._Element) -> bool:
    parent = node.getparent()
    first, separator, last = node.get("ref", "").partition(":")
    location = node.get("location")
    return (
        node.tag == _X + "hyperlink"
        and parent is not None
        and parent.tag == _X + "hyperlinks"
        and parent.getparent() is sheet
        and not len(node)
        and node.text is None
        and set(node.attrib) <= {_R + "id", "ref", "display", "tooltip", "location"}
        and _cell_reference(first)
        and (not separator or _cell_reference(last))
        and (location is None or _cell_reference(location))
    )


@dataclass(frozen=True)
class _ArrayRange:
    left: int
    top: int
    right: int
    bottom: int

    def contains(self, cell: tuple[int, int]) -> bool:
        column, row = cell
        return self.left <= column <= self.right and self.top <= row <= self.bottom


def _array_range(address: str, formula: etree._Element, *, part: str = CALC_CHAIN) -> _ArrayRange:
    first, separator, last = formula.get("ref", "").partition(":")
    start = _cell_coordinates(first)
    end = _cell_coordinates(last) if separator else start
    if (
        first != address
        or start is None
        or end is None
        or end[0] < start[0]
        or end[1] < start[1]
        or len(formula)
        or not (formula.text or "").strip()
        or any(
            key not in {"t", "ref"} and (key not in {"aca", "ca", "bx"} or value not in _BOOL)
            for key, value in formula.attrib.items()
        )
    ):
        raise unsupported(part)
    return _ArrayRange(*start, *end)


def validate_sheet_metadata_cell(cell: etree._Element, *, dynamic: bool) -> None:
    root = cell.getroottree().getroot()
    row = cell.getparent()
    sheet_data = row.getparent() if row is not None else None
    address = cell.get("r", "")
    position = _cell_coordinates(address)
    if (
        cell.tag != _X + "c"
        or cell.get("cm") != "1"
        or cell.get("t", "n") not in {"n", "s", "str", "b", "e", "d"}
        or row is None
        or row.tag != _X + "row"
        or position is None
        or (row.get("r") is not None and row.get("r") != str(position[1]))
        or sheet_data is None
        or sheet_data.tag != _X + "sheetData"
        or sheet_data.getparent() is not root
        or root.tag != _X + "worksheet"
    ):
        raise unsupported(SHEET_METADATA)
    children = tuple(child.tag for child in cell)
    if dynamic:
        if children not in {(_X + "f",), (_X + "f", _X + "v")} or cell[0].get("t") != "array":
            raise unsupported(SHEET_METADATA)
        _array_range(address, cell[0], part=SHEET_METADATA)
    elif children != (_X + "v",):
        raise unsupported(SHEET_METADATA)


def _check_calculated_cells(
    read: Callable[[str], bytes],
    name: str,
    references: dict[str, set[tuple[bool, bool, bool]]],
    remaining_checks: int,
) -> int:
    root = _open_part(read, name, _X + "worksheet")
    found = set()
    arrays: dict[str, _ArrayRange] = {}
    members: list[tuple[int, int]] = []
    for cell in root.iterfind(f"{_X}sheetData/{_X}row/{_X}c"):
        address = cell.get("r", "")
        formulas = cell.findall(_X + "f")
        array = next((formula for formula in formulas if formula.get("t") == "array"), None)
        if array is not None:
            if address in arrays or len(formulas) != 1:
                raise unsupported(CALC_CHAIN)
            arrays[address] = _array_range(address, array)
        roles = references.get(address)
        if roles is None:
            continue
        row = cell.getparent().get("r")
        position = _cell_coordinates(address)
        if (
            position is None
            or address in found
            or len(formulas) > 1
            or (row is not None and str(position[1]) != row)
            or (any(is_array for is_array, _, _ in roles) and array is None)
            or (roles == _DYNAMIC_MASTER_ROLES and cell.get("cm") != "1")
        ):
            raise unsupported(CALC_CHAIN)
        if not formulas:
            members.append(position)
        found.add(address)
    range_checks = len(members) * len(arrays)
    if found != references.keys() or range_checks > remaining_checks:
        raise unsupported(CALC_CHAIN)
    if any(sum(area.contains(position) for area in arrays.values()) != 1 for position in members):
        raise unsupported(CALC_CHAIN)
    return remaining_checks - range_checks


def _calc_chain(read: Callable[[str], bytes], sheets: dict[str, str]) -> None:
    root = _open_part(read, CALC_CHAIN, _X + "calcChain")
    if (
        root.attrib
        or not len(root)
        or _mixed_text(root)
        or not _simple_namespaces(root, _X)
        or root.getprevious() is not None
        or root.getnext() is not None
    ):
        raise unsupported(CALC_CHAIN)
    sheet_id = ""
    references: dict[str, dict[str, set[tuple[bool, bool, bool]]]] = {}
    for node in root:
        address = node.get("r", "")
        sheet_id = node.get("i", sheet_id)
        if (
            node.tag != _X + "c"
            or node.text is not None
            or len(node)
            or not _simple_namespaces(node, _X)
            or not _cell_reference(address)
            or sheet_id not in sheets
            or int(sheet_id) > 0x7FFFFFFF
            or any(
                key not in {"r", "i"} and (key not in {"l", "s", "a"} or value not in _BOOL)
                for key, value in node.attrib.items()
            )
        ):
            raise unsupported(CALC_CHAIN)
        roles = references.setdefault(sheets[sheet_id], {}).setdefault(address, set())
        role = (node.get("a") in _TRUE, node.get("s") in _TRUE, node.get("l") in _TRUE)
        if roles:
            flags = roles | {role}
            main_child = {(array, child) for array, child, _ in flags} == {
                (True, False),
                (False, True),
            }
            if (
                len(roles) != 1
                or role in roles
                or not (main_child or flags == _DYNAMIC_MASTER_ROLES)
            ):
                raise unsupported(CALC_CHAIN)
        roles.add(role)

    remaining_checks = _MAX_ARRAY_RANGE_CHECKS
    for name, addresses in references.items():
        remaining_checks = _check_calculated_cells(read, name, addresses, remaining_checks)


def _worksheet_relationships(
    read: Callable[[str], bytes],
    name: str,
    sheet_name: str,
    workbook_sheets: set[str],
    valid_id: re.Pattern[str],
    unclaimed_printers: set[str],
    result: ResaveParts,
    allow_external_hyperlinks: bool,
) -> None:
    root = _open_part(read, name, _PR + "Relationships")
    rels = _relationships(
        root,
        name,
        valid_id,
        strict_namespaces=True,
        allow_external_hyperlinks=allow_external_hyperlinks,
    )
    sheet = _open_part(read, sheet_name, _X + "worksheet")
    ids = _worksheet_ids(sheet, sheet_name)
    if set(ids) != set(rels):
        raise unsupported(name)
    changed = False
    for ident, entry in rels.items():
        value, kind = entry.attrib["Target"], entry.attrib["Type"]
        node = ids[ident]
        parent = node.getparent()
        if kind == HYPERLINK_REL and _internal_hyperlink(node, sheet):
            if entry.get("TargetMode") != "External":
                _target(value, "xl/worksheets/", _SHEET, workbook_sheets, name)
        elif (
            kind == _PRINTER_REL
            and node.tag == _X + "pageSetup"
            and parent is sheet
            and len(sheet.findall(_X + "pageSetup")) == 1
            and not len(node)
            and not node.text
            and set(node.attrib) <= _PAGE_SETUP_ATTRS
        ):
            target = _target(value.removeprefix("../"), "xl/", PRINTER, unclaimed_printers, name)
            if value not in {"/" + target, "../" + target.removeprefix("xl/")}:
                raise unsupported(name)
            unclaimed_printers.remove(target)
            setup = etree.Element(
                node.tag,
                attrib={key: value for key, value in node.attrib.items() if key != _R + "id"},
            )
            setup.tail = node.tail
            sheet.replace(node, setup)
            root.remove(entry)
            changed = True
        else:
            raise unsupported(name)
    if changed:
        result.replace(sheet_name, sheet)
        if len(root):
            result.replace(name, root)
        else:
            result.updated[name] = None


def _worksheet_ids(root: etree._Element, name: str) -> dict[str, etree._Element]:
    result = {}
    for node in root.iter():
        for key, value in node.attrib.items():
            if key == _XML_BASE:
                raise unsupported(name)
            if key.startswith(_R):
                if key != _R + "id" or value in result:
                    raise unsupported(name)
                result[value] = node
    return result


def check_worksheet_without_relationships(root: etree._Element, name: str, names: set[str]) -> None:
    if _SHEET.fullmatch(name):
        if root.tag != _X + "worksheet":
            raise unsupported(name)
        rels = "xl/worksheets/_rels/" + name.rsplit("/", 1)[-1] + ".rels"
        if rels not in names and _worksheet_ids(root, name):
            raise unsupported(name)


def _content_types(
    read: Callable[[str], bytes], names: set[str], printers: set[str], result: ResaveParts
) -> None:
    root = _open_part(read, _TYPES, _CT + "Types")
    calc_override = False
    declared_printers = set()
    removed = []
    for node in _children(root):
        part = node.get("PartName", "").removeprefix("/")
        content_type = node.get("ContentType")
        if part == CALC_CHAIN or content_type == CALC_MIME:
            if (
                calc_override
                or CALC_CHAIN not in names
                or node.tag != _CT + "Override"
                or dict(node.attrib) != {"PartName": "/" + CALC_CHAIN, "ContentType": CALC_MIME}
                or len(node)
                or _mixed_text(node)
            ):
                raise unsupported(CALC_CHAIN)
            calc_override = True
        elif (
            part in printers
            or content_type == _PRINT_MIME
            or node.get("Extension", "").lower() == "bin"
        ):
            if node.tag == _CT + "Default" and dict(node.attrib) == {
                "Extension": "bin",
                "ContentType": _PRINT_MIME,
            }:
                targets = printers
            elif (
                part in printers
                and node.tag == _CT + "Override"
                and dict(node.attrib) == {"PartName": "/" + part, "ContentType": _PRINT_MIME}
            ):
                targets = {part}
            else:
                raise unsupported(_TYPES)
            if (
                not targets
                or declared_printers & targets
                or len(node)
                or node.text
                or (node.tail or "").strip()
            ):
                raise unsupported(_TYPES)
            if any(root.nsmap.get(prefix) != uri for prefix, uri in node.nsmap.items()):
                raise unsupported(_TYPES)
            declared_printers.update(targets)
            removed.append(node)
    if (CALC_CHAIN in names) != calc_override:
        raise unsupported(CALC_CHAIN)
    if declared_printers != printers:
        raise unsupported(sorted(printers - declared_printers)[0])
    if removed:
        for node in removed:
            root.remove(node)
        result.replace(_TYPES, root)


def prepare_xlsx(
    read: Callable[[str], bytes],
    names: set[str],
    valid_id: re.Pattern[str],
    *,
    remove_printers: bool,
    allow_external_hyperlinks: bool = False,
) -> ResaveParts:
    result = ResaveParts()
    printers = {name for name in names if PRINTER.fullmatch(name)}
    if printers and not remove_printers:
        raise unsupported(min(printers))
    book = _open_part(read, _WORKBOOK, _X + "workbook")
    _remove_abs_path(book, result)

    root = None
    if _WORKBOOK_RELS in names:
        root = _open_part(read, _WORKBOOK_RELS, _PR + "Relationships")
        chain_relationships = [
            node
            for node in _children(root)
            if node.get("Type") == CALC_REL or node.get("Target", "").endswith("calcChain.xml")
        ]
    else:
        chain_relationships = []
    sheet_rel_parts = sorted(name for name in names if SHEET_RELS.fullmatch(name))
    has_chain = CALC_CHAIN in names or bool(chain_relationships)
    has_metadata = SHEET_METADATA in names
    sheets: dict[str, str] = {}
    if has_chain or has_metadata or sheet_rel_parts:
        error_part = (
            CALC_CHAIN if has_chain else SHEET_METADATA if has_metadata else sheet_rel_parts[0]
        )
        if root is None:
            raise unsupported(error_part)
        relationships = _relationships(root, _WORKBOOK_RELS, valid_id)
        sheets = _sheet_parts(book, relationships, names, error_part)
    if has_metadata and set(sheets.values()) != {name for name in names if _SHEET.fullmatch(name)}:
        raise unsupported(SHEET_METADATA)
    if has_chain:
        if len(chain_relationships) != 1 or CALC_CHAIN not in names:
            raise unsupported(CALC_CHAIN)
        relation = chain_relationships[0]
        if relation.get("Type") != CALC_REL or relation.get("Target") not in {
            "calcChain.xml",
            "/" + CALC_CHAIN,
        }:
            raise unsupported(CALC_CHAIN)
        if any(node.get(_R + "id") == relation.attrib["Id"] for node in book.iter()):
            raise unsupported(CALC_CHAIN)
        _calc_chain(read, sheets)

    unclaimed = printers.copy()
    workbook_sheets = set(sheets.values())
    for name in sheet_rel_parts:
        sheet_name = "xl/worksheets/" + name.rsplit("/", 1)[-1].removesuffix(".rels")
        if sheet_name not in workbook_sheets:
            raise unsupported(name)
        _worksheet_relationships(
            read,
            name,
            sheet_name,
            workbook_sheets,
            valid_id,
            unclaimed,
            result,
            allow_external_hyperlinks,
        )
    if unclaimed:
        raise unsupported(min(unclaimed))
    _content_types(read, names, printers, result)
    for name in sorted(printers):
        read(name)
        result.updated[name] = None
        result.removed.append(name)
    return result
