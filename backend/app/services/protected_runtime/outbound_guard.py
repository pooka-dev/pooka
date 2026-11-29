"""Check selected document fields against their local protection provenance."""

import hashlib
import json
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import ahocorasick
import regex

from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

_MIN_DISTINCTIVE = 3
_MAX_MATCHES_PER_FIELD = 8192
_IGNORABLE = regex.compile(r"[\p{Default_Ignorable_Code_Point}\p{Cf}]+")
_GRAPHEME = regex.compile(r"\X")
_ACCENT = regex.compile(r"(?=\p{Diacritic})\p{M}")
_MARKS = regex.compile(r"\p{M}+")
_SEPARATORS = frozenset("_./\N{MIDDLE DOT}\N{MINUS SIGN}")
_HANGUL_SEPARATORS = frozenset({"\u3161", "\uffda", "\u1173"})


class KnownValueError(ProtectionError):
    code = "KNOWN_VALUE_REMAINS"
    message = "발신 본문에서 보호값이 모두 가려졌는지 확인할 수 없습니다. 자료 범위를 확인하세요."


@dataclass(frozen=True)
class _Comparison:
    text: str = field(repr=False)
    offsets: list[tuple[int, int]]

    def without_accents(self) -> "_Comparison":
        if not _ACCENT.search(self.text):
            return self
        chars = []
        offsets = []
        for char, offset in zip(self.text, self.offsets, strict=True):
            if not _ACCENT.fullmatch(char):
                chars.append(char)
                offsets.append(offset)
        return _Comparison("".join(chars), offsets)

    def cluster_boundary(self, index: int, *, left: bool) -> int | None:
        if index in (0, len(self.offsets)) or self.offsets[index - 1] != self.offsets[index]:
            return index
        cluster = self.offsets[index]
        # Attached marks can decorate a whole match without changing its base letters.
        if left:
            start = bisect_left(self.offsets, cluster, 0, index)
            return start if _MARKS.fullmatch(self.text, start, index) else None
        end = bisect_right(self.offsets, cluster, index)
        return end if _MARKS.fullmatch(self.text, index, end) else None


def _comparison(text: str) -> _Comparison:
    ignored = list(_IGNORABLE.finditer(text))
    source_offsets: Sequence[int] = range(len(text))
    if ignored:
        kept = []
        cursor = 0
        for gap in ignored:
            kept.extend(range(cursor, gap.start()))
            cursor = gap.end()
        kept.extend(range(cursor, len(text)))
        source_offsets = kept
        text = "".join(text[index] for index in kept)

    chars: list[str] = []
    offsets: list[tuple[int, int]] = []
    for match in _GRAPHEME.finditer(text):
        cluster = match.group()
        # A standalone ㅡ is a separator. The vowel inside a Korean syllable is content.
        if cluster in _HANGUL_SEPARATORS:
            continue
        start, end = match.span()
        offset = (source_offsets[start], source_offsets[end - 1] + 1)
        folded = unicodedata.normalize("NFKD", cluster).casefold()
        for char in unicodedata.normalize("NFKD", folded):
            if char.isspace() or char in _SEPARATORS or unicodedata.category(char) == "Pd":
                continue
            chars.append(char)
            offsets.append(offset)
    return _Comparison("".join(chars), offsets)


@dataclass
class MaskedField:
    original: str = field(repr=False)
    entities: list[tuple[int, int, str]]
    location: dict[str, str]
    replacements: list[tuple[int, int, str]] = field(default_factory=list, repr=False)

    def record_replacement(self, start: int, end: int, token: str) -> None:
        self.replacements.append((start, end, token))

    def checked_offsets(self, projected: str, issued: dict[str, str]) -> bytearray:
        covered = bytearray(len(self.original))
        pieces = []
        cursor = 0
        for start, end, token in self.replacements:
            if not cursor <= start < end <= len(self.original) or token not in issued:
                raise KnownValueError(details=self.location)
            pieces.extend((self.original[cursor:start], token))
            covered[start:end] = b"\1" * (end - start)
            cursor = end
        pieces.append(self.original[cursor:])
        if "".join(pieces) != projected or any(
            not 0 <= start < end <= len(self.original) or 0 in covered[start:end]
            for start, end, _ in self.entities
        ):
            raise KnownValueError(details=self.location)
        return covered


