"""Same-format file bytes through the room's protected HTTP workflow."""

import asyncio
import base64
import hashlib
import io
import json
import os
import random
import re
import sqlite3
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF32_LE
from collections.abc import Callable
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import httpx
import lxml.etree as etree
import pytest
from PIL import Image, ImageDraw, PngImagePlugin
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.core.crypto import encrypt_value
from app.core.exceptions import BadRequestError
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.file_pseudonyms import FileProtectionInput
from app.services.file_upload import FileUploadService
from app.services.pii import file_pseudonyms as service
from app.services.pii.file_keysets import load_vault, seal_vault
from app.services.protected_runtime import ProtectionError
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.ner_bundle import MANIFEST_SHA256
from pipeline.file_pseudonyms import (
    TOKEN,
    XLSX_PATH_REFERENCE,
    Detector,
    FileProtectionError,
    Vault,
    mask,
    restore,
    validate,
    verify,
)
from pipeline.file_pseudonyms import (
    formats as file_formats,
)
from pipeline.file_pseudonyms import known_values as _known_values
from pipeline.file_pseudonyms.editor_terms import EditorTerms
from pipeline.file_pseudonyms.known_values import RESIDUE_ERROR, SCOPE_ERROR, matcher_factory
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
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_OFFICE_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CORE_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_CORE = "docProps/core.xml"
_CORE_CREATOR = f"{{{_DC_NS}}}creator"
_CORE_MODIFIER = f"{{{_CORE_NS}}}lastModifiedBy"
_WORD_PEOPLE_NS = "http://schemas.microsoft.com/office/word/2012/wordml"
_WORD_PEOPLE_REL = "http://schemas.microsoft.com/office/2011/relationships/people"
_WORD_PEOPLE_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml"
_WORD_AUTHOR = "zorvani-fiction@example.test"
_WORD_ACCOUNT = "presence-fiction@example.test"
_WORD_PUBLISHED = "Public review note"
_HWPX_AUTHOR = "first-fiction@example.test"
_HWPX_SAVER = "last-fiction@example.test"
_PREVIEW_NAME = "가상\u3164성명"
_PREVIEW_ADDRESS = "서울특별시 중구 세종대로 9999"
_PREVIEW_PUBLIC = "공개 공지"
_PREVIEW = "Preview/PrvText.txt"
_PREVIEW_IMAGE = "Preview/PrvImage.png"
_HWPX_PACKAGE = "Contents/content.hpf"
_OPF_NS = "http://www.idpf.org/2007/opf/"
_ODF_MANIFEST_NS = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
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


_REAL_LOAD = _known_values._load


@pytest.fixture
def office_copy_verifier(monkeypatch):
    """Exercise ADR 0008 Office copy issuance through the installed pinned VeilKit matcher."""
    from veilkit import KnownValueMatcher

    def load_with_installed(manifest: str):
        if manifest:
            return _REAL_LOAD(manifest)
        return KnownValueMatcher

    monkeypatch.setattr(_known_values, "_load", load_with_installed)


@pytest.fixture
def pinned_ner_manifest(monkeypatch, office_copy_verifier):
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
    if request.param == "off":
        return (lambda _: []), (lambda _: [])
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
    filename: str,
    office_detectors: tuple[Detector, Detector],
    workbook_with_empty_core_authors: bytes,
) -> None:
    detector, structure_detector = office_detectors
    suffix = Path(filename).suffix
    data = (
        workbook_with_empty_core_authors
        if suffix == ".xlsx"
        else (_hwpx_sample() if suffix == ".hwpx" else _docx())
    )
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


def _core_properties(**values: str) -> bytes:
    root = etree.Element(f"{{{_CORE_NS}}}coreProperties", nsmap={"cp": _CORE_NS, "dc": _DC_NS})
    fields = {"creator": _CORE_CREATOR, "modifier": _CORE_MODIFIER}
    for field, value in values.items():
        etree.SubElement(root, fields[field]).text = value
    return etree.tostring(root, encoding="UTF-8")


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


def _xlsx_with_residual_account(data: bytes) -> bytes:
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        target.comment = source.comment
        for name in source.namelist():
            contents = source.read(name)
            if name == _SHEET:
                assert b">public-control<" in contents
                contents = contents.replace(b">public-control<", b">preQzSyntheticAcct88<")
            target.writestr(ZipInfo(name), contents, ZIP_DEFLATED)
    return output.getvalue()


def test_standalone_xlsx_verify_checks_a_retained_path_with_no_masked_cells() -> None:
    source = _native_path_workbook(_MAC_SAVE_PATH, repeats=("public-control",))
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 0 and report.removed_parts == (_ABS_PATH,)
    assert not vault.entries
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    with pytest.raises(FileProtectionError, match=r"가려지지 않은 값.*absPath"):
        verify(_xlsx_with_residual_account(copy), ".xlsx", detect=lambda _: [], vault=vault)
    with pytest.raises(FileProtectionError, match="absPath"):
        verify(copy, ".xlsx", detect=lambda _: [], vault=Vault())
    restored, _ = restore(copy, ".xlsx", vault=vault)
    with ZipFile(io.BytesIO(copy)) as protected, ZipFile(io.BytesIO(restored)) as returned:
        assert _EDITOR_ACCOUNT.encode() not in protected.comment
        assert not returned.comment and b"absPath" not in returned.read(_WORKBOOK)

    unrelated, _ = mask(
        _editor_workbook(repeats=("preQzSyntheticAcct88",)),
        ".xlsx",
        detect=lambda _: [],
        vault=vault,
    )
    verify(unrelated, ".xlsx", detect=lambda _: [], vault=vault)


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
        ('<c r="C4" i="1" a="1" l="1"/><c r="C4" i="1"/>', "C4:D4"),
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
    document_id = "13_ncr:1_{00000000-0000-0000-0000-000000000000}"
    source = _native_path_workbook(path, repeats=("1 12 123", full_path))
    source = _edit_xlsx_part(source, _WORKBOOK, b"<x:calcPr ", b'<x:calcPr calcId="123" ')
    source = _edit_xlsx_part(
        source,
        _WORKBOOK,
        b"</x:workbook>",
        (
            f'<xr:revisionPtr xmlns:xr="{_XR}" documentId="{document_id}"'
            ' revIDLastSave="123"/></x:workbook>'
        ).encode(),
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1
    public, masked, _ = _editor_test_cells(copy)
    assert public == "1 12 123" and TOKEN.sub("<path>", masked) == "before<path>after"
    assert set(report.removed_parts) == {_ABS_PATH, "xl/workbook.xml#revisionPtr"}
    with ZipFile(io.BytesIO(copy)) as archive:
        workbook = archive.read(_WORKBOOK)
        assert document_id.encode() not in workbook
        assert etree.fromstring(workbook).find(_X + "calcPr").get("calcId") == "123"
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


def test_excel_resave_rejects_printer_when_removal_is_disabled() -> None:
    with pytest.raises(FileProtectionError) as error:
        mask(
            _editor_workbook(printer="default"),
            ".xlsx",
            detect=_find,
            vault=Vault(),
            remove_xlsx_printer_settings=False,
        )
    assert str(error.value) == f"지원하지 않거나 검사할 수 없는 파일 구성이 있습니다. [{_PRINTER}]"


@pytest.mark.parametrize("declaration, retained_link", [("default", True), ("override", False)])
def test_excel_resave_strips_all_printer_references_by_default(
    declaration: str, retained_link: bool
) -> None:
    source = _editor_workbook(
        printer=declaration, hyperlink="sheet1.xml" if retained_link else None
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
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


@pytest.mark.parametrize(
    "part, old, new",
    [
        pytest.param(
            _SHEET,
            b"</x:worksheet>",
            b'<x:pageSetup paperSize="9"/></x:worksheet>',
            id="duplicate-page-setup",
        ),
        pytest.param(
            _SHEET_RELS,
            b'Target="../printerSettings/',
            b'Target="printerSettings/',
            id="unsupported-printer-target",
        ),
    ],
)
def test_xlsx_rejects_ambiguous_printer_bindings(part: str, old: bytes, new: bytes) -> None:
    source = _editor_workbook(printer="default")
    data = _edit_xlsx_part(source, part, old, new)
    with pytest.raises(FileProtectionError, match=r"\[xl/worksheets/_rels/sheet1\.xml\.rels\]"):
        mask(data, ".xlsx", detect=_find, vault=Vault())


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
    masked_printer = await client.post(
        route, json={**_body("mask", _editor_workbook(printer="default")), "format": "xlsx"}
    )
    assert masked_printer.status_code == 200, masked_printer.text
    assert masked_printer.json()["removed_parts"] == [_PRINTER]
    with ZipFile(io.BytesIO(base64.b64decode(masked_printer.json()["data"]))) as archive:
        assert _PRINTER not in archive.namelist()
        assert _SHEET_RELS not in archive.namelist()
        assert _PRINT_MIME.encode() not in archive.read(_TYPES)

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
def workbook_with_header(workbook_with_empty_core_authors: bytes) -> Callable[[str, str], bytes]:
    base, _ = restore(workbook_with_empty_core_authors, ".xlsx", vault=Vault())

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


@pytest.mark.parametrize("custom", [False, True])
@pytest.mark.parametrize(
    "position", ["oddHeader", "evenHeader", "firstHeader", "oddFooter", "evenFooter", "firstFooter"]
)
@pytest.mark.parametrize("value", ["&C&P-900101-1234567", "&C&010-1234-5678"])
def test_excel_header_rejects_leak_matrix(
    workbook_with_header: Callable[[str, str], bytes],
    pinned_ner_manifest: None,
    custom: bool,
    position: str,
    value: str,
) -> None:
    path = f"customSheetViews/customSheetView/headerFooter/{position}" if custom else position
    source = workbook_with_header(path, value)
    vault = Vault()
    for operation in ("mask", "verify"):
        request = FileProtectionInput(operation=operation, format="xlsx", data="")
        with pytest.raises(FileProtectionError):
            service._operate(request, source, vault, {})
        assert not vault.entries and not vault.excel_paths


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


@pytest.mark.parametrize("field", ["creator", "modifier"])
@pytest.mark.parametrize(
    ("tag", "header", "pieces"),
    [
        ("oddHeader", "&C가상희령이", ["가상희령"]),
        ("oddHeader", "&C가상&B희령이", ["가상", "희령"]),
        (_CUSTOM_VIEW_HEADER + "evenFooter", "&C가상&B희령이", ["가상", "희령"]),
    ],
)
def test_core_author_masks_xlsx_header_without_detector(
    field: str,
    tag: str,
    header: str,
    pieces: list[str],
    workbook_with_header: Callable[[str, str], bytes],
) -> None:
    source = _with_office_parts(
        workbook_with_header(tag, header), {_CORE: _core_properties(**{field: "가상희령"})}
    )
    canonical, _ = restore(source, ".xlsx", vault=Vault())
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 1 + len(pieces)
    assert report.removed_parts == ()
    assert set(vault.entries.values()) == {"가상희령", *pieces}
    assert TOKEN.sub("[T]", _header_text(copy, tag.rsplit("/", 1)[-1])) == (
        "&C[T]이" if len(pieces) == 1 else "&C[T]&B[T]이"
    )
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, ("가상희령",))
        assert b"[FILE_PII_" in archive.read(_CORE)
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.changed == report.changed and recovered.unresolved == 0
    assert restored == canonical


def test_excel_resave_masks_path_account_and_core_author_in_cells_and_header() -> None:
    author = "가상희령"
    account_prefix, account_suffix = _EDITOR_ACCOUNT[:11], _EDITOR_ACCOUNT[11:]
    cell = f"{_EDITOR_ACCOUNT} {author}이"
    header = f"&C{account_prefix}&B{account_suffix} 가상&I희령이"
    source = _native_path_workbook(_MAC_SAVE_PATH, repeats=(cell,))
    with ZipFile(io.BytesIO(source)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
    etree.SubElement(etree.SubElement(sheet, _X + "headerFooter"), _X + "oddHeader").text = header
    source = _with_office_parts(
        source, {_SHEET: etree.tostring(sheet), _CORE: _core_properties(creator=author)}
    )

    def no_detection(_: str) -> list[tuple[int, int]]:
        return []

    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=no_detection, vault=vault)
    assert report.removed_parts == (_ABS_PATH,)
    assert report.changed == 7
    assert set(vault.entries.values()) == {
        _EDITOR_ACCOUNT,
        account_prefix,
        account_suffix,
        author,
        "가상",
        "희령",
    }
    assert TOKEN.sub("[T]", _header_text(copy, "oddHeader")) == "&C[T]&B[T] [T]&I[T]이"
    (reference,) = vault.excel_paths
    assert XLSX_PATH_REFERENCE.fullmatch(reference)
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(
            archive, (_EDITOR_ACCOUNT, author, _MAC_SAVE_PATH), comment=reference.encode("ascii")
        )
        sheet = etree.fromstring(archive.read(_SHEET))
        assert TOKEN.sub("[T]", sheet.findtext(f'.//{_X}c[@r="D4"]/{_X}v')) == "[T] [T]이"
    verify(copy, ".xlsx", detect=no_detection, vault=vault)

    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.changed == report.changed and recovered.unresolved == 0
    assert _header_text(restored, "oddHeader") == header
    with ZipFile(io.BytesIO(restored)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        assert sheet.findtext(f'.//{_X}c[@r="D4"]/{_X}v') == cell
        assert b"absPath" not in archive.read(_WORKBOOK)


def test_core_authors_mask_inline_cells_and_shared_strings_without_detector() -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as original:
        sheet = etree.fromstring(original.read(_SHEET))
        types = etree.fromstring(original.read("[Content_Types].xml"))
        rels = etree.fromstring(original.read("xl/_rels/workbook.xml.rels"))
    row = etree.SubElement(sheet.find(_X + "sheetData"), _X + "row", r="100")
    inline = etree.SubElement(row, _X + "c", r="A100", t="inlineStr")
    etree.SubElement(etree.SubElement(inline, _X + "is"), _X + "t").text = "가상희령이 참여"
    shared = etree.SubElement(row, _X + "c", r="B100", t="s")
    etree.SubElement(shared, _X + "v").text = "0"
    sst = etree.Element(_X + "sst")
    etree.SubElement(etree.SubElement(sst, _X + "si"), _X + "t").text = "가상지령이 검토"
    etree.SubElement(
        types,
        f"{{{etree.QName(types).namespace}}}Override",
        PartName="/xl/sharedStrings.xml",
        ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml",
    )
    etree.SubElement(
        rels,
        f"{{{_PACKAGE_RELS}}}Relationship",
        Id="rId500",
        Type=f"{_OFFICE_RELS}/sharedStrings",
        Target="sharedStrings.xml",
    )
    parts = {
        _SHEET: sheet,
        "xl/sharedStrings.xml": sst,
        "[Content_Types].xml": types,
        "xl/_rels/workbook.xml.rels": rels,
    }
    data = _with_office_parts(
        source,
        {
            _CORE: _core_properties(creator="가상희령", modifier="가상지령"),
            **{path: etree.tostring(node, encoding="UTF-8") for path, node in parts.items()},
        },
    )
    vault = Vault()
    copy, report = mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 4 and report.removed_parts == ()
    assert set(vault.entries.values()) == {"가상희령", "가상지령"}
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, ("가상희령", "가상지령"))
        assert b"[FILE_PII_" in archive.read(_SHEET)
        assert b"[FILE_PII_" in archive.read("xl/sharedStrings.xml")
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.changed == 4 and recovered.unresolved == 0
    assert restored == restore(data, ".xlsx", vault=Vault())[0]


def test_core_authors_mask_docx_body_header_and_comment_without_detector() -> None:
    body = "<w:p><w:r><w:t>가상</w:t></w:r><w:r><w:t>희령이 참여</w:t></w:r></w:p>"
    data = _with_office_parts(
        _docx(body),
        {
            _CORE: _core_properties(creator="가상희령", modifier="가상지령"),
            "word/header1.xml": (
                f'<w:hdr xmlns:w="{_WORD[1:-1]}"><w:p><w:r><w:t>가상지령이 작성</w:t></w:r></w:p></w:hdr>'
            ).encode(),
            "word/comments.xml": (
                f'<w:comments xmlns:w="{_WORD[1:-1]}"><w:comment w:id="0" w:author="가상희령">'
                "<w:p><w:r><w:t>가상지령이 검토</w:t></w:r></w:p></w:comment></w:comments>"
            ).encode(),
        },
    )
    vault = Vault()
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert report.changed == 6 and report.removed_parts == ()
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, ("가상희령", "가상지령"))
        for path in (_CORE, "word/document.xml", "word/header1.xml", "word/comments.xml"):
            assert b"[FILE_PII_" in archive.read(path)
    verify(copy, ".docx", detect=lambda _: [], vault=vault)
    restored, recovered = restore(copy, ".docx", vault=vault)
    assert recovered.changed == 6 and recovered.unresolved == 0
    canonical, _ = restore(data, ".docx", vault=Vault())
    with ZipFile(io.BytesIO(canonical)) as before, ZipFile(io.BytesIO(restored)) as after:
        assert before.namelist() == after.namelist()
        path = "word/document.xml"
        for document in (before, after):
            body_node = etree.fromstring(document.read(path))
            assert (
                "".join(node.text or "" for node in body_node.iter(_WORD + "t"))
                == "가상희령이 참여"
            )
        assert all(
            before.read(part) == after.read(part) for part in before.namelist() if part != path
        )


@pytest.mark.parametrize(
    ("author", "header"), [("Calibri", '&C&"Calibri,Regular"'), ("128", "&C&128")]
)
def test_core_author_rejects_xlsx_immutable_header_values(
    author: str, header: str, workbook_with_header: Callable[[str, str], bytes]
) -> None:
    data = _with_office_parts(
        workbook_with_header("oddHeader", header), {_CORE: _core_properties(creator=author)}
    )
    vault = Vault()
    with pytest.raises(FileProtectionError, match="코드에 안전하게"):
        mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert not vault.entries


