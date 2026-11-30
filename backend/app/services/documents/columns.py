"""Remember explicit column protection for a room and its workbook lineage."""

import asyncio
import hashlib
import hmac
import json
import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

import regex
from pydantic import ValidationError as SchemaError
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, ValidationError
from app.db.models.document import DocumentRun, ProtectedColumn
from app.repositories.document import conflict
from app.schemas.documents import (
    ColumnRuleInput,
    ColumnRuleRead,
    ColumnRuleRemovalImpact,
    ProtectedCellBlockDetails,
    ProtectedCellLocation,
    Target,
)
from app.services.documents.ooxml import (
    DEFAULT_WORKBOOK,
    FIELD_LABELS,
    WorkbookAdapter,
    coordinate,
    read_cell_values,
    same_value,
)
from pipeline.privacy.normalization import is_ignorable_gap, strip_ignorable_with_offsets

_SHORT_RESIDUAL = regex.compile(r"\X|[\p{P}\p{S}\s]+")
_BLANK_FILL = frozenset("\u115f\u1160\u200b\u3164\uffa0")
_FORMAT_CONTROLS = regex.compile(r"[\p{Bidi_Control}\p{Variation_Selector}\U000E0000-\U000E007F]")
_IMPACT_SECRET = secrets.token_bytes(32)
_IMPACT_TTL_SECONDS = 60


@dataclass
class Selection:
    target: Target
    column: str
    headers: dict[int, tuple[str, str]]
    rule: ProtectedColumn | None

    @property
    def active_rule(self) -> ProtectedColumn | None:
        return self.rule if self.rule and self.rule.enabled else None

    def location(self) -> ProtectedCellLocation:
        return ProtectedCellLocation(
            target_ref=self.target.target_ref,
            row=coordinate(self.target.cell)[0],
            column=self.column,
        )

    def read(self) -> ColumnRuleRead:
        rule = self.active_rule
        row = (
            rule.header_row
            if rule
            else next(
                (r for r, (label, _) in self.headers.items() if label.strip() in FIELD_LABELS),
                next(iter(self.headers), None),
            )
        )
        current = self.headers.get(row) if row is not None else None
        if rule:
            state = "ACTIVE" if current and current[1] == rule.header_fingerprint else "CHANGED"
        else:
            state = "UNSET" if current else "UNAVAILABLE"
        return ColumnRuleRead(
            target_ref=self.target.target_ref,
            column=self.column,
            header_row=row,
            header_label=current[0] if current else None,
            kind=rule.kind if rule else None,
            state=state,
            revision=self.rule.revision if self.rule else None,
        )


async def _saved_rules(
    db: AsyncSession, run: DocumentRun
) -> dict[tuple[str, str], ProtectedColumn]:
    rules = await db.scalars(
        select(ProtectedColumn)
        .filter_by(conversation_id=run.conversation_id, workbook_id=run.workbook_id)
        .execution_options(populate_existing=True)
    )
    return {(r.sheet, r.column): r for r in rules}


def _binding(revisions: Iterable[UUID]) -> str:
    return hashlib.sha256(
        ",".join(sorted({str(revision) for revision in revisions})).encode()
    ).hexdigest()


async def current_binding(db: AsyncSession, run: DocumentRun) -> str:
    """Read the revision of each selected column without reopening the immutable workbook."""
    saved = await _saved_rules(db, run)
    keys = {(unit["sheet"], unit["cell"].rstrip("0123456789")) for unit in run.workbook_ir["units"]}
    return _binding(rule.revision for key, rule in saved.items() if key in keys)


