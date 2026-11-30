"""The supported closed subset of Excel number formats and local formulas."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import product
from math import prod

from .excel_catalogue import cell_column

_FORMAT_ITEM = re.compile(
    r'(?P<quoted>"(?:[^"]|"")*")|(?P<escape>\\.)|(?P<padding>[_*].)'
    r"|(?P<bracket>\[(?:Black|Blue|Cyan|Green|Magenta|Red|White|Yellow|Color[1-9][0-9]?"
    r"|[<>=]{1,2}-?[0-9]+(?:\.[0-9]+)?|\$[-a-zA-Z0-9]*|h+|m+|s+)\])"
    r"|(?P<date>AM/PM|A/P|y{1,4}|m{1,5}|d{1,4}|h{1,2}|s{1,2})"
    r"|General|[0#?]+|[eE][+-]|[ .,:%/@+\-()!$€£¥₩]|(?P<section>;)",
    re.IGNORECASE,
)
_PLAIN_DECIMAL = re.compile(r"[#,]*0(?:\.[0#?]{1,15})?")
_CURRENCY_DECIMAL = re.compile(r'(?:\[Red\])?(?:\\[€£¥￥₩$]|"[€£¥￥₩$]-?")#,##0(?:\.0{1,2})?')
_DATE_CODE = re.compile(r"(?i)(?:AM/PM|A/P|[ymdhs]{1,5}|[/ :.\-]|\\[ :.\-/])+")
_DEFAULT_SHEET = re.compile(
    r"(?:Sheet|시트|Feuil|Tabelle|Hoja|Foglio|Planilha|Blad|工作表|シート|Лист)[1-9][0-9]{0,3}"
)
_BUILTIN_NAMES = frozenset(
    f"_xlnm.{name}".casefold()
    for name in ("Print_Area", "Print_Titles", "_FilterDatabase", "Criteria", "Extract", "Database")
)
_FUNCTIONS = frozenset(
    [
        "ABS",
        "ACOS",
        "AGGREGATE",
        "AND",
        "AVERAGE",
        "AVERAGEIF",
        "AVERAGEIFS",
        "BETA.DIST",
        "BETA.INV",
        "BINOM.DIST",
        "BINOM.INV",
        "CEILING",
        "CEILING.PRECISE",
        "CHOOSE",
        "CHISQ.DIST",
        "CHISQ.DIST.RT",
        "CHISQ.INV",
        "CHISQ.INV.RT",
        "CHISQ.TEST",
        "COLUMN",
        "COLUMNS",
        "CONCAT",
        "CONCATENATE",
        "CONFIDENCE.NORM",
        "CONFIDENCE.T",
        "COUNT",
        "COUNTA",
        "COUNTBLANK",
        "COUNTIF",
        "COUNTIFS",
        "COVARIANCE.P",
        "COVARIANCE.S",
        "DATE",
        "DAY",
        "DAYS",
        "ERF.PRECISE",
        "ERFC.PRECISE",
        "EXP",
        "EXPON.DIST",
        "F.DIST",
        "F.DIST.RT",
        "F.INV",
        "F.INV.RT",
        "F.TEST",
        "FIND",
        "FLOOR",
        "FLOOR.PRECISE",
        "GAMMA.DIST",
        "GAMMA.INV",
        "GAMMALN.PRECISE",
        "HLOOKUP",
        "HYPGEOM.DIST",
        "IF",
        "IFERROR",
        "IFNA",
        "IFS",
        "INDEX",
        "INT",
        "ISO.CEILING",
        "LEFT",
        "LEN",
        "LOG",
        "LOG10",
        "LOGNORM.DIST",
        "LOGNORM.INV",
        "LOWER",
        "MATCH",
        "MAX",
        "MEDIAN",
        "MID",
        "MIN",
        "MOD",
        "MODE.MULT",
        "MODE.SNGL",
        "MONTH",
        "NEGBINOM.DIST",
        "NETWORKDAYS",
        "NETWORKDAYS.INTL",
        "NORM.DIST",
        "NORM.INV",
        "NORM.S.DIST",
        "NORM.S.INV",
        "NOT",
        "OR",
        "PERCENTILE.EXC",
        "PERCENTILE.INC",
        "PERCENTRANK.INC",
        "POISSON.DIST",
        "POWER",
        "PRODUCT",
        "QUARTILE.EXC",
        "QUARTILE.INC",
        "RANK",
        "RANK.AVG",
        "RANK.EQ",
        "REPLACE",
        "RIGHT",
        "ROUND",
        "ROUNDDOWN",
        "ROUNDUP",
        "ROW",
        "ROWS",
        "SEARCH",
        "SIGN",
        "SQRT",
        "STDEV",
        "STDEV.P",
        "STDEV.S",
        "SUBSTITUTE",
        "SUBTOTAL",
        "SUM",
        "SUMIF",
        "SUMIFS",
        "SUMPRODUCT",
        "T.DIST",
        "T.DIST.2T",
        "T.DIST.RT",
        "T.INV",
        "T.INV.2T",
        "T.TEST",
        "TEXT",
        "TEXTJOIN",
        "TRIM",
        "TRUNC",
        "UPPER",
        "VALUE",
        "VAR",
        "VAR.P",
        "VAR.S",
        "VLOOKUP",
        "WEIBULL.DIST",
        "WORKDAY",
        "WORKDAY.INTL",
        "XLOOKUP",
        "XMATCH",
        "YEAR",
        "Z.TEST",
    ]
)
_FORMULA_ITEM = re.compile(
    r'(?P<string>"(?:[^"]|"")*")'
    r"|(?P<sheet>'(?:[^']|'')+'!|[\w.]+!(?!=))"
    r"|(?P<cell>\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6})(?![\w.(])"
    r"|(?P<axis>\$[A-Z]{1,3}(?![\w.(])|\$[1-9][0-9]{0,6}(?![\w.]))"
    r"|(?P<number>(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?)(?![\w.])"
    r"|(?P<name>[a-zA-Z_][a-zA-Z0-9_.]*)"
    r"|(?P<error>\#(?:REF!|DIV/0!|VALUE!|N/A|NAME\?|NUM!|NULL!))"
    r"|(?P<op><>|<=|>=|[+\-*/^&%=<>(),:])"
    r"|(?P<space> +)",
    re.IGNORECASE,
)
_JOIN_FUNCTIONS = frozenset({"CONCAT", "CONCATENATE", "TEXTJOIN"})


@dataclass(frozen=True)
class FormatText:
    literals: tuple[str, ...]
    ordinary_display: bool


def format_text(code: str) -> FormatText | None:
    if not code or len(code) > 255:
        return None
    sections: list[list[str]] = [[]]
    offset = 0
    while offset < len(code):
        match = _FORMAT_ITEM.match(code, offset)
        if match is None:
            return None
        item = match[0]
        if match.lastgroup == "section":
            sections.append([])
        elif match.lastgroup == "quoted":
            sections[-1].append(item[1:-1].replace('""', '"'))
        elif match.lastgroup in {"escape", "padding"}:
            sections[-1].append(item[1:])
        elif match.lastgroup == "bracket" and item.startswith("[$"):
            sections[-1].append(item[2:-1].partition("-")[0])
        offset = match.end()
    if len(sections) > 4:
        return None
    literals = tuple(
        dict.fromkeys(
            text
            for section in sections
            for text in (*section, "".join(section))
            if any(character.isalnum() for character in text)
        )
    )
    return FormatText(
        literals,
        bool(
            _PLAIN_DECIMAL.fullmatch(code)
            or (_DATE_CODE.fullmatch(code) and not literals and len(code) <= 32)
            or (
                not literals
                and all(_CURRENCY_DECIMAL.fullmatch(section) for section in code.split(";"))
            )
        ),
    )


def builtin_name(value: str) -> bool:
    return value.casefold() in _BUILTIN_NAMES


def default_sheet_name(value: str) -> bool:
    return _DEFAULT_SHEET.fullmatch(value) is not None


@dataclass(frozen=True)
class FormulaText:
    literals: tuple[str, ...]
    numbers: tuple[str, ...]
    references: tuple[Reference, ...] | None
    direct_reference: bool


@dataclass(frozen=True)
class Reference:
    sheet: str | None
    first: str
    last: str


def _sheet_name(value: str) -> str:
    name = value[:-1]
    return name[1:-1].replace("''", "'") if name.startswith("'") else name


def _formula_references(tokens: list[tuple[str, str]]) -> tuple[Reference, ...] | None:
    references: list[Reference] = []
    offset = 0
    while offset < len(tokens):
        kind, value = tokens[offset]
        sheet = None
        if kind == "sheet":
            sheet = _sheet_name(value).casefold()
            offset += 1
            kind, value = tokens[offset]
            if kind != "cell":
                return None
        if kind == "cell":
            first = last = value.replace("$", "").upper()
            if offset + 1 < len(tokens) and tokens[offset + 1] == ("op", ":"):
                offset += 2
                if offset >= len(tokens):
                    return None
                kind, value = tokens[offset]
                if kind == "sheet":
                    end_sheet = _sheet_name(value).casefold()
                    offset += 1
                    if end_sheet != sheet or offset >= len(tokens):
                        return None
                    kind, value = tokens[offset]
                if kind != "cell":
                    return None
                last = value.replace("$", "").upper()
            references.append(Reference(sheet, first, last))
        elif (
            kind == "axis"
            or value == ":"
            or (
                kind == "name"
                and value.upper() not in {"TRUE", "FALSE"}
                and (offset + 1 >= len(tokens) or tokens[offset + 1] != ("op", "("))
            )
        ):
            return None
        offset += 1
    return tuple(dict.fromkeys(references))


@dataclass
class _LiteralScope:
    function: str | None = None
    arguments: list[tuple[str, ...]] = field(default_factory=list)
    chain: list[tuple[str, ...]] = field(default_factory=list)
    joins: bool = False
    simple: bool = True

    def finish_chain(self, views: list[str]) -> tuple[str, ...]:
        parts = [values for values in self.chain if values]
        joined = _join_options(parts) if self.joins or len(parts) == 1 else ()
        if self.joins and len(parts) > 1:
            views.extend(joined)
        complete = len(parts) == len(self.chain)
        self.chain.clear()
        self.joins = False
        return joined if complete else ()

    def finish_argument(self, views: list[str]) -> None:
        value = self.finish_chain(views)
        self.arguments.append(value if self.simple else ())
        self.simple = True

    def finish(self, views: list[str]) -> tuple[str, ...]:
        self.finish_argument(views)
        if self.function is None:
            return self.arguments[0] if len(self.arguments) == 1 else ()
        if self.function in {"IF", "IFS", "IFERROR", "IFNA", "CHOOSE"}:
            alternatives = {
                "IF": slice(1, 3),
                "IFS": slice(1, None, 2),
                "IFERROR": slice(0, 2),
                "IFNA": slice(0, 2),
                "CHOOSE": slice(1, None),
            }[self.function]
            return tuple(
                dict.fromkeys(value for arg in self.arguments[alternatives] for value in arg)
            )
        if self.function not in _JOIN_FUNCTIONS:
            return ()
        is_textjoin = self.function == "TEXTJOIN"
        arguments = self.arguments[2:] if is_textjoin else self.arguments
        delimiters = self.arguments[0] if is_textjoin else ("",)
        parts = [values for values in arguments if values]
        unseparated = _join_options(parts)
        separated = _join_options(parts, delimiters)
        if len(parts) > 1:
            views.extend((*unseparated, *separated))
        return separated if len(parts) == len(arguments) else ()


class _LiteralViewLimit(ValueError):
    pass


def _join_options(
    parts: list[tuple[str, ...]], delimiters: tuple[str, ...] = ("",)
) -> tuple[str, ...]:
    if not parts:
        return ()
    if len(delimiters) * prod(map(len, parts)) > 64:
        raise _LiteralViewLimit
    return tuple(
        dict.fromkeys(
            delimiter.join(values) for delimiter in delimiters for values in product(*parts)
        )
    )


def _literal_join_views(tokens: list[tuple[str, str]]) -> list[str]:
    scopes = [_LiteralScope()]
    views: list[str] = []
    for index, (kind, value) in enumerate(tokens):
        scope = scopes[-1]
        if kind == "op":
            if value == "(":
                previous_kind, previous = tokens[index - 1] if index else ("", "")
                function = (
                    previous.upper().removeprefix("_XLFN.") if previous_kind == "name" else None
                )
                scopes.append(_LiteralScope(function))
            elif value == ")":
                scopes.pop()
                scopes[-1].chain.append(scope.finish(views))
            elif value == "&":
                scope.joins = True
            elif value == ",":
                scope.finish_argument(views)
            elif value in {"+", "-"} and (
                not index
                or (tokens[index - 1][0] == "op" and tokens[index - 1][1] not in {")", "%"})
            ):
                # Numeric literals are inspected with and without separators or signs.
                continue
            else:
                scope.finish_chain(views)
                scope.simple = False
        elif kind == "string":
            scope.chain.append((value[1:-1].replace('""', '"'),))
        elif kind == "number":
            scope.chain.append((value,))
        elif kind != "name" or tokens[index + 1 : index + 2] != [("op", "(")]:
            scope.chain.append(())
    scopes[0].finish(views)
    return views


def formula_text(
    text: str, sheets: set[str], names: set[str], *, allow_union: bool = False
) -> FormulaText | None:
    if len(text) > 1024:
        return None
    offset = 1 if text.startswith("=") else 0
    tokens: list[tuple[str, str]] = []
    while offset < len(text):
        match = _FORMULA_ITEM.match(text, offset)
        if match is None:
            return None
        kind = match.lastgroup
        if kind is None:
            return None
        if kind != "space":
            tokens.append((kind, match[0]))
        offset = match.end()
    if not tokens:
        return None
    literals: list[str] = []
    numbers: list[str] = []
    parens: list[bool] = []
    operand = False
    qualified = False
    joins_literals = False
    for index, (kind, value) in enumerate(tokens):
        following = tokens[index + 1] if index + 1 < len(tokens) else ("", "")
        if kind == "sheet":
            name = _sheet_name(value)
            if (
                operand
                or qualified
                or name.casefold() not in sheets
                or any(character in "[]:\\/?*" for character in name)
            ):
                return None
            if following[0] not in {"cell", "axis", "name", "number"}:
                return None
            qualified = True
            continue
        if kind == "name" and following[1] == "(":
            function = value.upper().removeprefix("_XLFN.")
            if operand or qualified or function not in _FUNCTIONS:
                return None
            joins_literals |= function in _JOIN_FUNCTIONS
            continue
        if kind == "op":
            if qualified:
                return None
            joins_literals |= value == "&"
            if value == "(":
                if operand or len(parens) >= 32:
                    return None
                parens.append(index > 0 and tokens[index - 1][0] == "name")
            elif value == ")":
                if not parens or (not operand and not parens[-1]):
                    return None
                parens.pop()
                operand = True
            elif value == "%":
                if not operand:
                    return None
            elif value == ",":
                if not (parens and parens[-1]) and not (allow_union and not parens and operand):
                    return None
                operand = False
            elif value in {"+", "-"}:
                operand = False
            elif not operand:
                return None
            else:
                operand = False
            continue
        if operand:
            return None
        if kind == "cell" and cell_column(value.replace("$", "").upper()) is None:
            return None
        if kind == "name" and (
            value.upper() not in {"TRUE", "FALSE"}
            and value.casefold() not in names
            and not builtin_name(value)
            and not (following[1] == ":" and re.fullmatch(r"[A-Z]{1,3}", value, re.IGNORECASE))
            and not (
                index > 0
                and tokens[index - 1][1] == ":"
                and re.fullmatch(r"[A-Z]{1,3}", value, re.IGNORECASE)
            )
        ):
            return None
        if kind == "string":
            literals.append(value[1:-1].replace('""', '"'))
        if kind == "number":
            numbers.append(value)
        qualified = False
        operand = True
    if not operand or qualified or parens:
        return None
    if joins_literals:
        try:
            literals.extend(_literal_join_views(tokens))
        except _LiteralViewLimit:
            return None
    direct = [kind for kind, _ in tokens] in (["cell"], ["sheet", "cell"])
    return FormulaText(
        tuple(dict.fromkeys(literals)), tuple(numbers), _formula_references(tokens), direct
    )
