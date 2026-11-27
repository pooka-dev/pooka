"""Same-format file bytes through the room's protected HTTP workflow."""

import base64
import io
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.services.pii import file_pseudonyms as service
from pipeline.file_pseudonyms import FileProtectionError, Vault, mask, restore, verify
from pipeline.privacy import detect

_PHONE = b"010-0000-9876"
_OWNER_SOURCE = "고객 연락처 010-0000-9876\r\n".encode()
_FIXTURES = Path(__file__).parent / "fixtures" / "documents"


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
async def test_pseudonym_http_export_restore_is_encrypted_and_room_scoped(
    protected_room, sqlite_db_path, monkeypatch
) -> None:
    client, room, second, another, room_owner = protected_room
    first_path = f"/api/v1/conversations/{room.id}/file-pseudonyms"
    second_path = f"/api/v1/conversations/{second.id}/file-pseudonyms"
    monkeypatch.setattr(service, "active_profile", lambda: (Path("fixture"), "simulated"))
    monkeypatch.setattr(service, "ner_spans", lambda _: [])
    masked = await client.post(first_path, json=_body("mask", _OWNER_SOURCE))
    assert masked.status_code == 200, masked.text
    assert masked.headers["cache-control"] == "private, no-store"
    result = masked.json()
    copy = base64.b64decode(result["data"])
    assert b"FILE_PII_" in copy and _PHONE not in copy
    assert result["filename"] == "가명-사본.txt" and result["changed"] == 1

    with closing(sqlite3.connect(sqlite_db_path)) as connection:
        (ciphertext,) = connection.execute(
            "SELECT ciphertext FROM file_pseudonym_vaults"
        ).fetchone()
        assert ciphertext.startswith("enc:") and _PHONE.decode() not in ciphertext

    checked = await client.post(first_path, json=_body("verify", copy))
    assert checked.status_code == 200 and checked.json()["sha256"] == result["sha256"]
    output = await client.post(first_path, json=_body("restore", copy))
    assert output.status_code == 200 and base64.b64decode(output.json()["data"]) == _OWNER_SOURCE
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
async def test_pseudonym_http_needs_pinned_detector_for_export(
    protected_room,
) -> None:
    client, room, *_ = protected_room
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