async def selections(
    db: AsyncSession,
    run: DocumentRun,
    data: bytes,
    *,
    workbook: WorkbookAdapter = DEFAULT_WORKBOOK,
    saved_only: bool = False,
) -> list[Selection]:
    saved = await _saved_rules(db, run)
    try:
        targets = [Target.model_validate(t) for t in run.workbook_ir["units"]]
    except SchemaError:
        raise conflict() from None
    if saved_only:
        targets = [t for t in targets if (t.sheet, t.cell.rstrip("0123456789")) in saved]
    if not targets:
        return []
    header_targets = (
        [t for t in targets if saved[(t.sheet, t.cell.rstrip("0123456789"))].enabled]
        if saved_only
        else targets
    )
    headers = (
        await asyncio.to_thread(workbook.inspect_headers, data, header_targets)
        if header_targets
        else {}
    )
    result = []
    for target in targets:
        column = target.cell.rstrip("0123456789")
        key = (target.sheet, column)
        data_row = coordinate(target.cell)[0]
        preceding = {r: h for r, h in headers.get(key, {}).items() if r < data_row}
        result.append(Selection(target, column, preceding, saved.get(key)))
    return result


def select_target(items: list[Selection], target_ref: str) -> Selection:
    item = next((i for i in items if i.target.target_ref == target_ref), None)
    if item is None:
        raise ValidationError(message="현재 작업에서 선택한 셀을 지정하세요.")
    return item


def _rule_scope(run: DocumentRun, item: Selection) -> dict[str, UUID | str]:
    return {
        "conversation_id": run.conversation_id,
        "workbook_id": run.workbook_id,
        "sheet": item.target.sheet,
        "column": item.column,
    }


async def store(
    db: AsyncSession,
    run: DocumentRun,
    item: Selection,
    choice: ColumnRuleInput,
) -> None:
    row = choice.header_row or item.read().header_row
    if row is None or row not in item.headers:
        raise ValidationError(message="선택 셀 위의 1~3행에서 글자가 있는 헤더를 선택하세요.")
    values = {
        "header_row": row,
        "header_fingerprint": item.headers[row][1],
        "kind": choice.kind,
        "revision": uuid4(),
        "enabled": True,
    }
    scope = _rule_scope(run, item)
    if choice.expected_revision is None:
        changed = await db.scalar(
            insert(ProtectedColumn)
            .values(**scope, **values)
            .on_conflict_do_nothing()
            .returning(ProtectedColumn.revision)
        )
    else:
        changed = await db.scalar(
            update(ProtectedColumn)
            .filter_by(**scope, revision=choice.expected_revision)
            .values(**values)
            .returning(ProtectedColumn.revision)
        )
    if changed is None:
        raise changed_rule()
    await db.flush()


def changed_rule() -> AlreadyExistsError:
    return AlreadyExistsError(
        message="보호 열 설정이 달라졌습니다. 최신 설정을 다시 확인하세요.",
        code="COLUMN_RULE_CHANGED",
    )


def bind_removal(
    scope: str,
    target_ref: str,
    revision: UUID,
    impact: ColumnRuleRemovalImpact,
    ready_ids: list[UUID],
) -> bytes:
    return json.dumps(
        [
            scope,
            target_ref,
            str(revision),
            impact.model_dump(mode="json"),
            sorted(map(str, ready_ids)),
        ],
        sort_keys=True,
    ).encode()


def _impact_signature(deadline: str, binding: bytes) -> str:
    return hmac.digest(_IMPACT_SECRET, deadline.encode() + b"\0" + binding, "sha256").hex()


def issue_impact_token(binding: bytes) -> str:
    deadline = str(int(monotonic()) + _IMPACT_TTL_SECONDS)
    return f"{deadline}.{_impact_signature(deadline, binding)}"


def check_impact_token(token: str, binding: bytes) -> None:
    deadline, _, signature = token.partition(".")
    if (
        not deadline.isdecimal()
        or monotonic() >= int(deadline)
        or not secrets.compare_digest(
            signature.encode(), _impact_signature(deadline, binding).encode()
        )
    ):
        raise AlreadyExistsError(
            message="보호 열 해제 영향 범위가 달라졌거나 만료되었습니다. 다시 확인하세요.",
            code="COLUMN_RULE_IMPACT_EXPIRED",
        )


async def remove(
    db: AsyncSession, run: DocumentRun, item: Selection, expected_revision: UUID
) -> None:
    # Keep the disabled revision so a preview made before the rule was created stays expired.
    changed = await db.scalar(
        update(ProtectedColumn)
        .filter_by(**_rule_scope(run, item), revision=expected_revision, enabled=True)
        .values(enabled=False, revision=uuid4())
        .returning(ProtectedColumn.revision)
    )
    if changed is None:
        raise changed_rule()
    await db.flush()


