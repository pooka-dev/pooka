"""Rule-based detection of structured personal data (no model involved).

Covers identifiers with a fixed shape and, where one exists, a checksum:
Korean resident/foreigner registration numbers, phone numbers, e-mail
addresses, payment cards (Luhn), business registration numbers (checksum),
bank accounts and passport numbers (only next to a keyword), IPv4 addresses.

Names, street addresses and organisations have no fixed shape; the optional
local-model tier in the app finds those.
"""

import bisect
import calendar
import re
from dataclasses import dataclass

from pipeline.privacy._veilkit_detection import PiiMatch, detect_pii


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    kind: str
    value: str


_RRN = re.compile(r"(?<![\d-])(\d{2})(\d{2})(\d{2})\s?-?\s?([1-8])(\d{6})(?!\d)")
_EMAIL = re.compile(
    r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
_MOBILE = re.compile(r"(?<![\d+])(?:\+82[-.\s]?|\+?0)1[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")
_LANDLINE = re.compile(
    r"(?<![\d+])(?:\+82[-.\s]?|\+?0)(?:2|[3-6][1-5])[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)"
)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_BIZNO = re.compile(r"(?<!\d)(\d{3})-(\d{2})-(\d{5})(?!\d)")
_ACCOUNT = re.compile(r"(?<!\d)\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,6})?(?!\d)|(?<!\d)\d{10,14}(?!\d)")
_PASSPORT = re.compile(r"(?<![A-Z0-9])[MSROD](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Z0-9])")
_IPV4 = re.compile(
    r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])"
)

_ACCOUNT_KEYWORDS = re.compile(r"계좌|입금|송금|이체|은행|뱅크|account|acct|iban", re.IGNORECASE)
_PASSPORT_KEYWORDS = re.compile(r"여권|passport", re.IGNORECASE)
_KEYWORD_WINDOW = 24


def _rrn_valid(m: re.Match[str]) -> bool:
    yy, mm, dd, gender = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    century = 1900 if gender in (1, 2, 5, 6) else 2000
    if not 1 <= mm <= 12:
        return False
    # The trailing digits are not checked: numbers issued since October 2020
    # end in random digits, so a checksum test would miss them.
    return 1 <= dd <= calendar.monthrange(century + yy, mm)[1]


def is_resident_number(value: str) -> bool:
    match = _RRN.fullmatch(value)
    return match is not None and _rrn_valid(match)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _bizno_valid(m: re.Match[str]) -> bool:
    d = [int(c) for c in m.group(1) + m.group(2) + m.group(3)]
    weights = [1, 3, 7, 1, 3, 7, 1, 3, 5]
    total = sum(a * b for a, b in zip(d[:9], weights, strict=True)) + (d[8] * 5) // 10
    return (10 - total % 10) % 10 == d[9]


def _near_keyword(text: str, start: int, keywords: re.Pattern[str]) -> bool:
    return bool(keywords.search(text[max(0, start - _KEYWORD_WINDOW) : start]))


def _detect_legacy(text: str) -> list[Match]:
    found: list[Match] = []
    starts: list[int] = []  # sorted starts of `taken`, for O(log n) overlap checks
    taken: list[tuple[int, int]] = []

    def add(kind: str, m: re.Match[str]) -> None:
        start, end = m.span()
        i = bisect.bisect_left(starts, start)
        if i < len(taken) and taken[i][0] < end:  # next interval begins inside this one
            return
        if i > 0 and taken[i - 1][1] > start:  # previous interval reaches into this one
            return
        starts.insert(i, start)
        taken.insert(i, (start, end))
        found.append(Match(start, end, kind, m.group(0)))

    for m in _EMAIL.finditer(text):
        add("EMAIL", m)
    for m in _RRN.finditer(text):
        if _rrn_valid(m):
            add("RRN", m)
    for m in _BIZNO.finditer(text):
        if _bizno_valid(m):
            add("BIZNO", m)
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            add("CARD", m)
    for pattern in (_MOBILE, _LANDLINE):
        for m in pattern.finditer(text):
            add("PHONE", m)
    for m in _ACCOUNT.finditer(text):
        if _near_keyword(text, m.start(), _ACCOUNT_KEYWORDS):
            add("ACCOUNT", m)
    for m in _PASSPORT.finditer(text):
        if _near_keyword(text, m.start(), _PASSPORT_KEYWORDS):
            add("PASSPORT", m)
    for m in _IPV4.finditer(text):
        add("IP", m)
    return sorted(found, key=lambda f: f.start)


def _veilkit_start(text: str, match: PiiMatch) -> int:
    if match.kind != "EMAIL":
        return match.start
    # Email local parts can include Markdown syntax. A matching delimiter after the
    # address gives us a content boundary, including for Markdown table cells.
    local_end = text.index("@", match.start, match.end)
    closing = text[match.end : match.end + 1]
    if closing and closing in "*`|}":
        opening = "{" if closing == "}" else closing
        local_part = text[match.start : local_end]
        width = len(local_part) - len(local_part.lstrip(opening))
        if 0 < width < len(local_part) and text.startswith(closing * width, match.end):
            return match.start + width
    return match.start


def detect(text: str) -> list[Match]:
    """Keep the existing detection coverage and include VeilKit's additional spans."""
    candidates = [(m.start, 0, m.end, m.kind) for m in _detect_legacy(text)]
    candidates.extend((_veilkit_start(text, m), 1, m.end, m.kind) for m in detect_pii(text))
    merged: list[tuple[int, int, int, str]] = []
    for start, priority, end, kind in sorted(candidates):
        if merged and start < merged[-1][2]:
            first, previous_priority, previous_end, previous_kind = merged[-1]
            # Use the existing token kind whenever the legacy detector found an overlap.
            priority, kind = min(
                ((previous_priority, previous_kind), (priority, kind)), key=lambda pair: pair[0]
            )
            merged[-1] = (first, priority, max(end, previous_end), kind)
        else:
            merged.append((start, priority, end, kind))
    return [Match(start, end, kind, text[start:end]) for start, _, end, kind in merged]
