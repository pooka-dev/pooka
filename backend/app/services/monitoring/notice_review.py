"""Prepare, re-open and accept one local notice review in its originating occurrence."""

import re
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyExistsError, AppException, BadRequestError, NotFoundError
from app.db.models.conversation import Message
from app.db.models.document import DocumentRun
from app.db.models.monitor import MonitorRule, MonitorRun
from app.repositories import document as documents
from app.repositories.monitor import room_file
from app.schemas.documents import CellAddress, CellChange, Evidence, Proposal, RunCreate, SourceIR
from app.schemas.monitor import NoticeRecheck, NoticeScope
from app.services.monitoring.notices import Assessment, assess
from pipeline.contracts.documents import NoticeSource

if TYPE_CHECKING:
    from app.services.documents import DocumentService

HELD = "NOTICE_CONFIRMATION_REQUIRED"


class NoticeChanged(AlreadyExistsError):
    code = "STALE_NOTICE"
    message = "공지 또는 기준 장부가 바뀌었습니다. 같은 예약 회차에서 다시 확인하세요."


async def _assessment(
    db: AsyncSession, rule: MonitorRule, run: MonitorRun, choices: dict[str, UUID]
) -> tuple[NoticeScope, Assessment]:
    assert run.task and rule.task and run.business_date
    scope = NoticeScope.model_validate(run.task["notice_scope"])
    scope.source_ids = NoticeScope.model_validate(rule.task["notice_scope"]).source_ids
    result = await assess(
        db,
        rule.conversation_id,
        scope,
        run.business_date,
        choices,
        pins=rule.notice_pins or {},
        dismissed=rule.dismissed_notice_hashes or {},
        pending=set(rule.pending_notice_pins or []),
    )
    if await documents.edit_revision(db, rule.conversation_id, scope.workbook_id):
        result.reason = "WORKBOOK_EDIT_PENDING"
    try:
        await room_file(db, rule.conversation_id, scope.workbook_id)
    except BadRequestError:
        result.reason = "WORKBOOK_UNAVAILABLE"
    if await documents.has_later_notice(
        db, rule.conversation_id, scope.workbook_id, run, {(t.sheet, t.cell) for t in scope.targets}
    ):
        result.reason = "NOTICE_SUPERSEDED"
    return scope, result


def _record(run: MonitorRun, result: Assessment, choices: dict[str, UUID], reason: str) -> None:
    previous = run.notice_review or {}
    history = previous.get("history", [])
    attempted = {k: str(v) for k, v in choices.items()}
    if previous and (previous["version"], previous["reason"], previous["choices"]) != (
        result.version(),
        reason,
        attempted,
    ):
        history = [*history, {k: v for k, v in previous.items() if k != "history"}]
    run.notice_review = {
        **result.model_dump(mode="json"),
        "reason": reason,
        "choices": attempted,
        "version": result.version(),
        "history": history,
    }


async def _draft(
    service: "DocumentService", run: MonitorRun, scope: NoticeScope, result: Assessment
) -> tuple[str, str]:
    chosen = {c.id: c for c in result.candidates}
    first = chosen[result.selected[scope.targets[0].item]]
    evidence = {}
    for item, file_id in result.selected.items():
        c = chosen[file_id]
        price = c.prices[item]
        amount = price.text.split("단가")[-1].strip()
        evidence[item] = Evidence(
            notice_source=NoticeSource(
                id=c.id,
                sha256=c.sha256,
                revision=c.revision,
                origin=c.origin,
                vendor=c.vendor,
                item=item,
            ),
            evidence_ref=uuid4().hex,
            text=amount,
            location=f"{c.filename} · {c.revision} · {item} · {price.location}",
        )
    source = SourceIR(
        source_id=first.id,
        source_version_id=first.id,
        source_kind="xlsx" if first.filename.lower().endswith(".xlsx") else "text",
        fingerprint=first.sha256,
        extraction_status="complete",
        units=list(evidence.values()),
        diagnostics=[],
    )
    async with service.db.begin_nested() as draft_transaction:
        started = await service.start(
            RunCreate(
                source_id=first.id,
                workbook_id=scope.workbook_id,
                sheet=scope.targets[0].sheet,
                cell=scope.targets[0].cell,
                additional_targets=[
                    CellAddress(sheet=t.sheet, cell=t.cell) for t in scope.targets[1:]
                ],
            ),
            notice_evidence=source,
            notice_run=run,
            check_web_freshness=False,
        )
        changes = []
        details = [f"업무 기준일 {run.business_date}"]
        for mapping, target in zip(scope.targets, started.targets, strict=True):
            c = chosen[result.selected[mapping.item]]
            price = c.prices[mapping.item]
            value: int | str = price.value
            if isinstance(target.expected_value, str):
                match = re.fullmatch(
                    r"(0|[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(\s*원)?", target.expected_value
                )
                if not match:
                    raise BadRequestError(
                        "대상 셀의 단가 표기를 확인하세요.", code="TARGET_TYPE_MISMATCH"
                    )
                amount = f"{price.value:,}" if "," in match[1] else str(price.value)
                value = amount + (match[2] or "")
            elif type(target.expected_value) not in (int, float):
                raise BadRequestError(
                    "단가 대상 셀의 형식을 확인하세요.", code="TARGET_TYPE_MISMATCH"
                )
            details.append(
                f"{c.origin} · {c.vendor} · {mapping.item} · {c.revision} ({c.start} ~ {c.end or '종료일 없음'}) · {mapping.sheet}!{mapping.cell} {target.expected_value} → {value}"
            )
            if target.expected_value != value:
                changes.append(
                    CellChange(
                        op="set_cell_value",
                        target_ref=target.target_ref,
                        value=value,
                        evidence_refs=[evidence[mapping.item].evidence_ref],
                    )
                )
        if not changes:
            await draft_transaction.rollback()
            return "SKIPPED_NO_CHANGE", "\n".join(details)
        draft = await service.propose(started.id, Proposal(schema_version=1, changes=changes))
        run.document_run_id = draft.id
        run.source_file_id = first.id
        return (
            "DOCUMENT_REVIEW_REQUIRED"
            if draft.status == "REVIEW_REQUIRED"
            else "DOCUMENT_DRAFT_READY"
        ), "\n".join(details)


