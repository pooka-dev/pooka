"""Same-format file bytes through the room's protected HTTP workflow."""

import asyncio
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import httpx
import lxml.etree as etree
import pytest
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.core.crypto import encrypt_value
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.file_pseudonyms import FileProtectionInput
from app.services.pii import file_pseudonyms as service
from app.services.protected_runtime import ProtectionError
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256
from pipeline.file_pseudonyms import (
    TOKEN,
    Detector,
    FileProtectionError,
    Vault,
    mask,
    restore,
    validate,
    verify,
)
from pipeline.privacy import detect

_PHONE = b"010-0000-9876"
_OWNER_SOURCE = "고객 연락처 010-0000-9876\r\n".encode()
_FIXTURES = Path(__file__).parent / "fixtures" / "documents"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_XR = "http://schemas.microsoft.com/office/spreadsheetml/2014/revision"
_SEQUENCE_UID = b"{00000000-0001-0000-0000-000000000000}"
_SHEET = "xl/worksheets/sheet1.xml"
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_HEADER_EMAIL = "excel-header@example.test"
_CUSTOM_VIEW_HEADER = "customSheetViews/customSheetView/headerFooter/"
_VIEW_GUID = "{F3A061A9-D5FD-4F9C-A7CD-483AD476BA25}"
_WORKBOOK = "xl/workbook.xml"
_WORKBOOK_RELS = "xl/_rels/workbook.xml.rels"
_SHEET_RELS = "xl/worksheets/_rels/sheet1.xml.rels"
_CALC_CHAIN = "xl/calcChain.xml"
_PRINTER = "xl/printerSettings/printerSettings1.bin"
_TYPES = "[Content_Types].xml"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_X15AC = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"
_X15 = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/main"
_CALC_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"
_PRINT_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"
_ABS_PATH = f"{_WORKBOOK}#absPath"
_EDITOR_ACCOUNT = "qzsyntheticacct"
_EDITOR_FOLDER = "zxsyntheticdir"
_MAC_SAVE_PATH = f"file:///Users/{_EDITOR_ACCOUNT}/{_EDITOR_FOLDER}/"
_WIN_SAVE_PATH = f"Z:\\Users\\{_EDITOR_ACCOUNT}\\{_EDITOR_FOLDER}\\"


def _docx(
    body: str = "<w:p><w:r><w:t>전화 010-</w:t></w:r><w:r><w:t>0000-9876 확인</w:t></w:r></w:p>",
) -> bytes:
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="application/xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="word/document.xml" Id="r1" Type="officeDocument"/></Relationships>',
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
        )
    return output.getvalue()


def _find(text: str) -> list[tuple[int, int]]:
    return [match.span() for match in re.finditer(r"010-0000-\d{4}", text)]


@pytest.fixture
def pinned_ner_manifest(monkeypatch):
    if manifest := os.environ.get("POOKA_PINNED_NER_TEST_MANIFEST"):
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", Path(manifest))
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", MANIFEST_SHA256)
    path, digest = active_profile()
    if path is None or digest != MANIFEST_SHA256:
        pytest.skip("set POOKA_PINNED_NER_TEST_MANIFEST to the pinned Korean CPU NER manifest")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")


@pytest.mark.parametrize("ignored", ["\uffa0", "\u200b", "\u3164", "\u00ad", "\u2060", "\u034f"])
def test_pinned_ner_detects_name_with_ignored_characters(pinned_ner_manifest, ignored: str) -> None:
    name = f"김{ignored}민수"
    prefix = "담당자 "
    assert ner_spans(f"{prefix}{name}에게 연락하세요.") == [
        (len(prefix), len(prefix + name), "PER")
    ]
    assert ner_spans(name) == [(0, len(name), "PER")]


def test_pinned_ner_preserves_complete_name_before_normalization(pinned_ner_manifest) -> None:
    original = "공개\u3164김민수\u3164공개"
    assert (3, 6, "PER") in ner_spans(original)


@pytest.mark.parametrize(
    ("file_format", "gap"),
    [
        pytest.param("txt", "\uffa0", id="txt-halfwidth-filler"),
        pytest.param("docx", "\uffa0", id="docx-halfwidth-filler"),
        pytest.param("docx", "\u3164", id="docx-hangul-filler"),
        pytest.param("docx", "\u034f", id="docx-combining-grapheme-joiner"),
        pytest.param("docx", "", id="docx-plain"),
    ],
)
def test_pinned_ner_protects_name_in_verified_file_copy(
    pinned_ner_manifest, file_format: str, gap: str
) -> None:
    name = f"김{gap}민수"
    sentence = f"담당자 {name}에게 연락하세요."
    data = (
        _docx(f"<w:p><w:r><w:t>{sentence}</w:t></w:r></w:p>")
        if file_format == "docx"
        else sentence.encode()
    )
    request = FileProtectionInput.model_validate(
        {"format": file_format, "operation": "mask", "data": base64.b64encode(data).decode()}
    )
    vault = Vault()
    copy, report = service._operate(request, data, vault, {})
    assert copy is not None
    assert report.changed == 1 and report.unresolved == 0
    verified, verification = service._operate(
        request.model_copy(update={"operation": "verify"}), copy, vault, {}
    )
    assert verified is None and verification.unresolved == 0
    restored, recovered = service._operate(
        request.model_copy(update={"operation": "restore"}), copy, vault, {}
    )
    assert restored is not None
    assert recovered.changed == 1 and recovered.unresolved == 0
    if file_format == "docx":
        with ZipFile(io.BytesIO(copy)) as archive:
            assert all(name.encode() not in archive.read(part) for part in archive.namelist())
        with ZipFile(io.BytesIO(restored)) as archive:
            assert sentence.encode() in archive.read("word/document.xml")
    else:
        assert name.encode() not in copy and restored == data


@pytest.fixture(params=["rules", "korean-ner"])
def office_detectors(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> tuple[Detector, Detector]:
    if request.param == "rules":
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
        monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)
    else:
        request.getfixturevalue("pinned_ner_manifest")

    @lru_cache(maxsize=1024)
    def detector(text: str, *, use_ner: bool = True) -> list[tuple[int, int]]:
        with service.DocumentVault() as vault:
            return service._detected_spans(text, vault, use_ner=use_ner)

    return detector, lambda text: detector(text, use_ner=False)


@pytest.mark.parametrize("filename", ["master.xlsx", "notice.hwpx", "minimal.docx"])
def test_office_roundtrip_with_product_detector(
    filename: str, office_detectors: tuple[Detector, Detector]
) -> None:
    detector, structure_detector = office_detectors
    suffix = Path(filename).suffix
    data = _docx() if suffix == ".docx" else (_FIXTURES / filename).read_bytes()
    vault = Vault()
    copy, report = mask(
        data, suffix, detect=detector, vault=vault, detect_structure=structure_detector
    )
    verify(copy, suffix, detect=detector, vault=vault, detect_structure=structure_detector)
    restored, recovered = restore(copy, suffix, vault=vault)
    assert report.changed == recovered.changed and recovered.unresolved == 0
    with ZipFile(io.BytesIO(data)) as original, ZipFile(io.BytesIO(restored)) as result:
        assert set(result.namelist()) == {
            part.filename for part in original.infolist() if not part.is_dir()
        }


def _with_office_parts(data: bytes, parts: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            if name not in parts:
                target.writestr(name, source.read(name))
        for name, value in parts.items():
            target.writestr(name, value)
    return output.getvalue()


def _editor_workbook(
    *,
    chain: str | None = None,
    path: str | None = None,
    printer: str | None = None,
    hyperlink: str | None = None,
    external: bool = False,
    repeats: tuple[str, ...] = (),
    encoding: str = "UTF-8",
) -> bytes:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(data)) as archive:
        book, sheet, types, book_rels = (
            etree.fromstring(archive.read(name))
            for name in (_WORKBOOK, _SHEET, _TYPES, _WORKBOOK_RELS)
        )
    parts = {}
    sheet_rels = etree.Element(_PR + "Relationships", nsmap={None: _PR[1:-1]})

    def relationship(root: etree._Element, ident: str, kind: str, target: str) -> etree._Element:
        return etree.SubElement(
            root, _PR + "Relationship", Id=ident, Type=f"{_R}/{kind}", Target=target
        )

    if chain is not None:
        parts[_CALC_CHAIN] = f'<calcChain xmlns="{_X[1:-1]}">{chain}</calcChain>'.encode()
        etree.SubElement(
            types, _CT + "Override", PartName=f"/{_CALC_CHAIN}", ContentType=_CALC_MIME
        )
        relationship(book_rels, "rId8", "calcChain", "calcChain.xml")
    if path is not None:
        alternate = etree.Element(f"{{{_MC}}}AlternateContent", nsmap={"mc": _MC})
        choice = etree.SubElement(
            alternate, f"{{{_MC}}}Choice", nsmap={"x15ac": _X15AC}, Requires="x15ac"
        )
        etree.SubElement(choice, f"{{{_X15AC}}}absPath", url=path)
        book.insert(0, alternate)
    if printer:
        parts[_PRINTER] = b"\x00\xff" + _EDITOR_ACCOUNT.encode("utf-16-le")
        if printer == "default":
            etree.SubElement(types, _CT + "Default", Extension="bin", ContentType=_PRINT_MIME)
        else:
            etree.SubElement(
                types, _CT + "Override", PartName=f"/{_PRINTER}", ContentType=_PRINT_MIME
            )
        relationship(
            sheet_rels, "rId1", "printerSettings", "../printerSettings/printerSettings1.bin"
        )
        setup = etree.SubElement(sheet, _X + "pageSetup", paperSize="9", orientation="landscape")
        setup.set(f"{{{_R}}}id", "rId1")
    if hyperlink is not None:
        entry = relationship(sheet_rels, "rId2", "hyperlink", hyperlink)
        if external:
            entry.set("TargetMode", "External")
        links = etree.Element(_X + "hyperlinks")
        etree.SubElement(links, _X + "hyperlink", ref="A3", attrib={f"{{{_R}}}id": "rId2"})
        sheet.insert(sheet.index(sheet.find(_X + "pageSetup")) if printer else len(sheet), links)
    for col, value in zip("DEF", repeats, strict=False):
        cell = etree.SubElement(sheet.find(f'.//{_X}row[@r="4"]'), _X + "c", r=col + "4", t="str")
        etree.SubElement(cell, _X + "v").text = value
    if len(sheet_rels):
        parts[_SHEET_RELS] = etree.tostring(sheet_rels)
    for name, root in zip(
        (_WORKBOOK, _SHEET, _TYPES, _WORKBOOK_RELS), (book, sheet, types, book_rels), strict=True
    ):
        parts[name] = etree.tostring(
            root, encoding=encoding if name in {_WORKBOOK, _SHEET} else "UTF-8"
        )
    return _with_office_parts(data, parts)


def _edit_xlsx_part(data: bytes, part: str, old: bytes, new: bytes) -> bytes:
    with ZipFile(io.BytesIO(data)) as archive:
        contents = archive.read(part)
    assert old in contents
    return _with_office_parts(data, {part: contents.replace(old, new, 1)})


def _native_path_workbook(path: str, *, repeats: tuple[str, ...] = ()) -> bytes:
    source = _editor_workbook(path=path, repeats=repeats)
    source = _edit_xlsx_part(
        source, _WORKBOOK, b"<x:workbook ", f'<x:workbook xmlns:x15="{_X15}" '.encode()
    )
    return _edit_xlsx_part(
        source,
        _WORKBOOK,
        f'<mc:Choice xmlns:x15ac="{_X15AC}" Requires="x15ac"><x15ac:absPath'.encode(),
        f'<mc:Choice Requires="x15"><x15ac:absPath xmlns:x15ac="{_X15AC}"'.encode(),
    )


def _assert_public_editor_cells(data: bytes) -> None:
    with ZipFile(io.BytesIO(data)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
    formula_cell = sheet.find(f'.//{_X}c[@r="C4"]')
    assert formula_cell.findtext(_X + "f") == "B4*1.1"
    assert formula_cell.findtext(_X + "v") == "13200"
    assert sheet.findtext(f'.//{_X}c[@r="A1"]/{_X}v') == "견적 현황표"


def test_excel_resave_verifies_calculation_chain() -> None:
    chain = '<c r="C4" i="1" l="0" s="true" a="0"/>'
    source = _editor_workbook(chain=chain)
    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=_find, vault=vault)
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    for data in (copy, restored):
        _assert_public_editor_cells(data)
        with ZipFile(io.BytesIO(data)) as archive:
            assert chain.encode() in archive.read(_CALC_CHAIN)


