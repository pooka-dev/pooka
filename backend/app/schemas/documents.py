"""Document run requests and reads. Raw values preserve JSON types.

The 016 source, proposal and review DTOs (``SourceIR``, ``Evidence``, ``Target``,
``ModelProposal``, ``Proposal``, ``ReviewedChange`` …) are defined in
:mod:`pipeline.contracts.documents` and re-exported here unchanged.
"""

from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import Field, StrictBool, StrictInt

from app.schemas.runtime import AliasChoice
from pipeline.contracts.documents import (
    CellChange,
    ChangeFields,
    Contract,
    Evidence,
    Grounding,
    GroundingIssue,
    ModelChange,
    ModelProposal,
    Proposal,
    Reference,
    ReviewedChange,
    RowKeyIssue,
    Scalar,
    SourceIR,
    Target,
    TypedToken,
)
from pipeline.publication import RunSignal as RunSignal
from pipeline.publication import RunState as RunState

__all__ = [
    "BoundRow",
    "CellAddress",
    "CellChange",
    "ChangeFields",
    "ColumnKind",
    "ColumnRuleInput",
    "ColumnRuleRead",
    "ColumnRuleRemovalImpact",
    "ColumnRuleRemovalInput",
    "ColumnRuleRemovalRead",
    "Contract",
    "EntityBinding",
    "Evidence",
    "Grounding",
    "GroundingIssue",
    "ModelChange",
    "ModelProposal",
    "OutboundReviewConfirmation",
    "Proposal",
    "ProtectedCellBlockDetails",
    "ProtectedCellLocation",
    "RedactionInput",
    "RedactionResult",
    "Reference",
    "ResidualTextLocation",
    "ReviewedChange",
    "RowKeyIssue",
    "RunApprove",
    "RunCreate",
    "RunExecute",
    "RunPreviewRead",
    "RunRead",
    "RunRestore",
    "RunSignal",
    "RunState",
    "Scalar",
    "SourceIR",
    "Target",
    "TypedToken",
]


class CellAddress(Contract):
    sheet: str = Field(min_length=1, max_length=31)
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")


class BoundRow(CellAddress):
    """A workbook row label the user linked to an identifier, e.g. Sheet1!A4 가상거래처 → V-001."""

    label: str = Field(min_length=1, max_length=255)
    entity_id: str = Field(min_length=1, max_length=128)


class EntityBinding(Contract):
    """The user-approved identifier column of the source table and the target rows' identifiers."""

    source_id_column: str = Field(min_length=1, max_length=64)
    rows: list[BoundRow] = Field(default_factory=list, max_length=32)


class WorkbookEditValue(CellAddress):
    value: Scalar


class WorkspaceWorkbookImport(Contract):
    filename: str = Field(min_length=1, max_length=255)


class WorkspaceWorkbookRead(Contract):
    id: UUID


class WorkbookEdit(Contract):
    base_version_id: UUID
    expected_edit_id: UUID | None = None
    proposal_run_id: UUID | None = None
    changes: list[WorkbookEditValue] = Field(max_length=32)


class WorkbookEditCell(Contract):
    row: int
    column: int
    address: str
    value: Scalar
    editable: bool
    formula: str | None


class WorkbookEditSheet(Contract):
    name: str
    cells: list[WorkbookEditCell]
    merges: list[str]


class WorkbookEditView(Contract):
    filename: str
    version: UUID
    edit_id: UUID | None = None
    sheets: list[WorkbookEditSheet]
    edits: list[WorkbookEditValue] = Field(default_factory=list)


class RunCreate(CellAddress):
    edit_id: UUID | None = None
    workbook_id: UUID
    source_id: UUID
    additional_targets: list[CellAddress] = Field(default_factory=list, max_length=31)
    entity_binding: EntityBinding | None = None


class RunApprove(Contract):
    base_version_id: UUID
    confirm_unverified: StrictBool = False
    selected_targets: list[Reference] | None = Field(default=None, min_length=1, max_length=32)


class TextReviewRange(Contract):
    segment_id: str = Field(min_length=1, max_length=24)
    start: StrictInt = Field(ge=0, le=64_000)
    end: StrictInt = Field(gt=0, le=64_000)


class TextReviewSelections(Contract):
    review_id: str = Field(min_length=1, max_length=128)
    keep: list[TextReviewRange] = Field(default_factory=list, max_length=512)
    add: list[TextReviewRange] = Field(default_factory=list, max_length=512)


_Engine = TypeVar("_Engine", bound=str)


class _ExecutionRequest(Contract, Generic[_Engine]):
    engine: _Engine
    allow_external: StrictBool = False
    preview_id: str | None = Field(default=None, min_length=1, max_length=128)
    additional_terms: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=64
    )
    additional_aliases: list[AliasChoice] = Field(default_factory=list, max_length=64)
    evidence_refs: list[Reference] = Field(min_length=1, max_length=32)


class OutboundReviewConfirmation(Contract):
    """The user read the residual free text of this exact previewed body before consenting."""

    reviewed: Literal[True]
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    destination: str = Field(min_length=1, max_length=2048)


