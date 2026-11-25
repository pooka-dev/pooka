"""Per-run, RAM-only redaction for typed document proposals."""

from __future__ import annotations

import math
import re
import secrets
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable
from typing import Self

import ahocorasick
from rapidfuzz.fuzz import ratio

from app.core.exceptions import ValidationError
from app.services.pii.rules import detect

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
_TOKEN = re.compile(r"\[PII:[A-Z]{1,12}_[a-f0-9]{12}_[0-9]{1,6}\]")
_PARTICLE_PAIRS = (("은", "는"), ("이", "가"), ("을", "를"), ("과", "와"), ("으로", "로"))
_PARTICLES = {word: pair for pair in _PARTICLE_PAIRS for word in pair}
_ADJACENT_PARTICLE = re.compile(
    f"({_TOKEN.pattern})(" + "|".join(_PARTICLES) + r")(?=$|\s|[.,!?…])"
)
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
_RESERVED = re.compile(r"(?i)(?:\[\s*PII\b|\bPII\s*[:_])")
_LEGAL = re.compile(r"^(?:\(주\)|\(유\)|주식회사|유한회사)|(?:\(주\)|\(유\)|주식회사|유한회사)$")
_TITLE_NAME = re.compile(
    r"(?<![가-힣])([가-힣](?:[ \t]?[가-힣]){1,3})[ \t]+(?:대리|과장|팀장|부장)(?=님|에게|[은는이가을를과와도]|[^가-힣]|$)"
)
_MAX_FIELD = 32000


class ProtectionError(ValidationError):
    message = "개인정보 검사를 완료하지 못했습니다. 자료 범위와 실행 설정을 확인하세요."
    code = "PROTECTION_BLOCKED"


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


def _shadow(text: str) -> tuple[str, list[int]]:
    chars, indices = [], []
    for i, char in enumerate(text):
        if unicodedata.category(char) == "Cf":
            continue
        normalized = unicodedata.normalize("NFKC", char)
        chars.append(normalized)
        indices.extend([i] * len(normalized))
    return "".join(chars), indices


