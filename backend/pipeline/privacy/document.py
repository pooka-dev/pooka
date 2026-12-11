"""Per-run, RAM-only redaction for typed document proposals."""

from __future__ import annotations

import math
import re
import secrets
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from copy import copy
from functools import lru_cache
from typing import Self

import ahocorasick
from rapidfuzz.fuzz import ratio

from pipeline.privacy.normalization import mark_ignorable_boundaries, strip_ignorable_with_offsets
from pipeline.privacy.rules import Match, detect

HEADERS = {
    "성명": "PER",
    "이름": "PER",
    "담당자": "PER",
    "연락처": "TEL",
    "전화번호": "TEL",
    "휴대전화": "TEL",
    "주소": "ADDR",
    "계좌번호": "ACCOUNT",
    "계좌": "ACCOUNT",
    "거래처": "ORG",
    "거래처명": "ORG",
    "업체명": "ORG",
    "단가": "AMT",
    "이메일": "EMAIL",
}
_KINDS = {"PHONE": "TEL", "PERSON": "PER", "ADDRESS": "ADDR"}
# Prefix custom kinds with X to keep kind codes reversible.
KIND_CODES = {
    "PER": "P",
    "ORG": "O",
    "TEL": "T",
    "ADDR": "A",
    "EMAIL": "E",
    "ACCOUNT": "B",
    "AMT": "M",
    "TERM": "W",
    "RRN": "R",
    "BIZNO": "N",
    "CARD": "C",
    "PASSPORT": "G",
    "IP": "I",
    "BIRTH": "D",
    "CVC": "V",
    "LICENSE": "L",
    "ID": "U",
    "IPIN": "Q",
    "SECRET": "S",
    "PLATE": "H",
    "ZIP": "Z",
}
_KIND_OF_CODE = {code: kind for kind, code in KIND_CODES.items()}
if len(_KIND_OF_CODE) != len(KIND_CODES) or "X" in _KIND_OF_CODE:
    raise RuntimeError("kind codes must be distinct single letters other than X")
TOKEN = re.compile(r"\[[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-f]{2,12}\]")
_TOKEN_PARTS = re.compile(r"\[([A-Z]{1,13})([1-9][0-9]{0,5})#([0-9a-f]{2,12})\]")
_TOKEN_PREFIX = re.compile(r"\[(?:[A-Z]{1,13}(?:[1-9][0-9]{0,5}(?:#[0-9a-f]{0,12})?)?)?")
# Reject damaged tokens after NFKC folding; preserve fragments indistinguishable from prose.
_INNER = r"[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-f]{2,12}"
# Markdown forms models give an issued token: emphasis or spaces inside the brackets, or escaped
# brackets. Only inners this vault issued are put back into `[inner]` form.
_BRACKET_VARIANT = re.compile(
    rf"\\?\[\s*(?P<emph>\*{{1,3}}|_{{1,3}})?\s*(?P<inner>{_INNER})\s*(?P=emph)?\s*\\?\]"
)
# An issued inner without brackets, such as `**P1#ab**` or `(P1#ab)`.
_BARE_INNER = re.compile(rf"(?<![\[\uff3bA-Za-z0-9#])(?P<inner>{_INNER})(?![A-Za-z0-9\]\uff3d])")
# A chunk tail that may still become an issued token or one of the forms above.
_PARTIAL_TAIL = re.compile(
    r"(?<![A-Za-z0-9#])(?:\\?\[\s*)?[*_]{0,3}\s*[A-Z]{1,13}(?:[1-9][0-9]{0,5}(?:#[0-9a-f]{0,12})?)?$"
    rf"|\\?\[\s*[*_]{{0,3}}\s*{_INNER}\s*[*_]{{0,3}}\s*\\?$"
    r"|(?:\\|\\?\[\s*[*_]{0,3}\s*)$"
)
_TOKEN_FRAGMENT = re.compile(r"\[[A-Z]{1,13}[0-9]{1,6}#|[0-9]#[0-9a-f]{2,12}\]")
# Include Unicode categories that can encode names.
_LETTER_LIKE = frozenset({"Nl", "So", "Co", "Cn"})
_PARTICLE_PAIRS = (("은", "는"), ("이", "가"), ("을", "를"), ("과", "와"), ("으로", "로"))
_PARTICLES = {word: pair for pair in _PARTICLE_PAIRS for word in pair}
_ADJACENT_PARTICLE = re.compile(f"({TOKEN.pattern})(" + "|".join(_PARTICLES) + r")(?=$|\s|[.,!?…])")
_QUOTE_END = {
    "“": "”",
    "‘": "’",  # noqa: RUF001 - distinct Korean quotation marks
    "「": "」",
    "『": "』",
    "《": "》",
    "〈": "〉",
    '"': '"',
    "'": "'",
}
_LITERAL_DELIMITERS = re.compile(
    r"`+|~{3,}|[" + re.escape("".join(_QUOTE_END) + "".join(_QUOTE_END.values())) + "]"
)
_RESERVED = re.compile(
    r"(?i)(?:\[\s*PII\b|\bPII\s*[:_]|\[\s*[A-Z]{1,13}\s*[0-9]{1,6}\s*#\s*[0-9a-f]{2,12}\s*\])"
)
_LEGAL = re.compile(r"^(?:\(주\)|\(유\)|주식회사|유한회사)|(?:\(주\)|\(유\)|주식회사|유한회사)$")
_TITLE_NAME = re.compile(
    r"(?<![가-힣])([가-힣](?:[ \t]?[가-힣]){1,3})[ \t]+(?:대리|과장|팀장|부장)(?=님|에게|[은는이가을를과와도]|[^가-힣]|$)"
)
_MAX_FIELD = 32000
_MAX_NUMERIC_COMPARISONS = 8192
_MAX_NUMERIC_RULE_WIDTH = 37
_MAX_NUMERIC_RULE_DIGITS = 19
_RULE_LEFT_CONTEXT = 26
_RULE_RIGHT_CONTEXT = 2
_NUMERIC_LEFT_GAP = re.compile(r"[\d+\-.A-Z][\d+(MSROD]")
_NUMERIC_RIGHT_GAP = re.compile(r"\d[\d.A-Z]")
_NUMERIC_RULE_BODY = re.compile(r"[\d+().\sA-Z-]+")


