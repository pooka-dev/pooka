"""Validate and ground workbook proposals before a caller can write a draft."""

import re
from decimal import Decimal

from pipeline.contracts.documents import (
    CellChange,
    Evidence,
    Grounding,
    GroundingIssue,
    Proposal,
    Scalar,
    Target,
)
from pipeline.entities import identifier_key, label_key
from pipeline.privacy import token_shaped

NUMBER = re.compile(
    r"(?:(?:견적액|금액|공급가액|단가|수량)\s*[:=]?\s*)?([+-]?(?:0|[1-9][0-9]{0,14}|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.[0-9]+)?)\s*(?:원|개|KRW)?"
)
_IMAGE_REFERENCE = re.compile(r"\[IMAGE_VALUE_[1-9][0-9]*\]", re.IGNORECASE)
_IDENTIFIER_TAGS = ("번호", "계좌", "코드", "id", "연락처", "사번", "식별자")
# Row problems the user must resolve before a draft exists (user decisions 2026-11-26).
_REVIEW_ROW_ISSUES = {
    "ROW_KEY_STALE_BINDING",
    "ROW_KEY_AMBIGUOUS_COLUMN",
    "ROW_KEY_AMBIGUOUS_RECORD",
}


def won_amount(text: str) -> int | None:
    match = re.fullmatch(r"(0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3})(?:\s*원)?", text)
    return int(match[1].replace(",", "")) if match else None


def _value_units(value: Scalar, evidence: list[Evidence]) -> list[Evidence]:
    """The cited units that carry the proposed value. Other cited units only anchor the row."""
    if type(value) in {int, float}:
        return [
            item
            for item in evidence
            if item.exact
            and not any(tag in (item.column_header or "").casefold() for tag in _IDENTIFIER_TAGS)
            and NUMBER.fullmatch(item.text.strip())
        ]
    if isinstance(value, str) and value:
        amount = won_amount(value)
        return [
            item
            for item in evidence
            if item.exact
            and (
                value == item.text.strip()
                or value in item.text.split("|")
                or (
                    item.notice_source is not None
                    and amount is not None
                    and amount == won_amount(item.text.strip())
                )
            )
        ]
    return []


def _leaf(item: Evidence) -> str | None:
    """A data cell's own header: the leaf of its header path, normalized for width, case and
    spaces only (`견적액(원)` stays a different header from `견적액`).

    Units outside tables, and table units of an IR saved before header paths existed, have none.
    """
    if item.cell_role != "data" or not item.header_path:
        return None
    return label_key(item.header_path[-1])


def _table_of(record_ref: str) -> str:
    """`section:table` of a record reference (`section:table:row` or a form's `section:table`)."""
    return ":".join(record_ref.split(":")[:2])


def supported(value: Scalar, evidence: list[Evidence]) -> bool:
    units = _value_units(value, evidence)
    if type(value) in {int, float}:
        numbers = {
            Decimal(match[1].replace(",", ""))
            for unit in units
            if (match := NUMBER.fullmatch(unit.text.strip()))
        }
        return numbers == {Decimal(str(value))}
    return bool(units)


def grounding(
    change: CellChange, target: Target, evidence: list[Evidence]
) -> tuple[Grounding, list[GroundingIssue]]:
    """Direct evidence must hold the value in the target's field and in the target's row.

    Only the cited units that carry the value are compared with the target's field, by the leaf of
    their header path; every cited unit must agree on the row. Review is the answer whenever the
    match is in doubt: a value in a header cell or an unclear table, a header that differs or that
    two columns (or two tables for the same identifier) share, an identifier that differs or that
    several records share, cited data cells from different records of one table, a stale approved
    binding or an ambiguous identifier column. A missing header or an empty identifier cannot prove the match either: the change is
    drafted as unverified, with the cause in the issues. Null never equals null. Without any
    approved binding, row identifiers are not compared.
    """
    if change.basis != "direct" or not supported(change.value, evidence):
        return "unsupported", []
    values = _value_units(change.value, evidence)
    field = label_key(target.column_header or target.field_hint)
    headers = [_leaf(item) for item in values]
    review: set[GroundingIssue] = set()
    if any(item.cell_role == "header" for item in values):
        review.add("COLUMN_LAYOUT_UNCLEAR")
    if field is not None and any(header not in {None, field} for header in headers):
        review.add("COLUMN_HEADER_MISMATCH")
    if field is not None and any(
        item.header_ambiguous and header == field for item, header in zip(values, headers)
    ):
        review.add("COLUMN_HEADER_AMBIGUOUS")
    for issue in [target.row_key_issue, *(item.row_key_issue for item in values)]:
        if issue in _REVIEW_ROW_ISSUES:
            review.add(issue)
    row = identifier_key(target.row_key)
    known = {identifier_key(item.row_key) for item in evidence} - {None}
    records: dict[str, set[str]] = {}
    for item in evidence:
        if item.record_ref:
            records.setdefault(_table_of(item.record_ref), set()).add(item.record_ref)
    if (
        len(known) > 1
        or (row is not None and known - {row})
        or any(len(refs) > 1 for refs in records.values())
    ):
        review.add("ROW_KEY_MISMATCH")
    if review:
        return "unsupported", sorted(review)
    issues: set[GroundingIssue] = set()
    if field is None or None in headers:
        issues.add("COLUMN_HEADER_MISSING")
    bound = target.row_key is not None or target.row_key_issue is not None
    if bound and row is None:
        issues.add(target.row_key_issue or "ROW_KEY_NOT_APPROVED")
    for item in values if bound else []:
        if identifier_key(item.row_key) is None:
            issues.add(item.row_key_issue or "ROW_KEY_NO_COLUMN")
    if any(issue.startswith("ROW_KEY") for issue in issues):
        return "unverified_row", sorted(issues)
    if issues:
        return "unverified_column", sorted(issues)
    return ("verified" if bound else "unbound"), []


class ProposalError(Exception):
    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


def validate(
    proposal: Proposal,
    targets: dict[str, Target],
    evidence: dict[str, Evidence],
    allowed: set[str] | None,
) -> None:
    """Reject invalid types and references before grounding or writing a copy."""
    permitted = set(evidence) if allowed is None else allowed & set(evidence)
    refs = [change.target_ref for change in proposal.changes]
    if len(set(refs)) != len(refs) or not set(refs) <= set(targets):
        raise ProposalError("Use distinct, selected targets only.", "INVALID_TARGET")
    for change in proposal.changes:
        previous = targets[change.target_ref].expected_value
        if previous is not None and change.value is not None:
            old_type, new_type = type(previous), type(change.value)
            if old_type is not new_type and not {old_type, new_type} <= {int, float}:
                raise ProposalError(
                    "The new value must match the selected cell type.", "TYPE_MISMATCH"
                )
        if not set(change.evidence_refs) <= permitted:
            raise ProposalError("Unknown or unapproved evidence.", "INVALID_EVIDENCE")
        if isinstance(change.value, str) and (
            token_shaped(change.value) or _IMAGE_REFERENCE.search(change.value)
        ):
            raise ProposalError("Unresolved privacy token.", "INVALID_TOKEN")