class DocumentVault:
    def __init__(
        self,
        terms: dict[str, str] | None = None,
        aliases: dict[str, str] | None = None,
        *,
        ttl: float = 180.0,
    ) -> None:
        self._scope = secrets.token_hex(6)
        self._expires = time.monotonic() + ttl
        self._closed = False
        self._counts: Counter[str] = Counter()
        self._tokens: dict[tuple[str, str], str] = {}
        self._values: dict[str, str] = {}
        self._terms = dict(terms or {})
        self._aliases = dict(aliases or {})
        if len(self._terms) > 512 or len(self._aliases) > 512:
            raise ProtectionError()
        for value, kind in self._terms.items():
            if not value.strip() or len(value) > 256 or not re.fullmatch(r"[A-Z]{1,12}", kind):
                raise ProtectionError()
        for alias, master in self._aliases.items():
            if not alias.strip() or not master.strip() or max(len(alias), len(master)) > 256:
                raise ProtectionError()
            if alias not in self._terms:
                raise ProtectionError()
            if (
                self._aliases.get(master, master) != master
                or self._terms.get(master, self._terms[alias]) != self._terms[alias]
            ):
                raise ProtectionError(message="대표 표기와 개인정보 유형을 일치시켜 주세요.")
            self._terms.setdefault(master, self._terms[alias])
        self._dictionary = self._build_dictionary()

    def _build_dictionary(self) -> ahocorasick.Automaton | None:
        if not self._terms:
            return None
        index = ahocorasick.Automaton()
        for term in self._terms:
            word = _shadow(term)[0]
            if not word or word in index:
                raise ProtectionError(message="정규화된 보호 용어가 비어 있거나 중복됩니다.")
            index.add_word(word, (len(word), term))
        index.make_automaton()
        return index

    def __enter__(self) -> Self:
        self._check()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _check(self) -> None:
        if self._closed or time.monotonic() >= self._expires:
            self.close()
            raise ProtectionError(message="작업 금고가 만료됐습니다. 새 실행이 필요합니다.")

    def close(self) -> None:
        self._tokens.clear()
        self._values.clear()
        self._counts.clear()
        self._aliases.clear()
        self._terms.clear()
        self._dictionary = None
        self._closed = True

    def mask(
        self, text: str, *, header: str | None = None, entities: Iterable[tuple[int, int, str]] = ()
    ) -> str:
        self._check()
        if len(text) > _MAX_FIELD:
            raise ProtectionError()
        shadow, indices = _shadow(text)
        if _RESERVED.search(shadow):
            raise ProtectionError(message="입력에 예약된 개인정보 토큰 표기가 있습니다.")
        # Track all overlapping matches. A shorter higher priority term must not expose
        # the remainder of a longer identifier or address.
        spans: list[tuple[int, int, int, str, str]] = []

        def add(start: int, end: int, priority: int, kind: str, display: str | None = None) -> None:
            if not 0 <= start < end <= len(text) or not re.fullmatch(r"[A-Z]{1,12}", kind):
                raise ProtectionError()
            if len(spans) >= 8192:
                raise ProtectionError(message="한 발췌의 탐지 구간이 너무 많습니다.")
            spans.append((start, end, priority, kind, display or text[start:end]))

        for start, end, kind in entities:
            add(start, end, 4, kind)
        if shadow:
            if self._dictionary:
                for last, (length, term) in self._dictionary.iter(shadow):
                    start, end = indices[last - length + 1], indices[last] + 1
                    add(
                        start, end, 0, self._terms[term], self._aliases.get(term) or text[start:end]
                    )
            for match in detect(shadow):
                add(
                    indices[match.start],
                    indices[match.end - 1] + 1,
                    2,
                    _KINDS.get(match.kind, match.kind),
                )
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
            ident = (kind, display)
            token = self._tokens.get(ident)
            if token is None:
                self._counts[kind] += 1
                token = f"[PII:{kind}_{self._scope}_{self._counts[kind]:02d}]"
                self._tokens[ident] = token
                self._values[token] = display
            pieces.extend((text[cursor:start], token))
            cursor = end
        pieces.append(text[cursor:])
        self._check()
        return "".join(pieces)

    def restore_typed(self, reference: dict) -> str | bool | float | int:
        token = reference.get("token")
        if (
            set(reference) != {"kind", "token", "as_type"}
            or reference["kind"] != "token"
            or not isinstance(token, str)
            or not _TOKEN.fullmatch(token)
        ):
            raise ProtectionError(message="전체 셀 토큰 형식이 유효하지 않습니다.")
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
        raise ProtectionError(message="복원된 셀 값의 유형을 확인할 수 없습니다.")

    def restore(self, text: str) -> str:
        self._check()
        remainder = _TOKEN.sub("", text)
        if _RESERVED.search(remainder) or self._scope in remainder.lower():
            raise ProtectionError(message="수정되거나 불완전한 토큰이 반환됐습니다.")

        def replace(m: re.Match[str]) -> str:
            if m[0] not in self._values:
                raise ProtectionError(message="이 작업에 등록되지 않은 토큰입니다.")
            return self._values[m[0]]

        return _TOKEN.sub(replace, text)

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
        # The exact restoration path still verifies expired, unknown, and malformed tokens.
        return self.restore("".join(lines))


class RestoredStream:
    """Hold an incomplete token until the next chunk, including a split '[' prefix."""

    def __init__(self, vault: DocumentVault) -> None:
        self.vault = vault
        self.pending = ""

    def feed(self, chunk: str) -> str:
        text = self.pending + chunk
        self.pending = ""
        index = text.rfind("[")
        if index >= 0 and "]" not in text[index:]:
            tail = text[index:]
            if "[PII:".startswith(tail) or tail.startswith("[PII:"):
                if len(tail) > 48:
                    raise ProtectionError()
                text, self.pending = text[:index], tail
        return self.vault.restore(text)

    def finish(self) -> str:
        pending, self.pending = self.pending, ""
        return self.vault.restore(pending)