class ProtectionError(ValueError):
    """The input, token or vault did not satisfy the local protection rules."""

    message = "개인정보 검사를 완료하지 못했습니다. 자료 범위와 실행 설정을 확인하세요."
    code = "PROTECTION_BLOCKED"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.__class__.message
        super().__init__(self.message)


def kind_code(kind: str) -> str:
    return KIND_CODES.get(kind) or "X" + kind


def token_parts(token: str) -> tuple[str, int, str] | None:
    """``(kind, index, salt)`` of a token-shaped string, or None. Says nothing about ownership."""
    match = _TOKEN_PARTS.fullmatch(token)
    if not match:
        return None
    code, index, salt = match.groups()
    kind = _KIND_OF_CODE.get(code) if len(code) == 1 else code[1:] if code[0] == "X" else None
    return (kind, int(index), salt) if kind else None


def token_shaped(text: str) -> bool:
    """Whether text holds a token shape that no restore can account for, without a vault.

    Checked on NFKC text after excluding format and default-ignorable characters: a bracketed
    token in any casing, width or spacing, the earlier `[PII` form, a token head `[P1#` or a
    tail with its index `1#d4]`. A vault's restore also rejects its own tokens' inner parts
    left without brackets.
    """
    normalized = _shadow(text)[0]
    return bool(_RESERVED.search(normalized) or _TOKEN_FRAGMENT.search(normalized))


def _salt_length(display: str, code: str, index: int) -> int:
    fixed = len(code) + len(str(index)) + 3
    return min(max(len(display) - fixed, 2), 12)


def canonical_key(text: str, kind: str) -> str:
    key = "".join(unicodedata.normalize("NFKC", text).casefold().split())
    if kind == "ORG":
        key = _LEGAL.sub("", key)
    return key


def alias_candidates(text: str, masters: Iterable[str], kind: str) -> list[tuple[str, int]]:
    """Scores are for review only, including an exact normalized collision."""
    query = unicodedata.normalize("NFD", canonical_key(text, kind))
    ranked = []
    for master in masters:
        other = unicodedata.normalize("NFD", canonical_key(master, kind))
        score = round(ratio(query, other))
        if score >= 70:
            ranked.append((master, score))
    return sorted(ranked, key=lambda match: (-match[1], match[0]))[:10]