@dataclass(frozen=True)
class ColumnProtection:
    binding: str
    skipped: list[ProtectedCellLocation]
    empty_terms: list[ProtectedCellLocation]


def _short_residual(literal: str) -> bool:
    # Preserve normal masking when formatting controls accompany ordinary cell content.
    if _BLANK_FILL.isdisjoint(literal) and _FORMAT_CONTROLS.search(literal):
        return False
    residual, _ = strip_ignorable_with_offsets(literal)
    if not residual or residual == literal:
        return False
    trimmed = residual.strip()
    return not trimmed or _SHORT_RESIDUAL.fullmatch(trimmed) is not None


def protect(items: list[Selection], data: bytes, terms: dict[str, str]) -> ColumnProtection:
    binding = _binding(item.rule.revision for item in items if item.rule is not None)
    active = [(item, rule) for item in items if (rule := item.active_rule) is not None]
    if not active:
        return ColumnProtection(binding, [], [])
    skipped = []
    empty_terms = []
    short = []
    unsupported_controls = []
    for item, _ in active:
        selection = item.read()
        if selection.state != "ACTIVE":
            details = None
            if selection.header_label and is_ignorable_gap(selection.header_label):
                details = {
                    "reason": "EMPTY_PROTECTED_HEADER",
                    "target_ref": selection.target_ref,
                    "header_row": selection.header_row,
                    "guidance": "헤더 이름을 수정하거나 이름이 있는 헤더 행을 다시 선택한 뒤 새 미리보기를 만드세요.",
                }
            raise ValidationError(
                message="기억한 열의 헤더가 달라졌습니다. 보호 규칙을 다시 확인하세요.",
                code="COLUMN_SCHEMA_CHANGED",
                details=details,
            )
    # The IR is a saved snapshot. Read the cell from the validated workbook or edit itself.
    actual = read_cell_values(data, [(item.target.sheet, item.target.cell) for item, _ in active])
    for (item, rule), current in zip(active, actual, strict=True):
        expected = item.target.expected_value
        formatted = item.target.formatted_value
        if not same_value(expected, current):
            raise conflict()
        if expected is not None and formatted is None:
            raise ValidationError(
                message="보호할 셀의 표시값을 확인할 수 없습니다.",
                code="COLUMN_DISPLAY_UNKNOWN",
                details=item.location().model_dump(),
            )
        literals = [str(value) for value in (formatted, expected, current) if value is not None]
        if any(
            is_ignorable_gap(literal) and not _BLANK_FILL.issuperset(literal)
            for literal in literals
        ):
            unsupported_controls.append(item.location())
            continue
        if len(literals) == 3 and all(is_ignorable_gap(literal) for literal in literals):
            skipped.append(item.location())
            continue
        if any(_short_residual(literal) for literal in literals):
            short.append(item.location())
            continue
        for literal in literals:
            if literal.strip():
                terms.setdefault(literal, rule.kind)
        if any(is_ignorable_gap(literal) for literal in literals):
            empty_terms.append(item.location())
    if unsupported_controls:
        raise ValidationError(
            message="보호 셀에 확인이 필요한 제어 문자가 있습니다.",
            code="PROTECTION_BLOCKED",
            details=ProtectedCellBlockDetails(
                reason="UNSUPPORTED_PROTECTED_CELL_CONTROL",
                locations=unsupported_controls,
                location_count=len(unsupported_controls),
            ).model_dump(),
        )
    if short:
        raise ValidationError(
            message="채움 문자를 제외한 보호 셀의 값을 확인하세요.",
            code="PROTECTION_BLOCKED",
            details=ProtectedCellBlockDetails(
                reason="SHORT_PROTECTED_CELL_RESIDUAL", locations=short, location_count=len(short)
            ).model_dump(),
        )
    return ColumnProtection(binding, skipped, empty_terms)
