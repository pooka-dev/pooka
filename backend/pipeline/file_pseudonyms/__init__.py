"""Byte-in, byte-out file pseudonyms. Trust in the supplied detector belongs to the caller."""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from uuid import uuid4

from pipeline.file_pseudonyms.editor_terms import EditorTerms
from pipeline.file_pseudonyms.formats import MAX_BYTES, Edits, FileProtectionError, rewrite

TOKEN = re.compile(r"\[FILE_PII_[0-9a-f]{32}\]")
RESERVED = re.compile(r"\[\s*file[ _-]*pii", re.IGNORECASE)
Detector = Callable[[str], Sequence[tuple[int, int]]]
TermCheck = Callable[[str], bool]
_MAX_VALUES = 8192
_MAX_TEXT = 400_000


@dataclass(frozen=True)
class Report:
    changed: int
    unresolved: int
    removed_parts: tuple[str, ...] = ()


class Vault:
    """A room-owned mapping. Ciphertext persistence and locking are app responsibilities."""

    def __init__(self, entries: dict[str, str] | None = None) -> None:
        self.entries = dict(entries or {})
        if len(self.entries) > _MAX_VALUES or any(
            not TOKEN.fullmatch(token) or not value or len(value) > _MAX_TEXT
            for token, value in self.entries.items()
        ):
            raise FileProtectionError("잘못된 복원 정보입니다.")
        self._by_value = {value: token for token, value in self.entries.items()}

    def put(self, value: str) -> str:
        token = self._by_value.get(value)
        if token is None:
            if len(self.entries) >= _MAX_VALUES:
                raise FileProtectionError("방의 파일 복원 한도에 도달했습니다.")
            token = f"[FILE_PII_{uuid4().hex}]"
            self.entries[token] = value
            self._by_value[value] = token
        return token


def _verified_spans(text: str, detect: Detector) -> Iterable[tuple[int, int]]:
    cursor = 0
    for start, end in detect(text):
        if not cursor <= start < end <= len(text):
            raise FileProtectionError("개인정보 검사의 위치를 확인하지 못했습니다.")
        cursor = end
        yield start, end


def _check_size(data: bytes) -> None:
    if not data or len(data) > MAX_BYTES:
        raise FileProtectionError("파일이 비어 있거나 보호 크기 한도를 초과했습니다.")


