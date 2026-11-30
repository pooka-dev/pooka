"""Identify numbers from the saved value and supported Excel display formats."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from pipeline.privacy.normalization import folded_term_view
from pipeline.privacy.rules import is_resident_number

from .excel_syntax import format_text

FILE_TOKEN = re.compile(r"\[FILE_PII_(?:XLSX[DN]_)?[0-9a-f]{32}\]")
NUMBER_TOKEN = re.compile(r"\[FILE_PII_XLSX([DN])_[0-9a-f]{32}\]")
_DOMESTIC = re.compile(
    r"(?:2[1-9][0-9]{6,7}|(?:1[016789]|3[1-3]|4[1-4]|5[1-5]|6[1-4]|70|80|50[2-8])[0-9]{7,9})"
)
_INTEGER = re.compile(r"[0-9]{1,19}")
_DOTTED_RRN = re.compile(r"[0-9]{6}\.[0-9]{7}")
_GROUPED_NUMBER = re.compile(r"[0-9]{2,6}([ .\t-])[0-9]{2,6}\1[0-9]{2,8}(?:\1[0-9]{1,6})?")
_DISPLAY_DIGITS = re.compile(r"[0-9](?:[0-9 .\t-]*[0-9])?")
_DISPLAY_PATTERN = re.compile(r"(?:[0#]+[-| ]){1,5}[0#]+|[0#]{1,32}")
_LITERAL_SEPARATOR = re.compile(r'\\([- .])|"([- .])"')
_ACCOUNT_LABEL = re.compile(
    r"계\s*좌|입\s*금|송\s*금|이\s*체|은\s*행|통\s*장|예\s*금"
    r"|\b(?:account|acct|iban|a\s*/\s*c|bank)\b",
    re.IGNORECASE,
)
_RESIDENT_LABEL = re.compile(r"주\s*민\s*(?:등\s*록\s*)?번\s*호|\brrn\b", re.IGNORECASE)
_DRIVER_NUMBER = re.compile(r"(?:1[1-9]|2[0-8])([0-9]{2})([0-9]{6})[0-9]{2}")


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


NumberTransform = Callable[[NumericCell], NumberAction | None]


def identifier_labels(text: str) -> tuple[bool, bool]:
    folded = folded_term_view(text)[0]
    return _ACCOUNT_LABEL.search(folded) is not None, _RESIDENT_LABEL.search(folded) is not None


def _is_driver_number(digits: str) -> bool:
    match = _DRIVER_NUMBER.fullmatch(digits)
    if match is None or int(match[2]) == 0:
        return False
    current_year = datetime.now(UTC).year
    issue_year = current_year // 100 * 100 + int(match[1])
    if issue_year > current_year:
        issue_year -= 100
    return issue_year >= 1950


def identifier_views(
    text: str, *, account: bool = False, resident: bool = False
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
    is_identifier = _is_driver_number(digits)
    minimum = 1 if resident else 10
    if minimum <= len(digits) < 13 and is_resident_number(padded := digits.zfill(13)):
        views.append(padded)
        is_identifier = True
    domestic = digits.removeprefix("82").removeprefix("0")
    if (
        8 <= len(digits) <= 13
        and _DOMESTIC.fullmatch(domestic)
        and any(digit != "0" for digit in domestic[2:])
    ):
        views.extend(("0" + domestic, "+82" + domestic))
        is_identifier = True
    if account and 10 <= len(digits) <= 14:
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
    account: bool,
    resident: bool,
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
        variants, identifier = identifier_views(view, account=account, resident=resident)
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
