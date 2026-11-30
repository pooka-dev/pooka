"""Same-format file bytes through the room's protected HTTP workflow."""

import asyncio
import base64
import io
import json
import os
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
from PIL import Image, ImageDraw
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.core.crypto import encrypt_value
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.file_pseudonyms import FileProtectionInput
from app.services.file_upload import FileUploadService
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
from pipeline.file_pseudonyms.editor_terms import EditorTerms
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
    data = (
        (_FIXTURES / filename).read_bytes()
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


def _assert_no_private_zip_text(archive: ZipFile, fragments: tuple[str, ...]) -> None:
    for member in archive.infolist():
        assert not member.comment and not member.extra
        raw = archive.read(member)
        for fragment in fragments:
            assert fragment not in member.filename
            for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
                if fragment.encode(encoding) in raw:
                    decoded = TOKEN.sub("", raw.decode(encoding, errors="ignore"))
                    assert fragment not in decoded, (member.filename, fragment, encoding)
    assert not archive.comment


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


def test_hwpx_creator_is_checked_in_an_unrecognized_attribute_value() -> None:
    source = _hwpx_editor_sample(b"Public notice")
    with ZipFile(io.BytesIO(source)) as archive:
        data = _with_office_parts(
            source,
            {
                _HWPX_PACKAGE: archive.read(_HWPX_PACKAGE).replace(_HWPX_AUTHOR.encode(), b"user"),
                "settings.xml": b'<settings lang="USER"/>',
            },
        )
    with pytest.raises(FileProtectionError, match="가릴 값"):
        mask(data, ".hwpx", detect=lambda _: [], vault=Vault())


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
            path = "docProps/core.xml"
            core_ns = _PACKAGE_RELS.rsplit("/", 1)[0] + "/metadata/core-properties"
            changes[path] = (
                f'<cp:coreProperties xmlns:cp="{core_ns}"><cp:lastModifiedBy>{text}</cp:lastModifiedBy></cp:coreProperties>'.encode()
            )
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


def test_workbook_grouped_numeric_cell_still_protects_a_structured_identifier(
    office_detectors: tuple[Detector, Detector],
) -> None:
    data = (_FIXTURES / "master.xlsx").read_bytes()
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
        (".xlsx", (_FIXTURES / "master.xlsx").read_bytes()),
        (".hwpx", _hwpx_sample()),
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


@pytest.mark.anyio
@pytest.mark.parametrize("suffix", ["docx", "hwpx"])
async def test_editor_file_copy_leaves_stored_origin_and_approved_workbook_unchanged(
    suffix: str, protected_room, sqlite_db_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, room, *_ = protected_room
    room_url = f"/api/v1/conversations/{room.id}"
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
    data = (
        _word_people_sample()
        if suffix == "docx"
        else _hwpx_editor_sample(BOM_UTF16_LE + _hwpx_section_text().encode("utf-16-le"))
    )

    async def skip_preview(*_: object) -> None:
        return None

    monkeypatch.setattr(FileUploadService, "parse_content", skip_preview)
    mime = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if suffix == "docx"
        else "application/hwp+zip"
    )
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
    with pytest.raises(FileProtectionError, match="새 가명 사본"):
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
        (_SHEET, "sheetData/row", "spans", "1:11"),
        (_SHEET, "sheetViews/sheetView", "zoomScale", "367"),
        (_SHEET, "sheetViews/sheetView/selection", "sqref", "B12:G30 C7"),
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
    ['CONCAT("010","1234","5678")', "WEBSERVICE(A1)", "SUM('[other.xlsx]Sheet1'!A1)"],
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
