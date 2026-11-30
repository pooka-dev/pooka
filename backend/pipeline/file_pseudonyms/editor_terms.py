"""Protect repetitions of values removed from Office editor metadata."""

import re

from pipeline.file_pseudonyms.formats import FileProtectionError
from pipeline.privacy.document import (
    DocumentVault,
    ProtectionError,
    canonical_key,
    protected_term_key,
)

_COMPONENT = re.compile(r"[^\W_]+")
_MAX_TERMS = 512
_MAX_TERM_LENGTH = 256
_MAX_TOTAL_LENGTH = 16_384
_MAX_SPANS = 8192
_ASCII_FRAGMENT_LENGTH = 3
_UNICODE_FRAGMENT_LENGTH = 2


class EditorTerms:
    def __init__(self, values: list[str]) -> None:
        keys: dict[str, str] = {}
        for value in values:
            if not value:
                continue
            if len(value) > _MAX_TERM_LENGTH:
                raise self._unsupported()
            term = value.strip()
            key = protected_term_key(term)
            if len(term) < 2 or sum(char.isalnum() for char in key) < 2:
                raise self._unsupported()
            keys.setdefault(key, term)
        if len(keys) > _MAX_TERMS or sum(map(len, keys)) > _MAX_TOTAL_LENGTH:
            raise self._unsupported()

        self._complete = tuple(canonical_key(key, "") for key in keys)
        self._components: dict[tuple[int, str], set[str]] = {}
        for key, compact in zip(keys, self._complete, strict=True):
            for component in set(_COMPONENT.findall(key.casefold()) + _COMPONENT.findall(compact)):
                self._index_component(component)
        try:
            self._vault = DocumentVault(dict.fromkeys(keys.values(), "TERM"))
        except ProtectionError as error:
            raise self._unsupported() from error

    @staticmethod
    def _unsupported() -> FileProtectionError:
        return FileProtectionError("삭제할 편집기 메타데이터의 보호 값을 확인할 수 없습니다.")

    def _index_component(self, component: str) -> None:
        widths = (_ASCII_FRAGMENT_LENGTH,)
        if not component.isascii():
            widths += (_UNICODE_FRAGMENT_LENGTH,)
        for width in widths:
            for start in range(len(component) - width + 1):
                self._components.setdefault((width, component[start : start + width]), set()).add(
                    component
                )

    def spans(self, text: str) -> list[tuple[int, int]]:
        result = []
        for start, end, term in self._vault.protected_term_spans(text):
            if len(result) >= _MAX_SPANS:
                raise self._unsupported()
            if term.isascii() and (
                (start > 0 and text[start - 1].isascii() and text[start - 1].isalnum())
                or (end < len(text) and text[end].isascii() and text[end].isalnum())
            ):
                raise FileProtectionError(
                    "편집기 메타데이터와 겹치는 값을 안전하게 가릴 수 없습니다."
                )
            result.append((start, end))
        return result

    def reject_residue(self, text: str) -> None:
        key = protected_term_key(text)
        compact = canonical_key(key, "")
        if any(term in compact for term in self._complete):
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")
        for component in _COMPONENT.findall(key.casefold()):
            width = _ASCII_FRAGMENT_LENGTH if component.isascii() else _UNICODE_FRAGMENT_LENGTH
            if len(component) >= width and any(
                component in removed
                for removed in self._components.get((width, component[:width]), ())
            ):
                raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")

    def close(self) -> None:
        self._vault.close()
