"""Perform protected file operations inside an owned room, using a local pinned detector."""

import asyncio
import base64
import hashlib
import json
import time
from uuid import UUID

from cryptography.fernet import InvalidToken
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import decrypt_value, encrypt_value, is_encrypted
from app.core.exceptions import AlreadyExistsError, BadRequestError, NotFoundError
from app.repositories import file_pseudonym as repo
from app.schemas.file_pseudonyms import FileProtectionInput, FileProtectionResult
from app.services.conversation import ConversationService
from app.services.protected_runtime import DocumentVault, room_dictionary
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.privacy import TOKEN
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

# Stay below the JSON proxy's 5 MiB body cap, including Base64 and request fields.
_MAX_UPLOAD = min(MAX_BYTES, 3 * 1024 * 1024)
_MAX_CIPHERTEXT = 4 * 1024 * 1024
_DETECTION_SLOT = asyncio.Semaphore(1)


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


def _detected_spans(text: str, detector: DocumentVault) -> list[tuple[int, int]]:
    """Recover exact source offsets from the shared detector's guarded masking output."""
    if not text.strip():
        return []
    masked = detector.mask(text, entities=ner_spans(text))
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


def _operate(
    request: FileProtectionInput, data: bytes, vault: Vault, terms: dict[str, str]
) -> tuple[bytes | None, Report]:
    suffix = "." + request.format
    if request.operation == "restore":
        return restore(data, suffix, vault=vault)

    profile = active_profile()
    if profile[0] is None:
        raise BadRequestError(
            message="검증된 한국어 개인정보 탐지기를 활성화한 뒤 가명 사본을 만들 수 있습니다.",
            code="FILE_NER_REQUIRED",
        )
    deadline = time.monotonic() + 15.0
    cached: dict[str, list[tuple[int, int]]] = {}

    def detect(text: str) -> list[tuple[int, int]]:
        if time.monotonic() > deadline:
            raise FileProtectionError("파일의 개인정보 검사 시간이 초과되었습니다.")
        if text not in cached:
            # No alias expansion here: restoring a file must recover the exact source spelling.
            with DocumentVault(terms) as detector:
                if active_profile() != profile:
                    raise FileProtectionError("파일 검사 중 개인정보 탐지 프로필이 바뀌었습니다.")
                cached[text] = _detected_spans(text, detector)
                if active_profile() != profile:
                    raise FileProtectionError("파일 검사 중 개인정보 탐지 프로필이 바뀌었습니다.")
        return cached[text]

    guarded_detector: Detector = detect
    if request.operation == "verify":
        verify(data, suffix, detect=guarded_detector, vault=vault)
        return None, Report(0, 0)
    return mask(data, suffix, detect=guarded_detector, vault=vault)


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
        try:
            entries = {}
            if row:
                if not is_encrypted(row.ciphertext) or len(row.ciphertext) > _MAX_CIPHERTEXT:
                    raise ValueError
                document = json.loads(decrypt_value(row.ciphertext, settings.SECRET_KEY))
                if document["room"] != str(self.room) or document["version"] != 1:
                    raise ValueError
                entries = document["tokens"]
                if type(entries) is not dict or any(type(v) is not str for v in entries.values()):
                    raise ValueError
            vault = Vault(entries)
        except (InvalidToken, ValueError, KeyError, TypeError) as exc:
            raise BadRequestError(
                message="이 방의 복원 정보를 열 수 없습니다. 앱 저장소를 확인하세요."
            ) from exc

        terms, _ = await room_dictionary(self.db, self.room)
        async with _DETECTION_SLOT:
            try:
                output, report = await asyncio.to_thread(_operate, request, data, vault, terms)
            except FileProtectionError as exc:
                raise BadRequestError(message=str(exc), code="FILE_PROTECTION_REJECTED") from exc
        if output is not None and len(output) > _MAX_UPLOAD:
            raise BadRequestError(message="가명 처리한 파일이 저장 한도인 3 MiB를 넘습니다.")
        if request.operation == "mask" and vault.entries != entries:
            ciphertext = encrypt_value(
                json.dumps(
                    {"room": str(self.room), "version": 1, "tokens": vault.entries},
                    ensure_ascii=False,
                ),
                settings.SECRET_KEY,
            )
            if len(ciphertext) > _MAX_CIPHERTEXT:
                raise BadRequestError(message="이 방의 복원 정보가 저장 한도를 넘습니다.")
            try:
                written = await repo.store(
                    self.db, room=self.room, revision=revision, ciphertext=ciphertext
                )
            except IntegrityError as exc:
                raise NotFoundError(message="Owned conversation not found.") from exc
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
            data=base64.b64encode(output).decode() if output is not None else None,
        )