def test_core_author_rejects_header_residue_without_detector(
    workbook_with_header: Callable[[str, str], bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _with_office_parts(
        workbook_with_header("oddHeader", "&C희령이랑 참석"),
        {_CORE: _core_properties(creator="가상희령")},
    )
    vault = Vault()
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert not vault.entries
    monkeypatch.setattr(EditorTerms, "spans", lambda *_: [])
    data = _with_office_parts(
        workbook_with_header("oddHeader", "&C가상희령이 참석"),
        {_CORE: _core_properties(creator="가상희령")},
    )
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert not vault.entries


def test_verify_uses_core_author_tokens_to_reject_reintroduced_value() -> None:
    source = _with_office_parts(_docx("<w:p/>"), {_CORE: _core_properties(creator="가상희령")})
    vault = Vault()
    copy, _ = mask(source, ".docx", detect=lambda _: [], vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        core = archive.read(_CORE)
    tampered = _with_office_parts(
        _docx("<w:p><w:r><w:t>가상희령이 참여</w:t></w:r></w:p>"), {_CORE: core}
    )
    canonical, _ = restore(tampered, ".docx", vault=Vault())
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(canonical, ".docx", detect=lambda _: [], vault=vault)


def test_word_removes_company_and_manager_and_masks_repetitions() -> None:
    app_props = b"""<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">
        <Manager>Public Manager</Manager><Company>Example Company</Company></Properties>"""
    source = _with_office_parts(
        _docx("<w:p><w:r><w:t>Example Company / Public Manager</w:t></w:r></w:p>"),
        {_CORE: _core_properties(creator="", modifier="  "), "docProps/app.xml": app_props},
    )
    vault = Vault()
    copy, report = mask(source, ".docx", detect=lambda _: [], vault=vault)
    assert set(report.removed_parts) == {"docProps/app.xml#Manager", "docProps/app.xml#Company"}
    assert set(vault.entries.values()) == {"Example Company", "Public Manager"}
    with ZipFile(io.BytesIO(copy)) as z:
        for name in ("word/document.xml", "docProps/app.xml"):
            assert b"Example Company" not in z.read(name)
            assert b"Public Manager" not in z.read(name)


@pytest.mark.parametrize("field", ["creator", "modifier"])
def test_core_author_rejects_unusable_nonempty_value(field: str) -> None:
    data = _with_office_parts(_docx("<w:p/>"), {_CORE: _core_properties(**{field: "김"})})
    vault = Vault()
    with pytest.raises(FileProtectionError, match="편집기 메타데이터"):
        mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert not vault.entries


def test_core_author_rejects_nested_value() -> None:
    properties = etree.fromstring(_core_properties(creator="가상"))
    author = properties.find(_CORE_CREATOR)
    etree.SubElement(author, f"{{{_DC_NS}}}description").text = "희령"
    data = _with_office_parts(_docx("<w:p/>"), {_CORE: etree.tostring(properties)})
    vault = Vault()
    with pytest.raises(FileProtectionError):
        mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert not vault.entries


def _extended_properties(application: str, app_version: str = "16.0") -> bytes:
    ns = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
    root = etree.Element(ns + "Properties", nsmap={None: ns[1:-1]})
    etree.SubElement(root, ns + "Application").text = application
    etree.SubElement(root, ns + "AppVersion").text = app_version
    return etree.tostring(root, encoding="UTF-8")


def test_core_author_matching_officecli_application_can_roundtrip() -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    vault = Vault()
    copy, report = mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 0 and not vault.entries
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    with ZipFile(io.BytesIO(data)) as original, ZipFile(io.BytesIO(copy)) as masked:
        assert etree.tostring(
            etree.fromstring(original.read("docProps/app.xml"))
        ) == etree.tostring(etree.fromstring(masked.read("docProps/app.xml")))
        assert b">OfficeCLI<" in masked.read(_CORE)


@pytest.mark.parametrize(
    ("author", "application"),
    [
        ("Microsoft Excel", "Microsoft Excel"),
        ("Apache POI", "Apache POI"),
        ("OfficeCLI", "OfficeCLI/1.0.163"),
        ("Microsoft Office User", "Microsoft Macintosh Excel"),
        ("\uff2ffficeCLI", "officecli/4.2"),
    ],
)
def test_core_author_generator_values_keep_xlsx_structure_and_text(
    author: str, application: str, workbook_with_empty_core_authors: bytes
) -> None:
    data = _with_office_parts(
        workbook_with_empty_core_authors,
        {
            _CORE: _core_properties(creator=author, modifier=author),
            "docProps/app.xml": _extended_properties(application),
        },
    )
    vault = Vault()
    copy, report = mask(data, ".xlsx", detect=lambda _: [], vault=vault)
    assert report.changed == 0 and not vault.entries
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)


def _with_author_cell(workbook: bytes, text: str) -> bytes:
    with ZipFile(io.BytesIO(workbook)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
    row = etree.SubElement(sheet.find(_X + "sheetData"), _X + "row", r="9")
    cell = etree.SubElement(row, _X + "c", r="A9", t="inlineStr")
    etree.SubElement(etree.SubElement(cell, _X + "is"), _X + "t").text = text
    return _with_office_parts(workbook, {_SHEET: etree.tostring(sheet, encoding="UTF-8")})


@pytest.mark.parametrize("office_detectors", ["off", "korean-ner"], indirect=True)
@pytest.mark.parametrize("location", ["cell", "header", "people"])
@pytest.mark.parametrize(
    ("author", "application", "repeated"),
    [
        ("가상희령", "가상희령", "가상희령이"),
        ("가상희령", "가상희령/1.0", "가상희령이"),
        ("qzravel", "qzravel", "qzravels"),
        ("qzravel", "qzravel/1.0", "qzravels"),
    ],
)
def test_unknown_application_cannot_disable_author_masking(
    author: str,
    application: str,
    repeated: str,
    location: str,
    workbook_with_empty_core_authors: bytes,
    workbook_with_header: Callable[[str, str], bytes],
    office_detectors: tuple[Detector, Detector],
) -> None:
    changes = {"docProps/app.xml": _extended_properties(application)}
    sentence = f"{repeated} 작성"
    if location == "people":
        source = _word_people_sample()
        with ZipFile(io.BytesIO(source)) as archive:
            changes["word/people.xml"] = (
                archive.read("word/people.xml")
                .replace(_WORD_AUTHOR.encode(), author.encode())
                .replace(_WORD_ACCOUNT.encode(), b"")
            )
            changes["word/document.xml"] = (
                archive.read("word/document.xml")
                .replace(_WORD_AUTHOR.encode(), b"")
                .replace(_WORD_PUBLISHED.encode(), sentence.encode())
            )
            changes["word/comments.xml"] = archive.read("word/comments.xml").replace(
                _WORD_AUTHOR.encode(), b""
            )
        suffix, part = ".docx", "word/document.xml"
    else:
        source = (
            workbook_with_header("oddHeader", f"&C{repeated}")
            if location == "header"
            else _with_author_cell(workbook_with_empty_core_authors, sentence)
        )
        changes[_CORE] = _core_properties(creator=author)
        suffix, part = ".xlsx", _SHEET

    detector, structure = office_detectors
    vault = Vault()
    try:
        copy, report = mask(
            _with_office_parts(source, changes),
            suffix,
            detect=detector,
            detect_structure=structure,
            vault=vault,
        )
    except FileProtectionError as error:
        assert re.search(r"가릴 값|가려지지 않은 값", str(error))
        assert not vault.entries
        return

    assert report.changed > 0
    if location == "people":
        assert report.removed_parts == ("word/people.xml",)
    with ZipFile(io.BytesIO(copy)) as archive:
        xml = etree.fromstring(archive.read(part))
        if location == "people":
            visible = "".join(xml.itertext())
        elif location == "header":
            visible = xml.findtext(f".//{_X}oddHeader")
        else:
            visible = xml.findtext(f".//{_X}c[@r='A9']/{_X}is/{_X}t")
        assert TOKEN.search(visible)
        assert author.casefold() not in visible.casefold()
    verify(copy, suffix, detect=detector, detect_structure=structure, vault=vault)


def test_unknown_application_cannot_disable_restored_author_check(
    workbook_with_empty_core_authors: bytes,
) -> None:
    author = "가상희령"
    source = _with_office_parts(
        workbook_with_empty_core_authors, {_CORE: _core_properties(creator=author)}
    )
    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    replaced = _with_office_parts(
        _with_author_cell(copy, f"{author}이 작성"),
        {"docProps/app.xml": _extended_properties(f"{author}/1.0")},
    )
    canonical, _ = restore(replaced, ".xlsx", vault=Vault())
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(canonical, ".xlsx", detect=lambda _: [], vault=vault)


def test_core_author_mac_excel_application_passes_product_detector(
    workbook_with_empty_core_authors: bytes, office_detectors: tuple[Detector, Detector]
) -> None:
    data = _with_office_parts(
        workbook_with_empty_core_authors,
        {
            _CORE: _core_properties(creator="Microsoft Office User"),
            "docProps/app.xml": _extended_properties("Microsoft Macintosh Excel"),
        },
    )
    detector, structure = office_detectors
    vault = Vault()
    copy, _ = mask(data, ".xlsx", detect=detector, detect_structure=structure, vault=vault)
    verify(copy, ".xlsx", detect=detector, detect_structure=structure, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b">Microsoft Macintosh Excel<" in archive.read("docProps/app.xml")


@pytest.mark.parametrize(
    ("application", "as_structure"),
    [("Microsoft Macintosh Excel/16.52", True), ("Microsoft Macintosh Excel/Private Name", False)],
)
def test_core_author_application_keeps_site_specific_detector(
    application: str, as_structure: bool
) -> None:
    data = _with_office_parts(
        _docx("<w:p/>"),
        {
            _CORE: _core_properties(creator="Microsoft Office User"),
            "docProps/app.xml": _extended_properties(application),
        },
    )

    def reject_application(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == application else []

    full_detector = (lambda _: []) if as_structure else reject_application
    structural_detector = reject_application if as_structure else (lambda _: [])
    vault = Vault()
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(
            data,
            ".docx",
            detect=full_detector,
            detect_structure=structural_detector,
            vault=vault,
        )
    assert not vault.entries


@pytest.mark.parametrize(
    "name",
    [
        "Microsoft Office User",
        "Microsoft Excel",
        "Microsoft Word",
        "Microsoft PowerPoint",
        "Microsoft Office",
        "OfficeCLI",
        "Apache POI",
        "openpyxl",
        "XlsxWriter",
        "LibreOffice",
        "Hancom Office",
        "한컴오피스",
        "Administrator",
        "admin",
        "user",
        "owner",
        "사용자",
        "작성자",
    ],
)
def test_core_author_known_defaults_still_use_regular_detection(name: str) -> None:
    body = f"<w:p><w:r><w:t>공개 {name} 안내</w:t></w:r></w:p>"
    data = _with_office_parts(_docx(body), {_CORE: _core_properties(creator=name)})
    vault = Vault()

    def core_detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == name else []

    copy, report = mask(data, ".docx", detect=core_detector, vault=vault)
    assert report.changed == 1 and list(vault.entries.values()) == [name]
    with ZipFile(io.BytesIO(copy)) as archive:
        assert f"공개 {name} 안내".encode() in archive.read("word/document.xml")
        assert name.encode() not in archive.read(_CORE)
    verify(copy, ".docx", detect=core_detector, vault=vault)


@pytest.mark.parametrize(
    "author", ["Word User", "Microsoft Office User", "kim@company.com", "word-author@example.test"]
)
def test_core_author_and_email_do_not_conflict_with_word_paths_and_settings(author: str) -> None:
    settings = (
        f'<w:settings xmlns:w="{_WORD[1:-1]}"><w:compat><w:compatSetting '
        'w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
        "</w:compat></w:settings>"
    ).encode()
    data = _with_office_parts(
        _docx("<w:p/>"),
        {_CORE: _core_properties(creator=author), "word/settings.xml": settings},
    )
    vault = Vault()
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert report.changed == (0 if author == "Microsoft Office User" else 1)
    verify(copy, ".docx", detect=lambda _: [], vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"schemas.microsoft.com/office/word" in archive.read("word/settings.xml")
        assert b"/word/document.xml" in archive.read("[Content_Types].xml")


@pytest.mark.parametrize(
    ("part", "whole", "partial"),
    [
        ("part-name", "/word/document.xml", "word"),
        ("content-type", "application/xml", "application"),
        ("target", "word/document.xml", "word"),
        ("relationship-type", "officeDocument", "office"),
        ("compat-uri", "http://schemas.microsoft.com/office/word", "office"),
        ("theme-name", "Fictional Theme", "Fictional"),
        ("application", "Fictional Studio/1.0", "Fictional"),
        ("app-version", "16.0", "16"),
        ("namespace", "urn:fictional:metadata", "fictional"),
    ],
)
@pytest.mark.parametrize("exact", [False, True], ids=["partial", "whole"])
def test_core_author_structure_uses_whole_value_only(
    part: str, whole: str, partial: str, exact: bool
) -> None:
    author = whole if exact else partial
    changes = {_CORE: _core_properties(creator=author.upper())}
    if part in {"compat-uri", "namespace"}:
        changes["word/settings.xml"] = (
            f'<w:settings xmlns:w="{_WORD[1:-1]}" xmlns:extra="urn:fictional:metadata">'
            '<w:compat><w:compatSetting w:name="compatibilityMode" '
            'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
            "</w:compat></w:settings>"
        ).encode()
    elif part == "theme-name":
        changes["word/theme/theme1.xml"] = (
            b'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            b'name="Fictional Theme"/>'
        )
    elif part in {"application", "app-version"}:
        changes["docProps/app.xml"] = _extended_properties("Fictional Studio/1.0")
    data = _with_office_parts(_docx("<w:p/>"), changes)
    vault = Vault()
    if exact:
        with pytest.raises(FileProtectionError, match=r"가릴 값|가려지지 않은 값"):
            mask(data, ".docx", detect=lambda _: [], vault=vault)
        assert not vault.entries
    else:
        copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
        assert report.changed == 1
        verify(copy, ".docx", detect=lambda _: [], vault=vault)


@pytest.mark.parametrize(
    "address", ["qzravel+schedule@company.example", "al@company.example", "가상희령@회사.한국"]
)
def test_core_author_email_masks_address_and_eligible_local_part_only(address: str) -> None:
    local, _, domain = address.partition("@")
    domain_text = domain.replace(".", " ")
    body = f"공개 {domain_text} {local} 전달 {address}"
    data = _with_office_parts(
        _docx(f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p>"),
        {_CORE: _core_properties(creator=address)},
    )
    vault = Vault()
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert report.changed == (3 if len(local) >= 3 else 2)
    assert set(vault.entries.values()) == ({address, local} if len(local) >= 3 else {address})
    with ZipFile(io.BytesIO(copy)) as archive:
        assert domain_text.encode() in archive.read("word/document.xml")
        _assert_no_private_zip_text(archive, (address,))
    verify(copy, ".docx", detect=lambda _: [], vault=vault)
    restored, _ = restore(copy, ".docx", vault=vault)
    assert restored == restore(data, ".docx", vault=Vault())[0]


def test_core_author_email_local_component_keeps_residue_check_without_domain_tokens() -> None:
    data = _with_office_parts(
        _docx("<w:p><w:r><w:t>schedule</w:t></w:r></w:p>"),
        {_CORE: _core_properties(creator="qzravel+schedule@company.example")},
    )
    vault = Vault()
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert not vault.entries


def test_word_people_filters_default_author_and_keeps_account_id_protection() -> None:
    source = _word_people_sample()
    author = b"OfficeCLI"
    with ZipFile(io.BytesIO(source)) as archive:
        parts = {
            "word/people.xml": archive.read("word/people.xml")
            .replace(_WORD_AUTHOR.encode(), author)
            .replace(_WORD_ACCOUNT.encode(), b"user"),
            "word/document.xml": archive.read("word/document.xml")
            .replace(_WORD_AUTHOR.encode(), author)
            .replace(_WORD_PUBLISHED.encode(), b"OfficeCLI / user"),
            "word/comments.xml": archive.read("word/comments.xml").replace(
                _WORD_AUTHOR.encode(), author
            ),
        }
    data = _with_office_parts(source, parts)
    vault = Vault()
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert report.changed == 1 and list(vault.entries.values()) == ["user"]
    with ZipFile(io.BytesIO(copy)) as archive:
        document = archive.read("word/document.xml")
        assert b"OfficeCLI / [FILE_PII_" in document
        assert b'w:author="OfficeCLI"' in document


def _hwpx_sample() -> bytes:
    return (_FIXTURES / "notice.hwpx").read_bytes()


def _word_people_sample(variant: str = "canonical") -> bytes:
    reference = f' r:id="rId2" xmlns:r="{_OFFICE_RELS}"' if variant == "explicit-reference" else ""
    data = _docx(
        f'<w:p><w:commentRangeStart w:id="0"/><w:ins w:id="1" w:author="{_WORD_AUTHOR}">'
        f'<w:r><w:t>{_WORD_PUBLISHED}</w:t></w:r></w:ins><w:commentRangeEnd w:id="0"/>'
        f'<w:r><w:commentReference w:id="0"{reference}/></w:r></w:p>'
    )
    with ZipFile(io.BytesIO(data)) as source:
        types = (
            source.read("[Content_Types].xml")
            .replace(b"</Types>", b"")
            .replace(
                b"application/xml",
                b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
            )
        )
        package_rels = source.read("_rels/.rels").replace(
            b'Type="officeDocument"', f'Type="{_OFFICE_RELS}/officeDocument"'.encode()
        )
    target = {
        "absolute": "/word/people.xml",
        "external": "https://example.test/people.xml",
        "traversal": "../word/people.xml",
    }.get(variant, "people.xml")
    mode = ' TargetMode="External"' if variant == "external" else ""
    declaration = f'<Override PartName="/word/people.xml" ContentType="{_WORD_PEOPLE_TYPE}"/>'
    people_rel = f'<Relationship Id="rId2" Type="{_WORD_PEOPLE_REL}" Target="{target}"{mode}/>'
    comments_rel_id = "rId2" if variant == "duplicate-id" else "rId1"
    parts = {
        "_rels/.rels": package_rels,
        "[Content_Types].xml": types
        + (
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/comments.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
            f"{'' if variant == 'missing-override' else declaration}</Types>"
        ).encode(),
        "word/_rels/document.xml.rels": (
            f'<Relationships xmlns="{_PACKAGE_RELS}">'
            f'<Relationship Id="{comments_rel_id}" Type="{_OFFICE_RELS}/comments" Target="comments.xml"/>'
            f"{'' if variant == 'missing-relationship' else people_rel}</Relationships>"
        ).encode(),
        "word/comments.xml": (
            f'<w:comments xmlns:w="{_WORD[1:-1]}"><w:comment w:id="0" w:author="{_WORD_AUTHOR}">'
            f"<w:p><w:r><w:t>Public comment</w:t></w:r></w:p></w:comment></w:comments>"
        ).encode(),
    }
    if variant != "missing-part":
        parts["word/people.xml"] = (
            f'<w15:people xmlns:w15="{_WORD_PEOPLE_NS}"><w15:person w15:author="{_WORD_AUTHOR}">'
            f'<w15:presenceInfo w15:providerId="None" w15:userId="{_WORD_ACCOUNT}"/>'
            "</w15:person></w15:people>"
        ).encode()
    if variant == "comment-extension":
        parts["word/commentsExtended.xml"] = b"<commentsEx/>"
    return _with_office_parts(data, parts)


def _hwpx_section_text() -> str:
    return f"{_PREVIEW_PUBLIC}\r\n{_PREVIEW_NAME}\t{_PREVIEW_ADDRESS}"


def _hwpx_editor_sample(preview: bytes, variant: str = "canonical") -> bytes:
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    with ZipFile(io.BytesIO(data)) as source:
        package = source.read(_HWPX_PACKAGE)
        container = source.read("META-INF/container.xml")
        section = etree.fromstring(source.read("Contents/section0.xml"))
    first_text = section.find(".//{http://www.hancom.co.kr/hwpml/2011/paragraph}t")
    assert first_text is not None
    first_text.text = f"{_PREVIEW_PUBLIC} {_PREVIEW_NAME} {_PREVIEW_ADDRESS}"
    creator = (
        f'<opf:meta name="creator" content="text">{_HWPX_AUTHOR}</opf:meta>'
        if variant != "nested-metadata"
        else f'<opf:meta name="creator"><opf:meta name="note">{_HWPX_AUTHOR}</opf:meta></opf:meta>'
    )
    saver = f'<opf:meta name="lastsaveby" content="{_HWPX_SAVER}"/>'
    image_target = "https://example.test/PrvImage.png" if variant == "external" else _PREVIEW_IMAGE
    if variant in {"author-metadata", "standalone-image", "nested-metadata"}:
        image_entry = b""
    else:
        image_entry = (
            f'<opf:item id="preview-image" href="{image_target}" media-type="image/png"/>'
        ).encode()
    package = package.replace(b"</opf:metadata>", (creator + saver).encode() + b"</opf:metadata>")
    package = package.replace(b"</opf:manifest>", image_entry + b"</opf:manifest>")
    if variant == "spine-reference":
        package = package.replace(
            b"</opf:spine>", b'<opf:itemref idref="preview-image"/></opf:spine>'
        )
    text_ref = f'<ocf:rootfile full-path="{_PREVIEW}" media-type="text/plain"/>'
    image_ref = (
        f'<ocf:rootfile full-path="{_PREVIEW_IMAGE}" media-type="image/png"/>'
        if image_entry
        else ""
    )
    container = container.replace(
        b"</ocf:rootfiles>", (text_ref + image_ref).encode() + b"</ocf:rootfiles>"
    )
    parts = {
        _HWPX_PACKAGE: package,
        "META-INF/container.xml": container,
        "Contents/section0.xml": etree.tostring(section, encoding="UTF-8"),
        _PREVIEW: preview,
    }
    if variant not in {"author-metadata", "missing-image", "nested-metadata"}:
        pixels = Image.new("RGB", (330, 30), "white")
        ImageDraw.Draw(pixels).text((0, 0), "FICTIONAL NAME / TEST ADDRESS 9999", fill="black")
        buffer = io.BytesIO()
        pixels.save(buffer, format="PNG")
        parts[_PREVIEW_IMAGE] = buffer.getvalue()
    if image_entry:
        parts["META-INF/manifest.xml"] = (
            f'<odf:manifest xmlns:odf="{_ODF_MANIFEST_NS}">'
            f'<odf:file-entry odf:full-path="{_PREVIEW_IMAGE}" odf:media-type="image/png"/>'
            f'<odf:file-entry odf:full-path="{_PREVIEW}" odf:media-type="text/plain"/>'
            "</odf:manifest>"
        ).encode()
    return _with_office_parts(data, parts)


def _assert_no_private_zip_text(
    archive: ZipFile, fragments: tuple[str, ...], *, comment: bytes = b""
) -> None:
    for member in archive.infolist():
        assert not member.comment and not member.extra
        raw = archive.read(member)
        for fragment in fragments:
            assert fragment not in member.filename
            for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
                if fragment.encode(encoding) in raw:
                    decoded = TOKEN.sub("", raw.decode(encoding, errors="ignore"))
                    assert fragment not in decoded, (member.filename, fragment, encoding)
    assert archive.comment == comment
    assert all(fragment.encode() not in archive.comment for fragment in fragments)


_XLSX_THUMB = "docProps/thumbnail.png"
_XLSX_THUMB_JPEG = "docProps/thumbnail.jpeg"
_XLSX_THUMB_REL = _PACKAGE_RELS + "/metadata/thumbnail"
_XLSX_METADATA = "xl/metadata.xml"
_XLSX_METADATA_REL = _OFFICE_RELS + "/sheetMetadata"
_XLSX_METADATA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml"
)
_XLSX_LABEL = "docMetadata/LabelInfo.xml"
_XLSX_LABEL_REL = "http://schemas.microsoft.com/office/2020/02/relationships/classificationlabels"
_XLSX_LABEL_TYPE = "application/vnd.ms-office.classificationlabels+xml"
_XLSX_LABEL_GUID = "{AAD1FA2A-8A3A-48E6-824F-83AE816E05ED}"
_XLSX_SITE_GUID = "{9BCBFE29-8521-4AED-BC42-4F5B82BA11BB}"
_XLSX_THUMB_MARKER = "synthetic thumbnail original pixels"
_ROOT_RELS = "_rels/.rels"
_XLSX_CELL_METADATA = (
    '<metadata xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    ' xmlns:xda="http://schemas.microsoft.com/office/spreadsheetml/2017/dynamicarray">'
    '<metadataTypes count="1"><metadataType name="XLDAPR" minSupportedVersion="120000"'
    ' copy="1" pasteAll="1" cellMeta="1"/></metadataTypes>'
    '<futureMetadata name="XLDAPR" count="1"><bk><extLst>'
    '<ext uri="{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}">'
    '<xda:dynamicArrayProperties fDynamic="0" fCollapsed="0"/>'
    "</ext></extLst></bk></futureMetadata>"
    '<cellMetadata count="1"><bk><rc t="1" v="0"/></bk></cellMetadata></metadata>'
)


def _xlsx_optional_sample(book: bytes, parts: tuple[str, ...], variant: str = "") -> bytes:
    with ZipFile(io.BytesIO(book)) as archive:
        roots = {
            name: etree.fromstring(archive.read(name))
            for name in (_TYPES, _ROOT_RELS, _WORKBOOK_RELS, _SHEET, "xl/workbook.xml")
        }
    types = roots[_TYPES]
    contents = {}
    for part in parts:
        if part in {_XLSX_THUMB, _XLSX_THUMB_JPEG}:
            uri, rels = _XLSX_THUMB_REL, roots[_ROOT_RELS]
            image = io.BytesIO()
            pixels = Image.new("RGB", (8, 8), (4, 103, 197))
            if part == _XLSX_THUMB:
                mime = "image/png"
                metadata = PngImagePlugin.PngInfo()
                metadata.add_text("Description", _XLSX_THUMB_MARKER)
                pixels.save(image, format="PNG", pnginfo=metadata)
            else:
                mime = "image/jpeg"
                pixels.save(image, format="JPEG")
            contents[part] = image.getvalue() + (b"\0" * 4 if variant == "jpeg-padded" else b"")
        elif part == _XLSX_METADATA:
            uri, mime, rels = _XLSX_METADATA_REL, _XLSX_METADATA_TYPE, roots[_WORKBOOK_RELS]
            contents[part] = _XLSX_CELL_METADATA.encode()
        else:
            uri, mime, rels = _XLSX_LABEL_REL, _XLSX_LABEL_TYPE, roots[_ROOT_RELS]
            contents[part] = (
                '<labelList xmlns="http://schemas.microsoft.com/office/2020/mipLabelMetadata">'
                f'<label id="{_XLSX_LABEL_GUID}" siteId="{_XLSX_SITE_GUID}"'
                ' enabled="0" method="Privileged" removed="1"/></labelList>'
            ).encode("utf-16")

        rel = etree.SubElement(
            rels,
            f"{{{_PACKAGE_RELS}}}Relationship",
            Type=uri,
            Target=part.removeprefix("xl/"),
            Id=f"rId{30 + len(contents)}",
        )
        if variant == "absolute":
            rel.set("Target", "/" + part)
        extension = part.rsplit(".", 1)[1]
        type_ns = etree.QName(types).namespace
        if part in {_XLSX_THUMB, _XLSX_THUMB_JPEG} and variant != "absolute":
            declaration = etree.SubElement(
                types, f"{{{type_ns}}}Default", Extension=extension, ContentType=mime
            )
        else:
            declaration = etree.SubElement(
                types, f"{{{type_ns}}}Override", PartName="/" + part, ContentType=mime
            )
        if variant == "external":
            rel.set("TargetMode", "External")
        if variant == "other-path":
            contents["xl/" + part] = contents.pop(part)
            rel.set("Target", "/xl/" + part)
        if variant == "different-case":
            contents[part.upper()] = contents.pop(part)
            rel.set("Target", "/" + part.upper())
        if variant == "wrong-type":
            rel.set("Type", _OFFICE_RELS + "/image")
        if variant == "bad-mime":
            declaration.set("ContentType", "image/jpeg")
        if variant == "missing-part":
            del contents[part]
        if variant == "missing-rel":
            rels.remove(rel)
        if variant == "missing-declaration":
            types.remove(declaration)
        if variant == "duplicate-id":
            rel.set("Id", rels[0].attrib["Id"])
        if variant == "wrong-source":
            roots[_WORKBOOK_RELS].append(rel)
            rel.set("Target", "/" + part)
        if variant == "shared-reference":
            etree.SubElement(
                roots[_WORKBOOK_RELS],
                f"{{{_PACKAGE_RELS}}}Relationship",
                Type=_OFFICE_RELS + "/image",
                Target="/" + part,
                Id="rId60",
            )
        if variant == "explicit-reference":
            roots["xl/workbook.xml"][0].set(f"{{{_OFFICE_RELS}}}id", rel.attrib["Id"])
        if variant == "foreign-relationship":
            rel.tag = "{urn:extension}Relationship"
        if variant == "base-uri":
            rels.set("{http://www.w3.org/XML/1998/namespace}base", "other/")

    sheet = roots[_SHEET]
    scalar = sheet.find(f".//{_X}c[@r='B4']")
    formula = sheet.find(f".//{_X}c[@r='C4']")
    assert scalar is not None and formula is not None
    if variant in {"cm", "dynamic-cm", "bad-index", "orphan-cm", "rich-vm"}:
        scalar.set("vm" if variant == "rich-vm" else "cm", "2" if variant == "bad-index" else "1")
    if variant in {"dynamic-cm", "unreferenced-dynamic"}:
        contents[_XLSX_METADATA] = contents[_XLSX_METADATA].replace(
            b'fDynamic="0"', b'fDynamic="1"'
        )
    if variant in {"array-cm", "array-cm-wrong-start", "array-duplicate-cell"}:
        contents[_XLSX_METADATA] = (
            contents[_XLSX_METADATA]
            .replace(
                b'fDynamic="0"',
                b'fDynamic="1"',
            )
            .replace(b"<metadata ", b'<metadata xmlns:hidden="urn:synthetic-namespace-private" ', 1)
        )
        formula.set("cm", "1")
        array = formula.find(_X + "f")
        assert array is not None
        array.set("t", "array")
        array.set("ref", "B4:C4" if variant == "array-cm-wrong-start" else "C4")
        if variant == "array-duplicate-cell":
            formula.getparent().append(etree.fromstring(etree.tostring(formula)))
    if variant == "formula-cm":
        formula.set("cm", "1")
    if variant == "foreign-cm":
        scalar.tag = "{urn:extension}c"
        scalar.set("cm", "1")
    if variant == "rich-unreferenced":
        contents[_XLSX_METADATA] = contents[_XLSX_METADATA].replace(b"XLDAPR", b"XLRICHVALUE")
    if variant == "active-label":
        contents[_XLSX_LABEL] = (
            contents[_XLSX_LABEL]
            .decode("utf-16")
            .replace('enabled="0"', 'enabled="1"')
            .replace('removed="1"', 'removed="0"')
            .encode("utf-16")
        )
    if variant == "repeated-label":
        sheet.find(f".//{_X}c[@r='A1']/{_X}v").text = _XLSX_SITE_GUID[1:-1].lower()
    if variant == "label-attribute":
        sheet.set(f"{{{_XR}}}uid", _XLSX_SITE_GUID)
    if variant == "label-compact":
        sheet.find(f".//{_X}c[@r='A1']/{_X}v").text = _XLSX_SITE_GUID[1:-1].replace("-", "")
    if variant == "orphan-image-default":
        extension = "jpg" if _XLSX_THUMB_JPEG in parts else "jpeg"
        etree.SubElement(
            types,
            f"{{{etree.QName(types).namespace}}}Default",
            Extension=extension,
            ContentType="image/jpeg",
        )
    if variant == "leftover-relationship-type":
        etree.SubElement(
            roots[_ROOT_RELS],
            f"{{{_PACKAGE_RELS}}}Relationship",
            Type=_XLSX_THUMB_REL.replace("/thumbnail", "/Thumbnail"),
            Target="/docProps/app.xml",
            Id="rId88",
        )
    if variant == "legacy-label":
        with ZipFile(io.BytesIO(book)) as archive:
            root = etree.fromstring(archive.read("docProps/custom.xml"))
        namespace = etree.QName(root).namespace
        label = etree.SubElement(
            root, f"{{{namespace}}}property", name="MSIP_Label_Synthetic_Enabled"
        )
        label.text = "true"
        contents["docProps/custom.xml"] = etree.tostring(root)
    if variant == "multiple-thumbnails":
        contents["docProps/thumbnail.jpg"] = contents[_XLSX_THUMB]
    if variant == "bad-image":
        contents[_XLSX_THUMB] = b"not a preview image"
    sheet.find(f".//{_X}c[@r='A4']/{_X}v").text = "문의 010-0000-9876"
    return _with_office_parts(
        book, {**{name: etree.tostring(root) for name, root in roots.items()}, **contents}
    )


@pytest.mark.parametrize(
    ("parts", "variant"),
    [
        ((_XLSX_THUMB,), ""),
        ((_XLSX_THUMB,), "absolute"),
        ((_XLSX_THUMB_JPEG,), "jpeg-padded"),
        ((_XLSX_METADATA,), ""),
        ((_XLSX_METADATA,), "unreferenced-dynamic"),
        ((_XLSX_LABEL,), ""),
        ((_XLSX_THUMB, _XLSX_METADATA, _XLSX_LABEL), "cm"),
    ],
)
def test_xlsx_optional_parts_and_cells_roundtrip(
    workbook_with_empty_core_authors: bytes, parts: tuple[str, ...], variant: str
) -> None:
    source = _xlsx_optional_sample(workbook_with_empty_core_authors, parts, variant)
    vault = Vault()
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=lambda _: [], vault=vault)
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
    removed = set(parts) - {_XLSX_METADATA}
    assert set(report.removed_parts) == removed
    assert report.changed == 1
    assert list(vault.entries.values()) == [_PHONE.decode()]
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.changed == 1 and recovery.unresolved == 0 and not recovery.removed_parts
    with ZipFile(io.BytesIO(source)) as original:
        for output in (copy, restored):
            with ZipFile(io.BytesIO(output)) as archive:
                assert set(archive.namelist()) == set(original.namelist()) - removed
                _assert_no_private_zip_text(
                    archive,
                    (
                        *removed,
                        _XLSX_THUMB_REL,
                        _XLSX_LABEL_REL,
                        _XLSX_LABEL_GUID,
                        _XLSX_SITE_GUID,
                        _XLSX_THUMB_MARKER,
                    ),
                )
                for thumbnail in set(parts) & {_XLSX_THUMB, _XLSX_THUMB_JPEG}:
                    assert all(
                        original.read(thumbnail) not in archive.read(n) for n in archive.namelist()
                    )
                    assert (
                        f'Extension="{thumbnail.rsplit(".", 1)[1]}"'.encode()
                        not in archive.read(_TYPES)
                    )
                raw = archive.read(_SHEET)
                assert (b' cm="1"' in raw) == (variant == "cm")
                assert b" vm=" not in raw
                if _XLSX_METADATA in parts:
                    metadata = etree.fromstring(archive.read(_XLSX_METADATA))
                    properties = metadata.find(".//{*}dynamicArrayProperties")
                    assert properties is not None
                    assert properties.get("fDynamic") == (
                        "1" if variant == "unreferenced-dynamic" else "0"
                    )
                    assert _XLSX_METADATA_TYPE.encode() in archive.read(_TYPES)
                    assert _XLSX_METADATA_REL.encode() in archive.read(_WORKBOOK_RELS)
                sheet = etree.fromstring(raw)
                assert sheet.findtext(f".//{_X}c[@r='B4']/{_X}v") == "12000"
                assert sheet.findtext(f".//{_X}c[@r='C4']/{_X}f") == "B4*1.1"
                assert sheet.findtext(f".//{_X}c[@r='C4']/{_X}v") == "13200"
                phone = sheet.findtext(f".//{_X}c[@r='A4']/{_X}v")
                assert phone == "문의 " + (
                    _PHONE.decode() if output == restored else next(iter(vault.entries))
                )


@pytest.mark.parametrize(
    ("parts", "variant"),
    [
        *(
            ((_XLSX_THUMB,), variant)
            for variant in (
                "external",
                "other-path",
                "different-case",
                "wrong-type",
                "bad-mime",
                "missing-part",
                "missing-rel",
                "missing-declaration",
                "duplicate-id",
                "wrong-source",
                "shared-reference",
                "multiple-thumbnails",
                "bad-image",
                "foreign-relationship",
                "base-uri",
                "leftover-relationship-type",
            )
        ),
        *(
            ((_XLSX_METADATA,), variant)
            for variant in (
                "explicit-reference",
                "dynamic-cm",
                "formula-cm",
                "array-cm-wrong-start",
                "array-duplicate-cell",
                "foreign-cm",
                "bad-index",
                "rich-vm",
                "rich-unreferenced",
            )
        ),
        ((_XLSX_LABEL,), "active-label"),
        ((_XLSX_LABEL,), "repeated-label"),
        ((_XLSX_LABEL,), "label-attribute"),
        ((_XLSX_LABEL,), "label-compact"),
        ((_XLSX_LABEL,), "legacy-label"),
        ((), "orphan-cm"),
    ],
)
def test_xlsx_optional_parts_reject_unproven_removal(
    workbook_with_empty_core_authors: bytes, parts: tuple[str, ...], variant: str
) -> None:
    source = _xlsx_optional_sample(workbook_with_empty_core_authors, parts, variant)
    vault = Vault()

    def detector(text: str) -> list[tuple[int, int]]:
        if text == _XLSX_SITE_GUID[1:-1].lower():
            return [(0, len(text))]
        return _find(text)

    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=detector, vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(b"<!-- synthetic-private -->", id="comment"),
        pytest.param(b"<?editor synthetic-private?>", id="processing-instruction"),
    ],
)
def test_xlsx_metadata_rebuild_discards_nonstructural_xml(
    workbook_with_empty_core_authors: bytes, payload: bytes
) -> None:
    clean = _xlsx_optional_sample(workbook_with_empty_core_authors, (_XLSX_METADATA,), "array-cm")
    source = _edit_xlsx_part(clean, _XLSX_METADATA, b"<metadataTypes", payload + b"<metadataTypes")
    vault = Vault()
    with pytest.raises(FileProtectionError):
        verify(source, ".xlsx", detect=_find, vault=vault)
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.unresolved == 0
    assert _XLSX_METADATA not in report.removed_parts
    assert all("synthetic-private" not in value for value in vault.entries.values())
    for artifact in (copy, restored):
        with ZipFile(io.BytesIO(artifact)) as archive:
            _assert_no_private_zip_text(archive, ("synthetic-private",))
            metadata = etree.fromstring(archive.read(_XLSX_METADATA))
            properties = metadata.find(".//{*}dynamicArrayProperties")
            assert properties is not None and properties.get("fDynamic") == "1"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b'cellMeta="1"', b'cellMeta="1" secret="1"'),
        (b'cellMeta="1"', b'cellMeta="1" xmlns:q="urn:q" q:copy="1"'),
        (b'name="XLDAPR" min', b'name="XLRICHVALUE" min'),
        (b'<rc t="1" v="0"/>', b'<rc t="1" v="0">x</rc>'),
        (b'<rc t="1" v="0"/>', b'<rc t="1" v="1"/>'),
        (
            b"</cellMetadata>",
            b'</cellMetadata><valueMetadata count="1"><bk><rc t="1" v="0"/></bk></valueMetadata>',
        ),
        (b"{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}", b"{BDBB8CDC-FA1E-496E-A857-3C3F30C029C3}"),
        (b'fCollapsed="0"', b'fCollapsed="0" xml:space="preserve"'),
        (b"</metadata>", b"<extLst/></metadata>"),
        (b'<metadataTypes count="1">', b'<metadataTypes count="1" xml:base="x/">'),
    ],
)
def test_xlsx_metadata_rebuild_rejects_structure_disguises(old: bytes, new: bytes) -> None:
    clean = _xlsx_optional_sample(
        _editor_workbook(chain='<c r="C4" i="1" a="1"/>', printer="default"),
        (_XLSX_METADATA, _XLSX_THUMB),
        "array-cm",
    )
    clean_vault = Vault()
    copy, _ = mask(clean, ".xlsx", detect=_find, vault=clean_vault)
    verify(copy, ".xlsx", detect=_find, vault=clean_vault)
    source = _edit_xlsx_part(clean, _XLSX_METADATA, old, new)
    vault = Vault()
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=_find, vault=vault)
    assert not vault.entries and not vault.excel_paths


