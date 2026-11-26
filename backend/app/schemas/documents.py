"""Document run requests and reads. Raw values preserve JSON types.

The 016 source, proposal and review DTOs (``SourceIR``, ``Evidence``, ``Target``,
``ModelProposal``, ``Proposal``, ``ReviewedChange`` …) are defined in
:mod:`pipeline.contracts.documents` and re-exported here unchanged.
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StrictBool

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

__all__ = [
    "BoundRow",
    "CellAddress",
    "CellChange",
    "ChangeFields",
    "ColumnKind",
    "ColumnRuleInput",
    "ColumnRuleRead",
    "Contract",
    "EntityBinding",
    "Evidence",
    "Grounding",
    "GroundingIssue",
    "ModelChange",
    "ModelProposal",
    "Proposal",
    "RedactionInput",
    "RedactionResult",
    "Reference",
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

RunState = Literal[
    "READY", "EXECUTING", "FAILED", "REVIEW_REQUIRED", "DRAFT_READY", "APPROVED", "REJECTED"
]
# Named document-run signals. `start`, `done` and `error` keep the meaning of the 022 CLI stream
# events: the request leaves for the executor, the successful result is stored, the run failed.
RunSignal = Literal[
    "claim",
    "start",
    "result",
    "verified",
    "review",
    "done",
    "error",
    "expired",
    "rejected",
    "approved",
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


class RunCreate(CellAddress):
    workbook_id: UUID
    source_id: UUID
    additional_targets: list[CellAddress] = Field(default_factory=list, max_length=31)
    entity_binding: EntityBinding | None = None


class RunApprove(Contract):
    base_version_id: UUID
    confirm_unverified: StrictBool = False


class RunExecute(Contract):
    engine: Literal[
        "local", "managed", "codex", "claude", "claude-local", "claude-managed", "company"
    ]
    allow_external: StrictBool = False
    preview_id: str | None = Field(default=None, min_length=1, max_length=128)
    additional_terms: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=64
    )
    additional_aliases: list[AliasChoice] = Field(default_factory=list, max_length=64)
    evidence_refs: list[Reference] = Field(min_length=1, max_length=32)


class RunPreviewRead(Contract):
    preview_id: str
    expires_in_seconds: int
    payload: dict[str, Any]
    # The exact request bytes (UTF-8 JSON) and endpoint that a consent to this preview sends.
    destination: str
    body: str
    body_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body_bytes: int = Field(ge=1)


ColumnKind = Literal["ORG", "PER", "ADDR", "TEL", "EMAIL", "ACCOUNT", "AMT", "TERM"]


class ColumnRuleInput(Contract):
    kind: ColumnKind
    header_row: int | None = Field(default=None, ge=1, le=3)


class ColumnRuleRead(Contract):
    target_ref: str
    column: str
    header_row: int | None
    header_label: str | None
    kind: ColumnKind | None
    state: Literal["UNSET", "ACTIVE", "CHANGED", "UNAVAILABLE"]


class RunRestore(Contract):
    base_version_id: UUID


class RunRead(Contract):
    id: UUID
    status: RunState
    base_version_id: UUID
    base_sha256: str
    workbook_id: UUID
    source_id: UUID
    workbook_filename: str
    source_filename: str
    targets: list[Target]
    evidence: list[Evidence]
    changes: list[ReviewedChange]
    diagnostics: list[str]
    draft_file_id: UUID | None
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
