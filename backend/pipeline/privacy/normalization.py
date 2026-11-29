"""Character exclusions shared by masking and outbound comparison."""

from collections.abc import Sequence

import regex

_IGNORABLE = regex.compile(r"[\p{Cf}\p{Default_Ignorable_Code_Point}]+")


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


def mark_ignorable_boundaries(text: str) -> str:
    """Keep offsets and use a separator that structured patterns cannot consume."""
    return _IGNORABLE.sub(lambda match: "\0" * len(match[0]), text)
