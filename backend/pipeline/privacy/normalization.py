"""Character exclusions shared by masking and outbound comparison."""

from collections.abc import Sequence
from unicodedata import normalize

import regex

_IGNORABLE = regex.compile(r"[\p{Cf}\p{Default_Ignorable_Code_Point}]+")
_GRAPHEME = regex.compile(r"\X")


def strip_ignorable_with_offsets(text: str) -> tuple[str, Sequence[int]]:
    """Return comparison text and each kept character's index in the original."""
    offsets = []
    cursor = 0
    for gap in _IGNORABLE.finditer(text):
        offsets.extend(range(cursor, gap.start()))
        cursor = gap.end()
    if cursor == 0:
        return text, range(len(text))
    offsets.extend(range(cursor, len(text)))
    return "".join(text[index] for index in offsets), offsets


def is_ignorable_gap(text: str) -> bool:
    return _IGNORABLE.fullmatch(text) is not None


def folded_term_view(text: str) -> tuple[str, list[tuple[int, int]]]:
    comparable, indices = strip_ignorable_with_offsets(text)
    if comparable.isascii():
        return comparable.lower(), [(index, index + 1) for index in indices]
    parts, offsets = [], []
    for match in _GRAPHEME.finditer(comparable):
        folded = normalize("NFKC", match[0]).casefold()
        parts.append(folded)
        offsets.extend([(indices[match.start()], indices[match.end() - 1] + 1)] * len(folded))
    return "".join(parts), offsets


def mark_ignorable_boundaries(text: str) -> str:
    """Keep offsets and use a separator that structured patterns cannot consume."""
    return _IGNORABLE.sub(lambda match: "\0" * len(match[0]), text)