def test_excel_resave_calc_chain_carries_sheet_id_until_changed() -> None:
    chain = '<c r="C4" i="1"/><c r="D4"/><c r="C4" i="2"/>'
    sheet_two = "xl/worksheets/sheet2.xml"
    source = _editor_workbook(chain=chain)
    with ZipFile(io.BytesIO(source)) as archive:
        book = archive.read(_WORKBOOK).replace(
            b"</x:sheets>", b'<x:sheet name="Next" sheetId="2" r:id="rId7"/></x:sheets>'
        )
        rels = archive.read(_WORKBOOK_RELS).replace(
            b"</Relationships>",
            f'<Relationship Id="rId7" Type="{_R}/worksheet" Target="/{sheet_two}"/></Relationships>'.encode(),
        )
        sheet = archive.read(_SHEET)
        types = archive.read(_TYPES).replace(
            b"</Types>",
            f'<Override PartName="/{sheet_two}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'.encode(),
        )
    source = _with_office_parts(
        source,
        {
            _WORKBOOK: book,
            _WORKBOOK_RELS: rels,
            _TYPES: types,
            sheet_two: sheet,
            _SHEET: sheet.replace(
                b"</x:row></x:sheetData>",
                b'<x:c r="D4"><x:f>B4+1</x:f><x:v>12001</x:v></x:c></x:row></x:sheetData>',
            ),
        },
    )
    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=_find, vault=vault)
    verify(copy, ".xlsx", detect=_find, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert chain.encode() in archive.read(_CALC_CHAIN)
        assert b"12001" in archive.read(_SHEET) and b"13200" in archive.read(sheet_two)


@pytest.mark.parametrize(
    "path, encoding",
    [
        (_MAC_SAVE_PATH, "UTF-8"),
        (_WIN_SAVE_PATH, "UTF-16"),
        (rf"\\{_EDITOR_ACCOUNT}\{_EDITOR_FOLDER}\project", "UTF-16BE"),
    ],
)
def test_excel_resave_removes_abs_path_and_masks_its_repetitions(path: str, encoding: str) -> None:
    repeats = (_EDITOR_ACCOUNT.upper(), "공개 대조", path)
    source = _editor_workbook(path=path, repeats=repeats, encoding=encoding)
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.removed_parts == (_ABS_PATH,)
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert report.changed == recovered.changed and recovered.unresolved == 0
    _assert_public_editor_cells(copy)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"AlternateContent" not in archive.read(_WORKBOOK)
        for member in archive.namelist():
            for residue in (path, _EDITOR_ACCOUNT, "syntheticacct"):
                for codec in ("utf-8", "utf-16-le", "utf-16-be"):
                    assert residue.lower().encode(codec) not in archive.read(member).lower()
    with ZipFile(io.BytesIO(restored)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert [sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v') for col in "DEF"] == list(repeats)
        assert b"AlternateContent" not in archive.read(_WORKBOOK)


@pytest.mark.parametrize("private", ["qzsynthetic%61cct", "%71%7Asyntheticacct"])
def test_excel_resave_rejects_unresolved_path_residue(private: str) -> None:
    source = _editor_workbook(path=_MAC_SAVE_PATH, repeats=(private,), encoding="UTF-16")
    vault = Vault()
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    "cell",
    [
        '<c r="C4" i="2"/>',
        '<c r="C4"/>',
        '<c r="B4" i="1"/>',
        '<c r="C5" i="1"/>',
        '<c r="XFE4" i="1"/>',
        '<c r="C1048577" i="1"/>',
        '<c r="C4" i="1" l="2"/>',
        '<c r="C4" i="1" unknown="secret"/>',
        '<c r="C4" i="1">secret</c>',
        '<c r="C4" i="1"> </c>',
        '<c r="C4" i="1"/>secret',
        'secret<c r="C4" i="1"/>',
        '<c r="C4" i="1"/><c r="C4"/>',
        '<c r="C4" i="1"><private/></c>',
    ],
)
def test_excel_resave_rejects_invalid_calc_chain(cell: str) -> None:
    with pytest.raises(FileProtectionError, match=r"\[xl/calcChain\.xml\]"):
        mask(_editor_workbook(chain=cell), ".xlsx", detect=_find, vault=Vault())


def _array_editor_workbook(chain: str, ref: str = "C4:D4") -> bytes:
    source = _editor_workbook(chain=chain)
    source = _edit_xlsx_part(
        source, _SHEET, b"<x:f>B4*1.1</x:f>", f'<x:f t="array" ref="{ref}">B4*1.1</x:f>'.encode()
    )
    return _edit_xlsx_part(
        source,
        _SHEET,
        b"</x:row></x:sheetData>",
        b'<x:c r="D4"><x:v>12600</x:v></x:c></x:row></x:sheetData>',
    )


def test_excel_resave_preserves_array_chain_master_child_and_cached_member() -> None:
    chain = '<c r="C4" i="1" a="1"/><c r="C4" s="true"/><c r="D4"/>'
    source = _array_editor_workbook(chain)
    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=_find, vault=vault)
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    for data in (copy, restored):
        _assert_public_editor_cells(data)
        with ZipFile(io.BytesIO(data)) as archive:
            assert chain.encode() in archive.read(_CALC_CHAIN)
            sheet = etree.fromstring(archive.read(_SHEET))
            assert sheet.find(f'.//{_X}c[@r="C4"]/{_X}f').attrib == {"t": "array", "ref": "C4:D4"}
            assert sheet.find(f'.//{_X}c[@r="D4"]/{_X}f') is None
            assert sheet.findtext(f'.//{_X}c[@r="D4"]/{_X}v') == "12600"


@pytest.mark.parametrize(
    "chain, ref",
    [
        ('<c r="C4" i="1" a="1"/><c r="C4" a="true"/>', "C4:D4"),
        ('<c r="C4" i="1" a="1"/><c r="C4" s="1"/><c r="C4"/>', "C4:D4"),
        ('<c r="C4" i="1" a="1"/><c r="C4" s="1"/>', "B4:D4"),
        ('<c r="C4" i="1" a="1"/><c r="C4" s="1"/>', "C4:XFE1048576"),
        ('<c r="C4" i="1" a="1"/><c r="D4"/>', "C4:C5"),
        ('<c r="C4" i="1" a="1"/><c r="E4"/>', "C4:E4"),
        ('<c r="C4" i="1" a="1"/><c r="D4" a="1"/>', "C4:D4"),
        ('<c r="C4" i="1" a="1"/><c r="D4"/>', "C4:D4,PRIVATE"),
    ],
)
def test_excel_resave_rejects_ambiguous_array_chain_entries(chain: str, ref: str) -> None:
    with pytest.raises(FileProtectionError, match=r"\[xl/calcChain\.xml\]"):
        mask(_array_editor_workbook(chain, ref), ".xlsx", detect=_find, vault=Vault())


def test_excel_resave_rejects_array_chain_marks_on_an_ordinary_duplicate_cell() -> None:
    source = _editor_workbook(chain='<c r="C4" i="1" a="1"/><c r="C4" s="1"/>')
    with pytest.raises(FileProtectionError, match=r"\[xl/calcChain\.xml\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


def test_excel_resave_rejects_a_cached_member_in_overlapping_array_ranges() -> None:
    source = _array_editor_workbook('<c r="C4" i="1" a="1"/><c r="D4"/>')
    source = _edit_xlsx_part(
        source,
        _SHEET,
        b'<x:c r="B4" s="2"><x:v>',
        b'<x:c r="B4" s="2"><x:f t="array" ref="B4:D4">1+2</x:f><x:v>',
    )
    with pytest.raises(FileProtectionError, match=r"\[xl/calcChain\.xml\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    "old, new",
    [
        (b'Requires="x15ac"', b'Requires="x15ac mc"'),
        (b" url=", b" unexpected="),
        (b"file:///Users/", b"https://example.test/"),
        (b"file:///Users/", b"file:///Users/%2e%2e/"),
        (b"</mc:AlternateContent>", b"<mc:Fallback>other</mc:Fallback></mc:AlternateContent>"),
        (
            b"</mc:AlternateContent>",
            b"<mc:Fallback><x:bookViews/></mc:Fallback></mc:AlternateContent>",
        ),
        (
            b"</mc:AlternateContent>",
            b"<mc:Fallback><!-- hidden --></mc:Fallback></mc:AlternateContent>",
        ),
        (b"<mc:Choice", b'<mc:Choice xmlns:extra="urn:private"'),
        (b"</mc:Choice>", b'</mc:Choice><mc:Choice Requires="x15ac"/>'),
    ],
)
def test_excel_resave_rejects_invalid_abs_path(old: bytes, new: bytes) -> None:
    source = _edit_xlsx_part(_editor_workbook(path=_MAC_SAVE_PATH), _WORKBOOK, old, new)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


def test_excel_resave_strips_a_path_with_a_child_namespace_and_empty_fallback() -> None:
    source = _edit_xlsx_part(
        _native_path_workbook(_MAC_SAVE_PATH),
        _WORKBOOK,
        b"</mc:Choice>",
        b"</mc:Choice><mc:Fallback/>",
    )
    copy, report = mask(source, ".xlsx", detect=_find, vault=Vault())
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"AlternateContent" not in archive.read(_WORKBOOK)
    assert report.removed_parts == (_ABS_PATH,)


@pytest.mark.parametrize(
    "old, new",
    [
        (b'Requires="x15"', b'Requires="x15ac"'),
        (b'Requires="x15"', b'Requires="other"'),
        (f'xmlns:x15="{_X15}" '.encode(), b""),
        (f'xmlns:x15="{_X15}"'.encode(), b'xmlns:x15="urn:fake"'),
        (b'Requires="x15"', b'Requires="x15" xmlns:x15="urn:fake"'),
    ],
)
def test_excel_resave_checks_the_choice_requires_namespace_binding(old: bytes, new: bytes) -> None:
    source = _edit_xlsx_part(_native_path_workbook(_MAC_SAVE_PATH), _WORKBOOK, old, new)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    "path, public",
    [
        ("/Users/qzsyntheticacct/Desktop/", ("Desktop", "top")),
        ("/Users/qzsyntheticacct/Documents/업무/2026/", ("업무", "2026")),
        ("C:\\Users\\가상인명\\Documents\\", ("Documents",)),
        (
            "C:\\Users\\qzsyntheticacct\\Documents\\git\\umya-spreadsheet\\tests\\test_files\\",
            ("spreadsheet", "sheet"),
        ),
        ("/Users/qzsyntheticacct/Work/excel-templates/", ("Work", "Workbook")),
        ("D:\\Downloads\\", ("Downloads",)),
        ("\\\\fileserver\\share\\finance\\", ("share", "finance")),
        ("https://d.docs.live.net/abcdef0123456789/Documents/", ("Documents",)),
        (
            "/Users/qzsyntheticacct/Library/Mobile Documents/com~apple~CloudDocs/",
            ("Library", "Mobile Documents"),
        ),
        ("/home/minsu/Desktop/보고서/", ("min", "보고서")),
        ("file:///Users/qzsynthetic%20account/Desktop/", ("Desktop",)),
    ],
)
def test_excel_resave_removes_native_paths_and_preserves_public_words(
    path: str, public: tuple[str, ...]
) -> None:
    source = _native_path_workbook(path, repeats=public)
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert (report.changed, report.removed_parts) == (0, (_ABS_PATH,))
    verify(copy, ".xlsx", detect=_find, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert [
            sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v') for col in "DEF"[: len(public)]
        ] == list(public)


@pytest.mark.parametrize(
    "path, repeats",
    [
        (
            _MAC_SAVE_PATH,
            (
                "".join(chr(ord(char) + 0xFEE0) for char in _EDITOR_ACCOUNT.upper()),
                "qzsyntheticacct님",
                "qzsyn\u00ad thetic\u2060acct",
            ),
        ),
        ("/home/가상인명/문서/", ("가상인명님", "가상인명씨", "가상\u200b인명")),
        ("file:///Users/qzsynthetic%20account/Desktop/", ("qzsynthetic account",)),
        ("https://d.docs.live.net/abcdef0123456789/Documents/", ("abcdef0123456789",)),
        (
            "https://qzsynthetic-my.sharepoint.com/personal/가상인명/Documents/",
            ("qzsynthetic", "가상인명님"),
        ),
        (r"\\qzsyntheticacct\가상인명\public", ("qzsyntheticacct", "가상인명씨")),
    ],
)
def test_excel_resave_masks_identifiers_with_boundary_normalization(
    path: str, repeats: tuple[str, ...]
) -> None:
    source = _native_path_workbook(path, repeats=repeats)
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == len(repeats)
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.changed == len(repeats)
    with ZipFile(io.BytesIO(restored)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert [
            sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v') for col in "DEF"[: len(repeats)]
        ] == list(repeats)


def test_excel_resave_applies_token_boundaries_to_account_components() -> None:
    source = _native_path_workbook(
        "/Users/qzadmin_minsu/Downloads/", repeats=("min", "adminsupport", "minsu")
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    with ZipFile(io.BytesIO(copy)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert sheet.findtext(f'.//{_X}c[@r="D4"]/{_X}v') == "min"
        assert sheet.findtext(f'.//{_X}c[@r="E4"]/{_X}v') == "adminsupport"


@pytest.mark.parametrize(
    "path, repeats",
    [
        (_MAC_SAVE_PATH, ("qzsyntheticacct1", "q\u0301zsyntheticacct", "preqzsyntheticacctpost")),
        ("/Users/가나/Desktop/", ("가나님", "가나이므로")),
        ("C:\\Users\\2023001\\2026\\", ("사번2023001A", "2023001")),
        (r"\\fileserver\home$\kimminsu", ("kimminsu2026",)),
        (r"\\corp-fs\profiles\kimminsu", ("kimminsu2",)),
        ("file://fileserver/share/kim%20minsu/", ("kim minsu2026",)),
        ("/home/x/문서/", ("x", "excel")),
        (r"C:\Documents and Settings\kimminsu\Desktop", ("kimminsu",)),
        ("/Volumes/KimMinsu/Projects/", ("KimMinsu",)),
        ("/가상계정/자료/", ("가상계정님",)),
        (r"D:\가상인명\업무", ("가상인명씨",)),
        (r"E:\가상인명_인사기록", ("가상인명_인사기록2026",)),
        ("/Users/Shared/보고서/", ("/Users/Shared/보고서/", "/Users/Shared/보고서")),
    ],
)
def test_excel_resave_protects_complete_path_identities_attached_to_other_text(
    path: str, repeats: tuple[str, ...]
) -> None:
    source = _native_path_workbook(path, repeats=repeats)
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    expected = len(repeats) - repeats.count("excel")
    assert report.changed == expected
    with ZipFile(io.BytesIO(copy)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        for col, original in zip("DEF", repeats, strict=False):
            result = sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v')
            assert (result == original) is (original == "excel")
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.changed == expected and not recovery.unresolved
    with ZipFile(io.BytesIO(restored)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        for col, original in zip("DEF", repeats, strict=False):
            assert sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v') == original


@pytest.mark.parametrize(
    "path, public",
    [
        ("/Users/Shared/보고서/", "Shared"),
        ("/Users/Desktop/2026/", "Desktop"),
        ("/Users/qzsyntheticacct/2026/보고서/", "2026"),
        (r"D:\2026\Downloads", "2026"),
        ("D:\\Downloads\\", "Downloads"),
    ],
)
def test_excel_resave_excludes_system_folders_and_unassigned_years(path: str, public: str) -> None:
    source = _native_path_workbook(path, repeats=(public,))
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=Vault())
    assert report.changed == 0
    with ZipFile(io.BytesIO(copy)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert sheet.findtext(f'.//{_X}c[@r="D4"]/{_X}v') == public


def _editor_test_cells(data: bytes) -> tuple[str | None, ...]:
    with ZipFile(io.BytesIO(data)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        return tuple(sheet.findtext(f'.//{_X}c[@r="{col}4"]/{_X}v') for col in "DEF")


@pytest.mark.parametrize(
    "folder, public",
    [
        ("WORK", "Worksheets"),
        ("Projects", "Projects"),
        ("Project", "Projects"),
        ("Shared", "Shared"),
        ("Data", "Database"),
        ("업무", "업무 보고"),
        ("프로젝트", "프로젝트"),
        ("공유", "파일 공유"),
        ("자료", "업무 자료"),
    ],
)
def test_excel_resave_excludes_workspace_folder_names_from_account_fallback(
    folder: str, public: str
) -> None:
    path = f"C:\\{folder}\\qzproject\\"
    entire_path = f"before{path}after"
    source = _native_path_workbook(path, repeats=(public, entire_path))
    source = _edit_xlsx_part(
        source,
        "docProps/app.xml",
        b"</ap:Properties>",
        (
            f'<ap:HeadingPairs><vt:vector xmlns:vt="{_R.rsplit("/", 1)[0]}/docPropsVTypes" size="2" baseType="variant">'
            f"<vt:variant><vt:lpstr>{public}</vt:lpstr></vt:variant><vt:variant><vt:i4>1</vt:i4>"
            "</vt:variant></vt:vector></ap:HeadingPairs></ap:Properties>"
        ).encode(),
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    preserved, masked, _ = _editor_test_cells(copy)
    assert report.changed == 1 and report.removed_parts == (_ABS_PATH,)
    assert preserved == public and TOKEN.sub("<path>", masked) == "before<path>after"
    with ZipFile(io.BytesIO(copy)) as archive:
        assert public.encode() in archive.read("docProps/app.xml")
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _editor_test_cells(restored) == (public, entire_path, None)


@pytest.mark.parametrize("account", ["김민수", "Work", "com"])
def test_excel_resave_keeps_protecting_explicit_accounts_under_work_folder(account: str) -> None:
    source = _native_path_workbook(f"C:\\Users\\{account}\\Work", repeats=(f"pre{account}post",))
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    assert TOKEN.sub("<account>", _editor_test_cells(copy)[0]) == "pre<account>post"
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _editor_test_cells(restored)[0] == f"pre{account}post"


@pytest.mark.parametrize("account", ["1", "12", "123", "\uff11\uff12\uff13"])
def test_excel_resave_protects_the_path_without_forcing_short_numeric_accounts(
    account: str,
) -> None:
    path = f"C:\\Users\\{account}\\Work\\"
    full_path = f"before{path}after"
    document_id = "13_ncr:1_12_123_{00000000-0000-0000-0000-000000000000}"
    source = _native_path_workbook(path, repeats=("1 12 123", full_path))
    source = _edit_xlsx_part(
        source,
        _WORKBOOK,
        b"</x:workbook>",
        (f'<xr:revisionPtr xmlns:xr="{_XR}" documentId="{document_id}"/></x:workbook>').encode(),
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    public, masked, _ = _editor_test_cells(copy)
    assert public == "1 12 123" and TOKEN.sub("<path>", masked) == "before<path>after"
    with ZipFile(io.BytesIO(copy)) as archive:
        assert document_id.encode() in archive.read(_WORKBOOK)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _editor_test_cells(restored) == ("1 12 123", full_path, None)


def test_excel_resave_still_protects_four_digit_numeric_accounts() -> None:
    source = _native_path_workbook(r"C:\Users\1234\Work", repeats=("employee1234ID", "123"))
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    masked, public, _ = _editor_test_cells(copy)
    assert TOKEN.sub("<account>", masked) == "employee<account>ID" and public == "123"


@pytest.mark.parametrize("selection", ["account", "tenant", "path", "component"])
def test_excel_resave_excludes_sharepoint_domain_tokens_but_protects_identities(
    selection: str,
) -> None:
    tenant = "qztenant"
    account = "qzaccount_com_net_org_co_kr_sharepoint_my_edu_gov"
    path = f"https://{tenant}-my.sharepoint.com/personal/{account}/Documents/"
    public = "example.com example.NET example.org example.co.kr sharepoint my edu gov"
    identity = {"account": account, "tenant": tenant, "path": path, "component": "qzaccount"}[
        selection
    ]
    value = f"before{identity}after" if selection != "component" else f"before {identity} after"
    source = _native_path_workbook(path, repeats=(public, value))
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    preserved, masked, _ = _editor_test_cells(copy)
    assert preserved == public and identity not in masked
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _editor_test_cells(restored) == (public, value, None)


def test_excel_resave_keeps_a_sharepoint_account_equal_to_a_domain_token() -> None:
    source = _native_path_workbook(
        "https://qztenant-my.sharepoint.com/personal/com/Documents/", repeats=("precompost",)
    )
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=Vault())
    assert report.changed == 1
    masked, _, _ = _editor_test_cells(copy)
    assert masked is not None and TOKEN.sub("<account>", masked) == "pre<account>post"


@pytest.mark.parametrize(
    "private", ["qzsyntheticacct1", "q\u0301zsyntheticacct", "qzsynthetic%61cct1"]
)
def test_excel_resave_blocks_embedded_identities_in_immutable_values(private: str) -> None:
    source = _edit_xlsx_part(
        _native_path_workbook(_MAC_SAVE_PATH),
        _WORKBOOK,
        b'name="Sheet1"',
        f'name="{private}"'.encode(),
    )
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(source, ".xlsx", detect=lambda _: [], vault=Vault())


def test_excel_resave_keeps_validated_package_structure_outside_path_residue_checks() -> None:
    source = _native_path_workbook("/Users/workbook/Desktop/", repeats=("workbook",))
    source = _edit_xlsx_part(
        source, _WORKBOOK, b"<x:workbook ", b'<x:workbook xmlns:probe="urn:workbook" '
    )
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=Vault())
    assert report.changed == 1
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"urn:workbook" in archive.read(_WORKBOOK)
        assert b"/xl/workbook.xml" in archive.read("_rels/.rels")


@pytest.mark.parametrize(
    "url",
    [
        "https://d.docs.live.net.evil.test/abcdef0123456789/Documents/",
        "https://d.docs.live.net/abcdef0123456789/%2e%2e/Documents/",
        "https://d.docs.live.net/abcdef0123456789/Documents/?share=abc",
        "https://d.docs.live.net@other.test/abcdef0123456789/Documents/",
        "https://qzsynthetic-my.sharepoint.com/sites/Team/Documents/",
        "https://qzsynthetic-my.sharepoint.com/personal/qz%2Fsynthetic/Documents/",
    ],
)
def test_excel_resave_keeps_unrecognized_cloud_path_urls_blocked(url: str) -> None:
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(_native_path_workbook(url), ".xlsx", detect=_find, vault=Vault())


def test_excel_resave_keeps_other_alternate_content_blocked() -> None:
    source = _edit_xlsx_part(
        _editor_workbook(path=_MAC_SAVE_PATH), _WORKBOOK, b"x15ac:absPath", b"x15ac:unverified"
    )
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


def test_excel_resave_verification_rejects_original_path_metadata() -> None:
    source = _editor_workbook(path=_MAC_SAVE_PATH)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        verify(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    "part, old, new",
    [
        (
            "docProps/core.xml",
            b"</cp:coreProperties>",
            f"<private>{_EDITOR_ACCOUNT}</private></cp:coreProperties>".encode(),
        ),
        (_WORKBOOK, b'name="Sheet1"', f'name="{_EDITOR_ACCOUNT}"'.encode()),
    ],
)
def test_excel_resave_rejects_path_repetitions_outside_editable_fields(
    part: str, old: bytes, new: bytes
) -> None:
    source = _edit_xlsx_part(_editor_workbook(path=_MAC_SAVE_PATH), part, old, new)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        mask(source, ".xlsx", detect=lambda _: [], vault=Vault())


def test_excel_resave_rejects_printer_by_default_with_exact_part() -> None:
    with pytest.raises(FileProtectionError) as error:
        mask(_editor_workbook(printer="default"), ".xlsx", detect=_find, vault=Vault())
    assert str(error.value) == f"지원하지 않거나 검사할 수 없는 파일 구성이 있습니다. [{_PRINTER}]"


@pytest.mark.parametrize("declaration, retained_link", [("default", True), ("override", False)])
def test_excel_resave_can_strip_all_printer_references(
    declaration: str, retained_link: bool
) -> None:
    source = _editor_workbook(
        printer=declaration, hyperlink="sheet1.xml" if retained_link else None
    )
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_find, vault=vault, remove_xlsx_printer_settings=True
    )
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert report.removed_parts == (_PRINTER,)
    with ZipFile(io.BytesIO(restored)) as archive:
        assert _PRINTER not in archive.namelist()
        assert _PRINT_MIME.encode() not in archive.read(_TYPES)
        setup = etree.fromstring(archive.read(_SHEET)).find(_X + "pageSetup")
        assert setup.attrib == {"paperSize": "9", "orientation": "landscape"}
        assert (_SHEET_RELS in archive.namelist()) == retained_link
        if retained_link:
            rels = etree.fromstring(archive.read(_SHEET_RELS))
            assert [entry.attrib for entry in rels] == [
                {"Id": "rId2", "Target": "sheet1.xml", "Type": f"{_R}/hyperlink"}
            ]
            sheet = etree.fromstring(archive.read(_SHEET))
            assert sheet.find(f"{_X}hyperlinks/{_X}hyperlink").get(f"{{{_R}}}id") == "rId2"
    _assert_public_editor_cells(restored)


@pytest.mark.parametrize(
    "target, external",
    [
        ("https://example.test/", True),
        ("sheet1.xml", True),
        ("sheet99.xml", False),
        ("../workbook.xml", False),
        ("/xl/styles.xml", False),
        ("../worksheets/sheet1.xml", False),
        ("%2e%2e/worksheets/sheet1.xml", False),
        ("./sheet1.xml", False),
        ("//xl/worksheets/sheet1.xml", False),
    ],
)
def test_excel_resave_rejects_unsafe_worksheet_relationships(target: str, external: bool) -> None:
    source = _editor_workbook(hyperlink=target, external=external)
    with pytest.raises(FileProtectionError, match=r"\[xl/worksheets/_rels/sheet1\.xml\.rels\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    "part, old, new",
    [
        (_SHEET_RELS, b'Id="rId2"', b'Id="rId1"'),
        (_SHEET_RELS, b"../printerSettings/", b"../worksheets/../printerSettings/"),
        (_SHEET, b'="rId1"', b'="rId7"'),
        (_SHEET, b'ref="A3"', b'ref="A3" location="[Other.xlsx]Sheet1!A1"'),
        (_SHEET, b'paperSize="9"', b'paperSize="9" xmlns:evil="urn:private" evil:shadow="rId1"'),
        (_TYPES, _PRINT_MIME.encode(), b"application/xml"),
        (_WORKBOOK_RELS, b'Id="rId8"', b'Id="rId1"'),
        (_WORKBOOK_RELS, b'Target="calcChain.xml"', b'Target="./calcChain.xml"'),
        (_TYPES, _CALC_MIME.encode(), b"application/xml"),
    ],
)
def test_excel_resave_rejects_broken_part_bindings(part: str, old: bytes, new: bytes) -> None:
    source = _editor_workbook(chain='<c r="C4" i="1"/>', printer="override", hyperlink="sheet1.xml")
    data = _edit_xlsx_part(source, part, old, new)
    with pytest.raises(FileProtectionError):
        mask(data, ".xlsx", detect=_find, vault=Vault(), remove_xlsx_printer_settings=True)


def test_excel_resave_rejects_corrupt_printer_part_even_when_removal_is_enabled() -> None:
    source = _editor_workbook(printer="default")
    payload = b"\x00\xff" + _EDITOR_ACCOUNT.encode("utf-16-le")
    assert source.count(payload) == 1
    source = source.replace(payload, b"\x88\xff" + payload[2:], 1)
    with pytest.raises(FileProtectionError, match=r"\[xl/printerSettings/printerSettings1\.bin\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault(), remove_xlsx_printer_settings=True)


def test_excel_resave_rejects_stray_relationship_to_calc_chain() -> None:
    source = _edit_xlsx_part(
        _editor_workbook(chain='<c r="C4" i="1"/>'),
        "_rels/.rels",
        b"</Relationships>",
        f'<Relationship Id="rId8" Type="{_R}/calcChain" Target="/{_CALC_CHAIN}"/></Relationships>'.encode(),
    )
    with pytest.raises(FileProtectionError, match=r"\[xl/calcChain\.xml\]"):
        mask(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.anyio
async def test_excel_resave_api_roundtrips_without_modifying_stored_workbooks(
    protected_room, pinned_ner_manifest, tmp_path: Path
) -> None:
    client, room, *_ = protected_room
    route = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    source = _editor_workbook(
        chain='<c r="C4" i="1"/>', path=_MAC_SAVE_PATH, repeats=(_EDITOR_ACCOUNT,)
    )
    blocked = await client.post(
        route, json={**_body("mask", _editor_workbook(printer="default")), "format": "xlsx"}
    )
    assert blocked.status_code == 400 and "data" not in blocked.json()
    assert blocked.json()["error"] == {
        "code": "FILE_PROTECTION_REJECTED",
        "message": f"지원하지 않거나 검사할 수 없는 파일 구성이 있습니다. [{_PRINTER}]",
        "details": None,
    }

    submitted = await client.post("/api/v1/files/upload", files={"file": ("source.xlsx", source)})
    assert submitted.status_code == 201, submitted.text
    original_url = f"/api/v1/files/{submitted.json()['id']}?disposition=attachment"
    baseline = (_FIXTURES / "master.xlsx").read_bytes()
    ledger = await client.post("/api/v1/files/upload", files={"file": ("ledger.xlsx", baseline)})
    evidence = await client.post("/api/v1/files/upload", files={"file": ("source.txt", b"15000")})
    route_runs = f"/api/v1/conversations/{room.id}/documents/runs"
    started = await client.post(
        route_runs,
        json={
            "workbook_id": ledger.json()["id"],
            "source_id": evidence.json()["id"],
            "cell": "B4",
            "sheet": "Sheet1",
        },
    )
    assert started.status_code == 201, started.text
    run = started.json()
    run_url = f"{route_runs}/{run['id']}"
    proposed = await client.post(
        run_url + "/propose",
        json={
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run["targets"][0]["target_ref"],
                    "value": 15000,
                    "evidence_refs": [
                        next(
                            item["evidence_ref"]
                            for item in run["evidence"]
                            if item["text"] == "15000"
                        )
                    ],
                },
            ],
        },
    )
    assert proposed.status_code == 200, proposed.text
    approved = await client.post(
        run_url + "/approve", json={"base_version_id": run["base_version_id"]}
    )
    assert approved.status_code == 200, approved.text
    approved_url = run_url + "/approved-file"
    original, confirmed = [await client.get(url) for url in (original_url, approved_url)]
    assert original.status_code == confirmed.status_code == 200 and source == original.content

    snapshot = {
        path: hashlib.sha256(path.read_bytes()).digest() for path in tmp_path.rglob("*.xlsx")
    }
    assert hashlib.sha256(source).digest() in snapshot.values()
    assert hashlib.sha256(confirmed.content).digest() in snapshot.values()
    masked = await client.post(route, json={**_body("mask", source), "format": "xlsx"})
    assert masked.status_code == 200, masked.text
    assert masked.json()["removed_parts"] == [_ABS_PATH]
    copy = base64.b64decode(masked.json()["data"])
    assert (
        await client.post(route, json={**_body("verify", copy), "format": "xlsx"})
    ).status_code == 200
    restored = await client.post(route, json={**_body("restore", copy), "format": "xlsx"})
    assert restored.status_code == 200 and restored.json()["unresolved"] == 0
    with ZipFile(io.BytesIO(base64.b64decode(restored.json()["data"]))) as archive:
        assert _EDITOR_ACCOUNT.encode() in archive.read(_SHEET)
        assert _EDITOR_ACCOUNT.encode() not in archive.read(_WORKBOOK)
    _assert_public_editor_cells(copy)
    assert (await client.get(original_url)).content == source
    assert (await client.get(approved_url)).content == confirmed.content
    assert (await client.get(route_runs, params={"current_only": "true"})).json()[0]["id"] == run[
        "id"
    ]
    assert {
        path: hashlib.sha256(path.read_bytes()).digest() for path in tmp_path.rglob("*.xlsx")
    } == snapshot


@pytest.fixture
def workbook_with_header() -> Callable[[str, str], bytes]:
    base, _ = restore((_FIXTURES / "master.xlsx").read_bytes(), ".xlsx", vault=Vault())

    def build(tag: str, text: str) -> bytes:
        output = io.BytesIO()
        with ZipFile(io.BytesIO(base)) as source, ZipFile(output, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == _SHEET:
                    sheet = etree.fromstring(data)
                    path = tag if "/" in tag else "headerFooter/" + tag
                    node = sheet
                    for element in path.split("/"):
                        node = etree.SubElement(node, _X + element)
                        if element == "headerFooter":
                            node.set("differentOddEven", "1")
                            node.set("differentFirst", "1")
                        elif element == "customSheetView":
                            node.set("guid", _VIEW_GUID)
                    node.text = text
                    data = etree.tostring(sheet, encoding="UTF-8", xml_declaration=True)
                target.writestr(ZipInfo(name), data, ZIP_DEFLATED)
        return output.getvalue()

    return build


def _header_text(data: bytes, tag: str) -> str:
    with ZipFile(io.BytesIO(data)) as workbook:
        return etree.fromstring(workbook.read(_SHEET)).findtext(f".//{_X}{tag}")


def _header_detector(text: str) -> list[tuple[int, int]]:
    return [
        match.span()
        for match in re.finditer(
            r"(?<=&)[LCRPNDTFABIUEXSY]|excel-header@example\.test|김민수|홍길동", text
        )
    ]


@pytest.mark.parametrize(
    "tag", ["oddHeader", "evenHeader", "firstHeader", "oddFooter", "evenFooter", "firstFooter"]
)
def test_excel_header_control_codes_are_not_redacted(
    tag: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    source = workbook_with_header(tag, f"&C {_HEADER_EMAIL}")
    vault = Vault()
    copy, masked = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert masked.changed == 1
    assert list(vault.entries.values()) == [_HEADER_EMAIL]
    assert _header_text(copy, tag) == "&C " + next(iter(vault.entries))
    _assert_header_roundtrip(source, copy, vault, _header_detector, "excel-header", "example.test")


def _assert_header_roundtrip(
    source: bytes,
    copy: bytes,
    vault: Vault,
    detector: Detector,
    *private_fragments: str,
    structure_detector: Detector | None = _find,
) -> None:
    with ZipFile(io.BytesIO(copy)) as archive:
        assert all(
            fragment.encode() not in archive.read(part)
            for part in archive.namelist()
            for fragment in private_fragments
        )
    verify(copy, ".xlsx", detect=detector, vault=vault, detect_structure=structure_detector)
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.changed == len(vault.entries) and recovered.unresolved == 0
    assert restored == source
    with ZipFile(io.BytesIO(restored)) as archive:
        assert all(b"FILE_PII" not in archive.read(part) for part in archive.namelist())


def test_excel_header_masks_each_section_and_preserves_excel_syntax(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    tag = "oddHeader"
    value = f'&L&A && &F&C"참조" {_HEADER_EMAIL}&R&"Arial,Bold"&12&P/&N &D &T'
    source = workbook_with_header(tag, value)
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert report.changed == 1
    assert _header_text(copy, tag) == value.replace(_HEADER_EMAIL, next(iter(vault.entries)))
    _assert_header_roundtrip(source, copy, vault, _header_detector, "excel-header", "example.test")


@pytest.mark.parametrize(
    "codes",
    [
        '&L&C&R&P&N&D&T&F&A&B&I&U&S&E&X&Y&"맑은 고딕,Bold Italic"&12&&',
        '&C&KFF0000&K04+50&P+2&N-1&P-&N&"-"&Z&G&1&08&409',
    ],
)
def test_excel_header_with_only_control_codes_preserves_canonical_bytes(
    codes: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    source = workbook_with_header("oddHeader", codes)
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert report.changed == 0 and not vault.entries
    assert copy == source
    _assert_header_roundtrip(source, copy, vault, _header_detector)


@pytest.mark.parametrize(
    ("source_text", "template", "fragments"),
    [
        ("&C김&B민수", "&C{}&B{}", ("김", "민수")),
        ('&C&"-,Bold"홍&"-,Regular"길동', '&C&"-,Bold"{}&"-,Regular"{}', ("홍", "길동")),
        ("&L김&C공개&R날짜&L민수", "&L{}&C공개&R날짜&L{}", ("김", "민수")),
    ],
)
def test_excel_header_masks_names_split_by_codes_in_same_section(
    source_text: str,
    template: str,
    fragments: tuple[str, str],
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    tag = "oddHeader"
    source = workbook_with_header(tag, source_text)
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert report.changed == 2
    assert tuple(vault.entries.values()) == fragments
    assert _header_text(copy, tag) == template.format(*vault.entries)
    _assert_header_roundtrip(source, copy, vault, _header_detector, *fragments)


def test_excel_header_detects_literal_ampersand_and_blocks_unsafe_edit(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(r"팀&담당", text)]

    source = workbook_with_header("oddHeader", "&C팀&&담당")
    vault = Vault()
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=detector, vault=vault)
    assert not vault.entries
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=detector, vault=vault)


def test_excel_header_keeps_phone_boundary_before_page_field(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header("oddHeader", "&C010-1234-5678&P012")
    vault = Vault()
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=_header_rules, vault=vault, detect_structure=_find)
    copy, report = mask(source, ".xlsx", detect=_header_rules, vault=vault, detect_structure=_find)
    assert report.changed == 1
    assert _header_text(copy, "oddHeader") == "&C" + next(iter(vault.entries)) + "&P012"
    _assert_header_roundtrip(source, copy, vault, _header_rules, "010-", "1234-5678")


def _header_rules(text: str) -> list[tuple[int, int]]:
    with service.DocumentVault() as terms:
        return service._detected_spans(text, terms, use_ner=False)


@pytest.mark.parametrize("operation", [mask, verify])
@pytest.mark.parametrize(
    "value",
    ["&C&P-900101-1234567", "&C&P+82-10-1234-5678", "&C&P-010-1234-5678", "&C&010-1234-5678"],
)
def test_excel_header_blocks_raw_identifiers_overlapping_code_payloads(
    operation: Callable[..., object], value: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    source = workbook_with_header("oddHeader", value)
    vault = Vault()
    with pytest.raises(FileProtectionError):
        operation(
            source, ".xlsx", detect=_header_rules, vault=vault, detect_structure=_header_rules
        )
    assert not vault.entries


def test_excel_header_masks_raw_detection_inside_editable_run(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    def raw_detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(r"(?<=&C)참조코드", text)]

    source = workbook_with_header("oddHeader", "&C참조코드")
    vault = Vault()
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=_find, vault=vault, detect_structure=raw_detector)
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault, detect_structure=raw_detector)
    assert report.changed == 1
    assert _header_text(copy, "oddHeader") == "&C" + next(iter(vault.entries))
    _assert_header_roundtrip(
        source, copy, vault, _find, "참조코드", structure_detector=raw_detector
    )


def test_excel_header_mask_blocks_raw_code_overlap_before_verification(
    workbook_with_header: Callable[[str, str], bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    def raw_detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(r"foo&Bbar@example\.test", text)]

    def unexpected_verify(*args: object, **kwargs: object) -> None:
        pytest.fail("The mask pass must reject the raw overlap before verifying a candidate.")

    monkeypatch.setattr("pipeline.file_pseudonyms.verify", unexpected_verify)
    source = workbook_with_header("oddHeader", "&Cfoo&Bbar@example.test 공개 안내")
    vault = Vault()
    with pytest.raises(FileProtectionError, match="코드에 안전하게 가릴 수 없는 값"):
        mask(source, ".xlsx", detect=_header_rules, vault=vault, detect_structure=raw_detector)
    assert not vault.entries


def test_excel_header_reports_cross_section_detection_limit(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header("oddHeader", "&L010-1234&C-5678")
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_rules, vault=vault, detect_structure=_header_rules
    )
    assert report.changed == 0
    assert copy == source
    verify(copy, ".xlsx", detect=_header_rules, vault=vault, detect_structure=_header_rules)


def test_excel_header_masks_custom_sheet_view(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header(
        "customSheetViews/customSheetView/headerFooter/oddHeader", f"&C {_HEADER_EMAIL}"
    )
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert report.changed == 1
    assert _header_text(copy, "oddHeader") == "&C " + next(iter(vault.entries))
    _assert_header_roundtrip(source, copy, vault, _header_detector, "excel-header", "example.test")


@pytest.mark.parametrize(
    "tag", ["oddHeader", "evenHeader", "firstHeader", "oddFooter", "evenFooter", "firstFooter"]
)
def test_excel_header_custom_view_roundtrips_with_pinned_product_ner(
    tag: str,
    workbook_with_header: Callable[[str, str], bytes],
    pinned_ner_manifest: None,
) -> None:
    source = workbook_with_header(_CUSTOM_VIEW_HEADER + tag, f"&C {_HEADER_EMAIL}")
    vault = Vault()
    copy, report = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy is not None and report.changed == 1
    assert _header_text(copy, tag) == "&C " + next(iter(vault.entries))
    with ZipFile(io.BytesIO(copy)) as archive:
        raw = archive.read(_SHEET)
        assert _VIEW_GUID.encode() in raw
        assert b"excel-header" not in raw and b"example.test" not in raw
    service._operate(
        FileProtectionInput(operation="verify", format="xlsx", data=""), copy, vault, {}
    )
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert restored == source and (recovered.changed, recovered.unresolved) == (1, 0)


@pytest.mark.parametrize(
    "guid", [None, "", _VIEW_GUID[1:-1], _VIEW_GUID.replace("F3", "G3"), " " + _VIEW_GUID]
)
def test_excel_header_custom_view_requires_a_strict_guid(
    guid: str | None,
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header(_CUSTOM_VIEW_HEADER + "oddHeader", "&C공지")
    with ZipFile(io.BytesIO(source)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
    view = next(sheet.iter(_X + "customSheetView"))
    if guid is None:
        del view.attrib["guid"]
    else:
        view.set("guid", guid)
    source = _with_office_parts(
        source, {_SHEET: etree.tostring(sheet, encoding="UTF-8", xml_declaration=True)}
    )
    with pytest.raises(FileProtectionError):
        validate(source, ".xlsx")
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=_find, vault=Vault(), detect_structure=_find)


def test_excel_header_custom_view_guid_only_checks_room_terms(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == _VIEW_GUID else []

    source = workbook_with_header(_CUSTOM_VIEW_HEADER + "oddHeader", "&C공지")
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=detector, vault=vault, detect_structure=detector)
    assert copy == source and report.changed == 0
    verify(copy, ".xlsx", detect=detector, vault=vault, detect_structure=detector)
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError):
            operation(
                source,
                ".xlsx",
                detect=_find,
                vault=vault,
                has_protected_term=lambda text: text == _VIEW_GUID,
            )


def test_excel_header_custom_view_guid_rejects_registered_term_in_product(
    workbook_with_header: Callable[[str, str], bytes], pinned_ner_manifest: None
) -> None:
    term = "001012345678"
    source = workbook_with_header(_CUSTOM_VIEW_HEADER + "oddHeader", "&C공지")
    with ZipFile(io.BytesIO(source)) as archive:
        sheet = archive.read(_SHEET).replace(
            _VIEW_GUID.encode(), f"{{00000000-0000-0000-0000-{term}}}".encode(), 1
        )
    source, _ = restore(_with_office_parts(source, {_SHEET: sheet}), ".xlsx", vault=Vault())
    vault = Vault()
    mask_request = FileProtectionInput(operation="mask", format="xlsx", data="")
    verify_request = FileProtectionInput(operation="verify", format="xlsx", data="")
    copy, report = service._operate(mask_request, source, vault, {})
    assert copy == source and report.changed == 0
    service._operate(verify_request, source, vault, {})

    terms = {term: "PHONE"}
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는 위치"):
        service._operate(mask_request, source, vault, terms)
    with pytest.raises(FileProtectionError, match="가려지지 않은 값이 남아"):
        service._operate(verify_request, source, vault, terms)
    assert not vault.entries


@pytest.mark.parametrize(
    "path", ["sheetData/headerFooter/oddHeader", "customSheetView/headerFooter/oddHeader"]
)
def test_excel_header_rejects_invalid_nesting(
    path: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    source = workbook_with_header(path, "&C공개")
    with pytest.raises(FileProtectionError):
        validate(source, ".xlsx")


@pytest.mark.parametrize("color", ["&K04+00", "&K04+000", "&K04-100", "&K04.+050"])
def test_excel_header_preserves_theme_tint_as_one_control(
    color: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [(0, 1)] if text == "0공지" else []

    source = workbook_with_header("oddHeader", f"&C{color}공지")
    copy, report = mask(source, ".xlsx", detect=detector, vault=Vault(), detect_structure=_find)
    assert copy == source and report.changed == 0


@pytest.mark.parametrize(
    "code",
    [
        "&Q",
        "&",
        '&"Arial,Bold',
        '&"Arial,",',
        "&K00G000",
        "&K04+101",
        "&0",
        "&410",
        "&1234",
        "_x0026_C",
    ],
)
def test_excel_header_rejects_unknown_or_malformed_codes(
    code: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    source = workbook_with_header("oddHeader", code)
    vault = Vault()
    with pytest.raises(FileProtectionError):
        validate(source, ".xlsx")
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=_find, vault=vault)
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=_find, vault=vault)
    with pytest.raises(FileProtectionError):
        restore(source, ".xlsx", vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    ("value", "argument"),
    [
        ('&"excel-header@example.test,Bold"', _HEADER_EMAIL),
        ('&"김민수,Bold"', "김민수"),
        ('&"Arial,김민수"', "김민수"),
        ('&"Calibri 김민수,Bold"', "Calibri 김민수"),
        ('&"Arial,Bold 홍길동"', "Bold 홍길동"),
    ],
)
def test_excel_header_rejects_sensitive_font_arguments(
    value: str, argument: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == argument else []

    source = workbook_with_header("oddHeader", value)
    vault = Vault()
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=detector, vault=vault, detect_structure=_find)
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=detector, vault=vault, detect_structure=_find)
    assert not vault.entries


@pytest.mark.parametrize("term", ["Calibri", "Semibold"])
def test_excel_header_allowlisted_font_arguments_still_use_structure_detector(
    term: str,
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == term else []

    source = workbook_with_header("oddHeader", '&C&"Calibri,Semibold"')
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError):
            operation(source, ".xlsx", detect=_find, vault=Vault(), detect_structure=detector)


@pytest.mark.parametrize(
    "font",
    [
        "Calibri,Regular",
        "Cambria,Bold",
        "Malgun Gothic,Bold",
        "Segoe UI,Semibold",
        "나눔고딕,Bold",
        " \uff23alibri ,\uff33emibold",
    ],
)
def test_excel_header_standard_font_pairs_pass_pinned_product_ner(
    font: str,
    workbook_with_header: Callable[[str, str], bytes],
    pinned_ner_manifest: None,
) -> None:
    source = workbook_with_header("oddHeader", f'&C&"{font}"안내')
    vault = Vault()
    copy, report = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy == source and report.changed == 0 and not vault.entries
    service._operate(
        FileProtectionInput(operation="verify", format="xlsx", data=""), source, vault, {}
    )


def test_excel_header_accepts_localized_font_style(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header("oddHeader", '&C&"맑은 고딕,굵게"공지')
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=Vault(), detect_structure=_find
    )
    assert copy == source and report.changed == 0


def test_excel_header_pinned_ner_checks_localized_and_private_font_payloads(
    workbook_with_header: Callable[[str, str], bytes], pinned_ner_manifest: None
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        with service.DocumentVault() as terms:
            return service._detected_spans(text, terms)

    template = '&C&"{name},{style}"'
    clean = workbook_with_header("oddHeader", template.format(name="맑은 고딕", style="굵게"))
    copy, report = mask(
        clean, ".xlsx", detect=detector, vault=Vault(), detect_structure=_header_rules
    )
    assert copy == clean and report.changed == 0
    for name, style in [
        ("김민수", "Bold"),
        ("Calibri 김민수", "Bold"),
        ("맑은 고딕", "Bold 홍길동"),
    ]:
        source = workbook_with_header("oddHeader", template.format(name=name, style=style))
        vault = Vault()
        with pytest.raises(FileProtectionError):
            mask(source, ".xlsx", detect=detector, vault=vault, detect_structure=_header_rules)
        with pytest.raises(FileProtectionError):
            verify(source, ".xlsx", detect=detector, vault=vault, detect_structure=_header_rules)
        assert not vault.entries


@pytest.mark.parametrize("boundary", ["&B", "&R공개&C"])
def test_excel_header_rejects_tokens_split_by_codes(
    boundary: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    vault = Vault()
    token = vault.put("김민수")
    assert TOKEN.fullmatch(token)
    source = workbook_with_header("oddHeader", f"&C{token[:5]}{boundary}{token[5:]}")
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=_find, vault=vault)
    restored, report = restore(source, ".xlsx", vault=vault)
    assert restored == source
    assert report.changed == 0 and report.unresolved == 1


@pytest.mark.parametrize("value", ["2", "&G", "_x0041_", "\x00", "글" * 255])
def test_excel_header_restore_reports_unsafe_value_and_recovers_other_tokens(
    value: str,
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    vault = Vault()
    unsafe = vault.put(value)
    safe = vault.put("복원")
    source = workbook_with_header("oddHeader", f"&C&12{unsafe}&R{safe}")
    restored, report = restore(source, ".xlsx", vault=vault)
    assert report.changed == 1 and report.unresolved == 1
    assert _header_text(restored, "oddHeader") == f"&C&12{unsafe}&R복원"


def test_excel_header_mask_rejects_replacements_that_exceed_excel_limit(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header("oddHeader", "&C김&B민&I수&U홍&S길&E동")

    def detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == "김민수홍길동" else []

    vault = Vault()
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=detector, vault=vault)
    assert not vault.entries


def test_excel_header_mask_preserves_escaped_line_break_and_compiles_same_runs(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = workbook_with_header("oddHeader", f"&C안내_x000A_{_HEADER_EMAIL}")
    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=_header_detector, vault=vault, detect_structure=_find
    )
    assert report.changed == 1
    assert _header_text(copy, "oddHeader") == "&C안내_x000A_" + next(iter(vault.entries))
    _assert_header_roundtrip(source, copy, vault, _header_detector, "excel-header", "example.test")


def test_excel_header_blocks_detection_crossing_escaped_line_break(
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(r"010-1234\n-5678", text)]

    source = workbook_with_header("oddHeader", "&C010-1234_x000A_-5678")
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError):
            operation(
                source, ".xlsx", detect=detector, detect_structure=_header_rules, vault=Vault()
            )


def test_excel_header_masks_split_names_with_the_pinned_ner(
    workbook_with_header: Callable[[str, str], bytes], pinned_ner_manifest: None
) -> None:
    def detector(text: str) -> list[tuple[int, int]]:
        with service.DocumentVault() as terms:
            return service._detected_spans(text, terms)

    source = workbook_with_header("oddHeader", '&L김&B민수&R&"-,Bold"홍&"-,Regular"길동')
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=detector, vault=vault, detect_structure=_find)
    assert report.changed == 4
    assert tuple(vault.entries.values()) == ("김", "민수", "홍", "길동")
    _assert_header_roundtrip(
        source, copy, vault, detector, "김", "민수", "홍", "길동", structure_detector=_find
    )


def _office_sample_root(
    data: bytes, namespaces: dict[str, str], *, ignorable: bool = True
) -> etree._Element:
    source = etree.fromstring(data)
    nsmap = source.nsmap | namespaces
    if ignorable:
        nsmap["mc"] = _MC
    root = etree.Element(source.tag, attrib=source.attrib, nsmap=nsmap)
    root.text = source.text
    root.extend(source)
    if ignorable:
        root.set(f"{{{_MC}}}Ignorable", " ".join(namespaces))
    return root


def _office_theme(book: ZipFile) -> bytes:
    root = etree.fromstring(book.read("xl/theme/theme1.xml"))
    namespace = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for collection in root.iter(namespace + "minorFont", namespace + "majorFont"):
        for script, font in (
            ("Hans", "宋体"),
            ("Hang", "Malgun Gothic"),
            ("Hebr", "Arial Unicode MS"),
        ):
            etree.SubElement(collection, namespace + "font", script=script, typeface=font)
    return etree.tostring(root)


@pytest.fixture(params=["xlsx", "docx", "hwpx"], ids=["excel-365", "word-365", "hancom-hwpx"])
def modern_office_sample(request: pytest.FixtureRequest) -> tuple[str, bytes, dict[str, bytes]]:
    suffix = "." + request.param
    workbook = (_FIXTURES / "master.xlsx").read_bytes()
    if suffix == ".xlsx":
        part = "xl/worksheets/sheet1.xml"
        with ZipFile(io.BytesIO(workbook)) as source:
            sheet = _office_sample_root(
                source.read(part),
                {
                    "x14ac": "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac",
                    "xr": _XR,
                    "xr2": "http://schemas.microsoft.com/office/spreadsheetml/2015/revision2",
                    "xr3": "http://schemas.microsoft.com/office/spreadsheetml/2016/revision3",
                },
            )
            sheet.set(f"{{{_XR}}}uid", _SEQUENCE_UID.decode())
            ns = "{" + sheet.nsmap["x"] + "}"
            row = sheet.find(f".//{ns}row[@r='4']")
            assert row is not None
            row.set(f"{{{sheet.nsmap['x14ac']}}}dyDescent", "0.25")
            cell = row.find(f"{ns}c[@r='A4']/{ns}v")
            assert cell is not None
            cell.text = _PHONE.decode()
            other = etree.SubElement(row, ns + "c", r="D4", t="str")
            etree.SubElement(other, ns + "v").text = _SEQUENCE_UID.decode()
            sheet_xml = etree.tostring(sheet)
            theme = _office_theme(source)
        data = _with_office_parts(workbook, {part: sheet_xml, "xl/theme/theme1.xml": theme})
        return (
            suffix,
            data,
            {
                part: b'xr:uid="' + _SEQUENCE_UID + b'"',
                "xl/theme/theme1.xml": b'typeface="Malgun Gothic"',
            },
        )
    if suffix == ".docx":
        part = "word/document.xml"
        data = _docx()
        with ZipFile(io.BytesIO(data)) as source, ZipFile(io.BytesIO(workbook)) as book:
            document = _office_sample_root(
                source.read(part),
                {
                    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
                    "w15": "http://schemas.microsoft.com/office/word/2012/wordml",
                    "w16se": "http://schemas.microsoft.com/office/word/2015/wordml/symex",
                    "w16cid": "http://schemas.microsoft.com/office/word/2016/wordml/cid",
                    "w16": "http://schemas.microsoft.com/office/word/2018/wordml",
                    "w16cex": "http://schemas.microsoft.com/office/word/2018/wordml/cex",
                    "w16sdtdh": "http://schemas.microsoft.com/office/word/2020/wordml/sdtdatahash",
                },
            )
            word = "{" + document.nsmap["w"] + "}"
            body = document.find(word + "body")
            assert body is not None
            paragraph = etree.SubElement(body, word + "p")
            revision = etree.SubElement(
                paragraph, word + "ins", {word + "id": "0", word + "author": "Malgun Gothic"}
            )
            etree.SubElement(etree.SubElement(revision, word + "r"), word + "t").text = "宋体"
            types = source.read("[Content_Types].xml").replace(
                b'application/xml"',
                b'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"',
            )
            types = types.replace(
                b"</Types>",
                b'<Override PartName="/word/theme/theme1.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/></Types>',
            )
            root_rels = source.read("_rels/.rels").replace(
                b'Type="officeDocument"',
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"',
            )
            theme = _office_theme(book)
        data = _with_office_parts(
            data,
            {
                part: etree.tostring(document),
                "[Content_Types].xml": types,
                "_rels/.rels": root_rels,
                "word/theme/theme1.xml": theme,
                "word/_rels/document.xml.rels": (
                    b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    b'<Relationship Id="rId1" '
                    b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" '
                    b'Target="theme/theme1.xml"/></Relationships>'
                ),
            },
        )
        return (
            suffix,
            data,
            {part: b"w16cid=", "word/theme/theme1.xml": b'typeface="Arial Unicode MS"'},
        )
    part = "Contents/header.xml"
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    with ZipFile(io.BytesIO(data)) as source:
        head = _office_sample_root(
            source.read(part),
            {
                "hp10": "http://www.hancom.co.kr/hwpml/2016/paragraph",
                "hhs": "http://www.hancom.co.kr/hwpml/2011/history",
                "hm": "http://www.hancom.co.kr/hwpml/2011/master-page",
                "ooxmlchart": "http://www.hancom.co.kr/hwpml/2016/ooxmlchart",
                "hwpunitchar": "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar",
                "epub": "http://www.idpf.org/2007/ops",
                "config": "urn:oasis:names:tc:opendocument:xmlns:config:1.0",
            },
            ignorable=False,
        )
    for font in head.iter(f"{{{head.nsmap['hh']}}}font"):
        font.set("face", "함초롬바탕" if font.get("id") == "0" else "함초롬돋움")
    return (
        suffix,
        _with_office_parts(data, {part: etree.tostring(head)}),
        {
            part: 'face="함초롬바탕"'.encode(),
        },
    )


def test_modern_office_syntax_roundtrips_with_product_detector(
    modern_office_sample: tuple[str, bytes, dict[str, bytes]],
    office_detectors: tuple[Detector, Detector],
) -> None:
    suffix, data, markers = modern_office_sample
    detector, structure = office_detectors
    vault = Vault()
    with service.DocumentVault() as term_guard:
        masked, report = mask(
            data,
            suffix,
            detect=detector,
            detect_structure=structure,
            vault=vault,
            has_protected_term=term_guard.has_protected_term,
        )
        verify(
            masked,
            suffix,
            detect=detector,
            detect_structure=structure,
            vault=vault,
            has_protected_term=term_guard.has_protected_term,
        )
    restored, recovery = restore(masked, suffix, vault=vault)
    assert report.changed == recovery.changed > 0 and recovery.unresolved == 0
    phone = b"010-0000-0000" if suffix == ".hwpx" else _PHONE
    with ZipFile(io.BytesIO(masked)) as copy, ZipFile(io.BytesIO(restored)) as original:
        for name, value in markers.items():
            assert value in copy.read(name) and value in original.read(name)
        assert all(phone not in copy.read(name) for name in copy.namelist())
        assert any(phone in original.read(name) for name in original.namelist())
        if suffix == ".xlsx":
            assert copy.read("xl/worksheets/sheet1.xml").count(_SEQUENCE_UID) == 1
            assert original.read("xl/worksheets/sheet1.xml").count(_SEQUENCE_UID) == 2
        if suffix == ".docx" and active_profile()[0] is not None:
            for value in (b"Malgun Gothic", "宋体".encode()):
                assert value not in copy.read("word/document.xml")
                assert value in original.read("word/document.xml")
                assert value in copy.read("word/theme/theme1.xml")


@pytest.mark.parametrize("value", ["author@example.test", "{7B26C0A5-59D8-40D8-96C4-01000009876A}"])
def test_excel_uid_with_user_value_is_rejected_by_mask_and_verify(
    value: str, office_detectors: tuple[Detector, Detector]
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    part = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(data)) as source:
        sheet = _office_sample_root(source.read(part), {"xr": _XR})
    sheet.set(f"{{{_XR}}}uid", value)
    data = _with_office_parts(data, {part: etree.tostring(sheet)})
    detector, structure = office_detectors
    vault = Vault()
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(data, ".xlsx", detect=detector, detect_structure=structure, vault=vault)
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(data, ".xlsx", detect=detector, detect_structure=structure, vault=vault)
    assert not vault.entries


@pytest.mark.parametrize("gap", ["", "\u3164"], ids=["literal", "normalized-room-term"])
def test_room_term_in_excel_sequence_uid_is_rejected_by_mask_and_verify(
    office_detectors: tuple[Detector, Detector], gap: str
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    part = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(data)) as source:
        sheet = _office_sample_root(source.read(part), {"xr": _XR})
    sheet.set(f"{{{_XR}}}uid", _SEQUENCE_UID.decode())
    data = _with_office_parts(data, {part: etree.tostring(sheet)})
    detector, structure = office_detectors
    vault = Vault()
    term = _SEQUENCE_UID.decode().replace("-0001-", f"-00{gap}01-")
    with service.DocumentVault({term: "TERM"}) as term_guard:
        with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
            mask(
                data,
                ".xlsx",
                detect=detector,
                detect_structure=structure,
                vault=vault,
                has_protected_term=term_guard.has_protected_term,
            )
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            verify(
                data,
                ".xlsx",
                detect=detector,
                detect_structure=structure,
                vault=vault,
                has_protected_term=term_guard.has_protected_term,
            )
    assert not vault.entries


def test_excel_sheet_name_with_protected_value_stays_immutable(
    office_detectors: tuple[Detector, Detector],
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    part = "xl/workbook.xml"
    with ZipFile(io.BytesIO(data)) as source:
        workbook = source.read(part).replace(b'name="Sheet1"', b'name="author@example.test"')
    data = _with_office_parts(data, {part: workbook})
    detector, structure = office_detectors
    vault = Vault()
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(data, ".xlsx", detect=detector, detect_structure=structure, vault=vault)
    assert not vault.entries


@pytest.mark.parametrize("cell_type", ["str", "inlineStr", "s"])
def test_workbook_text_cells_mask_and_restore_with_product_detector(
    cell_type: str, office_detectors: tuple[Detector, Detector]
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    part = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(data)) as source:
        sheet = source.read(part)
        relationships = source.read("xl/_rels/workbook.xml.rels")
        content_types = source.read("[Content_Types].xml")
    cells = {
        "str": b'<x:c r="A4" t="str"><x:v>' + _PHONE + b"</x:v></x:c>",
        "inlineStr": b'<x:c r="A4" t="inlineStr"><x:is><x:t>' + _PHONE + b"</x:t></x:is></x:c>",
        "s": b'<x:c r="A4" t="s"><x:v>0</x:v></x:c>',
    }
    original = re.search(rb'<x:c r="A4"[^>]*>.*?</x:c>', sheet)
    assert original is not None
    parts = {part: sheet.replace(original[0], cells[cell_type])}
    if cell_type == "s":
        part = "xl/sharedStrings.xml"
        parts[part] = (
            b'<x:sst xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            b"<x:si><x:r><x:t>010-</x:t></x:r><x:r><x:t>0000-9876</x:t></x:r></x:si></x:sst>"
        )
        relationship = (
            b'<Relationship Id="rId8" Type="http://schemas.openxmlformats.org/'
            b'officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
        )
        parts["xl/_rels/workbook.xml.rels"] = relationships.replace(
            b"</Relationships>", relationship + b"</Relationships>"
        )
        override = (
            b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.'
            b'openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        )
        parts["[Content_Types].xml"] = content_types.replace(b"</Types>", override + b"</Types>")
    prepared = _with_office_parts(data, parts)
    detector, structure_detector = office_detectors
    vault = Vault()
    copy, report = mask(
        prepared, ".xlsx", detect=detector, vault=vault, detect_structure=structure_detector
    )
    assert report.changed == 1 and list(vault.entries.values()) == [_PHONE.decode()]
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.changed == 1 and recovered.unresolved == 0
    with ZipFile(io.BytesIO(copy)) as masked, ZipFile(io.BytesIO(restored)) as original:
        sheet = masked.read("xl/worksheets/sheet1.xml")
        assert b"B4*1.1" in sheet and b">12000<" in sheet and b">13200<" in sheet
        assert _PHONE not in masked.read(part) and b"FILE_PII_" in masked.read(part)
        assert _PHONE in original.read(part)


def test_word_author_comment_and_tracked_change_stay_protected(
    office_detectors: tuple[Detector, Detector],
) -> None:
    ns = b"http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    source = _with_office_parts(
        _docx(
            '<w:p><w:ins w:id="0" w:author="editor@example.test">'
            "<w:r><w:t>revision</w:t></w:r></w:ins></w:p>"
        ),
        {
            "docProps/core.xml": (
                b'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
                b'metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                b"<dc:creator>owner@example.test</dc:creator></cp:coreProperties>"
            ),
            "word/comments.xml": (
                b'<w:comments xmlns:w="'
                + ns
                + b'"><w:comment w:id="0" w:author="reviewer@example.test">'
                b"<w:p><w:r><w:t>010-0000-9876</w:t></w:r></w:p></w:comment></w:comments>"
            ),
        },
    )
    detector, structure_detector = office_detectors
    vault = Vault()
    copy, report = mask(
        source, ".docx", detect=detector, vault=vault, detect_structure=structure_detector
    )
    restored, recovered = restore(copy, ".docx", vault=vault)
    assert report.changed == recovered.changed == 4 and not recovered.unresolved
    with ZipFile(io.BytesIO(copy)) as masked, ZipFile(io.BytesIO(restored)) as original:
        for name, private in (
            ("docProps/core.xml", b"owner@example.test"),
            ("word/document.xml", b"editor@example.test"),
            ("word/comments.xml", b"reviewer@example.test"),
            ("word/comments.xml", _PHONE),
        ):
            assert private not in masked.read(name)
            assert private in original.read(name)


def test_workbook_grouped_numeric_cell_still_blocks_a_structured_identifier(
    office_detectors: tuple[Detector, Detector],
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    name = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(data)) as source:
        sheet = source.read(name)
    data = _with_office_parts(data, {name: sheet.replace(b">12000<", b">9001011234567<")})
    detector, structure_detector = office_detectors
    vault = Vault()
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(data, ".xlsx", detect=detector, vault=vault, detect_structure=structure_detector)
    assert not vault.entries


def test_hwpx_blocks_private_values_from_uneditable_metadata(
    office_detectors: tuple[Detector, Detector],
) -> None:
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    part = "Contents/content.hpf"
    with ZipFile(io.BytesIO(data)) as source:
        package = source.read(part)
    data = _with_office_parts(
        data,
        {
            part: package.replace(
                b"</opf:metadata>",
                b'<opf:meta name="creator" content="owner@example.test"/></opf:metadata>',
            )
        },
    )
    detector, structure_detector = office_detectors
    vault = Vault()
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(data, ".hwpx", detect=detector, vault=vault, detect_structure=structure_detector)
    assert not vault.entries


def test_rules_include_veilkit_and_preserve_legacy_coverage() -> None:
    source = "연락처 (02)-0000-9876, in!fo@example.test, 010\n0000\n9876"
    matches = detect(source)
    assert [(match.kind, match.value) for match in matches] == [
        ("PHONE", "(02)-0000-9876"),
        ("EMAIL", "in!fo@example.test"),
        ("PHONE", "010\n0000\n9876"),
    ]
    assert all(source[match.start : match.end] == match.value for match in matches)


@pytest.mark.parametrize(
    ("before", "protected", "after"),
    [
        pytest.param("사업자번호 ", "123-45\u3164-67891", "\u200b1 공개", id="business-right-gap"),
        pytest.param(
            "사업자번호 8\u200b", "123-45\u3164-67891", "\u200b1 공개", id="business-two-gaps"
        ),
        pytest.param("공개: <", "ali\u3164ce@example.test", ">\u200b1 공개", id="email-delimited"),
        pytest.param("공개: ", "alice@exa\u3164mple.test", "\u200b1 공개", id="email-right-gap"),
    ],
)
def test_file_copy_masks_mixed_gaps_without_taking_public_neighbors(
    before: str, protected: str, after: str
) -> None:
    source = (before + protected + after).encode()

    def detector(text: str) -> list[tuple[int, int]]:
        with service.DocumentVault() as terms:
            return service._detected_spans(text, terms, use_ner=False)

    vault = Vault()
    copy, masked = mask(source, ".txt", detect=detector, vault=vault)
    assert masked.changed == 1
    assert re.fullmatch(
        re.escape(before) + r"\[FILE_PII_[0-9a-f]{32}\]" + re.escape(after), copy.decode()
    )
    verify(copy, ".txt", detect=detector, vault=vault)
    restored, recovered = restore(copy, ".txt", vault=vault)
    assert restored == source and recovered.changed == 1 and recovered.unresolved == 0


@pytest.mark.parametrize(
    ("opening", "email", "closing"),
    [
        ("**", "in!fo@example.test", "**"),
        ("`", "in!fo@example.test", "`"),
        ("|", "in!fo@example.test", "|"),
        ("{", "in!fo@example.test", "}"),
        ("**", "in*fo@example.test", "**"),
        ("``", "in`fo@example.test", "``"),
    ],
)
def test_veilkit_keeps_markdown_delimiters_outside_an_email_match(
    opening: str, email: str, closing: str
) -> None:
    source = f"{opening}{email}{closing}"

    def spans(text: str) -> list[tuple[int, int]]:
        return [(m.start, m.end) for m in detect(text)]

    vault = Vault()
    copy, report = mask(source.encode(), ".md", detect=spans, vault=vault)
    assert report.changed == 1
    assert re.fullmatch(
        re.escape(opening) + r"\[FILE_PII_[0-9a-f]{32}\]" + re.escape(closing), copy.decode()
    )
    assert restore(copy, ".md", vault=vault)[0].decode() == source


@pytest.mark.parametrize("control", ["tab", "br"])
def test_veilkit_rejects_a_replacement_that_crosses_a_word_text_boundary(control: str) -> None:
    source = _docx(
        "<w:p><w:r><w:t>(02)</w:t><w:noBreakHyphen/><w:t>0000</w:t>"
        f"<w:{control}/><w:t>9876</w:t></w:r></w:p>"
    )

    def spans(text: str) -> list[tuple[int, int]]:
        return [(m.start, m.end) for m in detect(text)]

    vault = Vault()
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(source, ".docx", detect=spans, vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    ("suffix", "data"),
    [
        (".txt", _OWNER_SOURCE),
        (".md", b"**Call** 010-0000-9876\r\n"),
        (".csv", b'\xef\xbb\xbflabel,phone\r\n"Team, A",010-0000-9876\r\n'),
        (".docx", _docx()),
        (".xlsx", (_FIXTURES / "master.xlsx").read_bytes()),
        (".hwpx", (_FIXTURES / "notice.hwpx").read_bytes()),
    ],
)
def test_same_format_pseudonyms_roundtrip(suffix: str, data: bytes) -> None:
    vault = Vault()
    copy, report = mask(data, suffix, detect=_find, vault=vault)
    verify(copy, suffix, detect=_find, vault=vault)
    restored, recovered = restore(copy, suffix, vault=vault)
    assert report.changed == recovered.changed and recovered.unresolved == 0
    if suffix in {".txt", ".md", ".csv"}:
        assert _PHONE not in copy
        assert data == restored
    elif suffix == ".docx":
        with ZipFile(io.BytesIO(copy)) as archive:
            xml = archive.read("word/document.xml")
        with ZipFile(io.BytesIO(restored)) as archive:
            original_values = archive.read("word/document.xml")
        assert b"FILE_PII_" in xml and b"010-" not in xml and b"0000-9876" not in xml
        assert b"010-0000-9876" in original_values
    elif suffix == ".xlsx":
        with ZipFile(io.BytesIO(copy)) as archive:
            xml = archive.read("xl/worksheets/sheet1.xml")
        assert b"B4*1.1" in xml and b'A1:C1"' in xml
    elif suffix == ".hwpx":
        with ZipFile(io.BytesIO(copy)) as archive:
            xml = archive.read("Contents/section0.xml")
        assert b"010-0000-0000" not in xml and b"FILE_PII_" in xml


def test_verifier_rejects_hidden_noncanonical_zip_payload() -> None:
    vault = Vault()
    copy, _ = mask(_docx(), ".docx", detect=_find, vault=vault)
    modified = io.BytesIO(copy)
    with ZipFile(modified, "a") as archive:
        archive.comment = _PHONE
    with pytest.raises(FileProtectionError, match="검사한 형식"):
        verify(modified.getvalue(), ".docx", detect=_find, vault=vault)


def test_unknown_embedded_part_is_rejected_and_vault_unchanged() -> None:
    unknown = io.BytesIO(_docx())
    with ZipFile(unknown, "a") as archive:
        archive.writestr("word/embeddings/object.bin", _PHONE)
    vault = Vault()
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(unknown.getvalue(), ".docx", detect=_find, vault=vault)
    assert not vault.entries


@pytest.fixture
async def protected_room(run_alembic, sqlite_db_path, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path / "files")
    monkeypatch.setattr(service, "_DETECTION_SLOT", asyncio.Semaphore(1))
    run_alembic("upgrade", "head")
    engine = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(sqlite_db_path)))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions.begin() as db:
        user = User(email="files@example.test", hashed_password="dummy")
        another = User(email="other@example.test", hashed_password="dummy")
        db.add_all([user, another])
        await db.flush()
        room = Conversation(id=uuid4(), user_id=user.id, title="source")
        second = Conversation(id=uuid4(), user_id=user.id, title="secondary")
        db.add_all([room, second])

    async def session():
        async with sessions.begin() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db_session, session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client, room, second, another, user
    finally:
        await engine.dispose()


def _body(operation: str, data: bytes) -> dict[str, str]:
    return {"operation": operation, "format": "txt", "data": base64.b64encode(data).decode()}


@pytest.mark.parametrize("operation", ["mask", "verify"])
def test_structure_only_office_still_requires_a_valid_ner_profile(
    operation: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    profile = tmp_path / "manifest.json"
    profile.write_bytes(b"damaged")
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", profile)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "0" * 64)
    monkeypatch.setattr(service, "ner_spans", lambda _: pytest.fail("No document content to scan."))
    source = _docx("<w:p/>")
    request = FileProtectionInput.model_validate({**_body(operation, source), "format": "docx"})
    with pytest.raises(ProtectionError, match="필수 NER 검사"):
        service._operate(request, source, Vault(), {})


@pytest.mark.anyio
async def test_pseudonym_http_masks_an_ner_only_value_in_office(
    protected_room, pinned_ner_manifest
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    value = "김민수".encode()
    text = "담당자 김민수에게 연락하세요."
    assert not detect(text)
    with service.DocumentVault() as vault:
        assert not service._detected_spans(text, vault, use_ner=False)
    source = _docx(
        '<w:p xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" w14:paraId="00100000">'
        f'<w:ins w:id="0" w:author="{value.decode()}">'
        f"<w:r><w:t>{text}</w:t></w:r></w:ins></w:p>"
    )

    masked = await client.post(path, json={**_body("mask", source), "format": "docx"})
    assert masked.status_code == 200, masked.text
    assert masked.json()["changed"] == 2
    copy = base64.b64decode(masked.json()["data"])
    with ZipFile(io.BytesIO(copy)) as archive:
        xml = archive.read("word/document.xml")
        assert value not in xml and b"FILE_PII_" in xml
    verified = await client.post(path, json={**_body("verify", copy), "format": "docx"})
    assert verified.status_code == 200, verified.text
    restored = await client.post(path, json={**_body("restore", copy), "format": "docx"})
    assert restored.status_code == 200, restored.text
    with ZipFile(io.BytesIO(base64.b64decode(restored.json()["data"]))) as archive:
        assert archive.read("word/document.xml").count(value) == 2


@pytest.mark.anyio
@pytest.mark.parametrize("ignored", ["", "\uffa0"], ids=["plain", "halfwidth-hangul-filler"])
async def test_pseudonym_http_export_restore_is_encrypted_and_room_scoped(
    protected_room, sqlite_db_path, monkeypatch, ignored: str
) -> None:
    client, room, second, another, room_owner = protected_room
    first_path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    second_path = f"/api/v1/conversations/{second.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    phone = _PHONE.replace(b"9876", f"98{ignored}76".encode())
    source = _OWNER_SOURCE.replace(_PHONE, phone)
    masked = await client.post(first_path, json=_body("mask", source))
    assert masked.status_code == 200, masked.text
    assert masked.headers["cache-control"] == "private, no-store"
    result = masked.json()
    copy = base64.b64decode(result["data"])
    assert b"FILE_PII_" in copy and phone not in copy
    assert result["filename"] == "가명-사본.txt" and result["changed"] == 1

    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        (ciphertext,) = connection.execute(
            "SELECT ciphertext FROM file_pseudonym_vaults"
        ).fetchone()
        assert ciphertext.startswith("enc:veilkit-v1:")
        token = re.search(rb"\[FILE_PII_[0-9a-f]{32}\]", copy)
        assert token is not None and token[0].decode() not in ciphertext
        assert phone.decode() not in ciphertext

    checked = await client.post(first_path, json=_body("verify", copy))
    assert checked.status_code == 200 and checked.json()["sha256"] == result["sha256"]
    output = await client.post(first_path, json=_body("restore", copy))
    assert output.status_code == 200 and base64.b64decode(output.json()["data"]) == source
    wrong_room = await client.post(second_path, json=_body("restore", copy))
    assert wrong_room.status_code == 200 and wrong_room.json()["unresolved"] == 1
    assert base64.b64decode(wrong_room.json()["data"]) == copy

    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: another)
    forbidden = await client.post(first_path, json=_body("restore", copy))
    assert forbidden.status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: room_owner)
    assert (await client.delete(f"/api/v1/conversations/{room.id}")).status_code == 204
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        assert connection.execute("SELECT ciphertext FROM file_pseudonym_vaults").fetchone() is None


@pytest.mark.anyio
async def test_legacy_file_keyset_is_read_and_upgraded_without_changing_tokens(
    protected_room, sqlite_db_path, monkeypatch
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    token = f"[FILE_PII_{uuid4().hex}]"
    legacy = encrypt_value(
        json.dumps({"room": str(room.id), "version": 1, "tokens": {token: _PHONE.decode()}}),
        settings.SECRET_KEY,
    )
    with closing(sqlite3.connect(sqlite_db_path)) as connection, connection:
        connection.execute(
            "INSERT INTO file_pseudonym_vaults VALUES (?, ?, ?)", (room.id.hex, 3, legacy)
        )

    original = await client.post(path, json=_body("restore", token.encode()))
    assert original.status_code == 200
    assert base64.b64decode(original.json()["data"]) == _PHONE
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        assert connection.execute(
            "SELECT revision, ciphertext FROM file_pseudonym_vaults"
        ).fetchone() == (3, legacy)

    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    same = await client.post(path, json=_body("mask", _PHONE))
    assert same.status_code == 200
    assert base64.b64decode(same.json()["data"]) == token.encode()
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        assert connection.execute(
            "SELECT revision, ciphertext FROM file_pseudonym_vaults"
        ).fetchone() == (3, legacy)

    source = _PHONE + b"\nsecondary: 010-0000-1234"
    changed = await client.post(path, json=_body("mask", source))
    assert changed.status_code == 200 and changed.json()["changed"] == 2
    copy = base64.b64decode(changed.json()["data"])
    assert copy.startswith(token.encode())
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        revision, ciphertext = connection.execute(
            "SELECT revision, ciphertext FROM file_pseudonym_vaults"
        ).fetchone()
    assert revision == 4 and ciphertext.startswith("enc:veilkit-v1:")
    reopened = await client.post(path, json=_body("restore", token.encode()))
    assert reopened.status_code == 200
    assert base64.b64decode(reopened.json()["data"]) == _PHONE
    restored = await client.post(path, json=_body("restore", copy))
    assert restored.status_code == 200 and base64.b64decode(restored.json()["data"]) == source


@pytest.mark.anyio
async def test_keysets_are_bound_to_room_and_revision(
    protected_room, sqlite_db_path, monkeypatch
) -> None:
    client, room, second, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    masked = await client.post(path, json=_body("mask", _PHONE))
    assert masked.status_code == 200
    copy = base64.b64decode(masked.json()["data"])

    with closing(sqlite3.connect(sqlite_db_path)) as connection, connection:
        connection.execute(
            "INSERT INTO file_pseudonym_vaults SELECT ?, revision, ciphertext FROM file_pseudonym_vaults",
            (second.id.hex,),
        )
        connection.execute(
            "UPDATE file_pseudonym_vaults SET revision = revision + 1 WHERE conversation_id = ?",
            (room.id.hex,),
        )

    for bad_path in (path, f"/api/v1/conversations/{second.id}/file-pseudonyms"):
        rejected = await client.post(bad_path, json=_body("restore", copy))
        assert rejected.status_code == 400
        assert _PHONE not in rejected.content and "data" not in rejected.json()


@pytest.mark.anyio
@pytest.mark.parametrize("same_room", [True, False])
async def test_concurrent_keyset_writes_are_scoped_and_retryable(
    protected_room, monkeypatch, same_room
) -> None:
    client, room, second, *_ = protected_room
    paths = [
        f"/api/v1/conversations/{target.id}/file-pseudonyms"
        for target in (room, room if same_room else second)
    ]
    values = [_PHONE, b"010-0000-1234"]
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    initial_value = b"010-0000-9870"
    if same_room:
        initial = await client.post(paths[0], json=_body("mask", initial_value))
        assert initial.status_code == 200
    read = service.repo.read
    barrier = asyncio.Barrier(2)

    async def read_together(db, target):
        result = await read(db, target)
        await asyncio.wait_for(barrier.wait(), timeout=5)
        return result

    with monkeypatch.context() as race:
        race.setattr(service.repo, "read", read_together)
        results = await asyncio.gather(
            *(
                client.post(path, json=_body("mask", value))
                for path, value in zip(paths, values, strict=True)
            )
        )
    assert sorted(result.status_code for result in results) == (
        [200, 409] if same_room else [200, 200]
    )
    for path, value, result in zip(paths, values, results, strict=True):
        if result.status_code == 409:
            assert "data" not in result.json()
            result = await client.post(path, json=_body("mask", value))
        assert result.status_code == 200
        copy = base64.b64decode(result.json()["data"])
        restored = await client.post(path, json=_body("restore", copy))
        assert restored.status_code == 200
        assert base64.b64decode(restored.json()["data"]) == value
    if same_room:
        initial_copy = base64.b64decode(initial.json()["data"])
        restored = await client.post(paths[0], json=_body("restore", initial_copy))
        assert restored.status_code == 200
        assert base64.b64decode(restored.json()["data"]) == initial_value


@pytest.mark.anyio
async def test_busy_sqlite_writer_returns_retry_without_a_copy(
    protected_room, sqlite_db_path, monkeypatch
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    store = service.repo.store

    async def store_with_short_timeout(db, **kwargs):
        await (await db.connection()).exec_driver_sql("PRAGMA busy_timeout = 20")
        return await store(db, **kwargs)

    monkeypatch.setattr(service.repo, "store", store_with_short_timeout)
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        rejected = await client.post(path, json=_body("mask", _PHONE))
        assert rejected.status_code == 409 and "data" not in rejected.json()
        assert rejected.json()["error"]["message"] == (
            "복원 정보를 지금 저장할 수 없습니다. 잠시 후 다시 시도하세요."
        )
        assert connection.execute("SELECT count(*) FROM file_pseudonym_vaults").fetchone() == (0,)
    retry = await client.post(path, json=_body("mask", _PHONE))
    assert retry.status_code == 200


@pytest.mark.anyio
async def test_pseudonym_http_needs_pinned_detector_for_export(protected_room, monkeypatch) -> None:
    client, room, *_ = protected_room
    monkeypatch.setattr(service, "active_profile", lambda: (None, ""))
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    response = await client.post(path, json=_body("mask", _OWNER_SOURCE))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "FILE_NER_REQUIRED"
    assert _PHONE not in response.content


@pytest.mark.anyio
async def test_veilkit_word_hyphens_are_masked_verified_and_restored(
    protected_room, monkeypatch
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    source = _docx(
        "<w:p><w:r><w:t>(02)</w:t><w:noBreakHyphen/><w:t>0000</w:t>"
        "<w:noBreakHyphen/><w:t>9876</w:t></w:r></w:p>"
        "<w:p><w:r><w:softHyphen/><w:t>in!fo@exa</w:t><w:softHyphen/>"
        "<w:t>mple.test</w:t><w:softHyphen/></w:r></w:p>"
    )

    def document_request(operation: str, data: bytes) -> dict[str, str]:
        return {**_body(operation, data), "format": "docx"}

    masked = await client.post(path, json=document_request("mask", source))
    assert masked.status_code == 200, masked.text
    assert masked.json()["changed"] == 2
    copy = base64.b64decode(masked.json()["data"])
    with ZipFile(io.BytesIO(copy)) as archive:
        xml = archive.read("word/document.xml")
    for fragment in (b"(02)", b">0000<", b">9876<", b"in!fo", b"mple.test", b"noBreakHyphen"):
        assert fragment not in xml
    assert xml.count(b"<w:softHyphen/>") == 2

    checked = await client.post(path, json=document_request("verify", copy))
    assert checked.status_code == 200, checked.text
    restored = await client.post(path, json=document_request("restore", copy))
    assert restored.status_code == 200, restored.text
    assert restored.json()["changed"] == 2
    with ZipFile(io.BytesIO(base64.b64decode(restored.json()["data"]))) as archive:
        xml = archive.read("word/document.xml")
    assert b"(02)-0000-9876" in xml and b"in!fo@example.test" in xml
    assert xml.count(b"<w:softHyphen/>") == 2


@pytest.mark.parametrize("place", ["package part", "element", "attribute"])
def test_document_rejects_protected_values_in_immutable_structure(place: str) -> None:
    marker = "PrivateIdentifier42"
    data = io.BytesIO()
    with ZipFile(io.BytesIO(_docx())) as original, ZipFile(data, "w") as modified:
        for name in original.namelist():
            raw = original.read(name)
            if name == "word/document.xml":
                if place == "element":
                    raw = raw.replace(b"</w:body>", f"<w:{marker}/></w:body>".encode())
                elif place == "attribute":
                    raw = raw.replace(b"<w:body>", f'<w:body w:{marker}="">'.encode())
            modified.writestr(name, raw)
        if place == "package part":
            modified.writestr(f"word/_rels/{marker}.xml.rels", b"<Relationships/>")

    def detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(marker, text)]

    with pytest.raises(FileProtectionError):
        mask(data.getvalue(), ".docx", detect=detector, vault=Vault())