def _normalize_with_offsets(source: Iterable[tuple[int, str]]) -> tuple[str, list[int]]:
    chars, indices = [], []
    for i, char in source:
        normalized = unicodedata.normalize("NFKC", char)
        chars.append(normalized)
        indices.extend([i] * len(normalized))
    return "".join(chars), indices


def _shadow(text: str) -> tuple[str, list[int]]:
    comparable, source_indices = strip_ignorable_with_offsets(text)
    return _normalize_with_offsets(zip(source_indices, comparable, strict=True))


def protected_term_key(text: str) -> str:
    return _shadow(text)[0]


def _mixed_numeric_spans(
    compact: str, indices: list[int], protection_error: Callable[..., Exception]
) -> Iterator[tuple[int, int, str]]:
    gaps = [i for i in range(1, len(indices)) if indices[i] > indices[i - 1] + 1]
    remaining = _MAX_NUMERIC_COMPARISONS

    @lru_cache(maxsize=256)
    def compare(view: str) -> list[Match]:
        nonlocal remaining
        if remaining == 0:
            raise protection_error(message="한 발췌의 정형값 경계 비교가 너무 많습니다.")
        remaining -= 1
        return detect(view)

    for i, edge in enumerate(gaps):
        if i > 0 and _NUMERIC_RIGHT_GAP.fullmatch(compact, edge - 1, edge + 1):
            interior = gaps[i - 1]
            digits_begin = edge - _MAX_NUMERIC_RULE_DIGITS - 1
            long_digit_run = digits_begin >= 0 and compact[digits_begin:edge].isdecimal()
            if edge - interior < _MAX_NUMERIC_RULE_WIDTH and not long_digit_run:
                begin = max(0, edge - _MAX_NUMERIC_RULE_WIDTH - _RULE_LEFT_CONTEXT)
                for match in compare(compact[begin:edge]):
                    start = begin + match.start
                    if edge == begin + match.end and start < interior and match.kind != "EMAIL":
                        yield start, edge, match.kind

        if i + 1 == len(gaps) or not _NUMERIC_LEFT_GAP.fullmatch(compact, edge - 1, edge + 1):
            continue
        interior = gaps[i + 1]
        if interior - edge >= _MAX_NUMERIC_RULE_WIDTH:
            continue
        context = compact[max(0, edge - _RULE_LEFT_CONTEXT) : edge] + "\0"
        limit = edge + _MAX_NUMERIC_RULE_WIDTH
        digits_end = edge + _MAX_NUMERIC_RULE_DIGITS
        if len(compact) > digits_end and compact[edge : digits_end + 1].isdecimal():
            limit = digits_end
        else:
            for match in compare(context + compact[edge : limit + _RULE_RIGHT_CONTEXT]):
                end = edge + match.end - len(context)
                if (
                    match.start == len(context)
                    and interior < end <= limit
                    and match.kind != "EMAIL"
                ):
                    yield edge, end, match.kind

        for j in range(i + 2, len(gaps)):
            end = gaps[j]
            if end > limit:
                break
            if end - edge < 7 or not _NUMERIC_RIGHT_GAP.fullmatch(compact, end - 1, end + 1):
                continue
            if _NUMERIC_RULE_BODY.fullmatch(compact, edge, end):
                for match in compare(context + compact[edge:end]):
                    if match.start == len(context) and match.end == len(context) + end - edge:
                        yield edge, end, match.kind


def _rule_spans(
    text: str, compact: str, indices: list[int], protection_error: Callable[..., Exception]
) -> Iterator[tuple[int, int, str]]:
    views = [(compact, indices)]
    bounded = mark_ignorable_boundaries(text)
    if bounded != text:
        views.append(_normalize_with_offsets(enumerate(bounded)))
        # Preserve matches with an embedded Cf and a non-Cf ignorable separator at the edge.
        legacy = _normalize_with_offsets(
            (i, char) for i, char in enumerate(text) if unicodedata.category(char) != "Cf"
        )
        if legacy not in views:
            views.append(legacy)

    seen: set[tuple[int, int]] = set()
    for comparison, offsets in views:
        for match in detect(comparison):
            start, end = offsets[match.start], offsets[match.end - 1] + 1
            if (start, end) not in seen:
                seen.add((start, end))
                yield start, end, _KINDS.get(match.kind, match.kind)
    if bounded != text:
        for first, last, kind in _mixed_numeric_spans(compact, indices, protection_error):
            start, end = indices[first], indices[last - 1] + 1
            if (start, end) not in seen:
                seen.add((start, end))
                yield start, end, _KINDS.get(kind, kind)