class RunExecute(
    _ExecutionRequest[
        Literal["local", "managed", "codex", "claude", "claude-local", "claude-managed", "company"]
    ]
):
    review_confirmation: OutboundReviewConfirmation | None = None


class ProtectedCellLocation(Contract):
    field: Literal["target"] = "target"
    target_ref: Reference
    row: int = Field(ge=1, le=1048576)
    column: str = Field(pattern=r"^[A-Z]{1,3}$")


class ProtectedCellBlockDetails(Contract):
    reason: Literal["SHORT_PROTECTED_CELL_RESIDUAL", "UNSUPPORTED_PROTECTED_CELL_CONTROL"]
    locations: list[ProtectedCellLocation]
    location_count: int
    guidance: str = "표시된 셀의 값을 수정하거나 실제로 비운 뒤 새 미리보기를 만드세요."


class RunTextReviewRequest(_ExecutionRequest[Literal["managed", "claude-managed", "company"]]):
    text_review: TextReviewSelections | None = None


class ResidualTextLocation(Contract):
    field: Literal["instruction"] | None = None
    target_ref: Reference | None = None
    evidence_ref: Reference | None = None


class RunPreviewRead(Contract):
    preview_id: str
    expires_in_seconds: int
    payload: dict[str, Any]
    # The exact request bytes (UTF-8 JSON) and endpoint that a consent to this preview sends.
    destination: str
    body: str
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body_bytes: int = Field(ge=1)
    skipped_protected_cells: list[ProtectedCellLocation] = Field(
        default_factory=list, max_length=32
    )
    # `review-and-consent`: user-written free text remains after verified NER. Execution then
    # needs `review_confirmation` for this body and destination together with the consent.
    confirmation: Literal["consent", "review-and-consent"] = "consent"
    residual_text: list[ResidualTextLocation] = Field(default_factory=list)


class TextReviewCandidateRead(Contract):
    start: int
    end: int
    kind: str
    sources: tuple[str, ...]


class TextReviewSegmentRead(Contract):
    segment_id: str
    field: Literal["targets", "evidence"]
    ref: str
    text: str
    candidates: list[TextReviewCandidateRead]


class RunTextReviewPending(Contract):
    kind: Literal["text-review"] = "text-review"
    review_id: str
    expires_in_seconds: int
    segments: list[TextReviewSegmentRead]


ColumnKind = Literal["ORG", "PER", "ADDR", "TEL", "EMAIL", "ACCOUNT", "AMT", "TERM"]


class ColumnRuleInput(Contract):
    kind: ColumnKind
    header_row: int | None = Field(default=None, ge=1, le=3)
    expected_revision: UUID | None = None


class ColumnRuleRead(Contract):
    target_ref: str
    column: str
    header_row: int | None
    header_label: str | None
    kind: ColumnKind | None
    state: Literal["UNSET", "ACTIVE", "CHANGED", "UNAVAILABLE"]
    revision: UUID | None = None


class ColumnRuleRemovalInput(Contract):
    confirm: StrictBool | None = None
    expected_revision: UUID | None = None
    impact_token: str | None = Field(default=None, pattern=r"^[0-9]{1,20}\.[0-9a-f]{64}$")


class ColumnRuleRemovalImpact(Contract):
    conversation_id: UUID
    workbook_id: UUID
    sheet: str
    column: str
    target_refs: list[Reference]
    ready_run_count: int = Field(ge=0)
    subsequent_runs: Literal["SAME_WORKBOOK_COLUMN"] = "SAME_WORKBOOK_COLUMN"
    may_leave_values_unmasked: Literal[True] = True


class ColumnRuleRemovalRead(Contract):
    rules: list[ColumnRuleRead]
    impact: ColumnRuleRemovalImpact
    impact_token: str | None = None


class RunRestore(Contract):
    base_version_id: UUID
    expected_edit_revision_id: UUID | None = None


class CheckpointCell(CellAddress):
    current_value: Scalar
    restored_value: Scalar


class CheckpointPreview(Contract):
    base_version_id: UUID
    edit_revision_id: UUID | None
    cells: list[CheckpointCell]
    truncated: bool


class RunRead(Contract):
    notice_run_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    id: UUID
    status: RunState
    base_version_id: UUID
    base_sha256: str
    edit_revision_id: UUID | None = None
    workbook_id: UUID
    source_id: UUID
    workbook_filename: str
    source_filename: str
    targets: list[Target]
    evidence: list[Evidence]
    changes: list[ReviewedChange]
    excluded_changes: list[ReviewedChange] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    diagnostics: list[str]
    draft_file_id: UUID | None
    proposal_file_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    is_current: bool
    a2ui: list[dict[str, Any]]
    created_at: datetime


class RedactionInput(Contract):
    image_id: UUID


class RedactionResult(Contract):
    source_file_id: UUID
    redacted_file_id: UUID
    total_lines: int
    redacted_lines: int
    width: int
    height: int
