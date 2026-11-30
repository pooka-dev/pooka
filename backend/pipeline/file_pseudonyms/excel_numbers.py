"""Identify numbers from the saved value and supported Excel display formats."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Flag, auto

from pipeline.privacy.normalization import folded_term_view
from pipeline.privacy.rules import is_resident_number

from .excel_syntax import format_text

FILE_TOKEN = re.compile(r"\[FILE_PII_(?:XLSX[DN]_)?[0-9a-f]{32}\]")
NUMBER_TOKEN = re.compile(r"\[FILE_PII_XLSX([DN])_[0-9a-f]{32}\]")
_AREA_CODE = r"(?:3[1-3]|4[1-4]|5[1-5]|6[1-4])"
_LEGACY_MOBILE = r"1[16789]"
_PERSONAL_NUMBER = r"50[2-8]"
_DOMESTIC = re.compile(
    rf"(?:10[0-9]{{8}}|{_LEGACY_MOBILE}[0-9]{{7,8}}|80[0-9]{{7}}|{_AREA_CODE}[1-9][0-9]{{6,7}}"
    rf"|2[1-9][0-9]{{6,7}}|70[0-9]{{8}}|{_PERSONAL_NUMBER}[0-9]{{7,8}})"
)
_LABELED_DOMESTIC = re.compile(
    rf"(?:2[1-9][0-9]{{6,7}}|(?:10|{_LEGACY_MOBILE}|{_AREA_CODE}|70|80|{_PERSONAL_NUMBER})[0-9]{{7,9}})"
)
_INTEGER = re.compile(r"[0-9]{1,19}")
_DOTTED_RRN = re.compile(r"[0-9]{6}\.[0-9]{7}")
_GROUPED_NUMBER = re.compile(r"[0-9]{2,6}([ .\t-])[0-9]{2,6}\1[0-9]{2,8}(?:\1[0-9]{1,6})?")
_DISPLAY_DIGITS = re.compile(r"[0-9](?:[0-9 .\t-]*[0-9])?")
_DISPLAY_PATTERN = re.compile(r"(?:[0#]+[-| ]){1,5}[0#]+|[0#]{1,32}")
_LITERAL_SEPARATOR = re.compile(r'\\([- .])|"([- .])"')
_DRIVER_NUMBER = re.compile(r"([0-9]{2})([0-9]{2})([0-9]{6})[0-9]{2}")
_DRIVER_REGIONS = frozenset(
    (
        "11",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
    )
)


class IdentifierLabel(Flag):
    NONE = 0
    ACCOUNT = auto()
    RESIDENT = auto()
    PHONE = auto()
    DRIVER = auto()


_LABEL_PATTERNS = (
    (
        IdentifierLabel.ACCOUNT,
        re.compile(
            r"계\s*좌|입\s*금|송\s*금|이\s*체|은\s*행|통\s*장|예\s*금"
            r"|\b(?:account|acct|iban|a\s*/\s*c|bank)\b",
            re.IGNORECASE,
        ),
    ),
    (
        IdentifierLabel.RESIDENT,
        re.compile(r"주\s*민\s*(?:등\s*록\s*)?번\s*호|\brrn\b", re.IGNORECASE),
    ),
    (
        IdentifierLabel.PHONE,
        re.compile(
            r"전\s*화|연\s*락\s*처|휴\s*대\s*폰|핸\s*드\s*폰"
            r"|\b(?:phone|telephone|tel|mobile)\b",
            re.IGNORECASE,
        ),
    ),
    (
        IdentifierLabel.DRIVER,
        re.compile(
            r"운\s*전\s*면\s*허|면\s*허\s*번\s*호"
            r"|\b(?:driver(?:['\u2019]?s)?|driving)\s+licen[cs]e\b",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True)
class NumericCell:
    raw: str
    rules: tuple[str, ...]
    general: tuple[str, ...]
    has_identifier: bool
    opaque_display: bool
    editable: bool
    explicit: bool
    cache: bool = False


@dataclass(frozen=True)
class NumberAction:
    token: str | None = None
    clear_cache: bool = False
    protected: Callable[[NumericCell], bool] | None = None


NumberTransform = Callable[[NumericCell], NumberAction | None]


def identifier_labels(text: str) -> IdentifierLabel:
    folded = folded_term_view(text)[0]
    labels = IdentifierLabel.NONE
    for label, pattern in _LABEL_PATTERNS:
        if pattern.search(folded):
            labels |= label
    return labels


def _is_driver_number(digits: str, *, labeled: bool) -> bool:
    match = _DRIVER_NUMBER.fullmatch(digits)
    if match is None:
        return False
    if labeled:
        return True
    region, year, serial = match.groups()
    if region not in _DRIVER_REGIONS or int(serial) == 0:
        return False
    current_year = datetime.now(UTC).year
    issue_year = current_year // 100 * 100 + int(year)
    if issue_year > current_year:
        issue_year -= 100
    return issue_year >= 1950


def identifier_views(
    text: str, *, labels: IdentifierLabel = IdentifierLabel.NONE
) -> tuple[tuple[str, ...], bool]:
    """Return normalized detector inputs and structurally validated identifiers."""
    value = text.lstrip("+-")
    views: list[str] = []
    if _DOTTED_RRN.fullmatch(value):
        views.append(value.replace(".", ""))
    digits = value
    if _GROUPED_NUMBER.fullmatch(value):
        digits = re.sub(r"[ .\t-]", "", value)
        views.append(digits)
    if _INTEGER.fullmatch(digits) is None:
        return tuple(views), False
    is_identifier = _is_driver_number(digits, labeled=IdentifierLabel.DRIVER in labels)
    resident = IdentifierLabel.RESIDENT in labels
    if (1 if resident else 10) <= len(digits) < 13:
        padded = digits.zfill(13)
        if (resident or padded[6] in "3478") and is_resident_number(padded):
            views.append(padded)
            is_identifier = True
    domestic = digits.removeprefix("82").removeprefix("0")
    phone_pattern = _LABELED_DOMESTIC if IdentifierLabel.PHONE in labels else _DOMESTIC
    if (
        8 <= len(digits) <= 13
        and phone_pattern.fullmatch(domestic)
        and any(digit != "0" for digit in domestic[2:])
    ):
        views.extend(("0" + domestic, "+82" + domestic))
        is_identifier = True
    if IdentifierLabel.ACCOUNT in labels and 10 <= len(digits) <= 14:
        views.append("계좌 " + digits)
    return tuple(views), is_identifier


def render_integer_identifier(code: str, canonical: str) -> str | None:
    """Render an integer with zero padding and literal separators, within a small grammar."""
    if re.fullmatch(r"-?[0-9]{1,19}", canonical) is None:
        return None
    if (placeholders := integer_placeholders(code)) is None:
        return None
    digits = iter(reversed(canonical.removeprefix("-")))
    pieces = [
        next(digits, "0") if marker == "0" else next(digits, "") if marker == "#" else marker
        for marker in reversed(placeholders)
    ]
    pieces.extend(digits)
    result = "".join(reversed(pieces)).replace("|", ".")
    if _DISPLAY_DIGITS.fullmatch(result) is None:
        return None
    return "-" + result if canonical.startswith("-") else result


def integer_placeholders(code: str) -> str | None:
    if len(code) > 80 or "|" in code:
        return None
    placeholders = _LITERAL_SEPARATOR.sub(lambda item: (item[1] or item[2]).replace(".", "|"), code)
    if len(placeholders) <= 40 and _DISPLAY_PATTERN.fullmatch(placeholders):
        return placeholders
    return None


def cell_views(
    raw: str,
    canonical: str,
    custom_formats: tuple[str, ...],
    *,
    grouped: bool,
    editable: bool,
    explicit: bool,
    labels: IdentifierLabel,
    cache: bool,
) -> NumericCell:
    inspected = dict.fromkeys((raw, canonical))
    if grouped and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})", canonical):
        display = f"{int(canonical):,}"
        inspected[display] = None
    opaque = False
    for code in custom_formats:
        if (display := render_integer_identifier(code, canonical)) is not None:
            inspected[display] = None
        elif (parsed := format_text(code)) is not None and parsed.ordinary_display:
            continue
        elif (
            len(canonical.lstrip("-").partition(".")[0]) >= 8
            or sum(code.count(char) for char in "0#?") >= 9
            or any(char in "123456789" for char in code)
        ):
            opaque = True
    has_identifier = False
    for view in tuple(inspected):
        variants, identifier = identifier_views(view, labels=labels)
        inspected.update(dict.fromkeys(variants))
        has_identifier = has_identifier or identifier
    return NumericCell(
        raw,
        tuple(inspected),
        (),
        has_identifier,
        opaque,
        editable,
        explicit,
        cache,
    )
