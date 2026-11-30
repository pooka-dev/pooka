"""Identify numbers from the saved value and supported Excel display formats."""

import re
from collections.abc import Callable
from dataclasses import dataclass

NUMBER_TOKEN = re.compile(r"\[FILE_PII_XLSX([DN])_[0-9a-f]{32}\]")
_DOMESTIC = re.compile(r"(?:1[016789]|2|3[1-3]|4[1-4]|5[1-5]|6[1-4]|70|80|50[2-8])[0-9]{7,8}")
_INTEGER = re.compile(r"[0-9]{1,19}")
_DOTTED_RRN = re.compile(r"[0-9]{6}\.[0-9]{7}")
_GROUPED_NUMBER = re.compile(r"[0-9]{2,6}([ .\t-])[0-9]{2,6}\1[0-9]{2,8}(?:\1[0-9]{1,6})?")
_DISPLAY_DIGITS = re.compile(r"[0-9](?:[0-9 .\t-]*[0-9])?")
_DISPLAY_PATTERN = re.compile(r"(?:[0#]+[-| ]){1,5}[0#]+|[0#]{1,32}")
_LITERAL_SEPARATOR = re.compile(r'\\([- .])|"([- .])"')


@dataclass(frozen=True)
class NumericCell:
    raw: str
    rules: tuple[str, ...]
    general: tuple[str, ...]
    has_identifier: bool
    opaque_display: bool
    editable: bool
    explicit: bool


NumberTransform = Callable[[NumericCell], str | None]


def identifier_views(text: str) -> tuple[tuple[str, ...], bool]:
    """Return additional detector inputs and whether a compact domestic phone matches."""
    value = text.lstrip("+-")
    views: list[str] = []
    if _DOTTED_RRN.fullmatch(value):
        views.append(value.replace(".", ""))
    digits = value
    if _GROUPED_NUMBER.fullmatch(value):
        digits = re.sub(r"[ .\t-]", "", value)
        views.append(digits)
        if 10 <= len(digits) <= 14:
            views.append("계좌 " + digits)
    if _INTEGER.fullmatch(digits) is None:
        return tuple(views), False
    domestic = digits.removeprefix("82") if digits.startswith("82") else digits.removeprefix("0")
    if 9 <= len(digits) <= 12 and _DOMESTIC.fullmatch(domestic):
        views.extend(("0" + domestic, "+82" + domestic))
        return tuple(views), True
    if len(digits) in {12, 13, 14} and re.fullmatch(r"[0-9]+", value):
        views.append("계좌 " + digits)
    return tuple(views), False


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
) -> NumericCell:
    inspected = dict.fromkeys((raw, canonical))
    general: list[str] = []
    if re.fullmatch(r"-?[0-9]{8,19}", canonical):
        general.append(raw)
    if grouped and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})", canonical):
        display = f"{int(canonical):,}"
        inspected[display] = None
        if raw == canonical:
            general.append(display)
    opaque = False
    for code in custom_formats:
        if (display := render_integer_identifier(code, canonical)) is not None:
            inspected[display] = None
        elif (
            len(canonical.lstrip("-").partition(".")[0]) >= 8
            or sum(code.count(char) for char in "0#?") >= 9
            or any(char in "123456789" for char in code)
        ):
            opaque = True
    has_identifier = False
    for view in tuple(inspected):
        variants, phone = identifier_views(view)
        inspected.update(dict.fromkeys(variants))
        has_identifier = has_identifier or phone
    return NumericCell(
        raw,
        tuple(inspected),
        tuple(dict.fromkeys(general)),
        has_identifier,
        opaque,
        editable,
        explicit,
    )