@pytest.mark.parametrize("parts", [(), (_XLSX_THUMB,), (_XLSX_THUMB_JPEG,)])
def test_xlsx_retains_unmatched_image_defaults(
    workbook_with_empty_core_authors: bytes, parts: tuple[str, ...]
) -> None:
    source = _xlsx_optional_sample(workbook_with_empty_core_authors, parts, "orphan-image-default")
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
    verify(copy, ".xlsx", detect=_find, vault=vault)
    assert set(report.removed_parts) == set(parts)
    with ZipFile(io.BytesIO(copy)) as archive:
        defaults = {
            node.get("Extension")
            for node in etree.fromstring(archive.read(_TYPES))
            if node.get("ContentType") == "image/jpeg"
        }
        assert defaults == ({"jpg"} if _XLSX_THUMB_JPEG in parts else {"jpeg"})


@pytest.mark.parametrize(
    "replacement",
    [
        pytest.param(
            b'Extension="jpeg" ContentType="image/png"/>',
            id="orphan-default-mime",
        ),
        pytest.param(
            b'Extension="jpeg" ContentType="image/jpeg"/>'
            b'<Default Extension="JPEG" ContentType="image/jpeg"/>',
            id="orphan-default-case-duplicate",
        ),
    ],
)
def test_xlsx_rejects_inconsistent_unmatched_image_defaults(
    workbook_with_empty_core_authors: bytes, replacement: bytes
) -> None:
    source = _xlsx_optional_sample(workbook_with_empty_core_authors, (), "orphan-image-default")
    data = _edit_xlsx_part(
        source, _TYPES, b'Extension="jpeg" ContentType="image/jpeg"/>', replacement
    )
    with pytest.raises(FileProtectionError):
        mask(data, ".xlsx", detect=_find, vault=Vault())


def test_xlsx_thumbnail_rejects_windows_normalized_member_name(
    workbook_with_empty_core_authors: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _xlsx_optional_sample(workbook_with_empty_core_authors, (_XLSX_THUMB,))
    output = io.BytesIO()
    with ZipFile(io.BytesIO(source)) as archive, ZipFile(output, "w") as target:
        for name in archive.namelist():
            written_name = name.replace("/", "\\") if name == _XLSX_THUMB else name
            info = ZipInfo(written_name)
            info.filename = written_name
            target.writestr(info, archive.read(name))

    class WindowsZipFile(ZipFile):
        def __init__(self, stream: io.BytesIO, mode: str = "r") -> None:
            super().__init__(stream, mode)
            if mode == "r":
                original = _XLSX_THUMB.replace("/", "\\")
                if original in self.NameToInfo:
                    info = self.NameToInfo.pop(original)
                    info.filename = _XLSX_THUMB
                    self.NameToInfo[_XLSX_THUMB] = info

    monkeypatch.setattr(file_formats, "ZipFile", WindowsZipFile)
    with pytest.raises(FileProtectionError):
        mask(output.getvalue(), ".xlsx", detect=_find, vault=Vault())


def test_xlsx_thumbnail_count_is_validated_before_relationships(
    workbook_with_empty_core_authors: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _xlsx_optional_sample(
        workbook_with_empty_core_authors, (_XLSX_THUMB,), "multiple-thumbnails"
    )

    def unexpected_relationship(*_: object) -> None:
        pytest.fail("Thumbnail cardinality must be checked before matching relationships.")

    monkeypatch.setattr(file_formats, "_optional_relationship", unexpected_relationship)
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    "chain", ['<c r="C4" i="1" a="1"/>', '<c r="C4" i="1" l="1" a="1"/><c r="C4" i="1"/>']
)
def test_xlsx_preserves_validated_dynamic_array_and_calc_chain(chain: str) -> None:
    source = _xlsx_optional_sample(
        _editor_workbook(chain=chain, printer="default"),
        (_XLSX_METADATA, _XLSX_THUMB),
        "array-cm",
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
    assert set(report.removed_parts) == {_PRINTER, _XLSX_THUMB}
    verify(copy, ".xlsx", detect=_find, vault=vault)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    with ZipFile(io.BytesIO(source)) as original:
        previous_sheet = etree.fromstring(original.read(_SHEET))
        previous_array = previous_sheet.find(f".//{_X}c[@r='C4']")
        for content in (copy, restored):
            with ZipFile(io.BytesIO(content)) as result:
                assert _CALC_CHAIN in result.namelist() and _XLSX_METADATA in result.namelist()
                assert _PRINTER not in result.namelist() and _XLSX_THUMB not in result.namelist()
                assert _SHEET_RELS not in result.namelist()
                _assert_no_private_zip_text(
                    result, ("urn:synthetic-namespace-private", _XLSX_THUMB_MARKER)
                )
                sheet = etree.fromstring(result.read(_SHEET))
                array = sheet.find(f".//{_X}c[@r='C4']")
                assert array is not None and previous_array is not None
                assert dict(array.attrib) == dict(previous_array.attrib)
                assert [(c.tag, dict(c.attrib), c.text) for c in array] == [
                    (c.tag, dict(c.attrib), c.text) for c in previous_array
                ]
                metadata = etree.fromstring(result.read(_XLSX_METADATA))
                properties = metadata.find(".//{*}dynamicArrayProperties")
                assert properties is not None and properties.attrib["fDynamic"] == "1"


def test_xlsx_printer_and_thumbnail_removal_keep_same_room_path_verification() -> None:
    source = _xlsx_optional_sample(
        _editor_workbook(path=_MAC_SAVE_PATH, printer="default"), (_XLSX_THUMB,)
    )
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=_find, vault=vault)
    assert set(report.removed_parts) == {_ABS_PATH, _PRINTER, _XLSX_THUMB}
    assert len(vault.excel_paths) == 1
    reference, path = next(iter(vault.excel_paths.items()))
    assert XLSX_PATH_REFERENCE.fullmatch(reference)
    assert path == _MAC_SAVE_PATH
    verify(copy, ".xlsx", detect=_find, vault=vault)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        verify(copy, ".xlsx", detect=_find, vault=Vault(vault.entries))
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.unresolved == 0 and recovery.changed == report.changed
    for data, comment in ((copy, reference.encode("ascii")), (restored, b"")):
        with ZipFile(io.BytesIO(data)) as archive:
            _assert_no_private_zip_text(
                archive, (_MAC_SAVE_PATH, _EDITOR_ACCOUNT, _XLSX_THUMB_MARKER), comment=comment
            )
            assert {_PRINTER, _XLSX_THUMB, _SHEET_RELS}.isdisjoint(archive.namelist())
            assert b"absPath" not in archive.read(_WORKBOOK)


def test_xlsx_number_classifier_uses_canonical_values_with_the_room_path_terms() -> None:
    source = _native_path_workbook(r"C:\Users\424242\Work\Reports")
    source = _edit_xlsx_part(source, _SHEET, b">12000<", b">00424242<")

    def no_detection(_: str) -> list[tuple[int, int]]:
        return []

    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=no_detection, vault=vault)
    assert report.changed == 1 and report.removed_parts == (_ABS_PATH,)
    assert TOKEN.fullmatch(_xlsx_cell_value(copy, "B4")[1])
    verify(copy, ".xlsx", detect=no_detection, vault=vault)
    restored, recovered = restore(copy, ".xlsx", vault=vault)
    assert recovered.unresolved == 0 and recovered.changed == 1
    assert _xlsx_cell_value(restored, "B4") == _xlsx_cell_value(source, "B4")

    output = io.BytesIO()
    with ZipFile(io.BytesIO(copy)) as issued, ZipFile(output, "w") as tampered:
        tampered.comment = issued.comment
        for part in issued.namelist():
            raw = issued.read(part)
            if part == _WORKBOOK:
                root = etree.fromstring(raw)
                calc = root.find(_X + "calcPr")
                assert calc is not None
                calc.set("calcId", "00424242")
                raw = etree.tostring(root)
            tampered.writestr(part, raw)
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#absPath\]"):
        verify(output.getvalue(), ".xlsx", detect=no_detection, vault=vault)


@pytest.mark.parametrize("variant", ["canonical", "absolute"])
def test_word_people_part_is_removed_and_author_tokens_roundtrip(
    variant: str, office_detectors: tuple[Detector, Detector]
) -> None:
    source = _word_people_sample(variant)
    detector, structure = office_detectors
    vault = Vault()
    copy, report = mask(source, ".docx", detect=detector, vault=vault, detect_structure=structure)
    verify(copy, ".docx", detect=detector, vault=vault, detect_structure=structure)
    with pytest.raises(FileProtectionError, match="가명 사본이 아닙니다"):
        verify(_word_people_sample(), ".docx", detect=lambda _: [], vault=Vault())
    restored, recovered = restore(copy, ".docx", vault=vault)
    assert report.changed == recovered.changed == 2 and recovered.unresolved == 0
    assert list(vault.entries.values()) == [_WORD_AUTHOR]
    with ZipFile(io.BytesIO(copy)) as masked, ZipFile(io.BytesIO(restored)) as result:
        _assert_no_private_zip_text(
            masked, (_WORD_AUTHOR, _WORD_ACCOUNT, "zorvani-fiction", "presence-fiction")
        )
        for archive in (masked, result):
            assert "word/people.xml" not in archive.namelist()
            assert b"people" not in archive.read("[Content_Types].xml")
            rels = etree.fromstring(archive.read("word/_rels/document.xml.rels"))
            assert [(rel.get("Id"), rel.get("Target")) for rel in rels] == [
                ("rId1", "comments.xml")
            ]
            document = etree.fromstring(archive.read("word/document.xml"))
            ids = [
                document.find(f".//{_WORD}{tag}").get(_WORD + "id")
                for tag in ("commentRangeStart", "commentRangeEnd", "commentReference")
            ]
            comments = etree.fromstring(archive.read("word/comments.xml"))
            assert ids == [comments[0].get(_WORD + "id")] * 3
            assert document.findtext(f".//{_WORD}t") == _WORD_PUBLISHED
            author = next(iter(vault.entries)) if archive is masked else _WORD_AUTHOR
            assert document.find(f".//{_WORD}ins").get(_WORD + "author") == author
            assert comments[0].get(_WORD + "author") == author


@pytest.mark.parametrize(
    "variant",
    [
        "missing-relationship",
        "missing-override",
        "missing-part",
        "external",
        "traversal",
        "explicit-reference",
        "duplicate-id",
        "comment-extension",
    ],
)
def test_word_people_rejects_unsupported_relationship_shapes(variant: str) -> None:
    vault = Vault()
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(_word_people_sample(variant), ".docx", detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize("mode", ["declared", "unknown", "undeclared"])
def test_word_people_ignorable_namespaces(mode: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        people = archive.read("word/people.xml")
    namespace = ' xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"'
    if mode == "unknown":
        namespace = ' xmlns:w14="urn:example:unlisted"'
    if mode == "undeclared":
        namespace = ""
    data = _with_office_parts(
        source,
        {
            "word/people.xml": people.replace(
                b"<w15:people ",
                f'<w15:people xmlns:mc="{_MC}"{namespace} mc:Ignorable="w14 w15" '.encode(),
                1,
            )
        },
    )
    if mode != "declared":
        with pytest.raises(FileProtectionError, match="검사할 수 없는"):
            mask(data, ".docx", detect=lambda _: [], vault=Vault())
        return
    _, report = mask(data, ".docx", detect=lambda _: [], vault=Vault())
    assert report.removed_parts == ("word/people.xml",)


def test_word_people_values_force_masking_when_detector_misses_them() -> None:
    source = _word_people_sample()
    name, account, provider = "Fictional Zorvani", "Quorin Account", "Windows Live"
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                "word/people.xml": archive.read("word/people.xml")
                .replace(_WORD_AUTHOR.encode(), name.encode())
                .replace(_WORD_ACCOUNT.encode(), account.encode())
                .replace(b'"None"', f'"{provider}"'.encode()),
                "word/document.xml": archive.read("word/document.xml")
                .replace(_WORD_AUTHOR.encode(), name.encode())
                .replace(
                    _WORD_PUBLISHED.encode(),
                    f"{_WORD_PUBLISHED} 한글{name.swapcase()}문서 {provider}".encode(),
                ),
                "word/comments.xml": archive.read("word/comments.xml")
                .replace(_WORD_AUTHOR.encode(), name.encode())
                .replace(b"Public comment", f"Public comment {account}".encode()),
                "docProps/core.xml": (
                    f'<cp:coreProperties xmlns:cp="{_PACKAGE_RELS.rsplit("/", 1)[0]}/metadata/core-properties">'
                    f"<cp:lastModifiedBy>{name}</cp:lastModifiedBy></cp:coreProperties>"
                ).encode(),
            },
        )
    vault = Vault()
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert report.changed == 5 and set(vault.entries.values()) == {name, name.swapcase(), account}
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, (name, name.swapcase(), account, "Zorvani", "Quorin"))
        document = archive.read("word/document.xml")
        assert all(
            value.encode() in document for value in (_WORD_PUBLISHED, "한글", "문서", provider)
        )


@pytest.mark.parametrize(
    "fragment", ["ZORVANI", "Fictional Zorvani", "Fictional\u200bZorvani", "FICT\uff29ONAL ZORVANI"]
)
def test_word_people_residue_blocks_structural_values(fragment: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                "word/people.xml": archive.read("word/people.xml").replace(
                    _WORD_AUTHOR.encode(), b"Fictional Zorvani"
                ),
                "word/document.xml": archive.read("word/document.xml").replace(
                    _WORD_AUTHOR.encode(), b"Independent Writer"
                ),
                "word/comments.xml": archive.read("word/comments.xml").replace(
                    _WORD_AUTHOR.encode(), b"Independent Writer"
                ),
                "word/settings.xml": f'<w:settings xmlns:w="{_WORD[1:-1]}" note="{fragment}"/>'.encode(),
            },
        )
    vault = Vault()
    with pytest.raises(FileProtectionError, match=r"가릴 값|가려지지 않은 값"):
        mask(data, ".docx", detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize("value", ["X", "\ufb03", "--", " ", "\ufeff"])
def test_word_people_rejects_unusable_forced_values(value: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        people = archive.read("word/people.xml").replace(_WORD_AUTHOR.encode(), value.encode())
    with pytest.raises(FileProtectionError, match="메타데이터"):
        mask(
            _with_office_parts(source, {"word/people.xml": people}),
            ".docx",
            detect=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize(("term", "changed"), [("", 0), ("pc", 0), ("review", 1)])
def test_word_people_applies_substring_matching_only_to_full_size_terms(
    term: str, changed: int
) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        people = archive.read("word/people.xml").replace(_WORD_AUTHOR.encode(), term.encode())
        document = (
            archive.read("word/document.xml")
            .replace(_WORD_AUTHOR.encode(), b"")
            .replace(_WORD_PUBLISHED.encode(), b"Public reviews pcase note")
        )
        comments = archive.read("word/comments.xml").replace(_WORD_AUTHOR.encode(), b"")
    data = _with_office_parts(
        source,
        {"word/people.xml": people, "word/document.xml": document, "word/comments.xml": comments},
    )
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=Vault())
    assert report.removed_parts == ("word/people.xml",) and report.changed == changed
    with ZipFile(io.BytesIO(copy)) as archive:
        document = archive.read("word/document.xml")
        assert b"pcase note" in document
        assert (b"Public reviews" in document) is (not changed)


@pytest.mark.parametrize("mutation", ["schema", "retained-relationship"])
def test_word_people_rejects_unknown_schema_and_retained_declarations(mutation: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        parts = (
            {
                "word/people.xml": archive.read("word/people.xml").replace(
                    b"w15:person", b"w15:unknown"
                )
            }
            if mutation == "schema"
            else {
                "word/_rels/comments.xml.rels": (
                    f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId1" Type="{_WORD_PEOPLE_REL}" '
                    'Target="document.xml"/></Relationships>'
                ).encode()
            }
        )
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(_with_office_parts(source, parts), ".docx", detect=lambda _: [], vault=Vault())


def test_word_people_values_are_checked_in_fixed_relationship_fields() -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                "word/people.xml": archive.read("word/people.xml").replace(
                    _WORD_ACCOUNT.encode(), b"Internal"
                ),
                "_rels/.rels": archive.read("_rels/.rels").replace(
                    b"<Relationship Target=", b'<Relationship TargetMode="Internal" Target='
                ),
            },
        )
    with pytest.raises(FileProtectionError, match="가릴 값"):
        mask(data, ".docx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("provider", ["None", "AD", "Windows Live", "PeoplePicker", "Unlisted"])
def test_word_people_validates_provider_without_using_it_as_a_term(provider: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                "word/people.xml": archive.read("word/people.xml").replace(
                    b'"None"', f'"{provider}"'.encode()
                ),
                "word/settings.xml": f'<w:settings xmlns:w="{_WORD[1:-1]}"><w:line w:val="{provider}"/></w:settings>'.encode(),
            },
        )
    if provider == "Unlisted":
        with pytest.raises(FileProtectionError, match="검사할 수 없는"):
            mask(data, ".docx", detect=lambda _: [], vault=Vault())
        return
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=Vault())
    assert report.changed == 2
    with ZipFile(io.BytesIO(copy)) as archive:
        assert f'val="{provider}"'.encode() in archive.read("word/settings.xml")


@pytest.mark.parametrize("name", ["Linda Park", "Caroline Yoo", "Valerie Cho", "Sara Collins"])
def test_word_people_component_does_not_match_markup_fragments(name: str) -> None:
    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                "word/people.xml": archive.read("word/people.xml").replace(
                    _WORD_AUTHOR.encode(), name.encode()
                ),
                "word/document.xml": archive.read("word/document.xml").replace(
                    _WORD_AUTHOR.encode(), name.encode()
                ),
                "word/comments.xml": archive.read("word/comments.xml").replace(
                    _WORD_AUTHOR.encode(), name.encode()
                ),
                "word/settings.xml": f'<w:settings xmlns:w="{_WORD[1:-1]}"><w:ind/><w:line w:val="0"/></w:settings>'.encode(),
            },
        )
    copy, report = mask(data, ".docx", detect=lambda _: [], vault=Vault())
    assert report.changed == 2
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"w:line w:val" in archive.read("word/settings.xml")


@pytest.mark.parametrize("name", ["user", "Hancom"])
def test_hwpx_creator_does_not_match_xml_names_or_namespace_uris(name: str) -> None:
    source = _hwpx_editor_sample(b"Public notice")
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(
                    _HWPX_AUTHOR.encode(), name.encode()
                ),
            },
        )
    _, report = mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
    assert f"{_HWPX_PACKAGE}:creator" in report.removed_parts


@pytest.mark.parametrize(("author", "blocked"), [("qzravel", True), ("user", False)])
def test_hwpx_creator_is_checked_in_an_unrecognized_attribute_value(
    author: str, blocked: bool
) -> None:
    source = _hwpx_editor_sample(b"Public notice")
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(
                    _HWPX_AUTHOR.encode(), author.encode()
                ),
                "settings.xml": f'<settings lang="{author.upper()}"/>'.encode(),
            },
        )
    if blocked:
        with pytest.raises(FileProtectionError, match="가릴 값"):
            mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
    else:
        copy, report = mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
        assert f"{_HWPX_PACKAGE}:creator" in report.removed_parts
        with ZipFile(io.BytesIO(copy)) as archive:
            assert b'lang="USER"' in archive.read("settings.xml")


@pytest.mark.parametrize(
    ("author", "public_word", "blocked"),
    [("김지원 님", "지원", True), ("김지원 님", "김지원", True), ("남궁 지원", "남궁", False)],
)
def test_hwpx_name_components_account_for_spaced_surnames_and_titles(
    author: str, public_word: str, blocked: bool
) -> None:
    source = _hwpx_editor_sample(f"{public_word} 요청".encode())
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(
                    _HWPX_AUTHOR.encode(), author.encode()
                ),
            },
        )
    if blocked:
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
        return
    copy, _ = mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
    with ZipFile(io.BytesIO(copy)) as archive:
        assert archive.read(_PREVIEW) == f"{public_word} 요청".encode()


@pytest.mark.parametrize("preview_value", ["김\ufeff지원", "지원"])
def test_hwpx_removed_author_protects_body_and_utf16_preview(preview_value: str) -> None:
    name = "김지원"
    source = _hwpx_editor_sample(
        BOM_UTF16_LE + (f"{_PREVIEW_PUBLIC} {preview_value}").encode("utf-16-le")
    )
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(
                    _HWPX_AUTHOR.encode(), name.encode()
                ),
                "Contents/section0.xml": archive.read("Contents/section0.xml").replace(
                    _PREVIEW_NAME.encode(), name.encode()
                ),
            },
        )
    vault = Vault()
    if preview_value == "지원":
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            mask(data, ".hwpx", detect=lambda _: [], vault=vault)
        assert not vault.entries
        return
    copy, report = mask(data, ".hwpx", detect=lambda _: [], vault=vault)
    assert set(report.removed_parts) == {
        f"{_HWPX_PACKAGE}:creator",
        f"{_HWPX_PACKAGE}:lastsaveby",
        _PREVIEW_IMAGE,
    }
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, (name, "지원", preview_value))
        assert _PREVIEW_PUBLIC in archive.read(_PREVIEW).decode("utf-16")


_EDITOR_REPETITION_PARTS = (
    "section",
    "preview-le",
    "preview-be",
    "preview-utf8",
    "document",
    "comments",
    "core",
    "header",
)


def _editor_repetition_sample(part: str, term: str, text: str) -> tuple[str, bytes, str, str]:
    preview_formats = {
        "preview-le": (BOM_UTF16_LE, "utf-16-le"),
        "preview-be": (BOM_UTF16_BE, "utf-16-be"),
        "preview-utf8": (b"", "utf-8"),
    }
    if part == "section" or part in preview_formats:
        bom, preview_encoding = preview_formats.get(part, preview_formats["preview-le"])
        preview_text = text if part != "section" else _PREVIEW_PUBLIC
        source = _hwpx_editor_sample(bom + preview_text.encode(preview_encoding))
        with ZipFile(io.BytesIO(source)) as archive:
            package = archive.read(_HWPX_PACKAGE).replace(_HWPX_AUTHOR.encode(), term.encode())
            package = package.replace(_HWPX_SAVER.encode(), term.encode())
            section_path = "Contents/section0.xml"
            section = etree.fromstring(archive.read(section_path))
            if part == "section":
                first = section.find(".//{http://www.hancom.co.kr/hwpml/2011/paragraph}t")
                assert first is not None
                first.text = text
            data = _with_office_parts(
                source,
                {
                    _HWPX_PACKAGE: package,
                    section_path: etree.tostring(section, encoding="UTF-8"),
                },
            )
        if part == "section":
            return ".hwpx", data, section_path, "utf-8"
        return ".hwpx", data, _PREVIEW, preview_encoding

    source = _word_people_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        changes = {
            "word/people.xml": archive.read("word/people.xml").replace(
                _WORD_AUTHOR.encode(), term.encode()
            ),
            "word/document.xml": archive.read("word/document.xml").replace(
                _WORD_AUTHOR.encode(), b""
            ),
            "word/comments.xml": archive.read("word/comments.xml").replace(
                _WORD_AUTHOR.encode(), b""
            ),
        }
        if part == "document":
            path = "word/document.xml"
            changes[path] = changes[path].replace(_WORD_PUBLISHED.encode(), text.encode())
        elif part == "comments":
            path = "word/comments.xml"
            changes[path] = changes[path].replace(b"Public comment", text.encode())
        elif part == "core":
            path = _CORE
            changes[path] = (
                f'<cp:coreProperties xmlns:cp="{_CORE_NS}" xmlns:dc="{_DC_NS}">'
                f"<dc:description>{text}</dc:description></cp:coreProperties>"
            ).encode()
        else:
            path = "word/header1.xml"
            changes[path] = (
                f'<w:hdr xmlns:w="{_WORD[1:-1]}"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:hdr>'.encode()
            )
            rels = "word/_rels/document.xml.rels"
            relationship = (
                f'<Relationship Id="rId3" Type="{_OFFICE_RELS}/header" Target="header1.xml"/>'
            )
            changes[rels] = archive.read(rels).replace(
                b"</Relationships>", relationship.encode() + b"</Relationships>"
            )
            content_types = "[Content_Types].xml"
            declaration = b'<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
            changes[content_types] = archive.read(content_types).replace(
                b"</Types>", declaration + b"</Types>"
            )
    return ".docx", _with_office_parts(source, changes), path, "utf-8"


