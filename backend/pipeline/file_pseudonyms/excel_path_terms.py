"""Force protection of path values learned from removed Excel editor metadata."""

import re
from unicodedata import category, normalize
from urllib.parse import unquote

from pipeline.file_pseudonyms.errors import FileProtectionError
from pipeline.file_pseudonyms.excel_parts import ABS_PATH_FIELD

_COMPONENT = re.compile(r"[^\W_]+")
_IGNORABLE = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)


def _shadow(text: str) -> tuple[str, list[int]]:
    normalized = []
    offsets = []
    for index, char in enumerate(text):
        if category(char) == "Cf" or _IGNORABLE.fullmatch(char):
            continue
        value = normalize("NFKD", char).casefold()
        normalized.append(value)
        offsets.extend([index] * len(value))
    return "".join(normalized), offsets


def _residue() -> FileProtectionError:
    return FileProtectionError(f"가명 사본에 가려지지 않은 값이 남아 있습니다. [{ABS_PATH_FIELD}]")


class ExcelPathTerms:
    def __init__(self, values: tuple[str, ...]) -> None:
        shadows = tuple(_shadow(value)[0] for value in values)
        if any(not key.strip() for key in shadows):
            raise _residue()
        keys = sorted(set(shadows), key=lambda key: (-len(key), key))
        self._pattern = re.compile("|".join(map(re.escape, keys)))
        self._compact = re.compile("|".join(map(re.escape, {"".join(key.split()) for key in keys})))
        self._components: dict[tuple[int, str], set[str]] = {}
        for component in set(_COMPONENT.findall(" ".join(shadows[2:]))):
            widths = (3,) if component.isascii() else (2, 3)
            for width in widths:
                for start in range(len(component) - width + 1):
                    self._components.setdefault(
                        (width, component[start : start + width]), set()
                    ).add(component)

    def spans(self, text: str) -> list[tuple[int, int]]:
        key, offsets = _shadow(text)
        result = []
        for match in self._pattern.finditer(key):
            start, end = match.span()
            if (start and key[start - 1].isalnum() and key[start].isalnum()) or (
                end < len(key) and key[end - 1].isalnum() and key[end].isalnum()
            ):
                raise _residue()
            first, last = offsets[start], offsets[end - 1] + 1
            while last < len(text) and (
                category(text[last]) == "Cf" or _IGNORABLE.fullmatch(text[last])
            ):
                last += 1
            result.append((first, last))
        return result

    def reject_residue(self, text: str) -> None:
        decoded = unquote(text, errors="replace") if "%" in text else text
        for value in {text, decoded}:
            key, _ = _shadow(value)
            if self._compact.search("".join(key.split())):
                raise _residue()
            for component in _COMPONENT.findall(key):
                width = 3 if component.isascii() else 2
                if len(component) >= width and any(
                    component in removed
                    for removed in self._components.get((width, component[:width]), ())
                ):
                    raise _residue()
