"""Protect repetitions of identities learned from removed Excel paths."""

import re
from collections.abc import Iterator
from unicodedata import category, name, normalize
from urllib.parse import unquote

from pipeline.file_pseudonyms.errors import FileProtectionError
from pipeline.file_pseudonyms.excel_parts import ABS_PATH_FIELD, EditorPathValues

_IGNORABLE = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)
_COMPONENT = re.compile(r"[^\W_]+")
_MIN_NUMERIC_ACCOUNT_DIGITS = 4


def _ignored(char: str) -> bool:
    kind = category(char)
    return kind == "Cf" or kind.startswith("M") or _IGNORABLE.fullmatch(char) is not None


def _shadow(text: str) -> tuple[str, list[int]]:
    normalized = []
    offsets = []
    for index, char in enumerate(text):
        if _ignored(char):
            continue
        value = "".join(part for part in normalize("NFKD", char).casefold() if not _ignored(part))
        normalized.append(value)
        offsets.extend([index] * len(value))
    return "".join(normalized), offsets


def _residue() -> FileProtectionError:
    return FileProtectionError(f"가명 사본에 가려지지 않은 값이 남아 있습니다. [{ABS_PATH_FIELD}]")


def _word_char(char: str) -> bool:
    return char.isalnum() or category(char).startswith("M")


def _boundary(text: str, offset: int) -> bool:
    if offset in {0, len(text)}:
        return True
    left, right = text[offset - 1], text[offset]
    if not _word_char(left) or not _word_char(right):
        return True
    scripts = {name(left, "").partition(" ")[0], name(right, "").partition(" ")[0]}
    return scripts == {"LATIN", "HANGUL"}


def _embedded_identity(key: str) -> bool:
    composed = normalize("NFC", key)
    return (
        sum("가" <= char <= "힣" for char in composed) >= 2
        or sum(char.isdecimal() or name(char, "").startswith("LATIN ") for char in composed) >= 3
    )


class ExcelPathTerms:
    def __init__(self, values: EditorPathValues) -> None:
        paths = {"".join(_shadow(path)[0].split()) for path in values.paths}
        if "" in paths:
            raise _residue()
        accounts = set()
        components = set()
        for value in values.identities:
            folded, _ = _shadow(value)
            account = "".join(folded.split())
            if not account:
                raise _residue()
            if account.isdecimal() and len(account) < _MIN_NUMERIC_ACCOUNT_DIGITS:
                continue
            accounts.add(account)
            components.update(
                part
                for part in _COMPONENT.findall(folded)
                if part not in values.excluded_components and _embedded_identity(part)
            )
        self._embedded = paths | {account for account in accounts if _embedded_identity(account)}
        ordered = sorted(paths | accounts | components, key=lambda key: (-len(key), key))
        self._pattern = re.compile("|".join(map(re.escape, ordered)))

    def _matches(self, text: str) -> Iterator[tuple[int, int]]:
        positions = [index for index, char in enumerate(text) if not char.isspace()]
        compact = "".join(text[index] for index in positions)
        cursor = 0
        while match := self._pattern.search(compact, cursor):
            start, end = positions[match.start()], positions[match.end() - 1] + 1
            if match[0] not in self._embedded and not (
                _boundary(text, start) and _boundary(text, end)
            ):
                cursor = match.start() + 1
                continue
            yield start, end
            cursor = match.end()

    def spans(self, text: str) -> list[tuple[int, int]]:
        key, offsets = _shadow(text)
        result = []
        for start, end in self._matches(key):
            first, last = offsets[start], offsets[end - 1] + 1
            while last < len(text) and _ignored(text[last]):
                last += 1
            result.append((first, last))
        return result

    def reject_residue(self, text: str) -> None:
        decoded = unquote(text, errors="replace") if "%" in text else text
        for value in {text, decoded}:
            key, _ = _shadow(value)
            if next(self._matches(key), None) is not None:
                raise _residue()