@pytest.mark.parametrize("part", _EDITOR_REPETITION_PARTS)
@pytest.mark.parametrize(
    ("term", "prefix", "private", "suffix", "block"),
    [
        ("가상희령", "앞", "가상희령", "에게", False),
        ("qzravel", "pre", "QZRAVEL", "ing", False),
        ("가상희령", "", "희령", "씨", True),
        ("Fictional Qzravel", "", "qzravel", "s", True),
    ],
)
def test_editor_repetitions_with_suffixes_without_detector(
    part: str, term: str, prefix: str, private: str, suffix: str, block: bool
) -> None:
    original = f"공개 {prefix}{private}{suffix} 공지"
    file_type, source, path, encoding = _editor_repetition_sample(part, term, original)
    vault = Vault()
    if block:
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            mask(source, file_type, detect=lambda _: [], vault=vault)
        assert not vault.entries
        return
    copy, report = mask(source, file_type, detect=lambda _: [], vault=vault)
    assert report.changed == 1 and list(vault.entries.values()) == [private]
    token = next(iter(vault.entries))
    restored, _ = restore(copy, file_type, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert f"공개 {prefix}{token}{suffix} 공지".encode(encoding) in archive.read(path)
    with ZipFile(io.BytesIO(restored)) as archive:
        assert original.encode(encoding) in archive.read(path)


def test_editor_residue_checks_full_value_without_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind, source, _, _ = _editor_repetition_sample("preview-le", "가상희령", "앞가상희령에게 전달")
    monkeypatch.setattr(EditorTerms, "spans", lambda *_: [])
    vault = Vault()
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(source, kind, detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize("part", _EDITOR_REPETITION_PARTS)
@pytest.mark.parametrize("ending", ["이랑", "조차", "까지", "이었다"])
def test_editor_extended_hangul_endings_block_in_each_part(part: str, ending: str) -> None:
    file_type, source, _, _ = _editor_repetition_sample(part, "가상희령", f"공개 희령{ending} 참여")
    vault = Vault()
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(source, file_type, detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    ("term", "part", "suffix"),
    [
        *(
            ("가상희령", "희령", suffix)
            for suffix in (
                "이",
                "에게",
                "께서",
                "이가",
                "님",
                "씨",
                "이랑",
                "랑",
                "조차",
                "까지",
                "마저",
                "부터",
                "처럼",
                "보다",
                "하고",
                "이나",
                "나",
                "이며",
                "이고",
                "이라",
                "라고",
                "이라고",
                "이야",
                "야",
                "에게서",
                "한테서",
                "께서는",
                "께서도",
                "이란",
                "란",
                "이든",
                "든",
                "이면",
                "면",
                "이었",
                "였",
                "이었다",
                "였다",
            )
        ),
        *(("Fictional Qzravel", "qzravel", suffix) for suffix in ("s", "es", "ed", "ing", "'s")),
    ],
)
def test_editor_component_suffix_requires_left_boundary(term: str, part: str, suffix: str) -> None:
    terms = EditorTerms([term])
    try:
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            terms.reject_residue(f"({part}{suffix})")
        prefix = "pre" if term.isascii() else "앞"
        terms.reject_residue(f"({prefix}{part}{suffix})")
    finally:
        terms.close()


@pytest.mark.parametrize(
    "variation", ["png-signature", "xml-base", "double-metadata", "isEmbeded", "bad-isEmbeded"]
)
def test_hwpx_preview_editor_declarations_fail_closed(variation: str) -> None:
    source = _hwpx_editor_sample(b"Public notice")
    with ZipFile(io.BytesIO(source)) as archive:
        package = archive.read(_HWPX_PACKAGE)
    changes = {
        "png-signature": {_PREVIEW_IMAGE: b"not a png"},
        "xml-base": {
            _HWPX_PACKAGE: package.replace(b"<opf:manifest>", b'<opf:manifest xml:base="path/">')
        },
        "double-metadata": {
            _HWPX_PACKAGE: package.replace(b"</opf:metadata>", b"</opf:metadata><opf:metadata/>")
        },
        "isEmbeded": {
            _HWPX_PACKAGE: package.replace(
                b'media-type="image/png"', b'media-type="image/png" isEmbeded="1"'
            )
        },
        "bad-isEmbeded": {
            _HWPX_PACKAGE: package.replace(
                b'media-type="image/png"', b'media-type="image/png" isEmbeded="owner"'
            )
        },
    }
    data = _with_office_parts(source, changes[variation])
    if variation == "isEmbeded":
        copy, _ = mask(data, ".hwpx", detect=lambda _: [], vault=Vault())
        with ZipFile(io.BytesIO(copy)) as archive:
            assert _PREVIEW_IMAGE not in archive.namelist() and b"isEmbeded" not in archive.read(
                _HWPX_PACKAGE
            )
        return
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(data, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize(
    ("encoding", "bom", "variant"),
    [
        ("utf-16-le", BOM_UTF16_LE, "canonical"),
        ("utf-16-be", BOM_UTF16_BE, "canonical"),
        ("utf-8", BOM_UTF8, "canonical"),
        ("utf-8", BOM_UTF8, "standalone-image"),
        ("utf-8", BOM_UTF8, "author-metadata"),
    ],
)
def test_hwpx_editor_metadata_and_preview_are_protected(
    encoding: str, bom: bytes, variant: str, office_detectors: tuple[Detector, Detector]
) -> None:
    preview_text = _hwpx_section_text()
    preview = bom + preview_text.encode(encoding)
    source = _hwpx_editor_sample(preview, variant)
    _, structure = office_detectors

    @lru_cache(maxsize=1024)
    def detector(text: str) -> list[tuple[int, int]]:
        with service.DocumentVault({"가상성명": "PER", _PREVIEW_ADDRESS: "ADDR"}) as terms:
            return service._detected_spans(text, terms, use_ner=active_profile()[0] is not None)

    vault = Vault()
    copy, report = mask(source, ".hwpx", detect=detector, vault=vault, detect_structure=structure)
    verify(copy, ".hwpx", detect=detector, vault=vault, detect_structure=structure)
    tampered = _with_office_parts(copy, {_PREVIEW: preview})
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(tampered, ".hwpx", detect=detector, vault=vault, detect_structure=structure)
    restored, recovered = restore(copy, ".hwpx", vault=vault)
    assert report.changed >= 4 and report.changed == recovered.changed and recovered.unresolved == 0
    assert _PREVIEW_NAME in vault.entries.values() and _PREVIEW_ADDRESS in vault.entries.values()
    with (
        ZipFile(io.BytesIO(source)) as input_file,
        ZipFile(io.BytesIO(copy)) as masked,
        ZipFile(io.BytesIO(restored)) as result,
    ):
        _assert_no_private_zip_text(
            masked,
            (
                _HWPX_AUTHOR,
                _HWPX_SAVER,
                "first-fiction",
                "last-fiction",
                _PREVIEW_NAME,
                "가상성명",
                "성명",
                _PREVIEW_ADDRESS,
                "세종대로",
                "9999",
            ),
        )
        for archive in (masked, result):
            assert _PREVIEW_IMAGE not in archive.namelist()
            if _PREVIEW_IMAGE in input_file.namelist():
                image = input_file.read(_PREVIEW_IMAGE)
                assert all(image not in archive.read(name) for name in archive.namelist())
            for name in ("META-INF/container.xml", _HWPX_PACKAGE, "META-INF/manifest.xml"):
                if name in archive.namelist():
                    xml = archive.read(name)
                    assert b"PrvImage" not in xml and b"preview-image" not in xml
            package = etree.fromstring(archive.read(_HWPX_PACKAGE))
            assert [entry.get("name") for entry in package.findall(f".//{{{_OPF_NS}}}meta")] == [
                "generator",
                "kordoc-layout",
            ]
            assert _PREVIEW_PUBLIC.encode() in archive.read("Contents/section0.xml")
        masked_preview = masked.read(_PREVIEW)
        assert masked_preview.startswith(bom)
        assert (
            masked_preview[len(bom) :]
            .decode(encoding)
            .startswith(_PREVIEW_PUBLIC + "\r\n[FILE_PII_")
        )
        assert result.read(_PREVIEW) == input_file.read(_PREVIEW) == preview
        input_section = etree.fromstring(input_file.read("Contents/section0.xml"))
        result_section = etree.fromstring(result.read("Contents/section0.xml"))
        assert list(result_section.itertext()) == list(input_section.itertext())


@pytest.mark.parametrize(
    "variant", ["missing-image", "external", "spine-reference", "nested-metadata"]
)
def test_hwpx_rejects_invalid_editor_metadata_or_preview_references(variant: str) -> None:
    sample = _hwpx_editor_sample(b"Public notice", variant)
    vault = Vault()
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(sample, ".hwpx", detect=lambda _: [], vault=vault)
    assert not vault.entries


@pytest.mark.parametrize(
    "preview",
    [
        BOM_UTF16_LE + b"\x00",
        BOM_UTF16_BE + b"\xd8\x00",
        BOM_UTF16_LE + BOM_UTF8 + b"A",
        BOM_UTF16_LE + "Public\x01".encode("utf-16-le"),
        b"\xff\x00\xff",
        BOM_UTF16_BE + b"\xff\xfe",
    ],
)
def test_hwpx_rejects_unknown_or_invalid_preview_encodings(preview: bytes) -> None:
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    vault = Vault()
    with pytest.raises(FileProtectionError, match="검사할 수 없는"):
        mask(
            _with_office_parts(data, {_PREVIEW: preview}), ".hwpx", detect=lambda _: [], vault=vault
        )
    assert not vault.entries


def test_hwpx_preview_rejects_utf32_explicitly() -> None:
    data = (_FIXTURES / "notice.hwpx").read_bytes()
    with pytest.raises(FileProtectionError, match="UTF-32"):
        mask(
            _with_office_parts(data, {_PREVIEW: BOM_UTF32_LE + "Public".encode("utf-32-le")}),
            ".hwpx",
            detect=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le", "utf-16-be"])
def test_hwpx_bomless_preview_roundtrip(encoding: str) -> None:
    preview = "공개 공지 010-0000-9876!! ".encode(encoding)
    assert len(preview) % 2 == 0
    data = _with_office_parts(_hwpx_sample(), {_PREVIEW: preview})
    vault = Vault()
    copy, _ = mask(data, ".hwpx", detect=_find, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        assert "[FILE_PII_" in archive.read(_PREVIEW).decode(encoding)
    returned, _ = restore(copy, ".hwpx", vault=vault)
    with ZipFile(io.BytesIO(returned)) as archive:
        assert archive.read(_PREVIEW) == preview


@pytest.mark.parametrize("bom", [b"", BOM_UTF8])
@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be"])
@pytest.mark.parametrize("tail", [b"", b"!"])
def test_hwpx_alternate_preview_scans_marker_and_forced_term(
    bom: bytes, encoding: str, tail: bytes
) -> None:
    raw = "곂냕볈".encode("utf-16-le")
    assert raw.decode("utf-8") != raw.decode(encoding)
    term = raw.decode(encoding)
    data = _with_office_parts(_hwpx_sample(), {_PREVIEW: bom + raw + tail})

    def detect(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(re.escape(term), text)]

    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".hwpx", detect=detect, vault=Vault())

    source = _hwpx_editor_sample(bom + raw + tail)
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(
                    _HWPX_AUTHOR.encode(), term.encode()
                ),
            },
        )
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("bom", [BOM_UTF16_LE, BOM_UTF16_BE])
def test_hwpx_alternate_utf8_view_scans_utf16_preview(bom: bytes) -> None:
    data = _with_office_parts(_hwpx_sample(), {_PREVIEW: bom + b"Zorvani!"})

    def detect(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer("Zorvani", text)]

    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        mask(data, ".hwpx", detect=detect, vault=Vault())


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
def modern_office_sample(
    request: pytest.FixtureRequest, workbook_with_empty_core_authors: bytes
) -> tuple[str, bytes, dict[str, bytes]]:
    suffix = "." + request.param
    workbook = workbook_with_empty_core_authors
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
    data = _hwpx_sample()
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
    value: str, office_detectors: tuple[Detector, Detector], workbook_with_empty_core_authors: bytes
) -> None:
    data = workbook_with_empty_core_authors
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
    office_detectors: tuple[Detector, Detector], gap: str, workbook_with_empty_core_authors: bytes
) -> None:
    data = workbook_with_empty_core_authors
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
    office_detectors: tuple[Detector, Detector], workbook_with_empty_core_authors: bytes
) -> None:
    data = workbook_with_empty_core_authors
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
    cell_type: str,
    office_detectors: tuple[Detector, Detector],
    workbook_with_empty_core_authors: bytes,
) -> None:
    data = workbook_with_empty_core_authors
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


def test_workbook_grouped_numeric_cell_still_protects_a_structured_identifier(
    office_detectors: tuple[Detector, Detector], workbook_with_empty_core_authors: bytes
) -> None:
    data = workbook_with_empty_core_authors
    name = "xl/worksheets/sheet1.xml"
    with ZipFile(io.BytesIO(data)) as source:
        sheet = source.read(name)
    data = _with_office_parts(data, {name: sheet.replace(b">12000<", b">9001011234567<")})
    detector, structure_detector = office_detectors
    vault = Vault()
    prepared, _ = restore(data, ".xlsx", vault=Vault())
    copy, report = mask(
        data, ".xlsx", detect=detector, vault=vault, detect_structure=structure_detector
    )
    assert report.changed == 1
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _xlsx_cell_value(restored, "B4") == _xlsx_cell_value(prepared, "B4")
    assert _xlsx_cell_value(restored, "C4")[1] is None


