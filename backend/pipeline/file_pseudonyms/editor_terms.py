"""Protect repetitions of values removed from Office editor metadata."""

from collections.abc import Iterator
from functools import lru_cache
from unicodedata import category, name

from pipeline.file_pseudonyms.formats import FileProtectionError
from pipeline.privacy.document import DocumentVault, ProtectionError
from pipeline.privacy.normalization import folded_term_view

_MAX_TERMS = 512
_MAX_TERM_LENGTH = 256
_MAX_TOTAL_LENGTH = 16_384
_MAX_SPANS = 8192


@lru_cache(maxsize=4096)
def _script(char: str) -> str:
    return name(char, "").partition(" ")[0] if char.isalpha() else ""


def _word_char(char: str) -> bool:
    return char.isalnum() or category(char).startswith("M")


def _boundary(text: str, index: int) -> bool:
    if index in {0, len(text)}:
        return True
    left, right = text[index - 1], text[index]
    if not _word_char(left) or not _word_char(right):
        return True
    left_script, right_script = _script(left), _script(right)
    return bool(left_script and right_script and left_script != right_script)


def _tokens(text: str) -> Iterator[str]:
    start = 0
    for index in range(1, len(text) + 1):
        if _boundary(text, index):
            if _word_char(text[start]):
                yield text[start:index]
            start = index


def _hangul(text: str) -> bool:
    return all(_script(char) == "HANGUL" for char in text)


def _name_components(text: str) -> set[str]:
    tokens = tuple(_tokens(text))
    components = {token for token in tokens if len(token) >= 3 and _script(token[0]) == "LATIN"}
    hangul = [token for token in tokens if _hangul(token)]
    if hangul:
        first, *following = hangul
        components.update(token for token in following if len(token) >= 2)
        components.update(first[width:] for width in (1, 2) if len(first) - width >= 2)
        if len(first) >= 3 and len(tokens) > 1:
            components.add(first)
    return components


class EditorTerms:
    def __init__(self, values: list[str]) -> None:
        keys: set[str] = set()
        self._components: set[str] = set()
        for value in values:
            if not value:
                continue
            if len(value) > _MAX_TERM_LENGTH:
                raise self._unsupported()
            term = value.strip()
            key, _ = folded_term_view(term)
            if len(term) < 2 or sum(char.isalnum() for char in key) < 2:
                raise self._unsupported()
            keys.add("".join(key.split()))
            self._components.update(_name_components(key))
        if len(keys) > _MAX_TERMS or sum(map(len, keys)) > _MAX_TOTAL_LENGTH:
            raise self._unsupported()
        try:
            self._vault = DocumentVault(dict.fromkeys(keys, "TERM"))
        except ProtectionError as error:
            raise self._unsupported() from error

    @staticmethod
    def _unsupported() -> FileProtectionError:
        return FileProtectionError("삭제할 편집기 메타데이터의 보호 값을 확인할 수 없습니다.")

    def _whole_spans(self, text: str) -> Iterator[tuple[int, int]]:
        positions = [index for index, char in enumerate(text) if not char.isspace()]
        compact = "".join(text[index] for index in positions)
        for index, (start, end, _) in enumerate(self._vault.protected_term_spans(compact)):
            if index >= _MAX_SPANS:
                raise self._unsupported()
            left, right = positions[start], positions[end - 1] + 1
            if _boundary(text, left) and _boundary(text, right):
                yield left, right

    def spans(self, text: str) -> list[tuple[int, int]]:
        folded, offsets = folded_term_view(text)
        return [
            (offsets[start][0], offsets[end - 1][1]) for start, end in self._whole_spans(folded)
        ]

    def reject_residue(self, text: str) -> None:
        folded, _ = folded_term_view(text)
        if next(self._whole_spans(folded), None) is not None or self._components.intersection(
            _tokens(folded)
        ):
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")

    def close(self) -> None:
        self._vault.close()
