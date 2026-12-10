"""Local document workflow with immutable input versions and explicit publication."""

import asyncio
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, TypedDict
from uuid import UUID, uuid4

from pydantic import ValidationError as SchemaError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError, ValidationError
from app.db.models.chat_file import ChatFile
from app.db.models.document import DocumentImage, DocumentRun
from app.db.models.monitor import MonitorRun
from app.repositories import document as repo
from app.schemas.documents import (
    BoundRow,
    CellChange,
    CheckpointPreview,
    ColumnRuleInput,
    ColumnRuleRead,
    ColumnRuleRemovalImpact,
    ColumnRuleRemovalInput,
    ColumnRuleRemovalRead,
    EntityBinding,
    Evidence,
    Grounding,
    GroundingIssue,
    ModelProposal,
    Proposal,
    ProtectedCellLocation,
    RedactionResult,
    ReviewedChange,
    RunApprove,
    RunCreate,
    RunExecute,
    RunRead,
    RunRestore,
    RunSignal,
    RunTextReviewRequest,
    SourceIR,
    Target,
    TextReviewSelections,
)
from app.services.conversation import ConversationService
from app.services.documents import columns, workflow
from app.services.documents.cleanup import after_column_changed
from app.services.documents.entities import identifier_key, label_key
from app.services.documents.ooxml import (
    DEFAULT_WORKBOOK,
    WorkbookAdapter,
    checkpoint_changes,
    coordinate,
    digest,
)
from app.services.documents.sources import source_ir
from app.services.file_storage import get_file_storage
from app.services.file_upload import FileUploadService
from app.services.kordoc import hwp_table_source
from app.services.protected_runtime.connection import LocalModelConfig
from app.services.protected_runtime.engines import TargetField
from app.services.protected_runtime.privacy import EmptyProtectionTermError
from app.services.protected_runtime.privacy import token_shaped as token_shaped
from pipeline.privacy.normalization import is_ignorable_gap
from pipeline.proposal import ProposalError
from pipeline.proposal import grounding as _grounding
from pipeline.proposal import supported as supported
from pipeline.proposal import validate as validate_proposal
from pipeline.publication import RunState
from pipeline.workflow import DocumentStages
from pipeline.workflow import execute as execute_workflow

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Reviewed fields are app-owned and do not change the original proposal's identity.
_supported = supported
_APP_FIELDS = {"origin", "row_key", "grounding", "grounding_issues"}
_MAX_EMPTY_TERM_LOCATIONS = 32


class _ExecutionContext(TypedDict):
    scope: str
    column_binding: str
    engine: str
    local_model: LocalModelConfig
    terms: dict[str, str]
    aliases: dict[str, str]
    targets: dict[str, str | TargetField]
    evidence: dict[str, str]
    instruction: str
    proposal_schema: dict[str, Any]


@dataclass(frozen=True)
class _SelectedExecution:
    context: _ExecutionContext
    dictionary: tuple[dict[str, str], dict[str, str]]
    empty_term_locations: list[dict[str, str | int]]
    skipped_protected_cells: list[ProtectedCellLocation]


_DocumentStages = DocumentStages[_SelectedExecution, RunState, dict[str, Any], Proposal, RunRead]
_WorkflowRunner = Callable[[_DocumentStages], Awaitable[RunRead]]


@contextmanager
def _explain_empty_terms(
    locations: list[dict[str, str | int]], *, execution_failed: bool = False
) -> Generator[None, None, None]:
    try:
        yield
    except EmptyProtectionTermError as exc:
        if locations:
            next_step = (
                "새 작업으로 다시 준비하세요." if execution_failed else "새 미리보기를 만드세요."
            )
            exc.details = {
                "reason": "EMPTY_PROTECTION_TERM",
                "locations": locations[:_MAX_EMPTY_TERM_LOCATIONS],
                "location_count": len(locations),
                "guidance": (
                    "오류 위치에 따라 셀, 방 사전 또는 가림 표현을 수정하거나 근거 자료를 교체하세요. "
                    + next_step
                ),
            }
        raise


def _bind_rows(
    data: bytes,
    targets: list[Target],
    binding: EntityBinding,
    workbook: WorkbookAdapter = DEFAULT_WORKBOOK,
) -> None:
    """Give each target the identifier the user approved for its row's label, if still current.

    Without one, `row_key_issue` records why: no approval for the row, or a stale approval whose
    label no longer matches the workbook row.
    """
    approved: dict[tuple[str, int], BoundRow] = {}
    for approval in binding.rows:
        row = (approval.sheet, coordinate(approval.cell)[0])
        if row in approved:
            raise ValidationError(
                message="Approve one identifier per workbook row.", code="INVALID_BINDING"
            )
        approved[row] = approval
    matched: dict[str, BoundRow] = {}
    for target in targets:
        if (row := (target.sheet, coordinate(target.cell)[0])) in approved:
            matched[target.target_ref] = approved[row]
    labels = workbook.cell_labels(data, list({(b.sheet, b.cell) for b in matched.values()}))
    for target in targets:
        bound = matched.get(target.target_ref)
        if bound is None or identifier_key(bound.entity_id) is None:
            target.row_key_issue = "ROW_KEY_NOT_APPROVED"
            continue
        label = label_key(labels[(bound.sheet, bound.cell)])
        if label is not None and label == label_key(bound.label):
            target.row_key = bound.entity_id.strip()
        else:
            target.row_key_issue = "ROW_KEY_STALE_BINDING"


