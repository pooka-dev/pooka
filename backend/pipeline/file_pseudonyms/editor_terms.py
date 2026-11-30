"""Protect repetitions of values from Office editor metadata."""

from collections.abc import Iterator
from functools import lru_cache
from unicodedata import category, name

from pipeline.file_pseudonyms.formats import (
    OFFICE_GENERATORS,
    FileProtectionError,
    _standard_application,
)
from pipeline.privacy import detect
from pipeline.privacy.document import DocumentVault, ProtectionError
from pipeline.privacy.normalization import folded_term_view

_MAX_TERMS = 512
_MAX_TERM_LENGTH = 256
_MAX_TOTAL_LENGTH = 16_384
_MAX_SPANS = 8192
_DEFAULT_AUTHORS = OFFICE_GENERATORS | {
    "microsoft office user",
    "administrator",
    "admin",
    "user",
    "owner",
    "사용자",
    "작성자",
}
_COMPANY_DEFAULTS = _DEFAULT_AUTHORS | {"your company name", "company", "microsoft"}
_LEGAL_DESIGNATORS = {
    "주식회사",
    "주",
    "inc",
    "corp",
    "co",
    "ltd",
    "llc",
    "incorporated",
    "corporation",
    "limited",
    "company",
}
_COMPONENT_SUFFIXES = {
    "HANGUL": (
        "이",
        "가",
        "은",
        "는",
        "을",
        "를",
        "의",
        "에",
        "에게",
        "께",
        "께서",
        "한테",
        "와",
        "과",
        "도",
        "만",
        "로",
        "으로",
        "에서",
        "님",
        "씨",
        "이가",
        "이는",
        "이를",
        "이의",
        "이에게",
        "이한테",
        "이와",
        "이도",
        "이만",
        "이랑",
        "랑",
        "조차",
        "까지",
        "마저",
        "부터",
        "처럼",
        "보다",
        "하고",
        "이나",
        "나",
        "이며",
        "이고",
        "이라",
        "라고",
        "이라고",
        "이야",
        "야",
        "에게서",
        "한테서",
        "께서는",
        "께서도",
        "이란",
        "란",
        "이든",
        "든",
        "이면",
        "면",
        "이었",
        "였",
        "이었다",
        "였다",
    ),
    "LATIN": ("s", "es", "ed", "ing", "'s"),
}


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


def _normalized_value(text: str) -> str:
    folded, _ = folded_term_view(text)
    return " ".join(folded.split())


def forced_authors(values: list[str], application: str) -> list[str]:
    product = ""
    product_text = application.partition("/")[0].partition("\uff0f")[0]
    if len(product_text) <= _MAX_TERM_LENGTH and _standard_application(application):
        product = _normalized_value(product_text)
    defaults = _DEFAULT_AUTHORS | ({product} if product else set())
    return [
        value
        for value in values
        if value and (len(value) > _MAX_TERM_LENGTH or _normalized_value(value) not in defaults)
    ]


def _mailboxes(text: str) -> Iterator[tuple[int, int, str]]:
    local, separator, domain = text.rpartition("@")
    if (
        separator
        and local
        and all(not char.isspace() and char not in '@"<>():,;' for char in local)
        and all(
            label
            and label[0].isalnum()
            and label[-1].isalnum()
            and all(char.isalnum() or char == "-" for char in label)
            for label in domain.split(".")
        )
    ):
        yield 0, len(text), text
        return
    for match in detect(text):
        if match.kind == "EMAIL":
            yield match.start, match.end, match.value


def _aliases_and_components(text: str) -> tuple[set[str], set[str]]:
    aliases = {text}
    components: set[str] = set()
    cursor = 0
    for start, end, address in _mailboxes(text):
        components.update(_name_components(text[cursor:start]))
        aliases.add(address)
        local = address.rpartition("@")[0]
        if len(local) >= 3:
            aliases.add(local)
            components.update(_name_components(local))
        cursor = end
    components.update(_name_components(text[cursor:]))
    return aliases, components


