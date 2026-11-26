"""Local document workflow with immutable input versions and explicit publication."""

import asyncio
import re
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError as SchemaError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError, ValidationError
from app.db.models.chat_file import ChatFile
from app.db.models.document import DocumentImage, DocumentRun
from app.repositories import document as repo
from app.schemas.documents import (
    BoundRow,
    CellChange,
    ColumnRuleInput,
    ColumnRuleRead,
    EntityBinding,
    Evidence,
    Grounding,
    GroundingIssue,
    ModelProposal,
    Proposal,
    RedactionResult,
    ReviewedChange,
    RunApprove,
    RunCreate,
    RunExecute,
    RunRead,
    RunRestore,
    RunSignal,
    Scalar,
    SourceIR,
    Target,
)
from app.services.conversation import ConversationService
from app.services.documents import columns, workflow
from app.services.documents.entities import identifier_key, label_key
from app.services.documents.ooxml import (
    DEFAULT_WORKBOOK,
    WorkbookAdapter,
    cell_labels,
    coordinate,
    digest,
)
from app.services.documents.sources import source_ir
from app.services.file_storage import get_file_storage
from app.services.file_upload import FileUploadService
from app.services.kordoc import hwp_table_source
from app.services.protected_runtime.privacy import token_shaped

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NUMBER = re.compile(
    r"(?:(?:견적액|금액|공급가액|단가|수량)\s*[:=]?\s*)?([+-]?(?:0|[1-9][0-9]{0,14}|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.[0-9]+)?)\s*(?:원|개|KRW)?"
)
# Reviewed-change fields the app sets. A correction is compared to its prior change without them.
_APP_FIELDS = {"origin", "row_key", "grounding", "grounding_issues"}
_IDENTIFIER_TAGS = ("번호", "계좌", "코드", "id", "연락처", "사번", "식별자")
# Row problems the user must resolve before a draft exists (user decisions 2026-11-26).
_REVIEW_ROW_ISSUES = {
    "ROW_KEY_STALE_BINDING",
    "ROW_KEY_AMBIGUOUS_COLUMN",
    "ROW_KEY_AMBIGUOUS_RECORD",
}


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
        return [
            item
            for item in evidence
            if item.exact and (value == item.text.strip() or value in item.text.split("|"))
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


def _supported(value: Scalar, evidence: list[Evidence]) -> bool:
    units = _value_units(value, evidence)
    if type(value) in {int, float}:
        numbers = {
            Decimal(match[1].replace(",", ""))
            for unit in units
            if (match := NUMBER.fullmatch(unit.text.strip()))
        }
        return numbers == {Decimal(str(value))}
    return bool(units)


def _grounding(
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
    if change.basis != "direct" or not _supported(change.value, evidence):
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


def _bind_rows(data: bytes, targets: list[Target], binding: EntityBinding) -> None:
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
    labels = cell_labels(data, list({(b.sheet, b.cell) for b in matched.values()}))
    for target in targets:
        bound = matched.get(target.target_ref)
        if bound is None or identifier_key(bound.entity_id) is None:
            target.row_key_issue = "ROW_KEY_NOT_APPROVED"
            continue
        label = label_key(labels[(bound.sheet, bound.cell)])
        if label is not None and label == label_key(bound.label):
            target.row_key = bound.entity_id.strip()
        else:
            # The row now holds another label (or none): the approval no longer names this row.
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

    async def start(self, request: RunCreate) -> RunRead:
        book = await self.files.get_user_file(request.workbook_id, self.user)
        if book.file_type != "xlsx":
            raise BadRequestError(message="The base must be an XLSX workbook.")
        source, source_bytes = await self.load(request.source_id)
        structured = await hwp_table_source(source_bytes) if source.file_type == "hwp" else None
        binding = request.entity_binding
        ir = await asyncio.to_thread(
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
        current = await repo.open_head(self.db, self.room, book.id)
        _, data = await self.load(current)
        cells = await asyncio.to_thread(
            self.workbook.inspect_targets,
            data,
            [(address.sheet, address.cell) for address in [request, *request.additional_targets]],
        )
        if binding:
            await asyncio.to_thread(_bind_rows, data, cells, binding)
        display_known = all(cell.formatted_value is not None for cell in cells)
        book_ir = SourceIR(
            source_id=book.id,
            source_version_id=current,
            source_kind="xlsx",
            fingerprint=digest(data),
            extraction_status="complete" if display_known else "partial",
            units=cells,
            # Without an approved identifier column rows are not compared: one run-level notice.
            diagnostics=([] if display_known else ["DISPLAY_FORMAT_UNAVAILABLE"])
            + ([] if binding else ["ROW_KEY_UNBOUND"]),
        )
        run = await repo.create(
            self.db,
            conversation_id=self.room,
            workbook_id=book.id,
            source_id=source.id,
            base_version_id=current,
            base_sha256=book_ir.fingerprint,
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
        # Each grounding cause once: why a draft is unverified or why a change waits for review.
        for change in run.changes or []:
            # Runs saved before `ROW_KEY_UNBOUND` was recorded at creation still get the notice.
            unbound = ["ROW_KEY_UNBOUND"] if change.get("grounding") == "unbound" else []
            for issue in [*unbound, *(change.get("grounding_issues") or [])]:
                if issue not in diagnostics:
                    diagnostics = [*diagnostics, issue]
        return RunRead(
            a2ui=frames,
            id=run.id,
            status=run.status,
            base_version_id=run.base_version_id,
            base_sha256=run.base_sha256,
            workbook_id=run.workbook_id,
            source_id=run.source_id,
            workbook_filename=run.workbook_filename,
            source_filename=run.source_filename,
            targets=run.workbook_ir["units"],
            evidence=run.evidence_ir["units"],
            changes=run.changes,
            diagnostics=diagnostics,
            draft_file_id=run.draft_file_id,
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

    async def sources(self, run_id: UUID) -> list[SourceIR]:
        run = await repo.get(self.db, self.room, run_id)
        return [SourceIR.model_validate(ir) for ir in (run.evidence_ir, run.workbook_ir)]

    async def column_rules(
        self, run_id: UUID, target_ref: str | None = None, choice: ColumnRuleInput | None = None
    ) -> list[ColumnRuleRead]:
        run = await repo.get(self.db, self.room, run_id)
        if run.status != "READY":
            raise repo.conflict()
        data = await self._base(run)
        items = await columns.selections(self.db, run, data)
        if target_ref is not None:
            from app.services.protected_runtime.preview import revoke_previews

            await columns.store(self.db, run, items, target_ref, choice)
            revoke_previews(f"{self.user}:{self.room}:{run.workbook_id}:")
            items = await columns.selections(self.db, run, data)
        return [i.read() for i in items]

    async def _base(self, run: DocumentRun) -> bytes:
        if await repo.head(self.db, self.room, run.workbook_id) != run.base_version_id:
            raise repo.conflict()
        _, data = await self.load(run.base_version_id)
        _, evidence = await self.load(run.source_id)
        if digest(data) != run.base_sha256 or digest(evidence) != run.evidence_ir["fingerprint"]:
            raise repo.conflict()
        return data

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
        result = await process_image(data, terms, aliases)
        text = await self._copy(
            "OCR-근거.txt",
            result.text.encode(),
            mime="text/plain",
            file_type="text",
            parsed=result.text,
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
            # A model answer for a run the user rejected meanwhile (or that failed) is dropped.
            workflow.advance(run.status, "result")
        elif run.status != "READY":
            raise repo.conflict()
        base = await self._base(run)
        targets = {t["target_ref"]: Target.model_validate(t) for t in run.workbook_ir["units"]}
        evidence = {e["evidence_ref"]: Evidence.model_validate(e) for e in run.evidence_ir["units"]}
        permitted = set(evidence) if allowed is None else allowed & set(evidence)
        refs = [c.target_ref for c in proposal.changes]
        if len(set(refs)) != len(refs) or not set(refs) <= set(targets):
            raise ValidationError(
                message="Use distinct, selected targets only.", code="INVALID_TARGET"
            )
        groundings: dict[str, tuple[Grounding, list[GroundingIssue]]] = {}
        for change in proposal.changes:
            previous = targets[change.target_ref].expected_value
            if previous is not None and change.value is not None:
                old_type, new_type = type(previous), type(change.value)
                if old_type is not new_type and not {old_type, new_type} <= {int, float}:
                    raise ValidationError(
                        message="The new value must match the selected cell type.",
                        code="TYPE_MISMATCH",
                    )
            if not set(change.evidence_refs) <= permitted:
                raise ValidationError(
                    message="Unknown or unapproved evidence.", code="INVALID_EVIDENCE"
                )
            # The same vault-free shape check that restore applies (privacy.token_shaped).
            if isinstance(change.value, str) and token_shaped(change.value):
                raise ValidationError(message="Unresolved privacy token.", code="INVALID_TOKEN")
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
            origin = "model" if allowed is not None else "user"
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
        await repo.transition(self.db, run, state, changes=reviewed, **fields)
        return self.read(run, run.base_version_id)

    async def correct(self, run_id: UUID, proposal: Proposal) -> RunRead:
        old = await repo.get(self.db, self.room, run_id)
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

        # A correction is an independent draft. Remint opaque refs and retain both versions.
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

    async def _execution_context(self, run_id: UUID, request: RunExecute) -> dict[str, Any]:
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
        terms, aliases = await room_dictionary(self.db, self.room)
        for term in request.additional_terms:
            terms.setdefault(term, "TERM")
        for entry in request.additional_aliases:
            aliases[entry.alias] = entry.canonical
            terms[entry.alias] = entry.kind
        for unit in run.evidence_ir["units"]:
            header = unit.get("column_header")
            if header and (kind := HEADERS.get(canonical_key(header, ""))):
                terms.setdefault(unit["text"], kind)
        saved = await columns.selections(self.db, run, data, saved_only=True)
        rule_binding = columns.protect(saved, terms)
        return {
            "scope": f"{self.user}:{self.room}:{run.workbook_id}:{run.id}:{rule_binding}",
            "engine": request.engine,
            "local_model": await read_local_model(self.db, self.user),
            "terms": terms,
            "aliases": aliases,
            "targets": {
                t["target_ref"]: t.get("field_hint") or DEFAULT_TARGET_TEXT
                for t in run.workbook_ir["units"]
            },
            "evidence": evidence,
            "instruction": DOCUMENT_INSTRUCTION,
            "proposal_schema": ModelProposal.model_json_schema(),
        }

    async def preview(self, run_id: UUID, request: RunExecute) -> dict[str, Any]:
        from app.services.protected_runtime import preview_protected_document

        return await preview_protected_document(**await self._execution_context(run_id, request))

    async def execute(self, run_id: UUID, request: RunExecute) -> RunRead:
        from app.services.protected_runtime import (
            PreviewExpiredError,
            ProtectionError,
            run_protected_document,
        )

        context = await self._execution_context(run_id, request)
        if request.engine in {"managed", "claude-managed", "company"} and not (
            request.allow_external and request.preview_id
        ):
            raise ProtectionError(message="전송할 내용을 미리 확인하고 외부 실행을 허용하세요.")
        # Commit the claim before any network I/O. A duplicate click, independent API worker
        # or process restart must never cause another outbound call for this run.
        sessions = async_sessionmaker(self.db.bind, expire_on_commit=False)
        async with sessions.begin() as claiming:
            claimed = await repo.get(claiming, self.room, run_id)
            await repo.transition(claiming, claimed, workflow.advance(claimed.status, "claim"))
        try:
            workflow.advance(claimed.status, "start")
            raw = await run_protected_document(
                **context,
                allow_external=request.allow_external,
                preview_id=request.preview_id,
            )
            try:
                proposal = Proposal.model_validate(raw)
            except SchemaError as exc:
                raise ValidationError(
                    message="The model did not return a valid Excel proposal.",
                    code="INVALID_PROPOSAL",
                ) from exc
            # The completing session atomically publishes the proposal if the claim is still live.
            async with sessions.begin() as finishing:
                completed = DocumentService(finishing, self.room, self.user, workbook=self.workbook)
                return await completed.propose(run_id, proposal, allowed=set(request.evidence_refs))

        except BaseException as exc:
            # The preview check runs before starting the model or child process.
            signal: RunSignal = "expired" if isinstance(exc, PreviewExpiredError) else "error"
            async with sessions.begin() as recording:
                active = await repo.get(recording, self.room, run_id)
                if active.status == "EXECUTING":
                    await repo.transition(
                        recording, active, workflow.advance(active.status, signal)
                    )
            raise

    async def approve(self, run_id: UUID, request: RunApprove) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        if run.base_version_id != request.base_version_id:
            raise repo.conflict()
        if run.status == "APPROVED":
            return await self.get(run_id)
        state = workflow.advance(run.status, "approved")
        base = await self._base(run)
        file_id, sha = run.draft_file_id, run.draft_sha256
        if run.status == "REVIEW_REQUIRED":
            if not request.confirm_unverified:
                raise ValidationError(
                    message="Explicitly confirm the value that requires review.",
                    code="REVIEW_REQUIRED",
                )
            file_id, sha = await self._draft(
                run, base, [ReviewedChange.model_validate(c) for c in run.changes]
            )
        assert file_id is not None
        _, output = await self.load(file_id)
        if digest(output) != sha:
            raise repo.conflict()
        await repo.publish(self.db, self.room, run.workbook_id, request.base_version_id, file_id)
        await repo.transition(self.db, run, state, draft_file_id=file_id, draft_sha256=sha)
        return self.read(run, file_id)

    async def reject(self, run_id: UUID) -> RunRead:
        run = await repo.get(self.db, self.room, run_id)
        if run.status != "REJECTED":
            await repo.transition(self.db, run, workflow.advance(run.status, "rejected"))
        return await self.get(run_id)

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
        await repo.publish(self.db, self.room, old.workbook_id, current, copy.id)
        # Restoration is a version operation, not a replay of a prior cell proposal.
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