class DocumentService:
    def __init__(
        self,
        db: AsyncSession,
        room: UUID,
        user: UUID,
        *,
        workbook: WorkbookAdapter = DEFAULT_WORKBOOK,
    ) -> None:
        self.db = db
        self.room = room
        self.user = user
        self.workbook = workbook
        self.files = FileUploadService(db)
        self.storage = get_file_storage()

    async def authorize(self) -> None:
        conversation = await ConversationService(self.db).get_conversation(
            self.room, user_id=self.user
        )
        if conversation.user_id != self.user:
            raise NotFoundError(message="Owned conversation not found.")

    async def load(self, file_id: UUID) -> tuple[ChatFile, bytes]:
        file = await self.files.get_user_file(file_id, self.user)
        try:
            return file, await self.storage.load(file.storage_path)
        except FileNotFoundError as exc:
            raise NotFoundError(message="The local document file is missing.") from exc

    async def load_attached(self, file_id: UUID) -> tuple[ChatFile, bytes]:
        from app.db.models.conversation import Message

        file = await self.files.get_user_file(file_id, self.user)
        if file.message_id:
            message = await self.db.get(Message, file.message_id)
            if message is None or message.conversation_id != self.room:
                raise NotFoundError(message="The file is attached to another room.")
        if await repo.has_other_room_file(self.db, self.room, file_id):
            raise NotFoundError(message="The file belongs to another room.")
        return await self.load(file_id)

    async def start(
        self,
        request: RunCreate,
        *,
        check_web_freshness: bool = True,
        notice_evidence: SourceIR | None = None,
        notice_run: MonitorRun | None = None,
    ) -> RunRead:
        book = await self.files.get_user_file(request.workbook_id, self.user)
        if book.file_type != "xlsx":
            raise BadRequestError(message="The base must be an XLSX workbook.")
        if request.edit_id is not None:
            await self.load_attached(book.id)
            source, source_bytes = await self.load_attached(request.source_id)
        else:
            source, source_bytes = await self.load(request.source_id)
        structured = await hwp_table_source(source_bytes) if source.file_type == "hwp" else None
        binding = request.entity_binding
        if notice_evidence and (
            notice_evidence.source_id != source.id
            or notice_evidence.fingerprint != digest(source_bytes)
        ):
            raise repo.conflict()
        ir = notice_evidence or await asyncio.to_thread(
            source_ir,
            source.id,
            source.file_type,
            source_bytes,
            source.parsed_content,
            structured,
            id_column=binding.source_id_column if binding else None,
        )
        if source.file_type == "text" and (
            url := await repo.snapshot_url(self.db, self.room, source.id)
        ):
            ir.source_kind = "web"
            ir.source_url = url
            if check_web_freshness:
                for unit in ir.units:
                    if isinstance(unit, Evidence):
                        unit.web_snapshot_id = source.id
        current = await repo.open_head(self.db, self.room, book.id)
        _, original = await self.load(current)
        data = original
        if request.edit_id is not None:
            if await repo.edit_revision(self.db, self.room, book.id) != request.edit_id:
                raise repo.conflict()
            edit = await repo.get(self.db, self.room, request.edit_id)
            if (
                edit.status != "DRAFT_READY"
                or edit.base_version_id != current
                or not edit.draft_file_id
            ):
                raise repo.conflict()
            _, data = await self.load(edit.draft_file_id)
            if digest(data) != edit.draft_sha256:
                raise repo.conflict()
        cells = await asyncio.to_thread(
            self.workbook.inspect_targets,
            data,
            [(address.sheet, address.cell) for address in [request, *request.additional_targets]],
        )
        if binding:
            await asyncio.to_thread(_bind_rows, data, cells, binding, self.workbook)
        display_known = all(cell.formatted_value is not None for cell in cells)
        book_ir = SourceIR(
            source_id=book.id,
            source_version_id=current,
            source_kind="xlsx",
            fingerprint=digest(original),
            extraction_status="complete" if display_known else "partial",
            units=cells,
            diagnostics=([] if display_known else ["DISPLAY_FORMAT_UNAVAILABLE"])
            + ([] if binding else ["ROW_KEY_UNBOUND"]),
        )
        run = await repo.create(
            self.db,
            conversation_id=self.room,
            workbook_id=book.id,
            notice_run_id=notice_run.id if notice_run else None,
            notice_business_date=notice_run.business_date if notice_run else None,
            notice_created_at=notice_run.created_at if notice_run else None,
            source_id=source.id,
            base_version_id=current,
            base_sha256=book_ir.fingerprint,
            edit_revision_id=request.edit_id,
            workbook_ir=book_ir.model_dump(mode="json"),
            evidence_ir=ir.model_dump(mode="json"),
            status="READY",
            workbook_filename=book.filename,
            source_filename=source.filename,
        )
        return self.read(run, current)

    @staticmethod
    def read(run: DocumentRun, current: UUID) -> RunRead:
        frames: list[dict[str, Any]] = []
        if settings.A2UI_ENABLED and run.changes:
            for change in run.changes:
                surface = f"run-{run.id}"
                if len(run.changes) > 1:
                    surface += f"-{change['target_ref']}"
                frames.extend(
                    [
                        {
                            "version": "1.0",
                            "createSurface": {
                                "surfaceId": surface,
                                "catalogId": "https://agent-kit.local/catalogs/document-review/v1/catalog.json",
                            },
                        },
                        {
                            "version": "1.0",
                            "updateComponents": {
                                "surfaceId": surface,
                                "components": [
                                    {
                                        "component": "VerifiedCellChange",
                                        "id": "root",
                                        "targetRef": change["target_ref"],
                                    }
                                ],
                            },
                        },
                    ]
                )
        diagnostics = run.evidence_ir["diagnostics"] + run.workbook_ir["diagnostics"]
        for change in run.changes or []:
            # Runs saved before `ROW_KEY_UNBOUND` was recorded at creation still get the notice.
            unbound = ["ROW_KEY_UNBOUND"] if change.get("grounding") == "unbound" else []
            for issue in [*unbound, *(change.get("grounding_issues") or [])]:
                if issue not in diagnostics:
                    diagnostics = [*diagnostics, issue]
        return RunRead(
            notice_run_id=run.notice_run_id,
            a2ui=frames,
            id=run.id,
            status=run.status,
            base_version_id=run.base_version_id,
            base_sha256=run.base_sha256,
            edit_revision_id=run.edit_revision_id,
            workbook_id=run.workbook_id,
            source_id=run.source_id,
            workbook_filename=run.workbook_filename,
            source_filename=run.source_filename,
            targets=run.workbook_ir["units"],
            evidence=run.evidence_ir["units"],
            changes=run.changes,
            excluded_changes=run.excluded_changes or [],
            diagnostics=diagnostics,
            draft_file_id=run.draft_file_id,
            proposal_file_id=run.proposal_file_id,
            is_current=run.status == "APPROVED" and current == run.draft_file_id,
            created_at=run.created_at,
        )

    async def history(self, limit: int, skip: int, current_only: bool = False) -> list[RunRead]:
        return [
            self.read(run, head)
            for run, head in await repo.list_runs(self.db, self.room, limit, skip, current_only)
        ]

    async def get(self, run_id: UUID) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        return self.read(run, await repo.head(self.db, self.room, run.workbook_id))

    async def draft_file(self, run_id: UUID) -> tuple[str, bytes]:
        run = await repo.get(self.db, self.room, run_id)
        if run.status not in {"DRAFT_READY", "APPROVED"} or not run.draft_file_id:
            raise NotFoundError(message="Workbook draft not found.")
        _, data = await self.load(run.proposal_file_id or run.draft_file_id)
        expected_sha = run.proposal_sha256 if run.proposal_file_id else run.draft_sha256
        if digest(data) != expected_sha:
            raise repo.conflict()
        return f"draft-{str(run.id)[:8]}-{run.workbook_filename}", data

    async def approved_file(self, run_id: UUID) -> tuple[str, bytes]:
        run = await repo.get(self.db, self.room, run_id)
        if run.status != "APPROVED" or not run.draft_file_id or not run.draft_sha256:
            raise NotFoundError("승인된 문서 버전을 찾을 수 없습니다.")
        file, content = await self.load(run.draft_file_id)
        if digest(content) != run.draft_sha256:
            raise repo.conflict()
        return file.filename, content

    async def sources(self, run_id: UUID) -> list[SourceIR]:
        run = await repo.get(self.db, self.room, run_id)
        return [SourceIR.model_validate(ir) for ir in (run.evidence_ir, run.workbook_ir)]

    async def _column_settings(
        self, run_id: UUID
    ) -> tuple[DocumentRun, bytes, list[columns.Selection]]:
        run = await repo.get(self.db, self.room, run_id)
        if run.status != "READY":
            raise repo.conflict()
        data = await self._base(run)
        items = await columns.selections(self.db, run, data, workbook=self.workbook)
        return run, data, items

    def _preview_scope(self, workbook_id: UUID, run_id: UUID) -> str:
        return f"{self.user}:{self.room}:{workbook_id}:{run_id}"

    async def column_rules(
        self, run_id: UUID, target_ref: str | None = None, choice: ColumnRuleInput | None = None
    ) -> list[ColumnRuleRead]:
        run, data, items = await self._column_settings(run_id)
        if target_ref is not None and choice is not None:
            item = columns.select_target(items, target_ref)
            await columns.store(self.db, run, item, choice)
            affected = await repo.runs_selecting_column(
                self.db, self.room, run.workbook_id, item.target.sheet, item.column
            )
            after_column_changed(
                self.db,
                [self._preview_scope(run.workbook_id, affected_id) for affected_id, _ in affected],
            )
            items = await columns.selections(self.db, run, data, workbook=self.workbook)
        return [i.read() for i in items]

    async def remove_column_rule(
        self,
        run_id: UUID,
        target_ref: str,
        choice: ColumnRuleRemovalInput,
    ) -> ColumnRuleRemovalRead:
        if (
            choice.confirm is None
            or choice.expected_revision is None
            or (choice.confirm and choice.impact_token is None)
        ):
            raise ValidationError(
                message="보호 열 해제 범위와 최신 규칙을 확인하세요.",
                code="COLUMN_RULE_CONFIRMATION_REQUIRED",
            )
        if not choice.confirm:
            await self.db.execute(text("BEGIN"))
        run, data, items = await self._column_settings(run_id)
        item = columns.select_target(items, target_ref)
        rule = item.active_rule
        if rule is None or rule.revision != choice.expected_revision:
            raise columns.changed_rule()
        if choice.confirm:
            # Keep the checked impact and the write in the same SQLite writer transaction.
            await self.db.execute(text("BEGIN IMMEDIATE"))
        affected = await repo.runs_selecting_column(
            self.db, self.room, run.workbook_id, item.target.sheet, item.column
        )
        ready_ids = [affected_id for affected_id, status in affected if status == "READY"]
        impact = ColumnRuleRemovalImpact(
            conversation_id=run.conversation_id,
            workbook_id=run.workbook_id,
            sheet=item.target.sheet,
            column=item.column,
            target_refs=[
                i.target.target_ref
                for i in items
                if (i.target.sheet, i.column) == (item.target.sheet, item.column)
            ],
            ready_run_count=len(ready_ids),
        )
        binding = columns.bind_removal(
            self._preview_scope(run.workbook_id, run.id),
            target_ref,
            rule.revision,
            impact,
            ready_ids,
        )
        token = None
        if choice.confirm:
            assert choice.impact_token is not None
            columns.check_impact_token(choice.impact_token, binding)
            await columns.remove(self.db, run, item, choice.expected_revision)
            after_column_changed(
                self.db,
                [self._preview_scope(run.workbook_id, affected_id) for affected_id, _ in affected],
            )
            items = await columns.selections(self.db, run, data, workbook=self.workbook)
        else:
            token = columns.issue_impact_token(binding)
        return ColumnRuleRemovalRead(
            rules=[i.read() for i in items],
            impact=impact,
            impact_token=token,
        )

    async def _base(self, run: DocumentRun) -> bytes:
        if await repo.head(self.db, self.room, run.workbook_id) != run.base_version_id:
            raise repo.conflict()
        _, data = await self.load(run.base_version_id)
        _, evidence = await self.load(run.source_id)
        if digest(data) != run.base_sha256 or digest(evidence) != run.evidence_ir["fingerprint"]:
            raise repo.conflict()
        if run.edit_revision_id is None:
            return data
        if await repo.edit_revision(self.db, self.room, run.workbook_id) != run.edit_revision_id:
            raise repo.conflict()
        if run.edit_revision_id == run.id:
            return data
        edit = await repo.get(self.db, self.room, run.edit_revision_id)
        if edit.status != "DRAFT_READY" or not edit.draft_file_id:
            raise repo.conflict()
        _, draft = await self.load(edit.draft_file_id)
        if digest(draft) != edit.draft_sha256:
            raise repo.conflict()
        return draft

    async def _copy(
        self,
        name: str,
        data: bytes,
        *,
        mime: str = XLSX,
        file_type: str = "xlsx",
        parsed: str | None = None,
    ) -> ChatFile:
        return await self.files.save_file(
            user_id=self.user,
            filename=name,
            mime_type=mime,
            data=data,
            file_type=file_type,
            parsed_content=parsed,
        )

    async def redact_image(self, image_id: UUID) -> RedactionResult:
        from app.services.documents.images import process_image
        from app.services.protected_runtime import room_dictionary

        image, data = await self.load(image_id)
        if image.file_type != "image":
            raise BadRequestError(message="PNG, JPEG 또는 WebP 이미지를 선택하세요.")
        terms, aliases = await room_dictionary(self.db, self.room)
        result = await process_image(data, terms, aliases, verify_output=True)
        evidence_text = result.prompt_text or result.text
        text = await self._copy(
            "OCR-근거.txt",
            evidence_text.encode(),
            mime="text/plain",
            file_type="text",
            parsed=evidence_text,
        )
        redacted = await self._copy("OCR-가림.png", result.png, mime="image/png", file_type="image")
        self.db.add(
            DocumentImage(
                conversation_id=self.room,
                original_id=image_id,
                text_id=text.id,
                redacted_id=redacted.id,
            )
        )
        await self.db.flush()
        return RedactionResult(
            source_file_id=text.id,
            redacted_file_id=redacted.id,
            total_lines=result.total,
            redacted_lines=result.hidden,
            width=result.width,
            height=result.height,
        )

    async def _draft(
        self, run: DocumentRun, data: bytes, changes: list[CellChange]
    ) -> tuple[UUID, str]:
        targets = {t["target_ref"]: Target.model_validate(t) for t in run.workbook_ir["units"]}
        output = await asyncio.to_thread(
            self.workbook.patch_many, data, [(targets[c.target_ref], c.value) for c in changes]
        )
        draft = await self._copy(run.workbook_filename, output)
        return draft.id, digest(output)

    async def propose(
        self,
        run_id: UUID,
        proposal: Proposal,
        allowed: set[str] | None = None,
        prior_changes: dict[str, ReviewedChange] | None = None,
    ) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        if allowed is not None:
            workflow.advance(run.status, "result")
        elif run.status != "READY":
            raise repo.conflict()
        base = await self._base(run)
        targets = {t["target_ref"]: Target.model_validate(t) for t in run.workbook_ir["units"]}
        evidence = {e["evidence_ref"]: Evidence.model_validate(e) for e in run.evidence_ir["units"]}
        try:
            validate_proposal(proposal, targets, evidence, allowed)
        except ProposalError as exc:
            raise ValidationError(message=str(exc), code=exc.code) from exc
        groundings: dict[str, tuple[Grounding, list[GroundingIssue]]] = {}
        for change in proposal.changes:
            groundings[change.target_ref] = _grounding(
                change, targets[change.target_ref], [evidence[r] for r in change.evidence_refs]
            )
        fields: dict[str, Any] = {}
        if any(grounding == "unsupported" for grounding, _ in groundings.values()):
            state = workflow.advance(run.status, "review")
        else:
            workflow.advance(run.status, "verified")
            file, sha = await self._draft(run, base, proposal.changes)
            fields = {"draft_file_id": file, "draft_sha256": sha}
            state = workflow.advance(run.status, "done")
        reviewed = []
        for change in proposal.changes:
            prior = (prior_changes or {}).get(change.target_ref)
            data = change.model_dump(mode="json")
            origin = "notice" if run.notice_run_id else ("model" if allowed is not None else "user")
            if prior and prior.model_dump(exclude=_APP_FIELDS, mode="json") == data:
                origin = prior.origin
            grounding, issues = groundings[change.target_ref]
            row_key = targets[change.target_ref].row_key if grounding == "verified" else None
            reviewed.append(
                {
                    **data,
                    "origin": origin,
                    "row_key": row_key,
                    "grounding": grounding,
                    "grounding_issues": issues,
                }
            )
        if run.edit_revision_id and run.edit_revision_id != run.id:
            prior = await repo.get(self.db, self.room, run.edit_revision_id)
            replaced = {
                (targets[change.target_ref].sheet, targets[change.target_ref].cell)
                for change in proposal.changes
            }
            prior_targets = {unit["target_ref"]: unit for unit in prior.workbook_ir["units"]}
            inherited = []
            for change in prior.changes:
                target = prior_targets[change["target_ref"]]
                if (target["sheet"], target["cell"]) not in replaced:
                    inherited.append(target)
                    reviewed.append(change)
            fields["workbook_ir"] = {
                **run.workbook_ir,
                "units": [*run.workbook_ir["units"], *inherited],
            }
            if len(reviewed) > 32:
                raise ValidationError(message="A review can include up to 32 cells.")
            if any(item.get("evidence_refs") for item in prior.changes):
                prior_evidence = {unit["evidence_ref"]: unit for unit in prior.evidence_ir["units"]}
                needed = {ref for item in reviewed for ref in item["evidence_refs"]} - set(evidence)
                fields["evidence_ir"] = {
                    **run.evidence_ir,
                    "units": [
                        *run.evidence_ir["units"],
                        *(prior_evidence[ref] for ref in sorted(needed)),
                    ],
                }
        await repo.transition(self.db, run, state, changes=reviewed, **fields)
        return self.read(run, run.base_version_id)

    async def correct(self, run_id: UUID, proposal: Proposal) -> RunRead:
        old = await repo.get(self.db, self.room, run_id)
        if old.notice_run_id:
            raise BadRequestError("원래 예약 회차에서 근거를 다시 확인하세요.")
        if old.status not in {"DRAFT_READY", "REVIEW_REQUIRED"}:
            raise repo.conflict()
        await self._base(old)
        targets = {u["target_ref"]: uuid4().hex for u in old.workbook_ir["units"]}
        evidence = {u["evidence_ref"]: uuid4().hex for u in old.evidence_ir["units"]}

        def replace_refs(change: dict[str, Any]) -> dict[str, Any]:
            try:
                return {
                    **change,
                    "target_ref": targets[change["target_ref"]],
                    "evidence_refs": [evidence[ref] for ref in change["evidence_refs"]],
                }
            except KeyError as exc:
                raise ValidationError(message="정정할 작업의 셀과 근거만 선택하세요.") from exc

        # A correction creates a new draft with its own references.
        corrected = Proposal(
            schema_version=1,
            changes=[
                CellChange.model_validate(replace_refs(c.model_dump())) for c in proposal.changes
            ],
        )
        previous = {
            targets[c["target_ref"]]: ReviewedChange.model_validate(replace_refs(c))
            for c in old.changes
        }
        new = await repo.create(
            self.db,
            conversation_id=self.room,
            workbook_id=old.workbook_id,
            source_id=old.source_id,
            base_version_id=old.base_version_id,
            base_sha256=old.base_sha256,
            status="READY",
            edit_revision_id=old.edit_revision_id if old.edit_revision_id != old.id else None,
            evidence_ir={
                **old.evidence_ir,
                "units": [
                    {**u, "evidence_ref": evidence[u["evidence_ref"]]}
                    for u in old.evidence_ir["units"]
                ],
            },
            workbook_ir={
                **old.workbook_ir,
                "units": [
                    {**u, "target_ref": targets[u["target_ref"]]} for u in old.workbook_ir["units"]
                ],
            },
            workbook_filename=old.workbook_filename,
            source_filename=old.source_filename,
        )
        return await self.propose(new.id, corrected, prior_changes=previous)

    async def _execution_context(
        self, run_id: UUID, request: RunExecute | RunTextReviewRequest
    ) -> _SelectedExecution:
        from app.services.protected_runtime import (
            DEFAULT_TARGET_TEXT,
            DOCUMENT_INSTRUCTION,
            read_local_model,
            room_dictionary,
        )
        from app.services.protected_runtime.privacy import HEADERS, canonical_key

        run = await repo.get(self.db, self.room, run_id)
        if run.status != "READY":
            raise repo.conflict()
        data = await self._base(run)
        requested = set(request.evidence_refs)
        evidence = {
            e["evidence_ref"]: e["text"]
            for e in run.evidence_ir["units"]
            if e["evidence_ref"] in requested
        }
        if set(evidence) != requested:
            raise ValidationError(message="Invalid evidence selection.", code="INVALID_EVIDENCE")
        dictionary = await room_dictionary(self.db, self.room)
        terms, aliases = (part.copy() for part in dictionary)
        empty_locations: list[dict[str, str | int]] = []
        for index, term in enumerate(request.additional_terms):
            terms.setdefault(term, "TERM")
            if is_ignorable_gap(term):
                empty_locations.append({"field": "additional_terms", "index": index})
        alias_indices = {}
        for index, entry in enumerate(request.additional_aliases):
            aliases[entry.alias] = entry.canonical
            terms[entry.alias] = entry.kind
            alias_indices[entry.alias] = index
        room_parts = set()
        for alias, canonical in aliases.items():
            for part, term in (("alias", alias), ("canonical", canonical)):
                if not is_ignorable_gap(term):
                    continue
                if alias in alias_indices:
                    empty_locations.append(
                        {"field": "additional_aliases", "index": alias_indices[alias], "part": part}
                    )
                if alias in dictionary[1] and (
                    part == "alias" or dictionary[1][alias] == canonical
                ):
                    room_parts.add(part)
        empty_locations.extend(
            {"field": "room_dictionary", "part": part} for part in sorted(room_parts)
        )
        for unit in run.evidence_ir["units"]:
            header = unit.get("column_header")
            if header and (kind := HEADERS.get(canonical_key(header, ""))):
                terms.setdefault(unit["text"], kind)
                if is_ignorable_gap(unit["text"]):
                    empty_locations.append(
                        {"field": "evidence", "evidence_ref": unit["evidence_ref"]}
                    )
        saved = await columns.selections(
            self.db, run, data, workbook=self.workbook, saved_only=True
        )
        protection = await asyncio.to_thread(columns.protect, saved, data, terms)
        skipped = {location.target_ref for location in protection.skipped}
        empty_targets = {
            location.target_ref: location.model_dump() for location in protection.empty_terms
        }
        target_text: dict[str, str | TargetField] = {
            t["target_ref"]: TargetField(label=t.get("field_hint") or DEFAULT_TARGET_TEXT)
            for t in run.workbook_ir["units"]
        }
        if run.edit_revision_id and run.edit_revision_id != run.id:
            for unit in run.workbook_ir["units"]:
                key = unit["target_ref"]
                value = unit["expected_value"]
                if value is None or key in skipped:
                    continue
                value_text = str(value)
                header = unit.get("column_header")
                if header and (kind := HEADERS.get(canonical_key(header, ""))):
                    terms.setdefault(value_text, kind)
                    if is_ignorable_gap(value_text):
                        empty_targets.setdefault(key, {"field": "target", "target_ref": key})
                current = target_text[key]
                label = current.label if isinstance(current, TargetField) else current
                target_text[key] = TargetField(label=label, current_value=value_text)
        context: _ExecutionContext = {
            "scope": self._preview_scope(run.workbook_id, run.id),
            "column_binding": protection.binding,
            "engine": request.engine,
            "local_model": await read_local_model(self.db, self.user),
            "terms": terms,
            "aliases": aliases,
            "targets": target_text,
            "evidence": evidence,
            "instruction": DOCUMENT_INSTRUCTION,
            "proposal_schema": ModelProposal.model_json_schema(),
        }
        empty_locations.extend(empty_targets.values())
        return _SelectedExecution(context, dictionary, empty_locations, protection.skipped)

    async def _check_prepared(
        self, run_id: UUID, selected: _SelectedExecution, *, status: Literal["READY", "EXECUTING"]
    ) -> None:
        from app.services.protected_runtime import (
            PreviewExpiredError,
            read_local_model,
            room_dictionary,
        )

        sessions = async_sessionmaker(self.db.bind, expire_on_commit=False)
        async with sessions() as checking:
            async with checking.begin():
                # SQLite does not open a transaction for its first SELECT in legacy mode.
                await checking.execute(text("BEGIN"))
                active = await repo.get(checking, self.room, run_id)
                if (
                    active.status != status
                    or await repo.head(checking, self.room, active.workbook_id)
                    != active.base_version_id
                ):
                    raise repo.conflict()
                if (
                    active.edit_revision_id
                    and await repo.edit_revision(checking, self.room, active.workbook_id)
                    != active.edit_revision_id
                ):
                    raise PreviewExpiredError()
                if await room_dictionary(checking, self.room) != selected.dictionary:
                    raise PreviewExpiredError()
                if (
                    selected.context["engine"] in {"local", "claude-local"}
                    and await read_local_model(checking, self.user)
                    != selected.context["local_model"]
                ):
                    raise PreviewExpiredError()
            # A rule change that committed during the previous reads is outside their snapshot.
            if (
                await columns.current_binding(checking, active)
                != selected.context["column_binding"]
            ):
                raise PreviewExpiredError()

    async def preview(self, run_id: UUID, request: RunExecute) -> dict[str, Any]:
        return await self._preview(run_id, request, mode="final")

    async def preview_text_review(
        self, run_id: UUID, request: RunTextReviewRequest
    ) -> dict[str, Any]:
        return await self._preview(run_id, request, mode="review", selections=request.text_review)

    async def _preview(
        self,
        run_id: UUID,
        request: RunExecute | RunTextReviewRequest,
        *,
        mode: Literal["final", "review"],
        selections: TextReviewSelections | None = None,
    ) -> dict[str, Any]:
        from app.services.protected_runtime import preview_protected_document

        selected = await self._execution_context(run_id, request)

        async def before_remember() -> None:
            await self._check_prepared(run_id, selected, status="READY")

        with _explain_empty_terms(selected.empty_term_locations):
            preview = await preview_protected_document(
                **selected.context,
                before_remember=before_remember,
                preview_mode=mode,
                text_review=selections,
            )
        if "preview_id" in preview:
            preview["skipped_protected_cells"] = selected.skipped_protected_cells
        return preview

    async def execute(
        self,
        run_id: UUID,
        request: RunExecute,
        *,
        orchestrate: _WorkflowRunner = execute_workflow,
    ) -> RunRead:
        from app.services.protected_runtime import (
            PreviewExpiredError,
            ProtectionError,
            ReviewConfirmation,
            run_protected_document,
        )

        sessions = async_sessionmaker(self.db.bind, expire_on_commit=False)
        confirmed = request.review_confirmation
        review_confirmation = (
            ReviewConfirmation(confirmed.body_sha256, confirmed.destination) if confirmed else None
        )

        async def prepare() -> _SelectedExecution:
            selected = await self._execution_context(run_id, request)
            if request.engine in {"managed", "claude-managed", "company"} and not (
                request.allow_external and request.preview_id
            ):
                raise ProtectionError(message="전송할 내용을 미리 확인하고 외부 실행을 허용하세요.")
            return selected

        async def claim() -> RunState:
            # Commit the claim before any network I/O. Duplicate requests must never send again.
            async with sessions.begin() as claiming:
                run = await repo.get(claiming, self.room, run_id)
                state = workflow.advance(run.status, "claim")
                await repo.transition(claiming, run, state)
            return state

        async def dispatch(selected: _SelectedExecution, state: RunState) -> dict[str, Any]:
            workflow.advance(state, "start")

            async def before_send() -> None:
                await self._check_prepared(run_id, selected, status="EXECUTING")

            with _explain_empty_terms(selected.empty_term_locations, execution_failed=True):
                return await run_protected_document(
                    **selected.context,
                    allow_external=request.allow_external,
                    preview_id=request.preview_id,
                    before_send=before_send,
                    review_confirmation=review_confirmation,
                )

        def decode(raw: dict[str, Any]) -> Proposal:
            try:
                return Proposal.model_validate(raw)
            except SchemaError as exc:
                raise ValidationError(
                    message="The model did not return a valid Excel proposal.",
                    code="INVALID_PROPOSAL",
                ) from exc

        async def complete(proposal: Proposal) -> RunRead:
            # Publish in a new transaction only while the run still owns the claim.
            async with sessions.begin() as finishing:
                completed = DocumentService(finishing, self.room, self.user, workbook=self.workbook)
                return await completed.propose(run_id, proposal, allowed=set(request.evidence_refs))

        async def record_failure(exc: BaseException) -> None:
            signal: RunSignal = "expired" if isinstance(exc, PreviewExpiredError) else "error"
            async with sessions.begin() as recording:
                active = await repo.get(recording, self.room, run_id)
                if active.status == "EXECUTING":
                    await repo.transition(
                        recording, active, workflow.advance(active.status, signal)
                    )

        return await orchestrate(
            DocumentStages(prepare, claim, dispatch, decode, complete, record_failure)
        )

    async def approve(self, run_id: UUID, request: RunApprove) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        if run.notice_run_id:
            await repo.lock_notice_draft(self.db, self.room, run)
        if run.base_version_id != request.base_version_id:
            raise repo.conflict()
        proposed = {change["target_ref"]: change for change in run.changes}
        selected = (
            proposed.keys() if request.selected_targets is None else set(request.selected_targets)
        )
        if request.selected_targets is not None and (
            len(selected) != len(request.selected_targets) or not selected <= proposed.keys()
        ):
            raise repo.conflict()
        partial = selected != proposed.keys()
        if run.status == "APPROVED":
            if partial:
                raise repo.conflict()
            return await self.get(run_id)
        if partial and (run.notice_run_id or run.edit_revision_id):
            raise ValidationError(message="This document draft must be approved as a group.")
        changes = [change for ref, change in proposed.items() if ref in selected]
        if (
            run.notice_run_id
            and run.status == "REJECTED"
            and "STALE_NOTICE" in run.evidence_ir["diagnostics"]
        ):
            from app.services.monitoring.notice_review import NoticeChanged

            raise NoticeChanged(details={"run_id": str(run.notice_run_id)})
        state = workflow.advance(run.status, "approved")
        if run.notice_run_id:
            from app.services.monitoring.notice_review import validate_approval

            await validate_approval(self, run)
        evidence_refs = {ref for change in changes for ref in change["evidence_refs"]}
        snapshots = {
            UUID(unit["web_snapshot_id"])
            for unit in run.evidence_ir["units"]
            if unit["evidence_ref"] in evidence_refs and unit.get("web_snapshot_id")
        }
        for snapshot in snapshots:
            await repo.lock_current_snapshot(self.db, self.room, snapshot)
        base = await self._base(run)
        file_id, sha = run.draft_file_id, run.draft_sha256
        needs_confirmation = run.status == "REVIEW_REQUIRED" and (
            not partial or any(change.get("grounding") == "unsupported" for change in changes)
        )
        if needs_confirmation and not request.confirm_unverified:
            raise ValidationError(
                message="Explicitly confirm the value that requires review.",
                code="REVIEW_REQUIRED",
            )
        if partial:
            file_id, sha = await self._draft(
                run, base, [ReviewedChange.model_validate(change) for change in changes]
            )
        if not partial and run.status == "REVIEW_REQUIRED":
            inherited = set()
            if run.edit_revision_id and run.edit_revision_id != run.id:
                prior = await repo.get(self.db, self.room, run.edit_revision_id)
                inherited = {change["target_ref"] for change in prior.changes}
            file_id, sha = await self._draft(
                run,
                base,
                [
                    ReviewedChange.model_validate(c)
                    for c in run.changes
                    if c["target_ref"] not in inherited
                ],
            )
        assert file_id is not None
        _, output = await self.load(file_id)
        if digest(output) != sha:
            raise repo.conflict()
        await repo.publish(
            self.db,
            self.room,
            run.workbook_id,
            request.base_version_id,
            file_id,
            edit_id=run.edit_revision_id,
        )
        await repo.transition(
            self.db,
            run,
            state,
            draft_file_id=file_id,
            draft_sha256=sha,
            changes=changes,
            proposal_file_id=run.draft_file_id if partial else None,
            proposal_sha256=run.draft_sha256 if partial else None,
            excluded_changes=[change for ref, change in proposed.items() if ref not in selected]
            or None,
        )
        return self.read(run, file_id)

    async def reject(self, run_id: UUID) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        if run.status != "REJECTED":
            await repo.transition(self.db, run, workflow.advance(run.status, "rejected"))
        return await self.get(run_id)

    async def preview_restore(self, run_id: UUID) -> CheckpointPreview:
        old = await repo.get(self.db, self.room, run_id)
        if old.status != "APPROVED" or not old.draft_file_id:
            raise repo.conflict()
        current, edit = await repo.head_state(self.db, self.room, old.workbook_id)
        _, before = await self.load(current)
        _, after = await self.load(old.draft_file_id)
        if digest(after) != old.draft_sha256:
            raise repo.conflict()
        cells, truncated = await asyncio.to_thread(checkpoint_changes, before, after)
        return CheckpointPreview(
            base_version_id=current, edit_revision_id=edit, cells=cells, truncated=truncated
        )

    async def restore(self, run_id: UUID, request: RunRestore) -> RunRead:
        old = await repo.get(self.db, self.room, run_id)
        current = await repo.head(self.db, self.room, old.workbook_id)
        if old.status != "APPROVED" or not old.draft_file_id or current != request.base_version_id:
            raise repo.conflict()
        if current == old.draft_file_id:
            return self.read(old, current)
        _, snapshot = await self.load(old.draft_file_id)
        if digest(snapshot) != old.draft_sha256:
            raise repo.conflict()
        _, base = await self.load(current)
        copy = await self._copy(old.workbook_filename, snapshot)
        await repo.publish(
            self.db,
            self.room,
            old.workbook_id,
            current,
            copy.id,
            edit_id=request.expected_edit_revision_id,
            check_edit="expected_edit_revision_id" in request.model_fields_set,
        )
        restore_ir = dict(
            old.workbook_ir,
            source_version_id=str(current),
            fingerprint=digest(base),
            units=[],
            diagnostics=["RESTORED_APPROVED_VERSION"],
        )
        run = await repo.create(
            self.db,
            conversation_id=self.room,
            workbook_id=old.workbook_id,
            source_id=old.source_id,
            base_version_id=current,
            base_sha256=digest(base),
            status="APPROVED",
            evidence_ir=old.evidence_ir,
            workbook_ir=restore_ir,
            changes=[],
            draft_file_id=copy.id,
            draft_sha256=old.draft_sha256,
            workbook_filename=old.workbook_filename,
            source_filename=old.source_filename,
        )
        return self.read(run, copy.id)
