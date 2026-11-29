"""Check selected document fields against their local protection provenance."""

import hashlib
import json
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import ahocorasick

from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

_MIN_DISTINCTIVE = 3
_MAX_MATCHES_PER_FIELD = 8192


class KnownValueError(ProtectionError):
    code = "KNOWN_VALUE_REMAINS"
    message = "발신 본문에서 보호값이 모두 가려졌는지 확인할 수 없습니다. 자료 범위를 확인하세요."


def _comparison(text: str) -> tuple[str, list[tuple[int, int]]]:
    chars: list[str] = []
    offsets: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        end = start + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        folded = unicodedata.normalize("NFKD", text[start:end]).casefold()
        for char in unicodedata.normalize("NFKD", folded):
            if (
                char.isspace()
                or char == "\N{MINUS SIGN}"
                or unicodedata.category(char) in {"Pd", "Cf"}
            ):
                continue
            chars.append(char)
            offsets.append((start, end))
        start = end
    return "".join(chars), offsets


def _ascii_word(char: str) -> bool:
    return char.isascii() and char.isalnum()


@dataclass
class MaskedField:
    original: str = field(repr=False)
    entities: list[tuple[int, int, str]]
    replacements: list[tuple[int, int, str]] = field(default_factory=list, repr=False)

    def record_replacement(self, start: int, end: int, token: str) -> None:
        self.replacements.append((start, end, token))

    def checked_offsets(self, projected: str, issued: dict[str, str]) -> bytearray:
        covered = bytearray(len(self.original))
        pieces = []
        cursor = 0
        for start, end, token in self.replacements:
            if not cursor <= start < end <= len(self.original) or token not in issued:
                raise KnownValueError()
            pieces.extend((self.original[cursor:start], token))
            covered[start:end] = b"\1" * (end - start)
            cursor = end
        pieces.append(self.original[cursor:])
        if "".join(pieces) != projected or any(
            0 in covered[start:end] for start, end, _ in self.entities
        ):
            raise KnownValueError()
        return covered


def verify_masked_fields(vault: DocumentVault, fields: list[tuple[MaskedField, str]]) -> None:
    configured, issued = vault.protection_snapshot()
    known = configured | set(issued.values())
    checked = []
    for source, projected in fields:
        checked.append((source.original, source.checked_offsets(projected, issued)))
        known.update(source.original[start:end] for start, end, _ in source.replacements)

    words: dict[str, set[str]] = {}
    for literal in known:
        word, _ = _comparison(literal)
        if not word:
            continue
        spellings = words.setdefault(word, set())
        if literal in configured:
            spellings.add(unicodedata.normalize("NFKC", literal))
    if not words:
        return
    index = ahocorasick.Automaton()
    for word, spellings in words.items():
        distinctive = sum(char.isalnum() for char in unicodedata.normalize("NFC", word))
        index.add_word(word, (len(word), distinctive >= _MIN_DISTINCTIVE, spellings))
    index.make_automaton()

    for original, covered in checked:
        if 0 not in covered:
            continue
        folded, offsets = _comparison(original)
        remaining = [0]
        for start, end in offsets:
            remaining.append(remaining[-1] + (0 in covered[start:end]))
        if not remaining[-1]:
            continue
        for count, (last, (width, distinctive, spellings)) in enumerate(index.iter(folded), 1):
            if count > _MAX_MATCHES_PER_FIELD:
                raise ProtectionError(message="한 발췌의 보호값 대조 구간이 너무 많습니다.")
            first = last - width + 1
            if remaining[first] == remaining[last + 1]:
                continue
            start, end = offsets[first][0], offsets[last][1]
            if spellings and (
                (first == 0 and last + 1 == len(folded))
                or unicodedata.normalize("NFKC", original[start:end]) in spellings
            ):
                raise KnownValueError()
            if not distinctive:
                continue
            # A variant inside an unbroken Latin word or identifier can be unrelated public text.
            left = first > 0 and offsets[first - 1][1] >= start and _ascii_word(folded[first - 1])
            right = (
                last + 1 < len(folded)
                and offsets[last + 1][0] <= end
                and _ascii_word(folded[last + 1])
            )
            if not ((left and _ascii_word(folded[first])) or (right and _ascii_word(folded[last]))):
                raise KnownValueError()


def checked_body_digest(data: dict[str, Any], body: bytes) -> bytes:
    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise KnownValueError()
        return obj

    try:
        if json.loads(body.decode("utf-8"), object_pairs_hook=unique_keys) != data:
            raise KnownValueError()
    except ValueError:
        raise KnownValueError() from None
    return hashlib.sha256(body).digest()


def require_checked_body(body: bytes, checked_digest: bytes | None) -> None:
    if checked_digest is None or hashlib.sha256(body).digest() != checked_digest:
        raise KnownValueError()
