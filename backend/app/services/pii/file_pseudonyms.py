"""Perform protected file operations inside an owned room, using a local pinned detector."""

import asyncio
import base64
import hashlib
import logging
import sqlite3
import time
from uuid import UUID

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AlreadyExistsError, AppException, BadRequestError, NotFoundError
from app.repositories import file_pseudonym as repo
from app.schemas.file_pseudonyms import FileProtectionInput, FileProtectionResult
from app.services.conversation import ConversationService
from app.services.pii import veilkit_text
from app.services.pii.file_keysets import load_vault, seal_vault
from app.services.protected_runtime import DocumentVault, room_dictionary
from app.services.protected_runtime.ner import active_profile, ensure_ner_profile, ner_spans
from app.services.protected_runtime.privacy import TOKEN, ProtectionError
from pipeline.file_pseudonyms import (
    MAX_BYTES,
    Detector,
    FileProtectionError,
    Report,
    Vault,
    mask,
    restore,
    verify,
)
from pipeline.file_pseudonyms.known_values import OFFICE_SUFFIXES, matcher_factory

# Stay below the JSON proxy's 5 MiB body cap, including Base64 and request fields.
_MAX_UPLOAD = min(MAX_BYTES, 3 * 1024 * 1024)
_DETECTION_SLOT = asyncio.Semaphore(1)
_logger = logging.getLogger(__name__)


def _decode(value: str) -> bytes:
    if len(value) > (_MAX_UPLOAD + 2) // 3 * 4:
        raise BadRequestError(message="가명 처리할 파일은 3 MiB 이하로 선택하세요.")
    try:
        data = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise BadRequestError(message="파일을 읽지 못했습니다.") from exc
    if not data or len(data) > _MAX_UPLOAD:
        raise BadRequestError(message="비어 있거나 3 MiB를 넘는 파일은 처리할 수 없습니다.")
    return data


def _detected_spans(
    text: str, detector: DocumentVault, *, use_ner: bool = True
) -> list[tuple[int, int]]:
    """Recover exact source offsets from the shared detector's guarded masking output."""
    if not text.strip():
        return []
    masked = detector.mask(text, entities=ner_spans(text) if use_ner else ())
    original_offset = masked_offset = 0
    spans = []
    for token in TOKEN.finditer(masked):
        before = masked[masked_offset : token.start()]
        length = len(before)
        if text[original_offset : original_offset + length] != before:
            raise FileProtectionError("개인정보 검사 위치를 확인하지 못했습니다.")
        original_offset += length
        value = detector.restore(token[0])
        end = original_offset + len(value)
        if text[original_offset:end] != value:
            raise FileProtectionError("개인정보 검사 값을 확인하지 못했습니다.")
        spans.append((original_offset, end))
        original_offset = end
        masked_offset = token.end()
    if text[original_offset:] != masked[masked_offset:]:
        raise FileProtectionError("개인정보 검사 결과가 원문과 일치하지 않습니다.")
    return spans


def _office_copy_checked(suffix: str) -> bool:
    """ADR 0008 (2026-12-06): issue Office copies only with the copy-only original check."""
    return suffix not in OFFICE_SUFFIXES or matcher_factory(suffix) is not None


def _operate(
    request: FileProtectionInput, data: bytes, vault: Vault, terms: dict[str, str]
) -> tuple[bytes | None, Report]:
    suffix = "." + request.format
    new_text = suffix == ".txt" and veilkit_text.uses_text_keyset(data)
    if request.operation == "restore":
        if new_text:
            if not veilkit_text.ENABLED:
                raise FileProtectionError("이 가명 사본을 복원하려면 새 VeilKit 버전이 필요합니다.")
            return veilkit_text.restore_text(data, vault)
        return restore(data, suffix, vault=vault)

    profile = active_profile()
    if profile[0] is None:
        raise BadRequestError(
            message="검증된 한국어 개인정보 탐지기를 활성화한 뒤 가명 사본을 만들 수 있습니다.",
            code="FILE_NER_REQUIRED",
        )
    if request.operation == "mask" and not _office_copy_checked(suffix):
        raise BadRequestError(
            message="이 실행 환경은 Word·한컴·Excel 사본의 원문 잔존 검사를 지원하지 않아 "
            "가명 사본을 만들지 않았습니다.",
            code="FILE_OFFICE_VERIFIER_REQUIRED",
        )
    deadline = time.monotonic() + 15.0
    cached: dict[tuple[str, bool], list[tuple[int, int]]] = {}
    ensure_ner_profile(profile[0], profile[1])

    def detect(text: str, *, use_ner: bool = True) -> list[tuple[int, int]]:
        if time.monotonic() > deadline:
            raise FileProtectionError("파일의 개인정보 검사 시간이 초과되었습니다.")
        key = (text, use_ner)
        if key not in cached:
            # No alias expansion here: restoring a file must recover the exact source spelling.
            with DocumentVault(terms) as detector:
                if active_profile() != profile:
                    raise FileProtectionError("파일 검사 중 개인정보 탐지 프로필이 바뀌었습니다.")
                cached[key] = _detected_spans(text, detector, use_ner=use_ner)
                if active_profile() != profile:
                    raise FileProtectionError("파일 검사 중 개인정보 탐지 프로필이 바뀌었습니다.")
        return cached[key]

    def detect_structure(text: str) -> list[tuple[int, int]]:
        return detect(text, use_ner=False)

    guarded_detector: Detector = detect
    with DocumentVault(terms) as term_guard:
        if request.operation == "verify":
            if new_text:
                veilkit_text.verify_text(data, vault, guarded_detector)
                return None, Report(0, 0)
            verify(
                data,
                suffix,
                detect=guarded_detector,
                vault=vault,
                detect_structure=detect_structure,
                has_protected_term=term_guard.has_protected_term,
            )
            return None, Report(0, 0)
        if (
            suffix == ".txt"
            and veilkit_text.ENABLED
            and (veiled := veilkit_text.mask_text(data, vault, guarded_detector)) is not None
        ):
            return veiled
        return mask(
            data,
            suffix,
            detect=guarded_detector,
            vault=vault,
            detect_structure=detect_structure,
            has_protected_term=term_guard.has_protected_term,
            remove_xlsx_printer_settings=settings.FILE_PSEUDONYMS_REMOVE_XLSX_PRINTER_SETTINGS,
        )