def _index(
    configured: set[str], detected: set[str], *, fold_accents: bool = False
) -> ahocorasick.Automaton | None:
    words: dict[str, set[str]] = {}
    detected_words: set[str] = set()
    for literal in configured | detected:
        comparison = _comparison(literal)
        word = comparison.without_accents().text if fold_accents else comparison.text
        if not word:
            continue
        spellings = words.setdefault(word, set())
        if literal in configured:
            spellings.add(unicodedata.normalize("NFKC", literal))
        if literal in detected:
            detected_words.add(word)
    if not words:
        return None
    index = ahocorasick.Automaton()
    for word, spellings in words.items():
        letters = sum(char.isalnum() for char in unicodedata.normalize("NFC", word))
        index.add_word(word, (len(word), letters, spellings, word in detected_words))
    index.make_automaton()
    return index


def _neighbor(original: str, position: tuple[int, int], boundary: int, *, left: bool) -> str:
    start, end = position
    gap = original[end:boundary] if left else original[boundary:start]
    if gap and not _IGNORABLE.fullmatch(gap):
        return ""
    return unicodedata.normalize("NFKC", original[start])


def _verify_comparison(
    source: MaskedField, covered: bytearray, comparison: _Comparison, index: ahocorasick.Automaton
) -> None:
    original = source.original
    offsets = comparison.offsets
    remaining = [0]
    for start, end in offsets:
        remaining.append(remaining[-1] + (0 in covered[start:end]))
    if not remaining[-1]:
        return

    for count, (last, (width, letters, spellings, detected)) in enumerate(
        index.iter(comparison.text), 1
    ):
        if count > _MAX_MATCHES_PER_FIELD:
            raise ProtectionError(message="한 발췌의 보호값 대조 구간이 너무 많습니다.")
        first, stop = last - width + 1, last + 1
        if remaining[first] == remaining[stop]:
            continue
        start, end = offsets[first][0], offsets[last][1]
        left_edge = comparison.cluster_boundary(first, left=True)
        right_edge = comparison.cluster_boundary(stop, left=False)
        if left_edge is None or right_edge is None:
            continue
        spelling = unicodedata.normalize("NFKC", original[start:end])
        exact = spelling in spellings
        left = _neighbor(original, offsets[left_edge - 1], start, left=True) if left_edge else ""
        right = (
            _neighbor(original, offsets[right_edge], end, left=False)
            if right_edge < len(offsets)
            else ""
        )
        if letters < _MIN_DISTINCTIVE:
            whole_field = left_edge == 0 and right_edge == len(offsets)
            bounded_pair = letters == 2 and not (left.isalnum() or right.isalnum())
            if not (spellings and (exact or whole_field or bounded_pair)):
                continue
        elif (
            not detected
            and exact
            and spelling.isascii()
            and spelling.isalnum()
            and any(neighbor.isascii() and neighbor.isalnum() for neighbor in (left, right))
        ):
            continue
        raise KnownValueError(details=source.location)


def verify_masked_fields(vault: DocumentVault, fields: list[tuple[MaskedField, str]]) -> None:
    configured, issued = vault.protection_snapshot()
    configured_spellings = {unicodedata.normalize("NFKC", literal) for literal in configured}
    restored = set(issued.values())
    entities: set[str] = set()
    checked = []
    for source, projected in fields:
        checked.append((source, source.checked_offsets(projected, issued)))
        restored.update(source.original[start:end] for start, end, _ in source.replacements)
        entities.update(source.original[start:end] for start, end, _ in source.entities)
    detected = entities | {
        literal
        for literal in restored
        if unicodedata.normalize("NFKC", literal) not in configured_spellings
    }

    strict = _index(configured, detected)
    if strict is None:
        return
    accentless = _index(configured, set(), fold_accents=True)
    for source, covered in checked:
        if 0 in covered:
            comparison = _comparison(source.original)
            _verify_comparison(source, covered, comparison, strict)
            if accentless is not None:
                _verify_comparison(source, covered, comparison.without_accents(), accentless)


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