def _merge_spans(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            first, last = merged[-1]
            merged[-1] = (first, max(last, end))
        else:
            merged.append((start, end))
    return merged


def validate(data: bytes, suffix: str) -> None:
    """Validate the supported file representation before other local operations."""
    _check_size(data)
    rewrite(data, suffix, lambda text, mutable: [])


def mask(
    data: bytes,
    suffix: str,
    *,
    detect: Detector,
    vault: Vault,
    detect_structure: Detector | None = None,
    has_protected_term: TermCheck | None = None,
) -> tuple[bytes, Report]:
    """Mask editable content and reject protected values in immutable fields."""
    _check_size(data)
    changed = 0
    inspected = 0
    working = Vault(vault.entries)
    removed_parts: tuple[str, ...] = ()
    editor_terms: EditorTerms | None = None

    def record_removals(removed: dict[str, tuple[str, ...]]) -> None:
        nonlocal removed_parts, editor_terms
        removed_parts = tuple(removed)
        if values := [value for part_values in removed.values() for value in part_values if value]:
            editor_terms = EditorTerms(values)

    def transform(
        text: str, mutable: bool, detector: Detector = detect, *, value: bool = True
    ) -> Edits:
        nonlocal changed, inspected
        inspected += len(text)
        if inspected > _MAX_TEXT:
            raise FileProtectionError("검사할 텍스트가 파일당 한도를 초과했습니다.")
        if RESERVED.search(text):
            raise FileProtectionError("문서에 예약된 파일 가명 표기가 있습니다.")
        edits = []
        detected = list(_verified_spans(text, detector))
        if value and editor_terms is not None:
            detected = _merge_spans([*detected, *editor_terms.spans(text)])
        for start, end in detected:
            if not mutable:
                raise FileProtectionError("안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다.")
            edits.append((start, end, working.put(text[start:end])))
            changed += 1
        return edits

    def inspect_structure(
        text: str, *, sequence: str | None = None, value: bool = False, unrecognized: bool = False
    ) -> None:
        nonlocal inspected
        if sequence is not None and has_protected_term is not None:
            if has_protected_term(text):
                raise FileProtectionError("안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다.")
            inspected += len(text) - len(sequence)
            text = sequence
        detector = detect if unrecognized else detect_structure or detect
        transform(text, False, detector, value=value)

    try:
        result = rewrite(
            data,
            suffix,
            transform,
            inspect_structure=inspect_structure,
            observe_removals=record_removals,
        )
        verify(
            result,
            suffix,
            detect=detect,
            vault=working,
            detect_structure=detect_structure,
            has_protected_term=has_protected_term,
            _editor_terms=editor_terms,
        )
    finally:
        if editor_terms is not None:
            editor_terms.close()
    vault.entries = working.entries
    vault._by_value = working._by_value
    return result, Report(changed, 0, removed_parts)


def verify(
    data: bytes,
    suffix: str,
    *,
    detect: Detector,
    vault: Vault,
    detect_structure: Detector | None = None,
    has_protected_term: TermCheck | None = None,
    _editor_terms: EditorTerms | None = None,
) -> None:
    """Reparse the exact candidate output and reject residual values and foreign tokens."""
    _check_size(data)

    def check_plain(text: str, detector: Detector, *, value: bool = True) -> None:
        if value and _editor_terms is not None:
            _editor_terms.reject_residue(text)
        _inspect_plain(text, detector)

    def inspect(text: str, mutable: bool, detector: Detector = detect) -> Edits:
        cursor = 0
        for match in TOKEN.finditer(text):
            if not mutable or match[0] not in vault.entries:
                raise FileProtectionError("검사할 수 없는 가명 표기가 있습니다.")
            check_plain(text[cursor : match.start()], detector)
            cursor = match.end()
        check_plain(text[cursor:], detector)
        return []

    def inspect_structure(
        text: str, *, sequence: str | None = None, value: bool = False, unrecognized: bool = False
    ) -> None:
        if sequence is not None and has_protected_term is not None:
            if has_protected_term(text):
                raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")
            text = sequence
        if TOKEN.search(text):
            raise FileProtectionError("검사할 수 없는 가명 표기가 있습니다.")
        detector = detect if unrecognized else detect_structure or detect
        check_plain(text, detector, value=value)

    def inspect_preview(text: str) -> None:
        inspect(text, True, detect_structure or detect)

    if (
        rewrite(
            data,
            suffix,
            inspect,
            inspect_structure=inspect_structure,
            inspect_preview=inspect_preview,
        )
        != data
    ):
        # A stripped comment, extra field, trailing payload or uninspected metadata must
        # not turn an arbitrary uploaded document into an apparently verified original.
        raise FileProtectionError("검사한 형식의 가명 사본이 아닙니다. 새 가명 사본을 만드세요.")


def _inspect_plain(text: str, detect: Detector) -> None:
    if RESERVED.search(text) or any(_verified_spans(text, detect)):
        raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")


def restore(data: bytes, suffix: str, *, vault: Vault) -> tuple[bytes, Report]:
    """Restore only exact tokens issued in the same room. Foreign and damaged tokens stay put."""
    _check_size(data)
    changed = 0
    unresolved = 0
    removed_parts: list[str] = []

    def transform(text: str, mutable: bool) -> Edits:
        nonlocal changed, unresolved
        unresolved += len(RESERVED.findall(TOKEN.sub("", text)))
        edits = []
        for match in TOKEN.finditer(text):
            value = vault.entries.get(match[0]) if mutable else None
            if value is None:
                unresolved += 1
            else:
                changed += 1
                edits.append((match.start(), match.end(), value))
        return edits

    def record_removals(removed: dict[str, tuple[str, ...]]) -> None:
        removed_parts.extend(removed)

    result = rewrite(data, suffix, transform, observe_removals=record_removals)
    _check_size(result)
    return result, Report(changed, unresolved, tuple(removed_parts))


__all__ = [
    "MAX_BYTES",
    "FileProtectionError",
    "Report",
    "Vault",
    "mask",
    "restore",
    "validate",
    "verify",
]