def test_hwpx_blocks_private_values_from_uneditable_metadata(
    office_detectors: tuple[Detector, Detector],
) -> None:
    data = _hwpx_sample()
    part = "Contents/content.hpf"
    with ZipFile(io.BytesIO(data)) as source:
        package = source.read(part)
    data = _with_office_parts(
        data,
        {
            part: package.replace(
                b"</opf:metadata>",
                b'<opf:meta name="unlisted-owner" content="owner@example.test"/></opf:metadata>',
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
        (".xlsx", None),
        (".hwpx", _hwpx_sample()),
    ],
)
def test_same_format_pseudonyms_roundtrip(
    suffix: str, data: bytes | None, workbook_with_empty_core_authors: bytes
) -> None:
    if data is None:
        data = workbook_with_empty_core_authors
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


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("suffix", "pinned"), [("docx", False), ("hwpx", False), ("xlsx", False), ("xlsx", True)]
)
async def test_editor_file_copy_leaves_stored_origin_and_approved_workbook_unchanged(
    suffix: str,
    pinned: bool,
    protected_room,
    sqlite_db_path,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    office_copy_verifier,
) -> None:
    client, room, *_ = protected_room
    room_url = f"/api/v1/conversations/{room.id}"
    if pinned:
        request.getfixturevalue("pinned_ner_manifest")
    else:
        monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
        monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
        monkeypatch.setattr(service, "ner_spans", lambda _: [])
    book = (_FIXTURES / "master.xlsx").read_bytes()
    uploaded = await client.post(
        "/api/v1/files/upload",
        files={
            "file": (
                "master.xlsx",
                book,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    workbook = uploaded.json()["id"]
    edit = await client.post(
        f"{room_url}/documents/workbooks/{workbook}/edits",
        json={
            "base_version_id": workbook,
            "changes": [{"sheet": "Sheet1", "cell": "B4", "value": 15000}],
        },
    )
    assert edit.status_code == 201, edit.text
    run = edit.json()
    run_url = f"{room_url}/documents/runs/{run['id']}"
    approved = await client.post(f"{run_url}/approve", json={"base_version_id": workbook})
    assert approved.status_code == 200, approved.text
    confirmed_url = f"{run_url}/approved-file"
    confirmed = await client.get(confirmed_url)
    assert confirmed.status_code == 200, confirmed.text
    assert sha256(confirmed.content).digest() != sha256(book).digest()
    if suffix == "docx":
        data = _word_people_sample()
    elif suffix == "hwpx":
        data = _hwpx_editor_sample(BOM_UTF16_LE + _hwpx_section_text().encode("utf-16-le"))
    else:
        data = _xlsx_optional_sample(book, (_XLSX_THUMB, _XLSX_METADATA, _XLSX_LABEL), "cm")

    async def skip_preview(*_: object) -> None:
        return None

    monkeypatch.setattr(FileUploadService, "parse_content", skip_preview)
    mime = {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "hwpx": "application/hwp+zip",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }[suffix]
    attachment = await client.post(
        "/api/v1/files/upload", files={"file": (f"original.{suffix}", data, mime)}
    )
    assert attachment.status_code == 201, attachment.text
    attachment_id = attachment.json()["id"]
    attachment_url = f"/api/v1/files/{attachment_id}?disposition=attachment"
    original = await client.get(attachment_url)
    assert original.status_code == 200 and original.content == data
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        keys = dict(connection.execute("SELECT id, storage_path FROM chat_files"))
    paths = [
        settings.MEDIA_DIR / keys[file_id.replace("-", "")]
        for file_id in (attachment_id, run["draft_file_id"])
    ]
    hashes = [sha256(path.read_bytes()).digest() for path in paths]
    assert hashes == [sha256(data).digest(), sha256(confirmed.content).digest()]

    async def run_operation(operation: str, content: bytes) -> httpx.Response:
        return await client.post(
            f"{room_url}/file-pseudonyms", json={**_body(operation, content), "format": suffix}
        )

    masked = await run_operation("mask", original.content)
    assert masked.status_code == 200, masked.text
    assert masked.json()["removed_parts"]
    if suffix == "xlsx":
        assert set(masked.json()["removed_parts"]) == {_XLSX_THUMB, _XLSX_LABEL}
    copy = base64.b64decode(masked.json()["data"])
    verified = await run_operation("verify", copy)
    assert verified.status_code == 200, verified.text
    restored = await run_operation("restore", copy)
    assert restored.status_code == 200 and restored.json()["unresolved"] == 0, restored.text
    attachment_after = await client.get(attachment_url)
    assert (
        attachment_after.status_code == 200
        and sha256(attachment_after.content).digest() == hashes[0]
    )
    assert [sha256(path.read_bytes()).digest() for path in paths] == hashes
    uploaded_after = await client.get(f"/api/v1/files/{workbook}?disposition=attachment")
    assert uploaded_after.status_code == 200, uploaded_after.text
    assert sha256(uploaded_after.content).digest() == sha256(book).digest()
    approved_after = await client.get(confirmed_url)
    assert approved_after.status_code == 200, approved_after.text
    assert sha256(approved_after.content).digest() == sha256(confirmed.content).digest()
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        (head,) = connection.execute("SELECT current_file_id FROM workbook_heads").fetchone()
        assert head.replace("-", "") == run["draft_file_id"].replace("-", "")


@pytest.mark.parametrize("operation", ["mask", "verify"])
def test_structure_only_office_still_requires_a_valid_ner_profile(
    operation: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, office_copy_verifier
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
    assert b"[[veilkit:" in copy and phone not in copy
    assert result["filename"] == "가명-사본.txt" and result["changed"] == 1

    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        (ciphertext,) = connection.execute(
            "SELECT ciphertext FROM file_pseudonym_vaults"
        ).fetchone()
        assert ciphertext.startswith("enc:veilkit-v1:")
        token = re.search(rb"\[\[veilkit:[0-9a-f]{32}:1\]\]", copy)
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
async def test_standalone_xlsx_verify_loads_path_terms_from_the_room_keyset(
    protected_room, sqlite_db_path, monkeypatch, office_copy_verifier
) -> None:
    client, room, second, *_ = protected_room
    route = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    other_route = f"/api/v1/conversations/{second.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "_detected_spans", lambda *_, **__: [])
    source = _native_path_workbook(_MAC_SAVE_PATH, repeats=("public-control",))
    result = await client.post(route, json={**_body("mask", source), "format": "xlsx"})
    assert result.status_code == 200, result.text
    assert result.json()["changed"] == 0
    copy = base64.b64decode(result.json()["data"])

    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        row = connection.execute("SELECT ciphertext FROM file_pseudonym_vaults").fetchone()
        assert row is not None and row[0].startswith("enc:veilkit-v1:")
        assert _EDITOR_ACCOUNT not in row[0]
    verified = await client.post(route, json={**_body("verify", copy), "format": "xlsx"})
    assert verified.status_code == 200, verified.text
    rejected = await client.post(
        route, json={**_body("verify", _xlsx_with_residual_account(copy)), "format": "xlsx"}
    )
    assert rejected.status_code == 400 and "absPath" in rejected.json()["error"]["message"]
    assert rejected.json()["error"]["code"] == "FILE_PROTECTION_REJECTED"
    wrong_room = await client.post(other_route, json={**_body("verify", copy), "format": "xlsx"})
    assert wrong_room.status_code == 400 and "absPath" in wrong_room.json()["error"]["message"]


@pytest.mark.anyio
async def test_txt_restore_accepts_owned_legacy_and_multiple_veilkit_keysets(
    protected_room, monkeypatch
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    sources = (b"010-0000-9876", b"010-0000-1234", b"010-0000-7654")
    copies = []
    for enabled, data in zip((False, True, True), sources, strict=True):
        monkeypatch.setattr(service.veilkit_text, "ENABLED", enabled)
        result = await client.post(path, json=_body("mask", data))
        assert result.status_code == 200, result.text
        copies.append(base64.b64decode(result.json()["data"]))
    edited = b" | ".join(copies)
    result = await client.post(path, json=_body("restore", edited))
    assert result.status_code == 200, result.text
    output = result.json()
    assert base64.b64decode(output["data"]) == b" | ".join(sources)
    assert (output["changed"], output["unresolved"]) == (3, 0)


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


def test_office_copy_gate_requires_the_copy_only_matcher(monkeypatch) -> None:
    monkeypatch.setattr(service, "matcher_factory", lambda _suffix: None)
    assert [service._office_copy_checked(s) for s in (".docx", ".hwpx", ".xlsx")] == [False] * 3
    assert all(service._office_copy_checked(s) for s in (".txt", ".md", ".csv"))
    monkeypatch.setattr(service, "matcher_factory", lambda _suffix: object())
    assert all(service._office_copy_checked(s) for s in (".docx", ".hwpx", ".xlsx"))


@pytest.mark.anyio
@pytest.mark.parametrize("fmt", ["docx", "hwpx", "xlsx"])
async def test_office_copy_is_not_issued_without_copy_only_check(
    fmt, protected_room, sqlite_db_path, monkeypatch
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.delenv("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST", raising=False)
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    source = {
        "docx": _docx(),
        "hwpx": _hwpx_sample(),
        "xlsx": _xlsx_with_cells({1: [("A1", "str", _PHONE.decode(), "")]}),
    }[fmt]
    response = await client.post(path, json={**_body("mask", source), "format": fmt})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "FILE_OFFICE_VERIFIER_REQUIRED"
    assert "data" not in response.json() and _PHONE not in response.content
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        assert connection.execute("SELECT count(*) FROM file_pseudonym_vaults").fetchone() == (0,)
    text_copy = await client.post(path, json=_body("mask", _OWNER_SOURCE))
    assert text_copy.status_code == 200
    assert _PHONE not in base64.b64decode(text_copy.json()["data"])


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failure", "code", "message"),
    [
        (FileProtectionError(RESIDUE_ERROR), "FILE_PROTECTION_REJECTED", RESIDUE_ERROR),
        (
            RuntimeError("담당자 정하늘 010-0000-9876"),
            "FILE_PROTECTION_INCOMPLETE",
            "파일 검사를 끝내지 못해 결과 파일을 만들지 않았습니다.",
        ),
    ],
)
async def test_failed_office_inspection_issues_no_copy_and_names_only_the_reason(
    failure,
    code,
    message,
    protected_room,
    sqlite_db_path,
    monkeypatch,
    caplog,
    office_copy_verifier,
) -> None:
    client, room, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(service, "mask", fail)
    monkeypatch.setattr(service, "verify", fail)
    for operation in ("mask", "verify"):
        response = await client.post(path, json={**_body(operation, _docx()), "format": "docx"})
        assert response.status_code == 400 and "data" not in response.json()
        assert response.json()["error"]["code"] == code
        assert response.json()["error"]["message"] == message
        assert "정하늘" not in response.text and _PHONE not in response.content
    assert "정하늘" not in caplog.text and _PHONE.decode() not in caplog.text
    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        assert connection.execute("SELECT count(*) FROM file_pseudonym_vaults").fetchone() == (0,)


def test_detection_timeout_stops_office_copy(monkeypatch, office_copy_verifier) -> None:
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    clock = iter([0.0])
    monkeypatch.setattr(service.time, "monotonic", lambda: next(clock, 16.0))
    vault = Vault()
    with pytest.raises(FileProtectionError, match="시간이 초과"):
        service._operate(
            FileProtectionInput(operation="mask", format="docx", data=""), _docx(), vault, {}
        )
    assert not vault.entries


@pytest.mark.anyio
async def test_veilkit_word_hyphens_are_masked_verified_and_restored(
    protected_room, monkeypatch, office_copy_verifier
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


def _xlsx_catalogue_sample(part: str, element_path: str, key: str, value: str) -> bytes:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(data)) as source:
        root = etree.fromstring(source.read(part))
    node = root
    for element in element_path.split("/"):
        tag = element if element.startswith("{") else _X + element
        child = node.find(tag)
        node = child if child is not None else etree.SubElement(node, tag)
    if key == "#text":
        node.getparent().set("t", "n")
        node.text = value
    else:
        node.set(key, value)
        if key == "t" and value == "n":
            node.find(_X + "v").text = "42"
    return _with_office_parts(data, {part: etree.tostring(root)})


@pytest.mark.parametrize(
    ("part", "element", "key", "value"),
    [
        ("xl/workbook.xml", "fileVersion", "rupBuild", "27928"),
        ("xl/workbook.xml", "workbookPr", "defaultThemeVersion", "166925"),
        ("xl/workbook.xml", "bookViews/workbookView", "windowWidth", "40960"),
        ("xl/workbook.xml", "bookViews/workbookView", "windowHeight", "25600"),
        ("xl/workbook.xml", "bookViews/workbookView", "tabRatio", "378"),
        ("xl/workbook.xml", "bookViews/workbookView", "xWindow", "-483"),
        ("xl/workbook.xml", "calcPr", "calcId", "191029"),
        ("xl/workbook.xml", "calcPr", "fullCalcOnLoad", "true"),
        ("xl/workbook.xml", "calcPr", "calcMode", "autoNoTable"),
        ("xl/styles.xml", "fonts/font/color", "rgb", "FFC0C0C0"),
        ("xl/styles.xml", "fonts/font/color", "theme", "10"),
        ("xl/styles.xml", "fonts/font/color", "indexed", "63"),
        ("xl/styles.xml", "fills/fill/patternFill/fgColor", "tint", "-0.19843787"),
        ("xl/styles.xml", "tableStyles", "defaultPivotStyle", "PivotStyleLight16"),
        (_SHEET, "dimension", "ref", "A1:XFD1048576"),
        (_SHEET, "sheetPr/tabColor", "rgb", "FFC0C0C0"),
        (_SHEET, "cols/col", "width", "8.7109375"),
        (_SHEET, "cols/col", "max", "16384"),
        (_SHEET, "sheetFormatPr", "defaultColWidth", "9.283589"),
        (_SHEET, "sheetFormatPr", "defaultRowHeight", "13.55"),
        (_SHEET, "sheetData/row", "ht", "14.25"),
        (_SHEET, "sheetViews/sheetView/selection", "activeCell", "AA928"),
        (_SHEET, "sheetData/row/c", "t", "n"),
        (_SHEET, "sheetData/row/c/v", "#text", "27.999999999999996"),
    ],
)
def test_xlsx_catalogue_values_use_the_rules_detector(
    part: str, element: str, key: str, value: str
) -> None:
    source = _xlsx_catalogue_sample(part, element, key, value)
    observed = []

    def general_ner(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == value else []

    def structured_rules(text: str) -> list[tuple[int, int]]:
        observed.append(text)
        return []

    vault = Vault()
    data, _ = mask(
        source, ".xlsx", detect=general_ner, detect_structure=structured_rules, vault=vault
    )
    verify(data, ".xlsx", detect=general_ner, detect_structure=structured_rules, vault=vault)
    assert value in observed
    assert not vault.entries


@pytest.mark.parametrize(
    ("part", "element", "key", "value"),
    [
        ("xl/workbook.xml", "fileVersion", "rupBuild", ""),
        ("xl/workbook.xml", "fileVersion", "rupBuild", "\uff12\uff17\uff19\uff12\uff18"),
        ("xl/workbook.xml", "fileVersion", "rupBuild", "27928 "),
        ("xl/workbook.xml", "bookViews/workbookView", "windowWidth", "2147483648"),
        ("xl/workbook.xml", "bookViews/workbookView", "tabRatio", "1001"),
        ("xl/workbook.xml", "bookViews/workbookView", "yWindow", "-2147483649"),
        ("xl/workbook.xml", "calcPr", "calcMode", "AUTO"),
        ("xl/workbook.xml", "calcPr", "fullCalcOnLoad", "on"),
        ("xl/styles.xml", "fonts/font/color", "rgb", "FFC0C0C"),
        ("xl/styles.xml", "fonts/font/color", "theme", "12"),
        ("xl/styles.xml", "fonts/font/color", "indexed", "66"),
        ("xl/styles.xml", "cellXfs/xf", "numFmtId", "164"),
        (_SHEET, "dimension", "ref", "XFE1"),
        (_SHEET, "dimension", "ref", "A1:XFD1048577"),
        (_SHEET, "dimension", "ref", "XFD1:A1"),
        (_SHEET, "dimension", "ref", "Other!A1:A2"),
        (_SHEET, "cols/col", "min", "16385"),
        (_SHEET, "cols/col", "width", "256"),
        (_SHEET, "cols/col", "width", "NaN"),
        (_SHEET, "sheetFormatPr", "defaultColWidth", "65536"),
        (_SHEET, "sheetFormatPr", "defaultRowHeight", "-1"),
        (_SHEET, "sheetData/row/c", "s", "65490"),
        (_SHEET, "sheetData/row/c", "r", "A1048576"),
        (_SHEET, "sheetData/row/c", "t", "text"),
        (_SHEET, "sheetData/row/c/v", "#text", "INF"),
    ],
)
def test_xlsx_catalogue_rejects_invalid_values_in_mask_and_verify(
    part: str, element: str, key: str, value: str
) -> None:
    source = _xlsx_catalogue_sample(part, element, key, value)
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError, match="SpreadsheetML"):
            operation(source, ".xlsx", detect=_find, vault=Vault())


@pytest.mark.parametrize(
    ("part", "element", "key"),
    [
        ("xl/workbook.xml", "workbookPr/fileVersion", "rupBuild"),
        ("xl/workbook.xml", "fileVersion", "{urn:example:untrusted}rupBuild"),
        ("xl/workbook.xml", "definedNames/definedName", "name"),
        ("xl/workbook.xml", "sheets/sheet", "name"),
    ],
)
def test_xlsx_catalogue_never_reclassifies_unlisted_values(
    part: str, element: str, key: str
) -> None:
    marker = "27928"
    source = _xlsx_catalogue_sample(part, element, key, marker)

    def general_ner(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == marker else []

    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(source, ".xlsx", detect=general_ner, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize(
    ("part", "element", "key", "value", "term"),
    [
        ("xl/workbook.xml", "fileVersion", "rupBuild", "92792", "92792"),
        ("xl/workbook.xml", "bookViews/workbookView", "windowWidth", "01000009876", None),
        (_SHEET, "sheetData/row/c/v", "#text", "01000009876", None),
        (_SHEET, "sheetData/row/c/v", "#text", "9001011234567", None),
        (_SHEET, "sheetData/row/c/v", "#text", "9.001011234567E12", None),
        (_SHEET, "sheetData/row/c/v", "#text", "+000123456", "123456"),
    ],
)
def test_xlsx_catalogue_keeps_product_rules_and_room_terms(
    part: str, element: str, key: str, value: str, term: str | None, pinned_ner_manifest: None
) -> None:
    source = _xlsx_catalogue_sample(part, element, key, value)
    vault = Vault()
    terms = {term: "TERM"} if term is not None else {}
    if key == "#text":
        copy, report = service._operate(
            FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, terms
        )
        assert copy and report.changed == 1
        service._operate(
            FileProtectionInput(operation="verify", format="xlsx", data=""), copy, vault, terms
        )
        source, _ = restore(source, ".xlsx", vault=Vault())
        assert _xlsx_cell_value(restore(copy, ".xlsx", vault=vault)[0], "A1") == ("n", value)
        with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
            service._operate(
                FileProtectionInput(operation="verify", format="xlsx", data=""),
                source,
                vault,
                terms,
            )
        return
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        service._operate(
            FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, terms
        )
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        service._operate(
            FileProtectionInput(operation="verify", format="xlsx", data=""), source, vault, terms
        )
    assert not vault.entries


def _workbook_revision_sample(*, revision_id: str = "1", document_id: str | None = None) -> bytes:
    revision = "http://schemas.microsoft.com/office/spreadsheetml/2014/revision"
    revision10 = "http://schemas.microsoft.com/office/spreadsheetml/2016/revision10"
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        root = _office_sample_root(
            archive.read("xl/workbook.xml"), {"xr": revision, "xr10": revision10}
        )
    node = etree.SubElement(root, f"{{{revision}}}revisionPtr")
    node.set("revIDLastSave", revision_id)
    node.set("documentId", document_id or "8_{ABFEFDDA-BFBA-4AAE-BAEE-EEBDDAFEAACE}")
    node.set(f"{{{revision10}}}uidLastSave", "{00000000-0000-0000-0000-000000000000}")
    return _with_office_parts(source, {"xl/workbook.xml": etree.tostring(root)})


def test_xlsx_catalogue_discards_the_known_non_excel_revision_record(
    pinned_ner_manifest: None,
) -> None:
    source = _workbook_revision_sample()
    vault = Vault()
    copy, report = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy
    assert report.removed_parts == ("xl/workbook.xml#revisionPtr",)
    service._operate(
        FileProtectionInput(operation="verify", format="xlsx", data=""), copy, vault, {}
    )
    restored, _ = service._operate(
        FileProtectionInput(operation="restore", format="xlsx", data=""), copy, vault, {}
    )
    assert restored
    assert not vault.entries
    for data in (copy, restored):
        with ZipFile(io.BytesIO(data)) as archive:
            _assert_no_private_zip_text(archive, ("revisionPtr", "ABFEFDDA", "EEBDDAFEAACE"))


@pytest.mark.parametrize(
    "repeated", ["ABFEFDDA", "EEBDDAFEAACE", "ABFEFDDABFBA4AAEBAEEEEBDDAFEAACE"]
)
def test_xlsx_catalogue_blocks_repeated_revision_markers_in_immutable_metadata(
    repeated: str,
) -> None:
    source = _workbook_revision_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read("xl/workbook.xml"))
        root.find(f"{_X}sheets/{_X}sheet").set("name", repeated)
    source = _with_office_parts(source, {"xl/workbook.xml": etree.tostring(root)})
    with pytest.raises(FileProtectionError):
        mask(source, ".xlsx", detect=_find, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize("revision_id", ["9001011234567", "01000009876"])
def test_xlsx_catalogue_blocks_telephone_and_resident_numbers_in_unsigned_long(
    revision_id: str, pinned_ner_manifest: None
) -> None:
    source = _workbook_revision_sample(revision_id=revision_id)
    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        service._operate(
            FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
        )


def _xlsx_with_cells(
    rows: dict[int, list[tuple[str, str, str, str]]], merges: tuple[str, ...] = ()
) -> bytes:
    data = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(data)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
    sheet_data = sheet.find(_X + "sheetData")
    sheet_data.clear()
    previous_merges = sheet.find(_X + "mergeCells")
    if previous_merges is not None:
        sheet.remove(previous_merges)
    for row_id, cells in sorted(rows.items()):
        row = etree.SubElement(sheet_data, _X + "row", r=str(row_id))
        for address, kind, value, formula in cells:
            cell = etree.SubElement(row, _X + "c", r=address, t=kind)
            if formula:
                etree.SubElement(cell, _X + "f").text = formula
            etree.SubElement(cell, _X + "v").text = value
    if merges:
        group = etree.SubElement(sheet, _X + "mergeCells", count=str(len(merges)))
        for span in merges:
            etree.SubElement(group, _X + "mergeCell", ref=span)
    return _with_office_parts(data, {_SHEET: etree.tostring(sheet)})


@pytest.mark.parametrize(
    "value",
    [
        "105153123456",
        "901014123456",
        "712254234567",
        "308313456789",
        "2294123456",
        "503154123456",
        "9001011234567",
        "912253123456",
        "101014123456",
        "612014123456",
        "1013123456",
        "105157123456",
        "111234567890",
    ],
)
@pytest.mark.parametrize("header", ["견적", "주민등록번호"])
def test_xlsx_masks_numeric_identity_with_lost_zeros(
    value: str, header: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells({1: [("A1", "str", header, "")], 2: [("A2", "n", value, "")]})
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy and _xlsx_cell_value(copy, "A2")[0] == "str"
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _xlsx_cell_value(restored, "A2") == ("n", value)


@pytest.mark.parametrize(
    "value",
    [
        "12000000",
        "100000000000",
        "20261201",
        "123456789012",
        "203199012345",
        "3012123456",
        "10301234567",
        "105151123456",
        "10500000000",
        "7312345678",
        "931234567890",
        "31555123",
        "45291",
    ],
)
def test_xlsx_keeps_public_amounts_dates_and_invalid_registration_shapes(
    value: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells({2: [("A2", "n", value, "")]})
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
    )
    assert _xlsx_cell_value(copy, "A2") == ("n", value)


@pytest.mark.parametrize(
    ("value", "header"),
    [
        ("3012123456", "주민 등록 번호"),
        ("105151123456", "RRN"),
        ("10500000000", "전화 번호"),
        ("10500000000", "Contact phone"),
        ("931234567890", "운전면허 번호"),
        ("931234567890", "Driver's license"),
        ("780123456789", "통장 번호"),
    ],
)
def test_xlsx_number_labels_keep_broader_detection(
    value: str, header: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells({1: [("A1", "str", header, "")], 45: [("A45", "n", value, "")]})
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert _xlsx_cell_value(copy, "A45")[0] == "str"
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _xlsx_cell_value(restored, "A45") == ("n", value)


@pytest.mark.parametrize(
    "value",
    [
        "1012345678",
        "1098765432",
        "111234567",
        "1612345678",
        "21234567",
        "212345678",
        "315551234",
        "645551234",
        "7012345678",
        "805551234",
        "5051234567",
        "821012345678",
        "8201012345678",
    ],
)
def test_xlsx_strict_phone_rules_preserve_valid_prefix_and_length_pairs(
    value: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells({4: [("B4", "n", value, "")]})
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert _xlsx_cell_value(copy, "B4")[0] == "str"
    restored, _ = restore(copy, ".xlsx", vault=vault)
    assert _xlsx_cell_value(restored, "B4") == ("n", value)


def test_xlsx_keeps_sum_cache_for_amounts_outside_identifier_shapes(
    pinned_ner_manifest: None,
) -> None:
    source = _xlsx_with_cells(
        {
            4: [
                ("A4", "n", "10000000000", ""),
                ("B4", "n", "500000000", ""),
                ("D4", "n", "10500000000", "SUM(A4:B4)"),
            ]
        }
    )
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
    )
    assert _xlsx_cell_value(copy, "A4") == ("n", "10000000000")
    assert _xlsx_cell_value(copy, "D4") == ("n", "10500000000")
    with ZipFile(io.BytesIO(copy)) as archive:
        assert b"SUM(A4:B4)" in archive.read(_SHEET)


@pytest.mark.parametrize("formula", ["SUM(A4:B4)", "SUM($A4,$B$4)"])
def test_xlsx_sum_uses_numeric_pseudonyms_and_restores_inputs(pinned_ner_manifest, formula) -> None:
    values = {"A4": "105153123456", "B4": "1012345678"}
    source = _xlsx_with_cells(
        {
            4: [
                *((addr, "n", value, "") for addr, value in values.items()),
                ("D4", "n", "1012345678", formula),
            ]
        }
    )
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy
    for addr in values:
        assert _xlsx_cell_value(copy, addr) == ("n", "1")
    assert _xlsx_cell_value(copy, "D4")[1] is None
    service._operate(
        FileProtectionInput(operation="verify", format="xlsx", data=""), copy, vault, {}
    )
    with pytest.raises(FileProtectionError):
        service._operate(
            FileProtectionInput(operation="verify", format="xlsx", data=""), copy, Vault(), {}
        )
    restored, report = restore(copy, ".xlsx", vault=vault)
    assert report.unresolved == 0
    for addr, value in values.items():
        assert _xlsx_cell_value(restored, addr) == ("n", value)
    with ZipFile(io.BytesIO(copy)) as archive:
        root = etree.fromstring(archive.read(_SHEET))
    for addr, original in values.items():
        cell = root.find(f".//{_X}c[@r='{addr}']")
        token = next(key for key, value in vault.entries.items() if value == original)
        assert cell.findtext(_X + "f") == f'COUNTA("{token}")'
    subtotal = root.find(f".//{_X}c[@r='D4']")
    etree.SubElement(subtotal, _X + "v").text = "2"
    resaved = _with_office_parts(copy, {_SHEET: etree.tostring(root)})
    restored, _ = restore(resaved, ".xlsx", vault=vault)
    assert _xlsx_cell_value(restored, "D4")[1] is None
    assert _xlsx_cell_value(restored, "A4") == ("n", values["A4"])
    cell.find(_X + "v").text = "67"
    tampered = _with_office_parts(copy, {_SHEET: etree.tostring(root)})
    with pytest.raises(FileProtectionError):
        verify(tampered, ".xlsx", detect=_find, vault=vault)


@pytest.mark.parametrize(
    "value,header,expected_kind",
    [
        ("3109999999", "금액", "n"),
        ("3109999999", "전화", "str"),
        ("3119999999", "금액", "str"),
        ("8099999999", "금액", "n"),
        ("8099999999", "연락처", "str"),
    ],
)
def test_xlsx_inferred_phone_uses_subscriber_exchange_and_toll_free_length(
    pinned_ner_manifest, value, header, expected_kind
) -> None:
    source = _xlsx_with_cells({1: [("A1", "str", header, "")], 2: [("A2", "n", value, "")]})
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
    )
    assert _xlsx_cell_value(copy, "A2")[0] == expected_kind


@pytest.mark.parametrize(
    ("inputs", "formula", "cached"),
    [
        ([("A4", "n", "900101", ""), ("B4", "n", "1234567", "")], 'A4&"-"&B4', "900101-1234567"),
        ([("A4", "n", "10", ""), ("B4", "n", "12345678", "")], "A4*100000000+B4", "1012345678"),
        (
            [("A4", "str", "010", ""), ("B4", "n", "1234", ""), ("C4", "n", "5678", "")],
            "A4&B4&C4",
            "01012345678",
        ),
        ([("A4", "n", "01012345678", "")], 'INDIRECT("A4")', "01012345678"),
        ([("A4", "n", "01012345678", "")], "OFFSET(A4,0,0)", "01012345678"),
    ],
)
def test_xlsx_sensitive_cache_blocks_unmasked_or_dynamic_formula_inputs(
    inputs: list[tuple[str, str, str, str]], formula: str, cached: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells({4: [*inputs, ("D4", "str", cached, formula)]})
    with pytest.raises(FileProtectionError):
        service._operate(
            FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
        )


@pytest.mark.parametrize("formula", ["B4", "SUM(A4:B4)"])
def test_xlsx_sensitive_cache_clears_when_all_reference_inputs_are_masked(
    formula: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_with_cells(
        {
            4: [
                ("A4", "n", "105153123456", ""),
                ("B4", "n", "1012345678", ""),
                ("D4", "n", "1012345678", formula),
            ]
        }
    )
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy and _xlsx_cell_value(copy, "D4")[1] is None
    with ZipFile(io.BytesIO(copy)) as archive:
        assert (
            etree.fromstring(archive.read("xl/workbook.xml"))
            .find(_X + "calcPr")
            .get("fullCalcOnLoad")
            == "1"
        )
    service._operate(
        FileProtectionInput(operation="verify", format="xlsx", data=""), copy, vault, {}
    )


@pytest.mark.parametrize(
    ("head", "merges", "row", "column"),
    [
        ({1: [("A1", "str", "입금 계좌", "")]}, ("A1:C1",), 2, "B"),
        (
            {1: [("A1", "str", "예금 정보 (계좌)", "")], 2: [("B2", "str", "번호", "")]},
            ("A1:C1",),
            3,
            "B",
        ),
        ({9: [("B9", "str", "통장번호", "")]}, (), 60, "B"),
        ({9: [("B9", "str", "A/C No", "")]}, (), 60, "B"),
        ({9: [("B9", "str", "Bank No", "")]}, (), 60, "B"),
        ({4: [("F4", "str", "계 좌 번호", "")]}, (), 4, "B"),
        ({4: [("A4", "str", "계좌번호", "")]}, (), 4, "F"),
        ({1: [("B1", "str", "계좌번호", '"계좌번호"')]}, (), 60, "B"),
    ],
)
@pytest.mark.parametrize("value", ["110123456789", "780123456789"])
def test_xlsx_account_headers_include_merged_stacked_and_distant_labels(
    head: dict[int, list[tuple[str, str, str, str]]],
    merges: tuple[str, ...],
    row: int,
    column: str,
    value: str,
    pinned_ner_manifest: None,
) -> None:
    address = f"{column}{row}"
    cells = [*head.get(row, []), (address, "n", value, "")]
    source = _xlsx_with_cells({**head, row: sorted(cells, key=lambda cell: cell[0])}, merges)
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
    )
    assert copy and _xlsx_cell_value(copy, address)[0] == "str"


@pytest.mark.parametrize("identifier", ["author@example.test", "8_{ABFEFDDA}"])
def test_xlsx_catalogue_rejects_unsupported_revision_shape(identifier: str) -> None:
    source = _workbook_revision_sample(document_id=identifier)
    with pytest.raises(FileProtectionError, match="SpreadsheetML"):
        mask(source, ".xlsx", detect=_find, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize(
    "child_uri", ["http://schemas.microsoft.com/office/spreadsheetml/2009/9/main", "urn:wrong"]
)
def test_xlsx_catalogue_scopes_extension_ids_to_the_declared_child(child_uri: str) -> None:
    part = "xl/styles.xml"
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read(part))
    ext_list = etree.SubElement(root, _X + "extLst")
    ext = etree.SubElement(ext_list, _X + "ext")
    uri = "{EB79DEF2-80B8-43e5-95BD-54CBDDF9020C}"
    ext.set("uri", uri)
    etree.SubElement(ext, f"{{{child_uri}}}slicerStyles").set(
        "defaultSlicerStyle", "SlicerStyleLight1"
    )
    source = _with_office_parts(source, {part: etree.tostring(root)})

    def general_ner(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == uri else []

    if child_uri == "urn:wrong":
        with pytest.raises(FileProtectionError, match="SpreadsheetML"):
            mask(source, ".xlsx", detect=general_ner, detect_structure=_find, vault=Vault())
    else:
        data, _ = mask(source, ".xlsx", detect=general_ner, detect_structure=_find, vault=Vault())
        verify(data, ".xlsx", detect=general_ner, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize(
    "value",
    [
        "1012345678",
        "1098765432",
        "212345678",
        "315551234",
        "7012345678",
        "821012345678",
        "8201012345678",
        "4111111111111111",
        "900101.1234567",
    ],
)
def test_xlsx_numeric_identifier_is_masked_and_restored_as_number(
    value: str, pinned_ner_manifest: None
) -> None:
    source = _xlsx_catalogue_sample(_SHEET, "sheetData/row/c/v", "#text", value)
    source, _ = restore(source, ".xlsx", vault=Vault())
    mask_request = FileProtectionInput(operation="mask", format="xlsx", data="")
    verify_request = FileProtectionInput(operation="verify", format="xlsx", data="")
    vault = Vault()
    copy, report = service._operate(mask_request, source, vault, {})
    assert copy and report.changed == 1
    with ZipFile(io.BytesIO(copy)) as archive:
        assert value.encode() not in archive.read(_SHEET)
    service._operate(verify_request, copy, vault, {})
    with pytest.raises(FileProtectionError):
        service._operate(verify_request, copy, Vault(), {})
    with pytest.raises(FileProtectionError):
        service._operate(verify_request, source, Vault(), {})
    assert _xlsx_cell_value(restore(copy, ".xlsx", vault=vault)[0], "A1") == ("n", value)


def test_xlsx_numeric_ordinary_seven_digit_value_is_preserved(pinned_ner_manifest: None) -> None:
    source = _xlsx_catalogue_sample(_SHEET, "sheetData/row/c/v", "#text", "1234567")
    source, _ = restore(source, ".xlsx", vault=Vault())
    copy, report = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
    )
    assert copy == source and report.changed == 0


@pytest.mark.parametrize("value", ["1012345678", "21234567"])
def test_xlsx_telephone_in_typed_window_width_is_blocked(
    pinned_ner_manifest: None, value: str
) -> None:
    source = _xlsx_catalogue_sample(
        "xl/workbook.xml", "bookViews/workbookView", "windowWidth", value
    )
    source, _ = restore(source, ".xlsx", vault=Vault())
    for op in ("mask", "verify"):
        with pytest.raises(FileProtectionError):
            service._operate(
                FileProtectionInput(operation=op, format="xlsx", data=""), source, Vault(), {}
            )


def test_xlsx_catalogue_verify_rejects_unremoved_revision_record() -> None:
    source, _ = restore(_workbook_revision_sample(), ".xlsx", vault=Vault())
    with pytest.raises(FileProtectionError, match=r"\[xl/workbook\.xml#revisionPtr\]"):
        verify(source, ".xlsx", detect=_find, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize("unsupported", [False, True])
def test_xlsx_custom_numeric_display_applies_protection(
    unsupported: bool, pinned_ner_manifest: None
) -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        styles = etree.fromstring(archive.read("xl/styles.xml"))
        sheet = etree.fromstring(archive.read(_SHEET))
    fmt = etree.SubElement(styles.find(_X + "numFmts"), _X + "numFmt")
    fmt.set("numFmtId", "164")
    fmt.set("formatCode", "[Red]000-0000-0000" if unsupported else "000-0000-0000")
    styles.find(f"{_X}cellXfs/{_X}xf[3]").set("numFmtId", "164")
    sheet.find(f".//{_X}c[@r='B3']/{_X}v").text = "계좌번호"
    sheet.find(f".//{_X}c[@r='B4']/{_X}v").text = "1234567"
    source = _with_office_parts(
        source, {"xl/styles.xml": etree.tostring(styles), _SHEET: etree.tostring(sheet)}
    )
    source, _ = restore(source, ".xlsx", vault=Vault())
    vault = Vault()
    request = FileProtectionInput(operation="mask", format="xlsx", data="")
    if unsupported:
        with pytest.raises(FileProtectionError, match="표시 서식"):
            mask(source, ".xlsx", detect=_find, detect_structure=_find, vault=vault)
        return
    copy, report = service._operate(request, source, vault, {})
    assert copy and report.changed == 1
    assert _xlsx_cell_value(restore(copy, ".xlsx", vault=vault)[0], "B4") == (None, "1234567")


@pytest.mark.parametrize(
    ("part", "element", "key", "value"),
    [
        ("xl/workbook.xml", "sheets/sheet", "sheetId", "499"),
        ("xl/styles.xml", "borders/border/left", "style", "mediumDashDotDot"),
        ("xl/styles.xml", "dxfs/dxf/fill/patternFill/bgColor", "rgb", "FFFFC7CE"),
        ("xl/styles.xml", "borders/border/right/color", "tint", "-0.24994659260841701"),
        ("xl/styles.xml", "cellXfs/xf/alignment", "textRotation", "255"),
        (_SHEET, "sheetData/row", "spans", "1:11"),
        (_SHEET, "sheetViews/sheetView", "zoomScale", "367"),
        (_SHEET, "sheetViews/sheetView/selection", "sqref", "B12:G30 C7"),
        (_SHEET, "mergeCells/mergeCell", "ref", "C24:C77"),
        (_SHEET, "pageMargins", "left", "0.39370078740157483"),
        (_SHEET, "pageSetup", "horizontalDpi", "300"),
        (_SHEET, "pageSetup", "scale", "0000"),
        (_SHEET, "sheetViews/sheetView", "zoomScaleNormal", "115"),
        (_SHEET, "cols/col", "bestFit", "false"),
        (_SHEET, "sheetData/row", "outlineLevel", "7"),
    ],
)
def test_xlsx_catalogue_r1_additions_use_only_structured_checks(
    part: str, element: str, key: str, value: str
) -> None:
    source = _xlsx_catalogue_sample(part, element, key, value)

    def general(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == value else []

    data, _ = mask(source, ".xlsx", detect=general, detect_structure=_find, vault=Vault())
    verify(data, ".xlsx", detect=general, detect_structure=_find, vault=Vault())


@pytest.mark.parametrize(
    ("element", "key", "value"),
    [
        ("mergeCells/mergeCell", "ref", "C77:C24"),
        ("mergeCells", "count", "99"),
        ("pageMargins", "left", "-0.5"),
        ("pageSetup", "scale", "401"),
        ("pageSetup", "scale", "9"),
        ("sheetViews/sheetView", "zoomScaleNormal", "401"),
        ("cols/col", "bestFit", "yes"),
        ("sheetData/row", "outlineLevel", "8"),
    ],
)
def test_xlsx_rejects_invalid_worksheet_layout_values(element: str, key: str, value: str) -> None:
    source = _xlsx_catalogue_sample(_SHEET, element, key, value)
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError, match="SpreadsheetML"):
            operation(source, ".xlsx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize(
    ("kind", "owner", "ref", "shared_index", "accepted"),
    [
        ("array", "A1", "A1:A2", "", True),
        ("array", "A1", "B1:B2", "", False),
        ("array", "A1", "A1:A1048577", "", False),
        ("normal", "A1", "A1:A2", "", False),
        ("shared", "D17", "C17:N19", ' si="0"', True),
        ("shared", "D17", "C18:N19", ' si="0"', False),
        ("shared", "D17", "C17:N19", "", False),
    ],
)
def test_xlsx_cell_formula_ref_requires_a_valid_range_at_the_owner(
    kind: str, owner: str, ref: str, shared_index: str, accepted: bool
) -> None:
    row = int(owner[1:])
    source = _xlsx_with_cells({row: [(owner, "n", "20", "10*2")]})
    source = _edit_xlsx_part(
        source, _SHEET, b"<x:f>", f'<x:f t="{kind}" ref="{ref}"{shared_index}>'.encode()
    )

    def general(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == ref else []

    def empty(_text: str) -> list[tuple[int, int]]:
        return []

    if not accepted:
        for operation in (mask, verify):
            with pytest.raises(FileProtectionError, match="SpreadsheetML"):
                operation(source, ".xlsx", detect=general, detect_structure=empty, vault=Vault())
        return
    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=general, detect_structure=empty, vault=vault)
    verify(copy, ".xlsx", detect=general, detect_structure=empty, vault=vault)
    assert _xlsx_cell_value(restore(copy, ".xlsx", vault=vault)[0], owner) == ("n", "20")


def test_xlsx_inline_phonetics_scan_separately_and_with_base_text() -> None:
    source = _xlsx_with_cells({1: [("A1", "str", "Public", "")]})
    source = _edit_xlsx_part(
        source,
        _SHEET,
        b'<x:c r="A1" t="str"><x:v>Public</x:v></x:c>',
        b'<x:c r="A1" t="inlineStr"><x:is><x:t>base</x:t>'
        b'<x:rPh sb="0" eb="2"><x:t>first</x:t></x:rPh>'
        b'<x:rPh sb="2" eb="4"><x:t>second</x:t></x:rPh></x:is></x:c>',
    )
    seen = set()

    def detect(text: str) -> list[tuple[int, int]]:
        seen.add(text)
        return [(0, len(text))] if text in {"base", "firstsecond"} else []

    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=detect, vault=vault)
    assert report.changed == 3
    assert {"basefirstsecond", "firstsecond", "base"} <= seen
    verify(copy, ".xlsx", detect=detect, vault=vault)
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.unresolved == 0
    with ZipFile(io.BytesIO(restored)) as archive:
        root = etree.fromstring(archive.read(_SHEET))
        values = [node.text for node in root.iter(_X + "t")]
        assert values == ["base", "first", "second"]


@pytest.mark.parametrize(
    ("rule_type", "attributes", "formulas", "accepted"),
    [
        ("expression", "", ("H2>1",), True),
        ("cellIs", 'operator="between"', ("10", "20"), True),
        ("top10", 'rank="3"', (), True),
        ("expression", "", ('A4="010-0000-1234"',), False),
        ("expression", "", ('INDIRECT("A4")',), False),
        ("expression", "", ("[External.xlsx]Sheet1!A4",), False),
        ("expression", "", ("<f>A1</f>",), False),
        ("cellIs", 'operator="between"', ("10",), False),
        ("cellIs", 'operator="unexpected"', ("10",), False),
        ("top10", 'rank="3"', ("20",), False),
    ],
)
def test_xlsx_conditional_formula_uses_local_formula_grammar(
    rule_type: str, attributes: str, formulas: tuple[str, ...], accepted: bool
) -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    children = "".join(f"<x:formula>{value}</x:formula>" for value in formulas)
    source = _edit_xlsx_part(
        source,
        _SHEET,
        b"</x:worksheet>",
        (
            f'<x:conditionalFormatting sqref="A1:B2"><x:cfRule type="{rule_type}" '
            f'priority="1" {attributes}>{children}</x:cfRule>'
            "</x:conditionalFormatting></x:worksheet>"
        ).encode(),
    )
    vault = Vault()
    if not accepted:
        with pytest.raises(FileProtectionError):
            mask(source, ".xlsx", detect=_find, detect_structure=lambda _: [], vault=vault)
        return
    copy, _ = mask(source, ".xlsx", detect=_find, detect_structure=lambda _: [], vault=vault)
    verify(copy, ".xlsx", detect=_find, detect_structure=lambda _: [], vault=vault)
    restored, _ = restore(copy, ".xlsx", vault=vault)
    for artifact in (copy, restored):
        with ZipFile(io.BytesIO(artifact)) as archive:
            root = etree.fromstring(archive.read(_SHEET))
            assert tuple(node.text for node in root.iter(_X + "formula")) == formulas


@pytest.mark.parametrize("location", ["reference", "salt", "hash"])
@pytest.mark.parametrize("kind", ["account", "author"])
def test_xlsx_typed_views_check_forced_terms_in_mask_and_verify(location: str, kind: str) -> None:
    marker = "C24" if location == "reference" else "ZqPrivateMarker"
    path = rf"C:\Users\{marker}\Work" if kind == "account" else _MAC_SAVE_PATH
    source = _native_path_workbook(path)
    if kind == "author":
        source = _with_office_parts(source, {"docProps/core.xml": _core_properties(creator=marker)})

    def add_marker(data: bytes) -> bytes:
        part = _SHEET if location == "reference" else _WORKBOOK
        with ZipFile(io.BytesIO(data)) as archive:
            root = etree.fromstring(archive.read(part))
        if location == "reference":
            etree.SubElement(root, _X + "dimension", ref=f"{marker}:D44")
        else:
            protection = etree.SubElement(root, _X + "workbookProtection")
            payload = marker.encode("utf-16-le")
            if location == "salt":
                protection.set("workbookSaltValue", base64.b64encode(payload).decode())
            else:
                protection.set("workbookAlgorithmName", "SHA-512")
                protection.set(
                    "workbookHashValue",
                    base64.b64encode(marker.ljust(32).encode("utf-16-le")).decode(),
                )
        replacement = etree.tostring(root)
        output = io.BytesIO()
        with ZipFile(io.BytesIO(data)) as archive, ZipFile(output, "w") as target:
            target.comment = archive.comment
            for name in archive.namelist():
                target.writestr(
                    ZipInfo(name), replacement if name == part else archive.read(name), ZIP_DEFLATED
                )
        return output.getvalue()

    vault = Vault()
    with pytest.raises(FileProtectionError, match=r"가려지지 않은 값|안전하게 바꿀 수 없는"):
        mask(add_marker(source), ".xlsx", detect=lambda _: [], vault=vault)
    assert not vault.entries and not vault.excel_paths
    copy, _ = mask(source, ".xlsx", detect=lambda _: [], vault=vault)
    verify(copy, ".xlsx", detect=lambda _: [], vault=vault)
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(add_marker(copy), ".xlsx", detect=lambda _: [], vault=vault)


@pytest.mark.parametrize("tag", ["stock", "invalid", "unknown"])
def test_xlsx_theme_only_trusts_registered_shapes_and_font_names(tag: str) -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    part = "xl/theme/theme1.xml"
    drawing = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    root = etree.Element(drawing + "theme")
    node = root
    for name in ("themeElements", "fontScheme", "majorFont", "latin"):
        node = etree.SubElement(node, drawing + name)
    value = "Tahoma" if tag != "unknown" else "owner@example.test"
    node.set("typeface", value)
    node.set("panose", "ffff" if tag == "invalid" else "020b0604020202020204")
    source = _with_office_parts(source, {part: etree.tostring(root)})

    def general(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == value else []

    if tag == "stock":
        data, _ = mask(source, ".xlsx", detect=general, detect_structure=_find, vault=Vault())
        verify(data, ".xlsx", detect=general, detect_structure=_find, vault=Vault())
    else:
        with pytest.raises(FileProtectionError):
            mask(source, ".xlsx", detect=general, detect_structure=_find, vault=Vault())


def test_xlsx_protection_hash_checks_decoded_printable_payload() -> None:
    private = b"owner@example.test".ljust(64, b"\x00")
    digest = base64.b64encode(private).decode()
    source = _xlsx_catalogue_sample(
        "xl/workbook.xml", "workbookProtection", "workbookHashValue", digest
    )
    part = "xl/workbook.xml"
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read(part))
    root.find(_X + "workbookProtection").set("workbookAlgorithmName", "SHA-512")
    source = _with_office_parts(source, {part: etree.tostring(root)})

    def general(text: str) -> list[tuple[int, int]]:
        needle = "owner@example.test"
        return [(text.index(needle), text.index(needle) + len(needle))] if needle in text else []

    with pytest.raises(FileProtectionError, match="안전하게 바꿀 수 없는"):
        mask(source, ".xlsx", detect=general, detect_structure=_find, vault=Vault())


def _xlsx_cell_value(data: bytes, address: str) -> tuple[str | None, str | None]:
    with ZipFile(io.BytesIO(data)) as archive:
        root = etree.fromstring(archive.read(_SHEET))
    cell = root.find(f".//{_X}c[@r='{address}']")
    return cell.get("t"), cell.findtext(_X + "v")


@pytest.mark.parametrize("suffix", [".md", ".txt", ".csv"])
def test_xlsx_number_token_restores_as_text_after_export(suffix: str) -> None:
    vault = Vault()
    token = vault.put("01012345678", number_kind="N")
    restored, report = restore(f"Value,{token}\n".encode(), suffix, vault=vault)
    assert restored == b"Value,01012345678\n"
    assert report.changed == 1 and report.unresolved == 0


@pytest.mark.parametrize("kind", ["inlineStr", "s"])
def test_xlsx_number_token_restores_in_resaved_strings_but_verify_rejects_relocation(
    kind: str,
) -> None:
    vault = Vault()
    token = vault.put("01012345678", number_kind="N")
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        sheet = etree.fromstring(archive.read(_SHEET))
        rels = etree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        types = etree.fromstring(archive.read("[Content_Types].xml"))
    cell = sheet.find(f".//{_X}c[@r='A1']")
    cell.remove(cell.find(_X + "v"))
    cell.set("t", kind)
    parts = {}
    if kind == "inlineStr":
        etree.SubElement(etree.SubElement(cell, _X + "is"), _X + "t").text = token
        xml_part = _SHEET
    else:
        xml_part = "xl/sharedStrings.xml"
        etree.SubElement(cell, _X + "v").text = "0"
        shared = etree.Element(_X + "sst")
        etree.SubElement(etree.SubElement(shared, _X + "si"), _X + "t").text = token
        parts[xml_part] = etree.tostring(shared)
        etree.SubElement(
            rels,
            f"{{{etree.QName(rels).namespace}}}Relationship",
            Id="rId9",
            Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings",
            Target="sharedStrings.xml",
        )
        etree.SubElement(
            types,
            f"{{{etree.QName(types).namespace}}}Override",
            PartName="/xl/sharedStrings.xml",
            ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml",
        )
        parts["xl/_rels/workbook.xml.rels"] = etree.tostring(rels)
        parts["[Content_Types].xml"] = etree.tostring(types)
    parts[_SHEET] = etree.tostring(sheet)
    source = _with_office_parts(source, parts)
    source, _ = restore(source, ".xlsx", vault=Vault())
    with pytest.raises(FileProtectionError, match="가명 표기"):
        verify(source, ".xlsx", detect=_find, detect_structure=_find, vault=vault)
    restored, report = restore(source, ".xlsx", vault=vault)
    assert (report.changed, report.unresolved) == (1, 0)
    with ZipFile(io.BytesIO(restored)) as archive:
        assert b"01012345678" in archive.read(xml_part)
        assert token.encode() not in archive.read(xml_part)


@pytest.mark.parametrize(
    ("value", "cache", "label", "expect_mask"),
    [
        ("12000000", "13200000", "견적 금액", False),
        ("123456789012", "13200000", "거래 식별자", False),
        ("123456789012", "13200000", "입금 계좌", True),
        ("1012345678", "101234567.8", "전화 번호", True),
        ("4111111111111111", "13200000", "카드 번호", True),
    ],
)
def test_xlsx_numeric_rules_use_account_context_and_clear_derived_cache(
    value: str, cache: str, label: str, expect_mask: bool, pinned_ner_manifest: None
) -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read(_SHEET))
    for address, content in {"B3": label, "B4": value, "C4": cache}.items():
        root.find(f".//{_X}c[@r='{address}']/{_X}v").text = content
    source = _with_office_parts(source, {_SHEET: etree.tostring(root)})
    vault = Vault()
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="xlsx", data=""), source, vault, {}
    )
    assert copy
    check = FileProtectionInput(operation="verify", format="xlsx", data="")
    service._operate(check, copy, vault, {})
    if expect_mask:
        assert _xlsx_cell_value(copy, "B4")[0] == "str"
        assert _xlsx_cell_value(copy, "C4")[1] is None
        with ZipFile(io.BytesIO(copy)) as archive:
            workbook = etree.fromstring(archive.read("xl/workbook.xml"))
            assert workbook.find(_X + "calcPr").get("fullCalcOnLoad") == "1"
            assert b"B4*1.1" in archive.read(_SHEET)
        restored, _ = restore(copy, ".xlsx", vault=vault)
        assert _xlsx_cell_value(restored, "B4") == (None, value)
    else:
        assert _xlsx_cell_value(copy, "B4") == (None, value)
        assert _xlsx_cell_value(copy, "C4") == (None, cache)


@pytest.mark.parametrize(
    "formula",
    [
        'CONCAT("010","1234","5678")',
        'CONCATENATE("010-",1234,"-5678")',
        'TEXTJOIN("-",TRUE,"010","1234","5678")',
        'TEXTJOIN("",TRUE,"010",1234,5678)',
        'CONCAT("010","1234")&"5678"',
        'IF(A1>0,"010-","")&"1234-5678"',
        'CONCAT(IF(A1>0,"010",""),1234,5678)',
        'IF(A1>0,"010-1234-5678","NG")',
        '"010-"&1234&"-5678"',
        "900101&1234567",
        "10123&-45678",
        "WEBSERVICE(A1)",
        "SUM('[other.xlsx]Sheet1'!A1)",
    ],
)
def test_formula_parser_rejects_private_literals_and_external_sources(
    formula: str, pinned_ner_manifest: None
) -> None:
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read(_SHEET))
    root.find(f".//{_X}c[@r='C4']/{_X}f").text = formula
    source = _with_office_parts(source, {_SHEET: etree.tostring(root)})
    with pytest.raises(FileProtectionError):
        service._operate(
            FileProtectionInput(operation="mask", format="xlsx", data=""), source, Vault(), {}
        )


@pytest.mark.parametrize(
    "formula",
    [
        'IF(A2>0,"OK","NG")',
        'IF(A2>0,"OK","NG")&"!"',
        'IF(A2>0,CONCAT("O","K"),"NG")',
        'IF(A2>0,"OK","NG")="&"',
    ],
)
def test_xlsx_formula_keeps_conditional_literals_in_their_branches(formula: str) -> None:
    source = _xlsx_with_cells({1: [("A1", "n", "1", formula)]})

    def detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer("OKNG", text)]

    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=detector, vault=vault)
    verify(copy, ".xlsx", detect=detector, vault=vault)
    assert report.changed == 0


@pytest.mark.parametrize(
    ("builtin_id", "name", "protected", "masked"),
    [
        ("27", "Bad", "Bad", False),
        ("0", "常规", "常规", False),
        ("0", "Bad", "Bad", True),
        (None, "Team: contact@example.test", "contact@example.test", True),
        (None, "Team: contact_x0040_example.test", "contact@example.test", True),
    ],
)
def test_xlsx_style_names_use_exact_builtin_pairs_or_restore_as_user_text(
    builtin_id: str | None, name: str, protected: str, masked: bool
) -> None:
    part = "xl/styles.xml"
    source = _xlsx_catalogue_sample(part, "cellStyles/cellStyle", "name", name)
    with ZipFile(io.BytesIO(source)) as archive:
        styles = etree.fromstring(archive.read(part))
    style = styles.find(f"{_X}cellStyles/{_X}cellStyle")
    style.attrib.pop("builtinId", None)
    if builtin_id is not None:
        style.set("builtinId", builtin_id)
    source = _with_office_parts(source, {part: etree.tostring(styles)})

    def detector(text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(re.escape(protected), text)]

    vault = Vault()
    copy, report = mask(
        source, ".xlsx", detect=detector, detect_structure=lambda _: [], vault=vault
    )
    verify(copy, ".xlsx", detect=detector, detect_structure=lambda _: [], vault=vault)
    assert report.changed == int(masked)
    with ZipFile(io.BytesIO(copy)) as archive:
        issued = etree.fromstring(archive.read(part)).find(f"{_X}cellStyles/{_X}cellStyle")
        assert issued.get("xfId") == style.get("xfId")
        assert issued.get("name") == (next(iter(vault.entries)) if masked else name)
    restored, recovery = restore(copy, ".xlsx", vault=vault)
    assert recovery.unresolved == 0 and recovery.changed == report.changed
    with ZipFile(io.BytesIO(restored)) as archive:
        recovered = etree.fromstring(archive.read(part)).find(f"{_X}cellStyles/{_X}cellStyle")
        assert dict(recovered.attrib) == dict(style.attrib)


@pytest.mark.parametrize(
    "guid",
    [
        "{AA00ABCD-4E34-4843-9043-6044ABCDEF00}",
        "{00000000-4242-0000-0000-000000000000}",
    ],
)
def test_xlsx_registered_style_guid_skips_number_rules_but_checks_room_terms(guid: str) -> None:
    source = _xlsx_catalogue_sample("xl/styles.xml", "cellStyles/cellStyle", f"{{{_XR}}}uid", guid)

    def rule_detector(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == guid else []

    vault = Vault()
    copy, _ = mask(source, ".xlsx", detect=rule_detector, vault=vault)
    verify(copy, ".xlsx", detect=rule_detector, vault=vault)
    compact = guid.strip("{}").replace("-", "")
    for operation, data in ((mask, source), (verify, copy)):
        with pytest.raises(FileProtectionError, match=r"가려지지 않은 값|안전하게 바꿀 수 없는"):
            operation(
                data,
                ".xlsx",
                detect=rule_detector,
                vault=vault,
                has_protected_term=lambda text: text == compact,
            )


@pytest.mark.parametrize("uid", ["1234567890123", "{AA00ABCD-4E34-4843-9043-6044ABCDEF00} "])
def test_xlsx_registered_style_guid_rejects_invalid_syntax(uid: str) -> None:
    source = _xlsx_catalogue_sample("xl/styles.xml", "cellStyles/cellStyle", f"{{{_XR}}}uid", uid)
    for operation in (mask, verify):
        with pytest.raises(FileProtectionError, match="SpreadsheetML"):
            operation(source, ".xlsx", detect=lambda _: [], vault=Vault())


def test_xlsx_currency_symbol_format_keeps_a_public_formula_cache() -> None:
    part = "xl/styles.xml"
    source = (_FIXTURES / "master.xlsx").read_bytes()
    with ZipFile(io.BytesIO(source)) as archive:
        styles = etree.fromstring(archive.read(part))
    formats = styles.find(_X + "numFmts")
    etree.SubElement(
        formats, _X + "numFmt", numFmtId="164", formatCode=r'\￥#,##0.00;"￥-"#,##0.00'
    )
    styles.find(f"{_X}cellXfs/{_X}xf[3]").set("numFmtId", "164")
    source = _with_office_parts(source, {part: etree.tostring(styles)})
    vault = Vault()
    copy, report = mask(source, ".xlsx", detect=_header_rules, vault=vault)
    verify(copy, ".xlsx", detect=_header_rules, vault=vault)
    assert report.changed == 0
    assert _xlsx_cell_value(copy, "C4") == (None, "13200")


@pytest.mark.parametrize(
    "value", ["ghost", "\uff11\uff12", "01000009876", "9001011234567", "4111111111111111"]
)
@pytest.mark.parametrize("operation", ["mask", "verify"])
def test_word_registered_dimension_rejects_malformed_or_sensitive(value, operation):
    source = _docx(f'<w:sectPr><w:cols w:space="{value}"/></w:sectPr>')
    with pytest.raises(FileProtectionError):
        (mask if operation == "mask" else verify)(
            source, ".docx", detect=lambda _: [], vault=Vault()
        )


@pytest.mark.parametrize("attribute", ["w:rsidR", "w14:paraId"])
@pytest.mark.parametrize("spoof", ["1G000001", "01000009876", "9001011234567"])
def test_word_paragraph_identifiers_reject_spoofs(attribute, spoof):
    source = _docx(
        f'<w:p xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" {attribute}="{spoof}"/>'
    )
    with pytest.raises(FileProtectionError):
        mask(source, ".docx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize(
    "element,allowed",
    [
        ('<w:sectPr><w:cols w:space="708"/></w:sectPr>', True),
        ('<w:p><w:cols w:space="708"/></w:p>', False),
        ('<w:sectPr><w:cols space="708"/></w:sectPr>', False),
        ('<w:sectPr><w:cols xmlns:x="urn:other" x:space="708"/></w:sectPr>', False),
        ('<w:sectPr><w:cols w:custom="708"/></w:sectPr>', False),
    ],
)
def test_word_column_spacing_requires_exact_location(element, allowed):
    source = _docx(element)

    def detector(text):
        return [(0, len(text))] if text == "708" else []

    if allowed:
        copy, _ = mask(
            source, ".docx", detect=detector, detect_structure=lambda _: [], vault=Vault()
        )
        verify(copy, ".docx", detect=detector, detect_structure=lambda _: [], vault=Vault())
    else:
        with pytest.raises(FileProtectionError):
            mask(source, ".docx", detect=detector, detect_structure=lambda _: [], vault=Vault())


def test_hwpx_border_width_and_font_require_exact_values():
    part = "Contents/header.xml"
    original = _hwpx_sample()
    for old, invalid in (
        (b'width="0.1 mm"', b'width="0.1 mm!"'),
        ('face="함초롬돋움"'.encode(), 'face="Calibri 김민수"'.encode()),
    ):
        with ZipFile(io.BytesIO(original)) as archive:
            header = archive.read(part)
        assert old in header
        source = _with_office_parts(original, {part: header.replace(old, invalid, 1)})
        with pytest.raises(FileProtectionError):
            mask(source, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("attribute", ["w:rsidR", "w14:paraId"])
@pytest.mark.parametrize("value", ["20010203", "21234567"])
def test_word_hex_identifier_keeps_decimal_looking_value(attribute, value, pinned_ner_manifest):
    source = _docx(
        f'<w:p xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" {attribute}="{value}"/>'
    )
    request = FileProtectionInput(operation="mask", format="docx", data="")
    copy, _ = service._operate(request, source, Vault(), {})
    assert copy
    with pytest.raises(FileProtectionError):
        service._operate(request, source, Vault(), {value: "PRIVATE"})


def test_word_numbering_reference_requires_unique_number_and_abstract_definition():
    source = _docx('<w:p><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:p>')
    number = '<w:num w:numId="1"><w:abstractNumId w:val="2"/></w:num>'
    abstract = '<w:abstractNum w:abstractNumId="2"/>'
    with ZipFile(io.BytesIO(source)) as archive:
        types = archive.read(_TYPES).replace(
            b"</Types>",
            b'<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>',
        )
    source = _with_office_parts(source, {_TYPES: types})
    relation = f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId1" Target="numbering.xml" Type="{_OFFICE_RELS}/numbering"/></Relationships>'.encode()
    for declarations in (
        number,
        number + number + abstract,
        number + abstract + abstract,
        number + abstract,
    ):
        package = _with_office_parts(
            source,
            {
                "word/numbering.xml": f'<w:numbering xmlns:w="{_WORD[1:-1]}">{declarations}</w:numbering>'.encode()
            },
        )
        if declarations == number + abstract:
            with pytest.raises(FileProtectionError):
                mask(package, ".docx", detect=lambda _: [], vault=Vault())
            package = _with_office_parts(package, {"word/_rels/document.xml.rels": relation})
            mask(package, ".docx", detect=lambda _: [], vault=Vault())
        else:
            package = _with_office_parts(package, {"word/_rels/document.xml.rels": relation})
            with pytest.raises(FileProtectionError):
                mask(package, ".docx", detect=lambda _: [], vault=Vault())


def test_hwpx_character_reference_requires_header_definition():
    part = "Contents/section0.xml"
    source = _hwpx_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        section = etree.fromstring(archive.read(part))
    run = section.find("{*}p/{*}run")
    assert run is not None
    run.set("charPrIDRef", "9999")
    with pytest.raises(FileProtectionError):
        mask(
            _with_office_parts(source, {part: etree.tostring(section)}),
            ".hwpx",
            detect=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize("suffix", ["docx", "hwpx"])
def test_word_and_hancom_catalogue_protected_product_roundtrip(pinned_ner_manifest, suffix):
    marker = "담당자 김민수에게 연락하세요."
    phone = "010-0000-9876"
    content = f"{marker} {phone}"
    if suffix == "docx":
        source = _docx(
            f'<w:p><w:r><w:t>{content}</w:t></w:r></w:p><w:sectPr><w:cols w:space="708"/></w:sectPr>'
        )
    else:
        source = _hwpx_sample()
        part = "Contents/section0.xml"
        with ZipFile(io.BytesIO(source)) as archive:
            section = etree.fromstring(archive.read(part))
        node = section.find(".//{http://www.hancom.co.kr/hwpml/2011/paragraph}t")
        assert node is not None
        node.text = content
        source = _with_office_parts(
            source,
            {
                part: etree.tostring(section, encoding="utf-8"),
                _PREVIEW: BOM_UTF16_LE + content.encode("utf-16-le"),
            },
        )
    vault = Vault()

    def operate(action, data):
        return service._operate(
            FileProtectionInput(operation=action, format=suffix, data=""), data, vault, {}
        )

    copy, report = operate("mask", source)
    assert copy and report.changed >= 2
    operate("verify", copy)
    restored, recovered = operate("restore", copy)
    assert restored and recovered.unresolved == 0
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, ("김민수", "민수", phone, "0000-9876"))
        for part in archive.namelist():
            if part.endswith((".xml", ".hpf")):
                root = etree.fromstring(archive.read(part))
                assert "민수" not in "".join(root.itertext()) and "0000-9876" not in "".join(
                    root.itertext()
                )
    part = "word/document.xml" if suffix == "docx" else "Contents/section0.xml"
    with ZipFile(io.BytesIO(source)) as original, ZipFile(io.BytesIO(restored)) as archive:
        assert etree.tostring(
            etree.fromstring(archive.read(part)), method="c14n"
        ) == etree.tostring(etree.fromstring(original.read(part)), method="c14n")
        if suffix == "hwpx":
            assert archive.read(_PREVIEW) == original.read(_PREVIEW)


@pytest.mark.parametrize(
    "key,value",
    [
        ("val", "{DEADBEEF-CAFE-BABE-DEAD-01000009876G}"),
        ("val", "DEADBEEF-CAFE-BABE-DEAD-123456789ABC"),
    ],
)
def test_word_settings_guid_checks_digits_and_braces(key, value, pinned_ner_manifest):
    part = f'<w:settings xmlns:w="{_WORD[1:-1]}" xmlns:w15="{_WORD_PEOPLE_NS}"><w15:docId w15:{key}="{value}"/></w:settings>'.encode()
    source = _with_office_parts(_docx("<w:p/>"), {"word/settings.xml": part})
    with pytest.raises(FileProtectionError):
        service._operate(
            FileProtectionInput(operation="mask", format="docx", data=""), source, Vault(), {}
        )


def test_word_user_style_name_keeps_full_detector():
    part = f'<w:styles xmlns:w="{_WORD[1:-1]}"><w:style w:styleId="Custom"><w:name w:val="민수가 만든 스타일"/></w:style></w:styles>'.encode()
    source = _with_office_parts(_docx("<w:p/>"), {"word/styles.xml": part})
    with pytest.raises(FileProtectionError):
        mask(
            source,
            ".docx",
            detect=lambda t: [(0, 2)] if "민수" in t else [],
            detect_structure=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize(
    "key,value",
    [("width", "01000009876"), ("height", "9001011234567"), ("width", "4111111111111111")],
)
def test_hwpx_page_dimensions_block_structured_numbers(key, value, pinned_ner_manifest):
    source = _hwpx_sample()
    part = "Contents/section0.xml"
    with ZipFile(io.BytesIO(source)) as archive:
        root = etree.fromstring(archive.read(part))
    page = root.find("{*}p/{*}run/{*}secPr/{*}pagePr")
    assert page is not None
    page.set(key, value)
    source = _with_office_parts(source, {part: etree.tostring(root)})
    for action in ("mask", "verify"):
        with pytest.raises(FileProtectionError):
            service._operate(
                FileProtectionInput(operation=action, format="hwpx", data=""), source, Vault(), {}
            )


def test_word_font_table_and_theme_reject_unlisted_font():
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    font = "Calibri 김민수"
    for name, xml in {
        "word/fontTable.xml": f'<w:fonts xmlns:w="{_WORD[1:-1]}"><w:font w:name="{font}"/></w:fonts>',
        "word/theme/theme1.xml": f'<a:theme xmlns:a="{a}"><a:themeElements><a:fontScheme><a:majorFont><a:latin typeface="{font}"/></a:majorFont></a:fontScheme></a:themeElements></a:theme>',
    }.items():
        source = _with_office_parts(_docx("<w:p/>"), {name: xml.encode()})
        with pytest.raises(FileProtectionError):
            verify(source, ".docx", detect=lambda _: [], vault=Vault())


def _cross_part_measurement(suffix, value, label):
    if suffix == ".docx":
        body = f"<w:p><w:r><w:t>{label}</w:t></w:r></w:p>"
        styles = f'<w:styles xmlns:w="{_WORD[1:-1]}"><w:style><w:pPr><w:spacing w:line="{value}"/></w:pPr></w:style></w:styles>'
        return _with_office_parts(_docx(body), {"word/styles.xml": styles.encode()})
    data = _hwpx_sample()
    with ZipFile(io.BytesIO(data)) as source:
        header = etree.fromstring(source.read("Contents/header.xml"))
        section = etree.fromstring(source.read("Contents/section0.xml"))
    header.find(".//{*}lineSpacing").set("value", value)
    section.find(".//{*}t").text = label
    return _with_office_parts(
        data,
        {
            "Contents/header.xml": etree.tostring(header),
            "Contents/section0.xml": etree.tostring(section),
        },
    )


@pytest.mark.parametrize("suffix", [".docx", ".hwpx"])
@pytest.mark.parametrize("value", ["1311111475", "1404285457", "1249103477"])
def test_measurement_in_another_part_uses_body_account_label(suffix, value):
    neutral = _cross_part_measurement(suffix, value, "문서")
    vault = Vault()
    copy, _ = mask(neutral, suffix, detect=_header_rules, vault=vault)
    verify(copy, suffix, detect=_header_rules, vault=vault)
    labeled = _cross_part_measurement(suffix, value, "계좌번호")
    with pytest.raises(FileProtectionError, match="가릴 값"):
        mask(labeled, suffix, detect=_header_rules, vault=Vault())

    def relabel(text, mutable, **kwargs):
        return [(0, len(text), "계좌번호")] if mutable and text == "문서" else []

    relabeled_copy = file_formats.rewrite(copy, suffix, relabel)
    assert relabeled_copy != copy
    with pytest.raises(FileProtectionError, match="가려지지 않은 값"):
        verify(relabeled_copy, suffix, detect=_header_rules, vault=vault)


@pytest.mark.parametrize("suffix", [".hwpx", ".docx"])
def test_cross_part_account_number_blocks_pinned_product_issuance(suffix, pinned_ner_manifest):
    req = FileProtectionInput(operation="mask", format=suffix[1:], data="")
    assert service._operate(req, _cross_part_measurement(suffix, "160", "Account"), Vault(), {})[0]
    # Include the three disclosed review witnesses and a reproducible independent sample.
    values = ["1311111475", "1404285457", "1249103477"]
    values.extend(
        str(1_000_000_000 + int(sha256(bytes([i])).hexdigest(), 16) % 1_000_000_000)
        for i in range(21)
    )
    for value in values:
        with pytest.raises(FileProtectionError):
            service._operate(req, _cross_part_measurement(suffix, value, "Account"), Vault(), {})


@pytest.mark.parametrize(
    "suffix,value", [(".docx", "31681"), (".hwpx", "501"), (".hwpx", "000000160")]
)
def test_measurements_outside_structural_limits_receive_full_detection(suffix, value):
    source = _cross_part_measurement(suffix, value, "문서")
    with pytest.raises(FileProtectionError, match="가릴 값"):
        mask(
            source,
            suffix,
            detect=lambda t: [(0, len(t))] if t == value else [],
            detect_structure=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize("value", ["900101", "19900101", "-19900101"])
def test_calendar_dates_rejected_in_signed_dimension_and_list_start(value):
    for part, body in (
        (
            "word/document.xml",
            f'<w:document><w:body><w:sectPr><w:pgMar w:top="{value}"/></w:sectPr></w:body></w:document>',
        ),
        (
            "word/numbering.xml",
            f'<w:numbering><w:abstractNum><w:lvl><w:start w:val="{value}"/></w:lvl></w:abstractNum></w:numbering>',
        ),
    ):
        xml = body.replace(">", f' xmlns:w="{_WORD[1:-1]}">', 1)
        with pytest.raises(FileProtectionError):
            mask(
                _with_office_parts(_docx("<w:p/>"), {part: xml.encode()}),
                ".docx",
                detect=lambda _: [],
                vault=Vault(),
            )


@pytest.mark.parametrize("attr", ["paraId", "textId"])
@pytest.mark.parametrize("nested", [False, True])
def test_paragraph_id_high_bit_is_reserved(attr, nested):
    paragraph = f'<w:p xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" w14:{attr}="80000000"/>'
    body = f"<w:sdt><w:sdtContent>{paragraph}</w:sdtContent></w:sdt>" if nested else paragraph
    with pytest.raises(FileProtectionError):
        mask(_docx(body), ".docx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize(
    "body",
    [
        '<w:tbl><w:tr w:rsidTr="00AB12CD" w:rsidR="00AB12CD"/></w:tbl>',
        '<w:sdt><w:sdtContent><w:p w:rsidR="00AB12CD"/></w:sdtContent></w:sdt>',
    ],
)
def test_nested_word_revision_ids_keep_exact_grammar(body, pinned_ner_manifest):
    req = FileProtectionInput(operation="mask", format="docx", data="")
    copy, _ = service._operate(req, _docx(body), Vault(), {})
    assert copy
    for invalid in ("00AB12C", "00AB12CG", "123456789"):
        with pytest.raises(FileProtectionError):
            mask(
                _docx(body.replace("00AB12CD", invalid)),
                ".docx",
                detect=lambda _: [],
                vault=Vault(),
            )


def test_word_removes_document_ids_and_masks_repeated_identifier():
    id14 = "1A2B3C4D"
    id15 = "{3F2504E0-4F89-41D3-9A0C-0305E82C3301}"
    compact_id = id15[1:-1].replace("-", "")
    part = "word/settings.xml"
    settings_xml = f'<w:settings xmlns:w="{_WORD[1:-1]}" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" xmlns:w15="{_WORD_PEOPLE_NS}"><w14:docId w14:val="{id14}"/><w15:docId w15:val="{id15}"/></w:settings>'
    source = _with_office_parts(
        _docx(f"<w:p><w:r><w:t>{id14} {compact_id}</w:t></w:r></w:p>"),
        {part: settings_xml.encode()},
    )
    vault = Vault()
    copy, report = mask(source, ".docx", detect=lambda _: [], vault=vault)
    assert part + "#docId" in report.removed_parts
    with ZipFile(io.BytesIO(copy)) as archive:
        _assert_no_private_zip_text(archive, (id14, id15, compact_id))
    with pytest.raises(FileProtectionError):
        verify(
            _with_office_parts(copy, {part: settings_xml.encode()}),
            ".docx",
            detect=lambda _: [],
            vault=vault,
        )
    restored, _ = restore(copy, ".docx", vault=vault)
    with ZipFile(io.BytesIO(restored)) as archive:
        assert b"docId" not in archive.read(part)
        assert id14.encode() in archive.read("word/document.xml")


def test_xlsx_sum_input_falls_back_when_surrogate_value_is_protected():
    source = _xlsx_with_cells({1: [("A1", "n", "1311111475", ""), ("B1", "n", "2", "SUM(A1)")]})
    token = "[FILE_PII_XLSXN_" + "a" * 32 + "]"

    def transform_number(cell):
        if cell.raw == "1311111475":
            return file_formats.excel_numbers.NumberAction(
                token, protected=lambda candidate: candidate.raw == "1"
            )
        return None

    copy = file_formats.rewrite(
        source, ".xlsx", lambda *args, **kw: [], transform_number=transform_number
    )
    assert _xlsx_cell_value(copy, "A1") == ("str", token)


@pytest.mark.parametrize(
    "stored,in_sum,valid", [("1", True, True), ("", True, False), ("1", False, False)]
)
def test_xlsx_surrogate_requires_saved_one_and_local_sum_input(stored, in_sum, valid):
    token = "[FILE_PII_XLSXN_" + "a" * 32 + "]"
    rows = {
        1: [
            ("A1", "n", stored, f'COUNTA("{token}")'),
            ("B1", "n", "2", "SUM(A1)" if in_sum else "SUM(C1)"),
        ]
    }

    def inspect():
        return file_formats.rewrite(
            _xlsx_with_cells(rows), ".xlsx", lambda *args, **kw: [], transform_number=lambda _: None
        )

    if valid:
        assert inspect()
    else:
        with pytest.raises(FileProtectionError):
            inspect()


@pytest.mark.parametrize(
    "name,value", [("Times New Roman", "02020603050405020304"), ("Cambria", "02040503050406030204")]
)
def test_stock_font_numeric_panose_is_hex(name, value, pinned_ner_manifest):
    part = f'<w:fonts xmlns:w="{_WORD[1:-1]}"><w:font w:name="{name}"><w:panose1 w:val="{value}"/></w:font></w:fonts>'.encode()
    req = FileProtectionInput(operation="mask", format="docx", data="")
    copy, _ = service._operate(
        req, _with_office_parts(_docx("<w:p/>"), {"word/fontTable.xml": part}), Vault(), {}
    )
    assert copy
    with ZipFile(io.BytesIO(copy)) as archive:
        assert value.encode() in archive.read("word/fontTable.xml")


@pytest.mark.parametrize("header", [False, True])
@pytest.mark.parametrize("container", ["sdt", "table"])
def test_nested_paragraph_ids_are_hex_across_word_stories(header, container, pinned_ner_manifest):
    paragraph = '<w:p xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" w14:paraId="25452269" w14:textId="7FFFFFFF"/>'
    body = (
        f"<w:sdt><w:sdtContent>{paragraph}</w:sdtContent></w:sdt>"
        if container == "sdt"
        else f"<w:tbl><w:tr><w:tc><w:tbl><w:tr><w:tc>{paragraph}</w:tc></w:tr></w:tbl></w:tc></w:tr></w:tbl>"
    )
    source = (
        _with_office_parts(
            _docx("<w:p/>"),
            {"word/header1.xml": f'<w:hdr xmlns:w="{_WORD[1:-1]}">{body}</w:hdr>'.encode()},
        )
        if header
        else _docx(body)
    )
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="docx", data=""), source, Vault(), {}
    )
    assert copy


def _hwpx_numeric_attribute(tag, key, value, label="문서"):
    base = _hwpx_sample()
    with ZipFile(io.BytesIO(base)) as archive:
        roots = {
            name: etree.fromstring(archive.read(name))
            for name in ("Contents/section0.xml", "Contents/header.xml")
        }
    roots["Contents/section0.xml"].find(".//{*}t").text = label
    node = next(n for root in roots.values() for n in root.findall(".//{*}" + tag))
    node.set(key, value)
    return _with_office_parts(base, {name: etree.tostring(root) for name, root in roots.items()})


@pytest.mark.parametrize("field", ["page", "language", "char"])
@pytest.mark.parametrize(
    "value,label",
    [("1012345678", "문서"), ("21234567", "문서"), ("1311111475", "계좌번호"), ("900101", "문서")],
)
def test_structural_codes_reject_disguised_identifiers(field, value, label):
    if field == "page":
        suffix = ".docx"
        source = _docx(
            f'<w:p><w:r><w:t>{label}</w:t></w:r></w:p><w:sectPr><w:pgSz w:code="{value}"/></w:sectPr>'
        )
    else:
        suffix = ".hwpx"
        tag, key = {
            "language": ("style", "langID"),
            "char": ("paraHead", "charPrIDRef"),
        }[field]
        source = _hwpx_numeric_attribute(tag, key, value, label)
    with pytest.raises(FileProtectionError):
        mask(source, suffix, detect=_header_rules, vault=Vault())


def test_table_ids_unique_across_sections():
    base = _hwpx_sample()
    with ZipFile(io.BytesIO(base)) as archive:
        section = etree.fromstring(archive.read("Contents/section0.xml"))
    section.find(".//{*}tbl").set("id", "01001")
    source = _with_office_parts(base, {"Contents/section1.xml": etree.tostring(section)})
    with pytest.raises(FileProtectionError, match="구조 속성"):
        mask(source, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("value,valid", [("0", True), ("4294967295", True), ("4294967294", False)])
def test_header_numbering_requires_char_style_or_absent_sentinel(value, valid):
    source = _hwpx_numeric_attribute("paraHead", "charPrIDRef", value)
    if valid:
        assert mask(source, ".hwpx", detect=lambda _: [], vault=Vault())[0]
    else:
        with pytest.raises(FileProtectionError, match="구조 속성"):
            mask(source, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("suffix", [".docx", ".hwpx"])
def test_legacy_measurement_branch_uses_document_label(suffix):
    def source(label):
        if suffix == ".hwpx":
            return _hwpx_numeric_attribute("outMargin", "bottom", "1311111475", label)
        return _docx(
            f'<w:p><w:pPr><w:ind w:left="1311111475"/></w:pPr><w:r><w:t>{label}</w:t></w:r></w:p>'
        )

    assert mask(source("문서"), suffix, detect=_header_rules, vault=Vault())[0]
    with pytest.raises(FileProtectionError, match="가릴 값"):
        mask(source("계좌번호"), suffix, detect=_header_rules, vault=Vault())


@pytest.mark.parametrize("value", ["19900101", "900101", "00900101"])
def test_note_line_rejects_decimal_date(value):
    with pytest.raises(FileProtectionError):
        mask(
            _hwpx_numeric_attribute("noteLine", "length", value),
            ".hwpx",
            detect=lambda _: [],
            vault=Vault(),
        )


@pytest.mark.parametrize(
    "value,valid", [("1", True), ("118", True), ("48", False), ("49", False), ("119", False)]
)
def test_word_page_size_checks_paper_code(value, valid):
    source = _docx(f'<w:sectPr><w:pgSz w:code="{value}"/></w:sectPr>')
    if valid:
        assert mask(source, ".docx", detect=lambda _: [], vault=Vault())[0]
    else:
        with pytest.raises(FileProtectionError, match="구조 속성"):
            mask(source, ".docx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("value,valid", [("1042", True), ("65535", True), ("65536", False)])
def test_hancom_style_language_id_range(value, valid):
    source = _hwpx_numeric_attribute("style", "langID", value)
    if valid:
        assert mask(source, ".hwpx", detect=lambda _: [], vault=Vault())[0]
    else:
        with pytest.raises(FileProtectionError, match="구조 속성"):
            mask(source, ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("value", ["-0", "4294967296", "00A1001", "00000001001"])
def test_table_id_requires_unsigned_decimal_syntax(value):
    with pytest.raises(FileProtectionError, match="구조 속성"):
        mask(
            _hwpx_numeric_attribute("tbl", "id", value), ".hwpx", detect=lambda _: [], vault=Vault()
        )


def test_hwpx_generated_table_ids_survive_pinned_product(pinned_ner_manifest):
    # IDs recorded in the SHA-pinned rhwp corpus, including its image controls.
    saved = [
        "1086414699",
        "1238471944",
        "1238471897",
        "1238471943",
        "1264151230",
        "1102200199",
        "2095997890",
        "2141913664",
        "1104270989",
    ]
    rng = random.Random(20261130)
    generated = [str(i) for i in rng.sample(range(10**9, 2**31), 30)]
    request = FileProtectionInput(operation="mask", format="hwpx", data="")
    for value in [*saved, *generated, "19900101", "00900101", "0101234567", "4294967295"]:
        source = _hwpx_numeric_attribute("tbl", "id", value, "계좌번호")
        vault = Vault()
        copy, _ = service._operate(request, source, vault, {})
        with ZipFile(io.BytesIO(copy)) as archive:
            section = etree.fromstring(archive.read("Contents/section0.xml"))
            assert section.find(".//{*}tbl").get("id") != value
        recovered, report = restore(copy, ".hwpx", vault=vault)
        assert not report.unresolved
        with ZipFile(io.BytesIO(recovered)) as archive:
            section = etree.fromstring(archive.read("Contents/section0.xml"))
            assert section.find(".//{*}tbl").get("id") == value


@pytest.mark.parametrize("source_of_term", ["room", "creator"])
def test_hwpx_generated_table_id_checks_protected_terms(source_of_term, pinned_ner_manifest):
    term = "101234567"
    source = _hwpx_numeric_attribute("tbl", "id", "0" + term)
    terms = {}
    if source_of_term == "room":
        terms[term] = "PRIVATE"
    else:
        with ZipFile(io.BytesIO(source)) as archive:
            package = etree.fromstring(archive.read(_HWPX_PACKAGE))
        metadata = package.find("{*}metadata")
        etree.SubElement(
            metadata, f"{{{etree.QName(metadata).namespace}}}meta", name="creator", content=term
        )
        source = _with_office_parts(source, {_HWPX_PACKAGE: etree.tostring(package)})
    with pytest.raises(FileProtectionError):
        service._operate(
            FileProtectionInput(operation="mask", format="hwpx", data=""), source, Vault(), terms
        )


def test_word_masks_new_detections_in_each_plain_gap():
    source = _docx("<w:p><w:r><w:t>Public AlphaBetaJ</w:t></w:r></w:p>")
    vault = Vault()

    def detector(text):
        for term in ("Alpha", "Beta", "J"):
            if term in text:
                start = text.index(term)
                return [(start, start + len(term))]
        return []

    copy, _ = mask(source, ".docx", detect=detector, detect_structure=lambda _: (), vault=vault)
    verify(copy, ".docx", detect=detector, detect_structure=lambda _: (), vault=vault)
    assert set(vault.entries.values()) == {"Alpha", "Beta", "J"}
    recovered, report = restore(copy, ".docx", vault=vault)
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert b"Public AlphaBetaJ" in archive.read("word/document.xml")
    assert not report.unresolved


@pytest.mark.parametrize("resource,valid", [("Contents/header.xml", True), ("missing.xml", False)])
def test_hwpx_rdf_resource_requires_a_package_part(resource, valid):
    rdf = (
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:pkg="http://www.hancom.co.kr/hwpml/2016/meta/pkg#">'
        f'<rdf:Description rdf:about=""><pkg:hasPart rdf:resource="{resource}"/>'
        "</rdf:Description></rdf:RDF>"
    )
    source = _with_office_parts(_hwpx_sample(), {"META-INF/container.rdf": rdf.encode()})
    if valid:
        validate(source, ".hwpx")
    else:
        with pytest.raises(FileProtectionError):
            validate(source, ".hwpx")


def test_hwpx_generated_id_is_numeric_reversible_and_room_bound():
    name = "Contents/section0.xml"
    sample = _hwpx_sample()
    with ZipFile(io.BytesIO(sample)) as z:
        root = etree.fromstring(z.read(name))
    source_id = "3121190098"
    root.find("{*}p").set("id", source_id)
    source = _with_office_parts(sample, {name: etree.tostring(root)})
    vault = Vault()
    copy, _ = mask(source, ".hwpx", detect=lambda _: [], vault=vault)
    with ZipFile(io.BytesIO(copy)) as z:
        assert source_id.encode() not in z.read(name) + z.comment
        assert etree.fromstring(z.read(name)).find("{*}p").get("id").isdigit()
    with pytest.raises(FileProtectionError):
        verify(copy, ".hwpx", detect=lambda _: [], vault=Vault())
    wrong_type = Vault(dict.fromkeys(vault.entries, "private text"))
    with pytest.raises(FileProtectionError):
        verify(copy, ".hwpx", detect=lambda _: [], vault=wrong_type)
    recovered, report = restore(copy, ".hwpx", vault=vault)
    assert not report.unresolved
    with ZipFile(io.BytesIO(recovered)) as z:
        assert etree.fromstring(z.read(name)).find("{*}p").get("id") == source_id


@pytest.mark.parametrize("ref,valid", [("Kopfzeile", True), ("Unknown", False)])
def test_word_custom_style_id_is_opaque_and_references_follow_it(ref, valid):
    source = _docx(
        f'<w:p><w:pPr><w:pStyle w:val="{ref}"/><w:pPrChange><w:pPr><w:pStyle w:val="{ref}"/></w:pPr></w:pPrChange></w:pPr></w:p>'
    )
    with ZipFile(io.BytesIO(source)) as z:
        types = z.read(_TYPES).replace(
            b"</Types>",
            (
                b'<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>'
            ),
        )
    data = _with_office_parts(
        source,
        {
            _TYPES: types,
            "word/_rels/document.xml.rels": (
                f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId3" Type="{_OFFICE_RELS}/styles" Target="styles.xml"/></Relationships>'
            ).encode(),
            "word/styles.xml": f'<w:styles xmlns:w="{_WORD[1:-1]}"><w:style w:styleId="Kopfzeile"><w:name w:val="민수가 만든 스타일"/></w:style></w:styles>'.encode(),
        },
    )
    vault = Vault()
    if not valid:
        with pytest.raises(FileProtectionError):
            mask(data, ".docx", detect=lambda _: [], vault=vault)
        return

    def detector(text):
        return [match.span() for match in re.finditer("민수", text)]

    copy, _ = mask(data, ".docx", detect=detector, vault=vault)
    with ZipFile(io.BytesIO(copy)) as archive:
        for name in ("word/document.xml", "word/styles.xml"):
            assert b"Kopfzeile" not in archive.read(name)
            assert next(
                token for token, value in vault.entries.items() if value == "Kopfzeile"
            ).encode() in archive.read(name)
        assert "민수".encode() not in archive.read("word/styles.xml")
        assert "민수" in vault.entries.values()
    raw_ids, _ = restore(
        copy,
        ".docx",
        vault=Vault(
            {token: value for token, value in vault.entries.items() if value == "Kopfzeile"}
        ),
    )
    with pytest.raises(FileProtectionError, match="원본 스타일 식별자"):
        verify(raw_ids, ".docx", detect=detector, vault=vault)
    restored, report = restore(copy, ".docx", vault=vault)
    assert report.unresolved == 0
    with ZipFile(io.BytesIO(restored)) as archive:
        assert "민수가 만든 스타일".encode() in archive.read("word/styles.xml")


@pytest.mark.parametrize(
    ("company", "body", "protected"),
    [
        ("한빛 주식회사", "주식회사 설립 안내", set()),
        ("Your Company Name", "Please write your name and company here.", set()),
        ("한빛 주식회사", "한빛에서 한빛 주식회사 주식회사", {"한빛에서", "한빛 주식회사"}),
        ("LG", "algorithm LG", {"LG"}),
        ("Acme", "PreAcmePost ACME Acmes", {"ACME"}),
        ("SK", "desk task SK", {"SK"}),
        ("Acme Corp Ltd", "Acme Corp Ltd and Acme, Corp and Ltd", {"Acme Corp Ltd", "Acme"}),
    ],
)
def test_company_terms_apply_to_the_mask_and_residue_check(company, body, protected):
    props = etree.fromstring(_extended_properties("Microsoft Word"))
    etree.SubElement(props, f"{{{etree.QName(props).namespace}}}Company").text = company
    source = _with_office_parts(
        _docx(f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p>"),
        {"docProps/app.xml": etree.tostring(props)},
    )
    vault = Vault()
    copy, _ = mask(source, ".docx", detect=lambda _: [], vault=vault)
    assert set(vault.entries.values()) == protected
    recovered, report = restore(copy, ".docx", vault=vault)
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert body == etree.fromstring(archive.read("word/document.xml")).find(".//{*}t").text
    assert not report.unresolved


def test_word_filename_cache_and_tab_boundaries_roundtrip():
    paragraph = '<w:p><w:r><w:t>Left</w:t><w:ptab/><w:t>Right</w:t></w:r><w:fldSimple w:instr=" FILENAME "><w:r><w:t>memo.docx</w:t></w:r></w:fldSimple></w:p>'
    vault = Vault()
    source = _docx(paragraph)

    def detector(text):
        return [m.span() for m in re.finditer("LeftRight", text)]

    copy, _ = mask(source, ".docx", vault=vault, detect=detector)
    assert set(vault.entries.values()) == {"Left", "Right", "memo.docx"}
    recovered, report = restore(copy, ".docx", vault=vault)
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert paragraph.encode() in archive.read("word/document.xml")
    assert not report.unresolved
    with pytest.raises(FileProtectionError):
        mask(
            _docx(paragraph.replace("FILENAME", "INCLUDETEXT")),
            ".docx",
            vault=vault,
            detect=detector,
        )


def test_restore_hwpx_with_missing_id_comment_reports_failure():
    vault = Vault()
    source = _hwpx_numeric_attribute("tbl", "id", "1238471944")
    copy, _ = mask(source, ".hwpx", detect=lambda _: [], vault=vault)
    with pytest.raises(FileProtectionError, match="ZIP 주석이 유실"):
        restore(_with_office_parts(copy, {}), ".hwpx", vault=vault)


def test_hwpx_rejects_modified_scripts_even_with_expected_declarations():
    from pipeline.file_pseudonyms import hwpx_resave

    base = _hwpx_sample()
    with ZipFile(io.BytesIO(base)) as archive:
        package = etree.fromstring(archive.read(_HWPX_PACKAGE))
    manifest = package.find("{*}manifest")
    spine = package.find("{*}spine")
    parts = {}
    for name, (identifier, _) in hwpx_resave.SCRIPTS.items():
        etree.SubElement(
            manifest,
            hwpx_resave.OPF + "item",
            id=identifier,
            href=name,
            attrib={"media-type": "application/x-javascript ;charset=utf-16"},
        )
        etree.SubElement(spine, hwpx_resave.OPF + "itemref", idref=identifier, linear="yes")
        parts[name] = b"changed"
    parts[_HWPX_PACKAGE] = etree.tostring(package)
    with pytest.raises(FileProtectionError, match="한컴 재저장 부품"):
        mask(_with_office_parts(base, parts), ".hwpx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("count", [1259, 1260])
def test_hwpx_large_id_map_capacity(count):
    section_name = "Contents/section0.xml"
    base = _hwpx_sample()
    with ZipFile(io.BytesIO(base)) as source:
        section = etree.fromstring(source.read(section_name))
    paragraph = section.find("{*}p")
    for i in range(count):
        etree.SubElement(section, paragraph.tag, id=str(2000000000 + i))
    base = _with_office_parts(base, {section_name: etree.tostring(section)})
    vault = Vault()
    if count == 1260:
        with pytest.raises(FileProtectionError, match="65,535"):
            mask(base, ".hwpx", detect=lambda _: [], vault=vault)
        assert not vault.entries
    else:
        copy, _ = mask(base, ".hwpx", detect=lambda _: [], vault=vault)
        with ZipFile(io.BytesIO(copy)) as archive:
            assert len(archive.comment) == 65484


@pytest.mark.parametrize("extra", ["", "<b:Source/>"])
def test_word_only_removes_an_empty_bibliography(extra):
    bib = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"
    props = "http://schemas.openxmlformats.org/officeDocument/2006/customXml"
    base = _docx("<w:p/>")
    with ZipFile(io.BytesIO(base)) as source:
        types = source.read(_TYPES).replace(
            b"</Types>",
            b'<Override PartName="/customXml/itemProps1.xml" ContentType="application/vnd.openxmlformats-officedocument.customXmlProperties+xml"/></Types>',
        )

    def relation(kind, target):
        return f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId1" Type="{_OFFICE_RELS}/{kind}" Target="{target}"/></Relationships>'.encode()

    custom = {
        "customXml/item1.xml": f'<b:Sources xmlns:b="{bib}" SelectedStyle="\\APA.XSL" StyleName="APA">{extra}</b:Sources>'.encode(),
        "customXml/itemProps1.xml": f'<ds:datastoreItem xmlns:ds="{props}" ds:itemID="{{11111111-2222-3333-4444-555555555555}}"><ds:schemaRefs><ds:schemaRef ds:uri="{bib}"/></ds:schemaRefs></ds:datastoreItem>'.encode(),
        "customXml/_rels/item1.xml.rels": relation("customXmlProps", "itemProps1.xml"),
    }
    base = _with_office_parts(
        base,
        {
            **custom,
            _TYPES: types,
            "word/_rels/document.xml.rels": relation("customXml", "../customXml/item1.xml"),
        },
    )
    if extra:
        with pytest.raises(FileProtectionError):
            mask(base, ".docx", detect=lambda _: [], vault=Vault())
    else:
        copy, report = mask(base, ".docx", detect=lambda _: [], vault=Vault())
        assert set(report.removed_parts) == set(custom)
        with ZipFile(io.BytesIO(copy)) as archive:
            assert not set(custom).intersection(archive.namelist())


@pytest.mark.parametrize("fallback", ["decimal", "upperLetter"])
def test_word_numbering_choice_checks_shape_and_masks_custom_format(fallback):
    source = _docx("<w:p/>")
    numbering = f'<w:numbering xmlns:w="{_WORD[1:-1]}" xmlns:mc="{_MC}" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"><w:abstractNum><w:lvl><mc:AlternateContent><mc:Choice Requires="w14"><w:numFmt w:val="custom" w:format="010-0000-9876"/></mc:Choice><mc:Fallback><w:numFmt w:val="{fallback}"/></mc:Fallback></mc:AlternateContent></w:lvl></w:abstractNum></w:numbering>'
    with ZipFile(io.BytesIO(source)) as archive:
        types = archive.read(_TYPES).replace(
            b"</Types>",
            b'<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>',
        )
    relation = f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId1" Target="numbering.xml" Type="{_OFFICE_RELS}/numbering"/></Relationships>'
    source = _with_office_parts(
        source,
        {
            "word/numbering.xml": numbering.encode(),
            _TYPES: types,
            "word/_rels/document.xml.rels": relation.encode(),
        },
    )
    vault = Vault()
    if fallback != "decimal":
        with pytest.raises(FileProtectionError):
            mask(source, ".docx", detect=_find, vault=vault)
    else:
        copy, _ = mask(source, ".docx", detect=_find, vault=vault)
        with ZipFile(io.BytesIO(copy)) as archive:
            assert _PHONE not in archive.read("word/numbering.xml")
        restored, _ = restore(copy, ".docx", vault=vault)
        with ZipFile(io.BytesIO(restored)) as archive:
            assert _PHONE in archive.read("word/numbering.xml")


@pytest.mark.parametrize("base_styles", [True, False])
def test_word_effects_part_requires_the_standard_style_fallback(base_styles):
    source = _docx("<w:p/>")
    types = etree.Element("{http://schemas.openxmlformats.org/package/2006/content-types}Types")
    rels = etree.Element(f"{{{_PACKAGE_RELS}}}Relationships")
    parts = {}
    style_xml = f'<w:styles xmlns:w="{_WORD[1:-1]}"/>'.encode()
    for part, kind, mime in [
        (
            "stylesWithEffects.xml",
            "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects",
            "application/vnd.ms-word.stylesWithEffects+xml",
        ),
        (
            "styles.xml",
            _OFFICE_RELS + "/styles",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml",
        ),
    ]:
        if part == "styles.xml" and not base_styles:
            continue
        name = "word/" + part
        etree.SubElement(
            types,
            f"{{{etree.QName(types).namespace}}}Override",
            PartName="/" + name,
            ContentType=mime,
        )
        etree.SubElement(
            rels,
            f"{{{_PACKAGE_RELS}}}Relationship",
            Id=f"rId{len(rels) + 1}",
            Type=kind,
            Target=part,
        )
        parts[name] = style_xml
    with ZipFile(io.BytesIO(source)) as archive:
        original_types = etree.fromstring(archive.read(_TYPES))
    original_types.extend(types)
    source = _with_office_parts(
        source,
        {
            **parts,
            _TYPES: etree.tostring(original_types),
            "word/_rels/document.xml.rels": etree.tostring(rels),
        },
    )
    if base_styles:
        copy, report = mask(source, ".docx", detect=lambda _: [], vault=Vault())
        assert report.removed_parts == ("word/stylesWithEffects.xml",)
        with ZipFile(io.BytesIO(copy)) as archive:
            assert (
                "word/styles.xml" in archive.namelist()
                and "word/stylesWithEffects.xml" not in archive.namelist()
            )
            assert all(
                b"stylesWithEffects" not in archive.read(part)
                for part in (_TYPES, "word/_rels/document.xml.rels")
            )
    else:
        with pytest.raises(FileProtectionError):
            mask(source, ".docx", detect=lambda _: [], vault=Vault())


@pytest.mark.parametrize("policy", ["matcher_free", "known_values"])
@pytest.mark.parametrize("fmt", ["docx", "hwpx", "xlsx"])
def test_package_consistently_masks_context_dependent_names(
    fmt, policy, pinned_ner_manifest, monkeypatch
):
    if policy == "matcher_free":
        monkeypatch.delenv("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST", raising=False)
        monkeypatch.setattr(_known_values, "_load", _REAL_LOAD)
    else:
        _require_office_qualification()
    name = "정하늘"
    first, second = "결재 정하늘", "담당자 정하늘에게 연락하세요."
    assert not any(name in first[a:b] for a, b, _ in ner_spans(first))
    assert any(name == second[a:b] for a, b, _ in ner_spans(second))
    if fmt == "docx":
        source = _docx(
            "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in (first, second))
        )
        parts = ["word/document.xml"]
    elif fmt == "xlsx":
        source = _xlsx_with_cells({1: [("A1", "str", first, ""), ("B1", "str", second, "")]})
        parts = [_SHEET]
    else:
        source = _hwpx_sample()
        part = "Contents/section0.xml"
        with ZipFile(io.BytesIO(source)) as archive:
            section = etree.fromstring(archive.read(part))
        nodes = section.findall(".//{*}t")
        nodes[0].text, nodes[-1].text = first, second
        source = _with_office_parts(
            source,
            {part: etree.tostring(section), _PREVIEW: BOM_UTF16_LE + first.encode("utf-16-le")},
        )
        parts = [part, _PREVIEW]
    vault = Vault()

    def operate(op, data):
        return service._operate(
            FileProtectionInput(operation=op, format=fmt, data=""), data, vault, {}
        )

    if policy == "matcher_free":
        # Without copy-only checks the first mention stayed in the copy; the copy is not issued.
        with pytest.raises(BadRequestError) as blocked:
            operate("mask", source)
        assert blocked.value.code == "FILE_OFFICE_VERIFIER_REQUIRED"
        assert name not in blocked.value.message and not vault.entries
        return
    copy, _ = operate("mask", source)
    assert name in vault.entries.values()
    operate("verify", copy)
    recovered, report = operate("restore", copy)
    assert not report.unresolved
    with (
        ZipFile(io.BytesIO(copy)) as masked,
        ZipFile(io.BytesIO(recovered)) as restored,
        ZipFile(io.BytesIO(source)) as orig,
    ):
        for part in parts:
            if part == _PREVIEW:
                assert part not in masked.namelist() and part not in restored.namelist()
                continue
            assert name not in "".join(etree.fromstring(masked.read(part)).itertext())
            assert list(etree.fromstring(restored.read(part)).itertext()) == list(
                etree.fromstring(orig.read(part)).itertext()
            )


def _require_office_qualification() -> None:
    if matcher_factory(".docx") is None:
        pytest.skip("stage the VeilKit Office qualification wheel")


def _replace_qualified_part(data: bytes, part: str, old: bytes, new: bytes) -> bytes:
    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(output, "w") as target:
        target.comment = source.comment
        for name in source.namelist():
            raw = source.read(name)
            if name == part:
                assert old in raw
                raw = raw.replace(old, new)
            target.writestr(ZipInfo(name), raw, ZIP_DEFLATED)
    return output.getvalue()


@pytest.mark.parametrize(
    ("fmt", "attribute", "public_value", "detected_value", "invalid_value"),
    [
        ("docx", "w:val", "Footer", "Footer", "Footer Outside"),
        ("docx", "w:val", "Title", "Title", "Title Outside"),
        ("hwpx", "xmlVersion", "1.4", "1.4", "1.4 Outside"),
        ("hwpx", "buildNumber", "1", "1", "1 Outside"),
    ],
)
def test_qualification_validates_structural_values_before_skipping_repeats(
    fmt: str, attribute: str, public_value: str, detected_value: str, invalid_value: str
) -> None:
    _require_office_qualification()
    seed = "seed " + detected_value
    if fmt == "docx":
        part = "word/document.xml"
        source = _docx(
            f'<w:p><w:pPr><w:pStyle w:val="{public_value}"/></w:pPr>'
            f"<w:r><w:t>{seed}</w:t></w:r></w:p>"
        )
        with ZipFile(io.BytesIO(source)) as archive:
            types = archive.read(_TYPES).replace(
                b"</Types>",
                b'<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
            )
        source = _with_office_parts(
            source,
            {
                _TYPES: types,
                "word/_rels/document.xml.rels": (
                    f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId3" '
                    f'Type="{_OFFICE_RELS}/styles" Target="styles.xml"/></Relationships>'
                ).encode(),
                "word/styles.xml": (
                    f'<w:styles xmlns:w="{_WORD[1:-1]}"><w:style w:styleId="{public_value}"/>'
                    "</w:styles>"
                ).encode(),
            },
        )
    elif fmt == "hwpx":
        part = "version.xml"
        header_name = "Contents/header.xml"
        section_name = "Contents/section0.xml"
        source = _hwpx_sample()
        with ZipFile(io.BytesIO(source)) as archive:
            section = etree.fromstring(archive.read(section_name))
            header = etree.fromstring(archive.read(header_name))
        paragraph = "{" + etree.QName(section.find(".//{*}t")).namespace + "}"
        header.clear()
        section.clear()
        node = etree.SubElement(section, paragraph + "p")
        run = etree.SubElement(node, paragraph + "run")
        etree.SubElement(run, paragraph + "t").text = seed
        source = _with_office_parts(
            source,
            {
                header_name: etree.tostring(header),
                section_name: etree.tostring(section),
                part: (
                    '<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
                    f'application="Hancom Office Hangul" {attribute}="{public_value}"/>'
                ).encode(),
            },
        )

    def detect_seed(text: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if text == seed else []

    suffix = "." + fmt
    vault = Vault()
    issued, _ = mask(source, suffix, detect=detect_seed, vault=vault)
    assert detected_value in vault.entries.values()
    verify(issued, suffix, detect=detect_seed, vault=vault)

    valid = f'{attribute}="{public_value}"'.encode()
    invalid = f'{attribute}="{invalid_value}"'.encode()
    reason = "스타일 선언" if fmt == "docx" else RESIDUE_ERROR
    malformed_source = _replace_qualified_part(source, part, valid, invalid)
    with pytest.raises(FileProtectionError, match=reason):
        mask(malformed_source, suffix, detect=detect_seed, vault=Vault())
    malformed_copy = _replace_qualified_part(issued, part, valid, invalid)
    with pytest.raises(FileProtectionError, match=reason):
        verify(malformed_copy, suffix, detect=detect_seed, vault=vault)

    def detect_field(text: str) -> list[tuple[int, int]]:
        return [(0, len(text))] if text == public_value else detect_seed(text)

    with pytest.raises(FileProtectionError):
        mask(source, suffix, detect=detect_field, detect_structure=detect_field, vault=Vault())
    with pytest.raises(FileProtectionError):
        verify(issued, suffix, detect=detect_field, detect_structure=detect_field, vault=vault)


def test_qualification_only_exempts_registered_stock_font() -> None:
    _require_office_qualification()
    source = _docx(
        '<w:p><w:r><w:rPr><w:rFonts w:ascii="Arial"/></w:rPr><w:t>seed Arial</w:t></w:r></w:p>'
    )

    def detect(text: str) -> list[tuple[int, int]]:
        return [(5, len(text))] if text == "seed Arial" else []

    vault = Vault()
    issued, _ = mask(source, ".docx", detect=detect, vault=vault)
    verify(issued, ".docx", detect=detect, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        assert b'w:ascii="Arial"' in archive.read("word/document.xml")
    tampered = _replace_qualified_part(
        issued, "word/document.xml", b'w:ascii="Arial"', b'w:ascii="Arial Outside"'
    )
    with pytest.raises(FileProtectionError):
        verify(tampered, ".docx", detect=detect, vault=vault)


@pytest.mark.parametrize(
    ("control", "name", "before"),
    [
        ("<w:tab/>", "John Smith", True),
        ("<w:br/>", "John Smith", True),
        ('<w:ptab w:alignment="right" w:relativeTo="margin" w:leader="none"/>', "Right", True),
        ("<w:tab/>", "Kim", True),
        ("<w:tab/>", "jsmith@example.test", True),
        ("<w:tab/>", "John Smith", False),
        ("<w:cr/>", "John Smith", False),
        ('<w:sym w:font="Symbol" w:char="F0B7"/>', "John Smith", True),
    ],
)
def test_qualification_matches_word_originals_at_controls(
    control: str, name: str, before: bool
) -> None:
    _require_office_qualification()
    seed = "seed " + name
    left, right = ("Manager", name) if before else (name, "Manager")
    source = _docx(
        f"<w:p><w:r><w:t>{seed}</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>{left}</w:t>{control}<w:t>{right}</w:t></w:r></w:p>"
    )
    vault = Vault()

    def detect(text: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if text == seed else []

    issued, _ = mask(source, ".docx", detect=detect, vault=vault)
    verify(issued, ".docx", detect=detect, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        xml = archive.read("word/document.xml")
        token = re.findall(rb"\[FILE_PII_[a-f0-9]{32}\]", xml)[-1]
        assert name.encode() not in xml
        assert control.encode().split()[0].removesuffix(b"/>") in xml
    edited = _replace_qualified_part(issued, "word/document.xml", token, name.encode())
    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        verify(edited, ".docx", detect=detect, vault=vault)


@pytest.mark.parametrize("name", ["John Smith", "JohnSmith"])
def test_qualification_rejects_word_match_crossing_control(name: str) -> None:
    _require_office_qualification()
    seed = "seed " + name
    source = _docx(
        f"<w:p><w:r><w:t>{seed}</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>John</w:t><w:br/><w:t>Smith</w:t></w:r></w:p>"
    )

    def detect(text: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if text == seed else []

    with pytest.raises(FileProtectionError):
        mask(source, ".docx", detect=detect, vault=Vault())


@pytest.mark.parametrize("marker", ["_x0009_", "&#10;", "&amp;P"])
def test_qualification_checks_excel_header_control_views(marker: str) -> None:
    _require_office_qualification()
    seed = "seed John Smith"
    source = _xlsx_with_cells({1: [("A1", "str", seed, "")]})
    with ZipFile(io.BytesIO(source)) as archive:
        sheet = archive.read(_SHEET).replace(
            b"</worksheet>",
            f"<headerFooter><oddHeader>Manager{marker}John Smith</oddHeader></headerFooter>"
            "</worksheet>".encode(),
        )
    source = _with_office_parts(source, {_SHEET: sheet})

    def detect(text: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if text == seed else []

    vault = Vault()
    issued, _ = mask(source, ".xlsx", detect=detect, vault=vault)
    verify(issued, ".xlsx", detect=detect, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        assert b"John Smith" not in archive.read(_SHEET)


@pytest.mark.parametrize("control", ["tab", "lineBreak", "fieldBegin", "fieldEnd"])
def test_qualification_rejects_hwpx_original_after_inline_control(control: str) -> None:
    _require_office_qualification()
    part = "Contents/section0.xml"
    seed = "seed John Smith"
    source = _hwpx_sample()
    with ZipFile(io.BytesIO(source)) as archive:
        section = etree.fromstring(archive.read(part))
    text = section.find(".//{*}t")
    text.text = seed
    namespace = "{" + etree.QName(text).namespace + "}"
    paragraph = etree.SubElement(section, namespace + "p")
    run = etree.SubElement(paragraph, namespace + "run")
    mixed = etree.SubElement(run, namespace + "t")
    mixed.text = "Manager"
    etree.SubElement(mixed, namespace + control).tail = "John Smith"
    source = _with_office_parts(source, {part: etree.tostring(section)})

    def detect(value: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if value == seed else []

    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        mask(source, ".hwpx", detect=detect, vault=Vault())


def test_qualification_rejects_payload_after_copy_reference() -> None:
    _require_office_qualification()
    vault = Vault()
    issued, _ = mask(_docx(), ".docx", detect=_find, vault=vault)
    modified = io.BytesIO(issued)
    with ZipFile(modified, "a") as archive:
        archive.comment += _PHONE
    with pytest.raises(FileProtectionError):
        verify(modified.getvalue(), ".docx", detect=_find, vault=vault)


@pytest.mark.parametrize(
    ("kind", "identifier", "original"),
    [
        ("paraId", "0ABCDEF1", "0ABCDEF1"),
        ("paraId", "12345678", "12345678"),
        ("textId", "12345678", "12345678"),
        ("rsid", "12345678", "12345678"),
        ("docx", "R4111111111111111", "4111111111111111"),
        ("xlsx", "rId1234", "1234"),
        ("xlsx", "R4111111111111111", "4111111111111111"),
    ],
)
def test_qualification_regenerates_colliding_ids_and_rejects_reinsertion(
    kind: str, identifier: str, original: str
) -> None:
    _require_office_qualification()
    seed = "seed " + original
    linked = None
    if kind in {"paraId", "textId", "rsid"}:
        suffix = ".docx"
        part = "word/document.xml"
        if kind == "rsid":
            attrs = f'w:rsidR="{identifier}"'
            linked = "word/settings.xml"
        else:
            w14 = "http://schemas.microsoft.com/office/word/2010/wordml"
            attrs = f'xmlns:w14="{w14}" w14:{kind}="{identifier}"'
        source = _docx(f"<w:p {attrs}><w:r><w:t>{seed}</w:t></w:r></w:p>")
        if linked:
            source = _with_office_parts(
                source,
                {
                    linked: (
                        f'<w:settings xmlns:w="{_WORD[1:-1]}"><w:rsids>'
                        f'<w:rsid w:val="{identifier}"/></w:rsids></w:settings>'
                    ).encode()
                },
            )
    elif kind == "docx":
        suffix = ".docx"
        part = "_rels/.rels"
        source = _docx(f"<w:p><w:r><w:t>{seed}</w:t></w:r></w:p>")
        source = _replace_qualified_part(source, part, b'Id="r1"', f'Id="{identifier}"'.encode())
    else:
        suffix = ".xlsx"
        part = "_rels/.rels"
        source = _xlsx_with_cells({1: [("A1", "str", seed, "")]})
        with ZipFile(io.BytesIO(source)) as archive:
            relationships = etree.fromstring(archive.read(part))
        relationships.find(f"{_PR}Relationship").set("Id", identifier)
        source = _with_office_parts(source, {part: etree.tostring(relationships)})

    def detect(value: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if value == seed else []

    vault = Vault()
    issued, _ = mask(source, suffix, detect=detect, vault=vault)
    verify(issued, suffix, detect=detect, vault=vault)
    (scope,) = vault.office_scopes.values()
    (aliases,) = scope.generated_ids.values()
    (alias,) = aliases
    assert aliases[alias] == identifier
    with ZipFile(io.BytesIO(issued)) as archive:
        assert identifier.encode() not in archive.read(part)
        if linked:
            assert alias.encode() in archive.read(linked)

    tampered = _replace_qualified_part(issued, part, alias.encode(), identifier.encode())
    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        verify(tampered, suffix, detect=detect, vault=vault)
    if kind == "docx":

        def detect_card(text: str) -> list[tuple[int, int]]:
            return [match.span() for match in re.finditer(original, text)]

        with pytest.raises(FileProtectionError):
            mask(source, suffix, detect=detect_card, vault=Vault())

    room = uuid4()
    sealed = seal_vault(vault, room=room, revision=1, secret="test-secret")
    reloaded = load_vault(sealed, room=room, revision=1, secret="test-secret")
    recovered, report = restore(issued, suffix, vault=reloaded)
    assert report.unresolved == 0
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert identifier.encode() in archive.read(part)
        if linked:
            assert identifier.encode() in archive.read(linked)


@pytest.mark.parametrize(
    ("attribute", "original"), [("buildNumber", "4242"), ("xmlVersion", "42.42")]
)
def test_qualification_rejects_original_in_unlisted_hwpx_version(
    attribute: str, original: str
) -> None:
    _require_office_qualification()
    seed = "seed " + original
    source = _hwpx_sample()
    part = "Contents/section0.xml"
    with ZipFile(io.BytesIO(source)) as archive:
        section = etree.fromstring(archive.read(part))
    section.find(".//{*}t").text = seed
    version = (
        '<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" '
        f'application="Hancom Office Hangul" {attribute}="1"/>'
    ).encode()
    source = _with_office_parts(source, {part: etree.tostring(section), "version.xml": version})
    old = f'{attribute}="1"'.encode()
    new = f'{attribute}="{original}"'.encode()

    def detect(value: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if value == seed else []

    vault = Vault()
    issued, _ = mask(source, ".hwpx", detect=detect, vault=vault)
    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        mask(
            _replace_qualified_part(source, "version.xml", old, new),
            ".hwpx",
            detect=detect,
            vault=Vault(),
        )
    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        verify(
            _replace_qualified_part(issued, "version.xml", old, new),
            ".hwpx",
            detect=detect,
            vault=vault,
        )


def test_qualification_regenerates_colliding_small_hwpx_table_id() -> None:
    _require_office_qualification()
    part = "Contents/section0.xml"
    identifier = "4242"
    seed = "seed " + identifier
    source = _hwpx_numeric_attribute("tbl", "id", identifier, seed)

    def detect(value: str) -> list[tuple[int, int]]:
        return [(5, len(seed))] if value == seed else []

    vault = Vault()
    issued, _ = mask(source, ".hwpx", detect=detect, vault=vault)
    verify(issued, ".hwpx", detect=detect, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        alias = etree.fromstring(archive.read(part)).find(".//{*}tbl").attrib["id"]
        assert alias != identifier and alias.isdecimal()
    recovered, report = restore(issued, ".hwpx", vault=vault)
    assert report.unresolved == 0
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert etree.fromstring(archive.read(part)).find(".//{*}tbl").get("id") == identifier


def test_qualification_verifies_same_copy_originals_and_preserves_old_copies(monkeypatch) -> None:
    _require_office_qualification()
    name = "정하늘"
    part = "word/document.xml"
    source = _docx(
        "<w:p><w:r><w:t>public-control</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>담당자 {name}</w:t></w:r></w:p>"
    )

    def detect_name(text: str) -> list[tuple[int, int]]:
        return [match.span(1) for match in re.finditer(f"담당자 ({name})", text)]

    vault = Vault()
    with monkeypatch.context() as baseline:
        baseline.delenv("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST")
        old, _ = mask(source, ".docx", detect=detect_name, vault=vault)
    qualified, _ = mask(source, ".docx", detect=detect_name, vault=vault)
    room = uuid4()
    sealed = seal_vault(vault, room=room, revision=1, secret="test-secret")
    vault = load_vault(sealed, room=room, revision=1, secret="test-secret")
    verify(old, ".docx", detect=detect_name, vault=vault)
    previous, report = restore(old, ".docx", vault=vault)
    assert report.unresolved == 0
    with ZipFile(io.BytesIO(previous)) as archive:
        assert name.encode() in archive.read(part)
    verify(qualified, ".docx", detect=detect_name, vault=vault)
    with pytest.raises(FileProtectionError, match=SCOPE_ERROR):
        verify(qualified, ".docx", detect=detect_name, vault=Vault())
    tampered = _replace_qualified_part(qualified, part, b"public-control", name.encode())
    with pytest.raises(FileProtectionError, match=RESIDUE_ERROR):
        verify(tampered, ".docx", detect=detect_name, vault=vault)
    stripped = _replace_qualified_part(qualified, part, b"public-control", b"public-control")
    with ZipFile(io.BytesIO(stripped)) as archive:
        assert archive.comment
    stripped = stripped[: -(len(archive.comment) + 2)] + b"\x00\x00"
    with pytest.raises(FileProtectionError, match=SCOPE_ERROR):
        verify(stripped, ".docx", detect=detect_name, vault=vault)


@pytest.mark.anyio
async def test_qualification_endpoint_reports_residue_and_rejects_another_room(
    protected_room, monkeypatch
) -> None:
    _require_office_qualification()
    client, room, second, *_ = protected_room
    path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    other_path = f"/api/v1/conversations/{second.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ensure_ner_profile", lambda *_: None)
    original = "정하늘"

    def contextual(text: str, *_args, **_kwargs) -> list[tuple[int, int]]:
        return [(4, 7)] if text == "담당자 " + original else []

    monkeypatch.setattr(service, "_detected_spans", contextual)
    source = _docx(
        f"<w:p><w:r><w:t>담당자 {original}</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>public-control</w:t></w:r></w:p>"
    )
    response = await client.post(path, json={**_body("mask", source), "format": "docx"})
    assert response.status_code == 200
    issued = base64.b64decode(response.json()["data"])
    foreign = await client.post(other_path, json={**_body("verify", issued), "format": "docx"})
    assert foreign.status_code == 400 and foreign.json()["error"]["message"] == SCOPE_ERROR

    tampered = _replace_qualified_part(
        issued, "word/document.xml", b"public-control", original.encode()
    )
    residual = await client.post(path, json={**_body("verify", tampered), "format": "docx"})
    assert residual.status_code == 400
    assert residual.json()["error"]["code"] == "FILE_PROTECTION_REJECTED"
    assert residual.json()["error"]["message"] == RESIDUE_ERROR


def test_qualification_masks_korean_compounds_but_keeps_unrelated_latin_substrings() -> None:
    _require_office_qualification()
    texts = ("seed 김구 Ann", "담당자김구에게", "김구Jr", "Joanna Annual", "Ann")
    source = _docx("".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in texts))
    vault = Vault()

    def seed(text: str) -> list[tuple[int, int]]:
        return [(5, 7), (8, 11)] if text == texts[0] else []

    issued, _ = mask(source, ".docx", detect=seed, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        assert b"Joanna Annual" in archive.read("word/document.xml")
        assert "김구".encode() not in archive.read("word/document.xml")
    recovered, report = restore(issued, ".docx", vault=vault)
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert [
            "".join(node.itertext())
            for node in etree.fromstring(archive.read("word/document.xml")).iter(_WORD + "t")
        ] == list(texts)
    assert report.unresolved == 0


@pytest.mark.parametrize("fmt", ["docx", "xlsx"])
@pytest.mark.parametrize("colliding_id", [False, True])
def test_qualification_suspends_external_link_and_restores_exact_target(
    fmt: str, colliding_id: bool
) -> None:
    _require_office_qualification()
    target = "https://example.test/contact?q=John+Sm%2569th"
    if fmt == "docx":
        part = "word/_rels/document.xml.rels"
        source = _docx(
            f'<w:p xmlns:r="{_OFFICE_RELS}"><w:hyperlink r:id="rId2">'
            "<w:r><w:t>Contact</w:t></w:r></w:hyperlink></w:p>"
        )
        source = _with_office_parts(
            source,
            {
                part: (
                    f'<Relationships xmlns="{_PACKAGE_RELS}"><Relationship Id="rId2" '
                    f'Type="{_OFFICE_RELS}/hyperlink" Target="{target}" TargetMode="External"/>'
                    "</Relationships>"
                ).encode()
            },
        )
    else:
        part = _SHEET_RELS
        source = _editor_workbook(
            hyperlink=target, external=True, repeats=("seed rId2",) if colliding_id else ()
        )
    source_part = "word/document.xml" if fmt == "docx" else _SHEET
    with ZipFile(io.BytesIO(source)) as archive:
        relation = etree.fromstring(archive.read(part)).find(f"{_PR}Relationship")
        original_id = relation.attrib["Id"]
        text = etree.fromstring(archive.read(source_part))
    if colliding_id and fmt == "docx":
        text.find(".//{*}t").text = "seed " + original_id
        source = _with_office_parts(source, {source_part: etree.tostring(text)})

    def detect(text: str) -> list[tuple[int, int]]:
        return [(5, len(text))] if colliding_id and text == "seed " + original_id else _find(text)

    vault = Vault()
    issued, _ = mask(source, "." + fmt, detect=detect, vault=vault)
    verify(issued, "." + fmt, detect=detect, vault=vault)
    with ZipFile(io.BytesIO(issued)) as archive:
        rel = etree.fromstring(archive.read(part)).find(f"{_PR}Relationship")
        placeholder = rel.attrib["Target"]
        assert placeholder.startswith("about:blank#pooka-link-")
        assert (rel.attrib["Id"] != original_id) is colliding_id
        assert (
            etree.fromstring(archive.read(source_part))
            .find(".//{*}hyperlink")
            .get("{" + _OFFICE_RELS + "}id")
            == rel.attrib["Id"]
        )
    tampered = _replace_qualified_part(issued, part, placeholder.encode(), target.encode())
    with pytest.raises(FileProtectionError, match="외부 링크"):
        verify(tampered, "." + fmt, detect=_find, vault=vault)
    recovered, report = restore(issued, "." + fmt, vault=vault)
    assert report.unresolved == 0
    with ZipFile(io.BytesIO(recovered)) as archive:
        rel = etree.fromstring(archive.read(part)).find(f"{_PR}Relationship")
        assert rel.get("Target") == target and rel.get("Id") == original_id
        assert (
            etree.fromstring(archive.read(source_part))
            .find(".//{*}hyperlink")
            .get("{" + _OFFICE_RELS + "}id")
            == original_id
        )


@pytest.mark.parametrize("field", ["PAGE", "NUMPAGES", "PAGE \\* MERGEFORMAT"])
def test_page_fields_issue_with_pinned_ner(field, pinned_ner_manifest):
    source = _docx(
        f'<w:p><w:fldSimple w:instr=" {field} "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p>'
    )
    copy, _ = service._operate(
        FileProtectionInput(operation="mask", format="docx", data=""), source, Vault(), {}
    )
    with ZipFile(io.BytesIO(copy)) as archive:
        assert (
            etree.fromstring(archive.read("word/document.xml"))
            .find(".//{*}fldSimple")
            .get(_WORD + "instr")
            .strip()
            == field
        )


@pytest.mark.parametrize("style_id", ["TableNormal", "NoList"])
def test_word_preserves_default_table_and_numbering_styles(style_id):
    from collections import Counter

    from pipeline.file_pseudonyms import word_styles

    assert word_styles.check_id(style_id, Counter({style_id: 1}))