class DocumentVault:
    """Mask and restore fields within an expiring, in-memory run scope."""

    _protection_error: Callable[..., Exception] = ProtectionError
    _empty_term_error: Callable[..., Exception] | None = None

    @staticmethod
    def _new_scope() -> str:
        return secrets.token_hex(6)

    def __init__(
        self,
        terms: dict[str, str] | None = None,
        aliases: dict[str, str] | None = None,
        *,
        ttl: float = 180.0,
    ) -> None:
        self._scope = self._new_scope()
        self._created = time.monotonic()
        self._expires = self._created + ttl
        self._closed = False
        self._counts: Counter[str] = Counter()
        self._tokens: dict[tuple[str, str], str] = {}
        self._values: dict[str, str] = {}
        self._persisted_tokens: set[str] = set()
        self._terms = dict(terms or {})
        self._aliases = dict(aliases or {})
        if len(self._terms) > 512 or len(self._aliases) > 512:
            raise self._protection_error()
        for value, kind in self._terms.items():
            if not value.strip() or len(value) > 256 or not re.fullmatch(r"[A-Z]{1,12}", kind):
                raise self._protection_error()
        for alias, master in self._aliases.items():
            if not alias.strip() or not master.strip() or max(len(alias), len(master)) > 256:
                raise self._protection_error()
            if alias not in self._terms:
                raise self._protection_error()
            if (
                self._aliases.get(master, master) != master
                or self._terms.get(master, self._terms[alias]) != self._terms[alias]
            ):
                raise self._protection_error(message="대표 표기와 개인정보 유형을 일치시켜 주세요.")
            self._terms.setdefault(master, self._terms[alias])
        self._dictionary = self._build_dictionary()
        self._bare: ahocorasick.Automaton | None = None
        self._bare_count = 0

    def _bare_inner(self, normalized: str) -> bool:
        """Whether a registered token's inner part (`P1#55`) appears without its brackets.

        ``normalized`` is NFKC text after excluding ignorable characters and exact tokens.
        Whitespace is ignored and the minted casing is required, so ordinary text such as a
        lowercase URL fragment (`/p1#ab`) or an issue number (`#12`) does not match.
        """
        if not self._values:
            return False
        if self._bare is None or self._bare_count != len(self._values):
            index = ahocorasick.Automaton()
            for token in self._values:
                index.add_word(token[1:-1], True)
            index.make_automaton()
            self._bare, self._bare_count = index, len(self._values)
        compact = "".join(normalized.split())
        return next(self._bare.iter(compact), None) is not None

    def _build_dictionary(self) -> ahocorasick.Automaton | None:
        if not self._terms:
            return None
        words = {term: protected_term_key(term) for term in self._terms}
        message = "정규화된 보호 용어가 비어 있거나 중복됩니다."
        if "" in words.values():
            error = self._empty_term_error or self._protection_error
            raise error(message=message)
        index = ahocorasick.Automaton()
        for term, word in words.items():
            if word in index:
                raise self._protection_error(message=message)
            index.add_word(word, (len(word), term))
        index.make_automaton()
        return index

    def __enter__(self) -> Self:
        self._check()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def has_protected_term(self, text: str) -> bool:
        self._check()
        return (
            self._dictionary is not None
            and next(self._dictionary.iter(protected_term_key(text)), None) is not None
        )

    def _dictionary_spans(self, shadow: str, indices: list[int]) -> Iterator[tuple[int, int, str]]:
        if self._dictionary is not None:
            for last, (length, term) in self._dictionary.iter(shadow):
                yield indices[last - length + 1], indices[last] + 1, term

    def protected_term_spans(self, text: str) -> Iterator[tuple[int, int, str]]:
        self._check()
        yield from self._dictionary_spans(*_shadow(text))

    def time_left(self, *, limit: float) -> float:
        """Seconds this vault can still be kept alive under `limit` from creation."""
        return max(0.0, self._created + limit - time.monotonic())

    def keep_alive(self, seconds: float, *, limit: float) -> None:
        """Extend the lifetime while a run waits on the user, never past `limit` from creation."""
        self._check()
        self._expires = min(max(self._expires, time.monotonic() + seconds), self._created + limit)

    def _check(self) -> None:
        if self._closed or time.monotonic() >= self._expires:
            self.close()
            raise self._protection_error(message="작업 금고가 만료됐습니다. 새 실행이 필요합니다.")

    def close(self) -> None:
        self._tokens.clear()
        self._values.clear()
        self._counts.clear()
        self._aliases.clear()
        self._terms.clear()
        self._dictionary = None
        self._bare = None
        self._closed = True

    def mask(
        self,
        text: str,
        *,
        header: str | None = None,
        entities: Iterable[tuple[int, int, str]] = (),
        on_replacement: Callable[[int, int, str], None] | None = None,
        include_known: bool = False,
    ) -> str:
        """Mask the field and optionally report each complete replacement's source range."""
        self._check()
        if len(text) > _MAX_FIELD:
            raise self._protection_error()
        shadow, indices = _shadow(text)
        if _RESERVED.search(shadow):
            raise self._protection_error(message="입력에 예약된 개인정보 토큰 표기가 있습니다.")
        # Keep overlapping matches so a short term cannot expose the rest of a value.
        spans: list[tuple[int, int, int, str, str]] = []

        def add(start: int, end: int, priority: int, kind: str, display: str | None = None) -> None:
            if not 0 <= start < end <= len(text) or not re.fullmatch(r"[A-Z]{1,12}", kind):
                raise self._protection_error()
            if len(spans) >= 8192:
                raise self._protection_error(message="한 발췌의 탐지 구간이 너무 많습니다.")
            spans.append((start, end, priority, kind, display or text[start:end]))

        for start, end, kind in entities:
            add(start, end, 4, kind)
        if shadow:
            for start, end, term in self._dictionary_spans(shadow, indices):
                add(start, end, 0, self._terms[term], self._aliases.get(term) or text[start:end])
            if include_known and self._tokens:
                known: dict[str, tuple[str, str]] = {}
                for kind, value in self._tokens:
                    word = _shadow(value)[0]
                    if word:
                        known.setdefault(word, (kind, value))
                if known:
                    index = ahocorasick.Automaton()
                    for word, (kind, value) in known.items():
                        index.add_word(word, (len(word), kind, value))
                    index.make_automaton()
                    for last, (width, kind, value) in index.iter(shadow):
                        start, end = indices[last - width + 1], indices[last] + 1
                        add(start, end, 1, kind, value)
            for start, end, kind in _rule_spans(text, shadow, indices, self._protection_error):
                add(start, end, 2, kind)
            for name in _TITLE_NAME.finditer(shadow):
                add(indices[name.start(1)], indices[name.end(1) - 1] + 1, 3, "PER")
        header_kind = HEADERS.get(canonical_key(header or "", ""))
        if header_kind and text.strip():
            add(0, len(text), 1, header_kind)

        pieces = []
        cursor = 0
        spans.sort()
        i = 0
        while i < len(spans):
            start, end, p, kind, display = spans[i]
            best = (p, start, end, kind, display)
            i += 1
            while i < len(spans) and spans[i][0] < end:
                s, e, p, k, d = spans[i]
                best = min(best, (p, s, e, k, d))
                end = max(end, e)
                i += 1
            _, s, e, kind, display = best
            if (s, e) != (start, end):
                display = text[start:end]
            token = self._issue_token(kind, display)
            if on_replacement is not None:
                on_replacement(start, end, token)
            pieces.extend((text[cursor:start], token))
            cursor = end
        pieces.append(text[cursor:])
        self._check()
        return "".join(pieces)

    def _issue_token(self, kind: str, display: str) -> str:
        ident = (kind, display)
        token = self._tokens.get(ident)
        if token is None:
            self._counts[kind] += 1
            index, code = self._counts[kind], kind_code(kind)
            if index > 999999:
                raise self._protection_error(message="한 작업의 보호 토큰이 너무 많습니다.")
            salt = self._scope[: _salt_length(display, code, index)]
            token = f"[{code}{index}#{salt}]"
            self._tokens[ident] = token
            self._values[token] = display
        return token

    def fork(self) -> Self:
        """Preview replacements without registering them in the live run."""
        self._check()
        branch = copy(self)
        branch._counts = self._counts.copy()
        branch._tokens = self._tokens.copy()
        branch._values = self._values.copy()
        branch._persisted_tokens = self._persisted_tokens.copy()
        branch._terms = self._terms.copy()
        branch._aliases = self._aliases.copy()
        branch._bare = None
        branch._bare_count = 0
        return branch

    def merge_selected(self, branch: Self, prompt: str) -> None:
        """Adopt only selected preview tokens, preserving the existing run mappings."""
        self._check()
        branch._check()
        if self._scope != branch._scope or any(
            branch._values.get(token) != value for token, value in self._values.items()
        ):
            raise self._protection_error(message="미리보기 뒤 실행 입력이 바뀌었습니다.")
        selected = set(TOKEN.findall(prompt))
        for key, token in branch._tokens.items():
            if token in selected:
                self._tokens[key] = token
                self._values[token] = branch._values[token]
        self._counts.update(branch._counts - self._counts)
        self._bare = None
        self._bare_count = 0

    def load_room_state(
        self,
        *,
        scope: str,
        entries: list[dict[str, str]],
        counts: dict[str, int],
    ) -> None:
        """Seed a room's persisted pseudonym mappings for multi-turn consistency."""
        self._check()
        if not re.fullmatch(r"[0-9a-f]{12}", scope):
            raise self._protection_error(message="방 가명 금고 형식이 유효하지 않습니다.")
        self._scope = scope
        self._counts = Counter({k: int(v) for k, v in counts.items() if int(v) >= 0})
        self._tokens.clear()
        self._values.clear()
        self._persisted_tokens.clear()
        for entry in entries:
            kind = entry.get("kind", "")
            original = entry.get("original", "")
            token = entry.get("token", "")
            if not kind or not original or not TOKEN.fullmatch(token):
                raise self._protection_error(message="방 가명 금고 항목이 손상되었습니다.")
            self._tokens[(kind, original)] = token
            self._values[token] = original
            self._persisted_tokens.add(token)
        self._bare = None
        self._bare_count = 0

    def export_room_state(self) -> dict[str, object]:
        """Export current mappings for encrypted per-room storage."""
        self._check()
        entries = [
            {"kind": kind, "original": original, "token": token}
            for (kind, original), token in self._tokens.items()
        ]
        return {
            "scope": self._scope,
            "entries": entries,
            "counts": dict(self._counts),
        }

    def retain_input_tokens(self, prompt: str) -> None:
        """After a local preview, discard mappings for input that was not sent."""
        self._check()
        keep = set(TOKEN.findall(prompt)) | self._persisted_tokens
        self._values = {token: value for token, value in self._values.items() if token in keep}
        self._tokens = {key: token for key, token in self._tokens.items() if token in keep}
        self._bare = None
        self._bare_count = 0

    def restore_typed(self, reference: dict) -> str | bool | float | int:
        token = reference.get("token")
        if (
            set(reference) != {"kind", "token", "as_type"}
            or reference["kind"] != "token"
            or not isinstance(token, str)
            or not TOKEN.fullmatch(token)
        ):
            raise self._protection_error(message="전체 셀 토큰 형식이 유효하지 않습니다.")
        value = self.restore(token)
        target_type = reference["as_type"]
        if target_type == "string":
            return value
        if target_type == "boolean" and value in {"true", "false"}:
            return value == "true"
        if target_type == "number" and re.fullmatch(
            r"-?(?:0|[1-9][0-9]{0,62})(?:\.[0-9]{1,63})?(?:[eE][+-]?[0-9]{1,3})?", value
        ):
            result = float(value) if any(c in value for c in ".eE") else int(value)
            if math.isfinite(result):
                return result
        raise self._protection_error(message="복원된 셀 값의 유형을 확인할 수 없습니다.")

    def _canonical(self, text: str) -> str:
        """Put Markdown-rewritten forms of this vault's tokens back into their exact `[inner]` form."""
        if not self._values:
            return text
        issued = {token[1:-1] for token in self._values}

        def bracketed(match: re.Match[str]) -> str:
            if match["inner"] not in issued:
                return match[0]
            emphasis = match["emph"] or ""
            return f"{emphasis}[{match['inner']}]{emphasis}"

        text = _BRACKET_VARIANT.sub(bracketed, text)
        return _BARE_INNER.sub(
            lambda match: f"[{match['inner']}]" if match["inner"] in issued else match[0], text
        )

    def restore(self, text: str) -> str:
        """Replace only the tokens this vault issued, including their Markdown-rewritten forms.

        Anything else that looks like a token fails.
        """
        self._check()
        text = self._canonical(text)
        remainder = _shadow(TOKEN.sub("", text))[0]
        if (
            token_shaped(remainder)
            or self._scope in remainder.lower()
            or self._bare_inner(remainder)
        ):
            raise self._protection_error(message="수정되거나 불완전한 토큰이 반환됐습니다.")

        def replace(m: re.Match[str]) -> str:
            if m[0] not in self._values:
                raise self._protection_error(message="이 작업에 등록되지 않은 토큰입니다.")
            return self._values[m[0]]

        return TOKEN.sub(replace, text)

    def mentions_token(self, text: str) -> bool:
        """Whether text contains the inner part of a token this vault issued."""
        self._check()
        return any(token[1:-1] in text for token in self._values)

    def free_text(self, text: str) -> bool:
        """Whether a letter-like character remains outside this vault's registered tokens.

        The remainder is NFKC-normalized first, as in mask(), so circled, parenthesized and
        fullwidth letters count as letters.
        """
        self._check()
        remainder = TOKEN.sub(lambda m: "" if m[0] in self._values else m[0], text)
        return any(
            category[0] == "L" or category in _LETTER_LIKE
            for category in map(unicodedata.category, unicodedata.normalize("NFKC", remainder))
        )

    def restore_generated_prose(self, text: str, *, masked_source: str) -> str:
        """Adjust a known token's particle in completed Korean narrative. Keep quotations exact."""
        if not _ADJACENT_PARTICLE.search(text) or re.search(r"</?[a-zA-Z]", text):
            return self.restore(text)

        def adjust(match: re.Match[str]) -> str:
            token, particle = match.groups()
            value = self._values.get(token)
            if not value or match[0] in masked_source or not "가" <= value[-1] <= "힣":
                return match[0]
            coda = (ord(value[-1]) - ord("가")) % 28
            closed, opened = _PARTICLES[particle]
            # ㄹ (coda 8) takes 로, while retaining the consonant form for other pairs.
            use_closed = coda != 0 and not (closed == "으로" and coda == 8)
            return token + (closed if use_closed else opened)

        lines = []
        closing = ""
        blockquote = False
        for line in text.splitlines(keepends=True):
            if not line.strip():
                blockquote = False
            elif line.lstrip().startswith(">"):
                blockquote = True
            delimiters = _LITERAL_DELIMITERS.findall(line)
            literal = closing or delimiters or blockquote or line.startswith(("    ", "\t"))
            for marker in delimiters:
                if closing:
                    if marker == closing:
                        closing = ""
                else:
                    closing = _QUOTE_END.get(marker, marker if marker[0] in "`~" else "")
            lines.append(line if literal else _ADJACENT_PARTICLE.sub(adjust, line))
        return self.restore("".join(lines))