async def prepare(
    service: "DocumentService",
    rule: MonitorRule,
    run: MonitorRun,
    choices: dict[str, UUID],
    *,
    acknowledged: str | None = None,
) -> tuple[str, str]:
    scope, result = await _assessment(service.db, rule, run, choices)
    reason = result.reason
    if choices and acknowledged != result.version():
        reason = "CANDIDATES_CHANGED"
    if not reason:
        try:
            status, summary = await _draft(service, run, scope, result)
            _record(run, result, choices, "")
            return status, summary
        except AppException as exc:
            reason = exc.code
    _record(run, result, choices, reason)
    if reason == "NOTICE_SUPERSEDED":
        return reason, f"{run.business_date} · 더 최근 회차에서 해당 셀을 확정했습니다."
    return HELD, f"{run.business_date} · 공지 확인 필요 ({reason})"


async def _hold(
    service: "DocumentService",
    rule: MonitorRule,
    run: MonitorRun,
    doc: DocumentRun,
    result: Assessment,
) -> None:
    await documents.transition(
        service.db,
        doc,
        "REJECTED",
        evidence_ir={
            **doc.evidence_ir,
            "diagnostics": [*doc.evidence_ir["diagnostics"], "STALE_NOTICE"],
        },
    )
    _record(run, result, {}, result.reason or "CANDIDATES_CHANGED")
    run.status = "NOTICE_SUPERSEDED" if result.reason == "NOTICE_SUPERSEDED" else HELD
    run.summary = (
        f"{run.business_date} · 더 최근 회차에서 해당 셀을 확정했습니다."
        if run.status == "NOTICE_SUPERSEDED"
        else f"{run.business_date} · 공지 또는 장부가 변경되어 재확인이 필요합니다."
    )
    service.db.add(
        Message(
            conversation_id=rule.conversation_id,
            role="assistant",
            content=f"{rule.name}\n\n{run.summary}",
            model_name="local-schedule",
        )
    )
    if not rule.active_id and run.id == await service.db.scalar(
        select(MonitorRun.id)
        .where(MonitorRun.rule_id == rule.id)
        .order_by(MonitorRun.created_at.desc(), MonitorRun.id.desc())
        .limit(1)
    ):
        rule.last_status = run.status


async def validate_approval(service: "DocumentService", doc: DocumentRun) -> None:
    db = service.db
    run = await db.get(MonitorRun, doc.notice_run_id)
    if run is None or run.document_run_id != doc.id:
        raise AlreadyExistsError("예약 회차와 검토 사본의 연결을 확인하세요.")
    rule = await db.get(MonitorRule, run.rule_id)
    if not rule or rule.conversation_id != service.room:
        raise NotFoundError("예약을 찾을 수 없습니다.")
    saved = run.notice_review or {}
    choices = {k: UUID(v) for k, v in saved.get("choices", {}).items()}
    _, result = await _assessment(db, rule, run, choices)
    if not result.reason and result.version() == saved.get("version"):
        try:
            await service._base(doc)
            _record(run, result, choices, "")
            return
        except AppException:
            pass
    _, current = await _assessment(db, rule, run, {})
    await _hold(service, rule, run, doc, current)
    raise NoticeChanged(details={"run_id": str(run.id), "rule_id": str(rule.id)})


async def recheck(
    service: "DocumentService", rule_id: UUID, run_id: UUID, request: NoticeRecheck
) -> MonitorRun:
    db = service.db
    locked = await db.scalar(
        update(MonitorRule)
        .where(MonitorRule.id == rule_id, MonitorRule.conversation_id == service.room)
        .values(last_status=MonitorRule.last_status)
        .returning(MonitorRule.id)
    )
    rule = await db.get(MonitorRule, locked) if locked else None
    run = await db.get(MonitorRun, run_id)
    if not rule or not run or run.rule_id != rule_id:
        raise NotFoundError("이 방의 예약 회차를 찾을 수 없습니다.")
    if not rule.enabled:
        return run
    if (
        run.status != HELD
        or not run.notice_review
        or run.notice_review["version"] != request.version
    ):
        raise AlreadyExistsError("현재 회차의 근거를 다시 열어 주세요.")
    run.document_run_id = None
    run.source_file_id = None
    run.status, run.summary = await prepare(
        service, rule, run, request.choices, acknowledged=request.version
    )
    if not rule.active_id and run.id == await db.scalar(
        select(MonitorRun.id)
        .where(MonitorRun.rule_id == rule.id)
        .order_by(MonitorRun.created_at.desc(), MonitorRun.id.desc())
        .limit(1)
    ):
        rule.last_status = run.status
    db.add(
        Message(
            conversation_id=rule.conversation_id,
            role="assistant",
            content=f"{rule.name}\n\n{run.summary}",
            model_name="local-schedule",
        )
    )
    await db.flush()
    return run
