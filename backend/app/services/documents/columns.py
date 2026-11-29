"""Remember explicit column protection for a room and its workbook lineage."""

import asyncio
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.db.models.document import DocumentRun, ProtectedColumn
from app.schemas.documents import ColumnRuleInput, ColumnRuleRead, Target
from app.services.documents.ooxml import DEFAULT_WORKBOOK, FIELD_LABELS, WorkbookAdapter, coordinate
from pipeline.privacy.normalization import is_ignorable_gap


@dataclass
class Selection:
    target: Target
    column: str
    headers: dict[int, tuple[str, str]]
    rule: ProtectedColumn | None

    def read(self) -> ColumnRuleRead:
        row = (
            self.rule.header_row
            if self.rule
            else next(
                (r for r, (label, _) in self.headers.items() if label.strip() in FIELD_LABELS),
                next(iter(self.headers), None),
            )
        )
        current = self.headers.get(row) if row is not None else None
        if self.rule:
            state = (
                "ACTIVE" if current and current[1] == self.rule.header_fingerprint else "CHANGED"
            )
        else:
            state = "UNSET" if current else "UNAVAILABLE"
        return ColumnRuleRead(
            target_ref=self.target.target_ref,
            column=self.column,
            header_row=row,
            header_label=current[0] if current else None,
            kind=self.rule.kind if self.rule else None,
            state=state,
        )


async def _saved_rules(
    db: AsyncSession, run: DocumentRun
) -> dict[tuple[str, str], ProtectedColumn]:
    rules = await db.scalars(
        select(ProtectedColumn).where(
            ProtectedColumn.conversation_id == run.conversation_id,
            ProtectedColumn.workbook_id == run.workbook_id,
        )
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
    targets = [Target.model_validate(t) for t in run.workbook_ir["units"]]
    if saved_only:
        targets = [t for t in targets if (t.sheet, t.cell.rstrip("0123456789")) in saved]
    if not targets:
        return []
    headers = await asyncio.to_thread(workbook.inspect_headers, data, targets)
    result = []
    for target in targets:
        column = target.cell.rstrip("0123456789")
        key = (target.sheet, column)
        data_row = coordinate(target.cell)[0]
        preceding = {r: h for r, h in headers.get(key, {}).items() if r < data_row}
        result.append(Selection(target, column, preceding, saved.get(key)))
    return result


async def store(
    db: AsyncSession,
    run: DocumentRun,
    items: list[Selection],
    target_ref: str,
    choice: ColumnRuleInput | None,
) -> None:
    item = next((i for i in items if i.target.target_ref == target_ref), None)
    if item is None:
        raise ValidationError(message="현재 작업에서 선택한 셀을 지정하세요.")
    if choice is None:
        if item.rule:
            await db.delete(item.rule)
    else:
        row = choice.header_row or item.read().header_row
        if row is None or row not in item.headers:
            raise ValidationError(message="선택 셀 위의 1~3행에서 글자가 있는 헤더를 선택하세요.")
        values = {
            "header_row": row,
            "header_fingerprint": item.headers[row][1],
            "kind": choice.kind,
            "revision": uuid4(),
        }
        query = insert(ProtectedColumn).values(
            conversation_id=run.conversation_id,
            workbook_id=run.workbook_id,
            sheet=item.target.sheet,
            column=item.column,
            **values,
        )
        await db.execute(
            query.on_conflict_do_update(
                index_elements=["conversation_id", "workbook_id", "sheet", "column"], set_=values
            )
        )
        if item.rule:
            await db.refresh(item.rule)
    await db.flush()


def protect(items: list[Selection], terms: dict[str, str]) -> tuple[str, list[str]]:
    revisions = []
    empty_refs = []
    for item in items:
        selection = item.read()
        if selection.state != "ACTIVE" or item.rule is None:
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
        value = item.target.expected_value
        if value is not None and item.target.formatted_value is None:
            raise ValidationError(
                message="보호할 셀의 표시값을 확인할 수 없습니다.", code="COLUMN_DISPLAY_UNKNOWN"
            )
        values = [item.target.formatted_value]
        if value is not None:
            values.append(str(value))
        for literal in values:
            if literal and literal.strip():
                terms.setdefault(literal, item.rule.kind)
        if any(literal and is_ignorable_gap(literal) for literal in values):
            empty_refs.append(item.target.target_ref)
        revisions.append(item.rule.revision)
    return _binding(revisions), empty_refs