class RestoredStream:
    """Restore a chunked answer for display, then check the whole answer once in finish().

    A possible token prefix, from a lone '[' to a missing ']', waits for the next chunk. A token
    altered across a chunk boundary can pass chunk by chunk, so finish() restores the joined raw
    answer with the same rules and requires the text already shown. Save only after finish().
    """

    def __init__(self, vault: DocumentVault) -> None:
        self.vault = vault
        self.pending = ""
        self._raw: list[str] = []
        self._shown: list[str] = []

    def feed(self, chunk: str) -> str:
        self._raw.append(chunk)
        text = self.pending + chunk
        self.pending = ""
        index = text.rfind("[")
        if index >= 0 and _TOKEN_PREFIX.fullmatch(text, index):
            if index and text[index - 1] == "\\":  # An escaped bracket waits with its backslash.
                index -= 1
            text, self.pending = text[:index], text[index:]
        elif tail := _PARTIAL_TAIL.search(text):
            text, self.pending = text[: tail.start()], text[tail.start() :]
        shown = self.vault.restore(text)
        self._shown.append(shown)
        return shown

    def finish(self) -> str:
        pending, self.pending = self.pending, ""
        tail = self.vault.restore(pending)
        if self.vault.restore("".join(self._raw)) != "".join(self._shown) + tail:
            raise self.vault._protection_error(message="수정되거나 불완전한 토큰이 반환됐습니다.")
        return tail