class FilePseudonymService:
    def __init__(self, db: AsyncSession, room: UUID, user: UUID) -> None:
        self.db = db
        self.room = room
        self.user = user

    async def transform(self, request: FileProtectionInput) -> FileProtectionResult:
        room = await ConversationService(self.db).get_conversation(self.room, user_id=self.user)
        if room.user_id != self.user:
            raise NotFoundError(message="Owned conversation not found.")

        data = _decode(request.data.get_secret_value())
        row = await repo.read(self.db, self.room)
        revision = row.revision if row else None
        vault = (
            load_vault(
                row.ciphertext, room=self.room, revision=row.revision, secret=settings.SECRET_KEY
            )
            if row
            else Vault()
        )
        previous_entries = vault.entries
        previous_paths = vault.excel_paths
        previous_scopes = vault.office_scopes
        previous_text_keysets = vault.text_keysets

        terms, _ = await room_dictionary(self.db, self.room)
        async with _DETECTION_SLOT:
            try:
                output, report = await asyncio.to_thread(_operate, request, data, vault, terms)
            except (FileProtectionError, ProtectionError) as exc:
                raise BadRequestError(message=str(exc), code="FILE_PROTECTION_REJECTED") from exc
            except AppException:
                raise
            except Exception as exc:
                # Exception text and tracebacks can carry document values; log only the type.
                _logger.warning("File protection stopped by %s", type(exc).__name__)
                raise BadRequestError(
                    message="파일 검사를 끝내지 못해 결과 파일을 만들지 않았습니다.",
                    code="FILE_PROTECTION_INCOMPLETE",
                ) from None
        if output is not None and len(output) > _MAX_UPLOAD:
            raise BadRequestError(message="가명 처리한 파일이 저장 한도인 3 MiB를 넘습니다.")
        if request.operation == "mask" and (
            vault.entries != previous_entries
            or vault.excel_paths != previous_paths
            or vault.office_scopes != previous_scopes
            or vault.text_keysets != previous_text_keysets
        ):
            ciphertext = seal_vault(
                vault, room=self.room, revision=(revision or 0) + 1, secret=settings.SECRET_KEY
            )
            try:
                written = await repo.store(
                    self.db, room=self.room, revision=revision, ciphertext=ciphertext
                )
            except IntegrityError as exc:
                raise NotFoundError(message="Owned conversation not found.") from exc
            except OperationalError as exc:
                code = getattr(exc.orig, "sqlite_errorcode", 0)
                if code & 0xFF not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                    raise
                raise AlreadyExistsError(
                    message="복원 정보를 지금 저장할 수 없습니다. 잠시 후 다시 시도하세요."
                ) from None
            if not written:
                raise AlreadyExistsError(
                    message="이 방의 복원 정보가 바뀌었습니다. 다시 확인하세요."
                )
        stem = "원래-값-파일" if request.operation == "restore" else "가명-사본"
        return FileProtectionResult(
            operation=request.operation,
            filename=f"{stem}.{request.format}",
            sha256=hashlib.sha256(output if output is not None else data).hexdigest(),
            changed=report.changed,
            unresolved=report.unresolved,
            removed_parts=report.removed_parts,
            data=base64.b64encode(output).decode() if output is not None else None,
        )