class EditorTerms:
    def __init__(self, values: list[str], *, company: str = "") -> None:
        self._exact_terms: set[str] = set()
        self._components: set[str] = set()
        self._company_components: set[str] = set()
        for value in values:
            if not value:
                continue
            if len(value) > _MAX_TERM_LENGTH:
                raise self._unsupported()
            term = value.strip()
            key, _ = folded_term_view(term)
            if len(term) < 2 or sum(char.isalnum() for char in key) < 2:
                raise self._unsupported()
            aliases, components = _aliases_and_components(key)
            self._exact_terms.update(" ".join(alias.split()) for alias in aliases)
            self._components.update(components)
        keys = {key.replace(" ", "") for key in self._exact_terms}
        self._substring_terms = {
            key
            for key in keys
            if sum("가" <= char <= "힣" for char in key) >= 2
            or sum(_script(char) == "LATIN" for char in key) >= 3
        }
        if company.strip():
            if len(company) > _MAX_TERM_LENGTH:
                raise self._unsupported()
            key = _normalized_value(company)
            if key not in _COMPANY_DEFAULTS:
                if sum(char.isalnum() for char in key) < 2:
                    raise self._unsupported()
                company_key = key.replace(" ", "")
                keys.add(company_key)
                if not all(_script(char) == "LATIN" for char in key):
                    self._substring_terms.add(company_key)
                self._exact_terms.add(key)
                self._company_components.update(
                    token for token in _tokens(key) if token not in _LEGAL_DESIGNATORS
                )
        if len(keys) > _MAX_TERMS or sum(map(len, keys)) > _MAX_TOTAL_LENGTH:
            raise self._unsupported()
        try:
            self._vault = DocumentVault(dict.fromkeys(keys, "TERM"))
        except ProtectionError as error:
            raise self._unsupported() from error

    @staticmethod
    def _unsupported() -> FileProtectionError:
        return FileProtectionError("편집기 메타데이터의 보호 값을 확인할 수 없습니다.")

    def _whole_spans(self, text: str) -> Iterator[tuple[int, int]]:
        if self._company_components:
            cursor = 0
            for token in _tokens(text):
                start = text.index(token, cursor)
                cursor = start + len(token)
                suffixes = _COMPONENT_SUFFIXES["HANGUL"] if _hangul(token) else ()
                if token in self._company_components or any(
                    token.endswith(suffix) and token[: -len(suffix)] in self._company_components
                    for suffix in suffixes
                ):
                    yield start, cursor
        positions = [index for index, char in enumerate(text) if not char.isspace()]
        compact = "".join(text[index] for index in positions)
        for index, (start, end, term) in enumerate(self._vault.protected_term_spans(compact)):
            if index >= _MAX_SPANS:
                raise self._unsupported()
            left, right = positions[start], positions[end - 1] + 1
            if term in self._substring_terms or (_boundary(text, left) and _boundary(text, right)):
                yield left, right

    def spans(self, text: str) -> list[tuple[int, int]]:
        folded, offsets = folded_term_view(text)
        return [
            (offsets[start][0], offsets[end - 1][1]) for start, end in self._whole_spans(folded)
        ]

    def reject_residue(self, text: str) -> None:
        folded, _ = folded_term_view(text)
        if next(self._whole_spans(folded), None) is not None or any(
            self._matches_component(token) for token in _tokens(folded)
        ):
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")

    def reject_exact(self, text: str) -> None:
        if _normalized_value(text) in self._exact_terms:
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")

    def _matches_component(self, token: str) -> bool:
        return token in self._components or any(
            token.endswith(suffix) and token[: -len(suffix)] in self._components
            for suffix in _COMPONENT_SUFFIXES.get(_script(token[0]), ())
        )

    def close(self) -> None:
        self._vault.close()
