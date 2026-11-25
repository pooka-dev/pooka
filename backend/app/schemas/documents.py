"""Local source, model-proposal and review contracts. Raw values preserve JSON types."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from app.schemas.runtime import AliasChoice

Scalar = Annotated[StrictStr, Field(max_length=32767)] | StrictInt | StrictFloat | StrictBool | None
Reference = Annotated[str, Field(min_length=1, max_length=80)]
RunState = Literal[
    "READY", "EXECUTING", "FAILED", "REVIEW_REQUIRED", "DRAFT_READY", "APPROVED", "REJECTED"
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Evidence(Contract):
    evidence_ref: str
    text: str
    location: str
    exact: bool = True
    column_header: str | None = None


class Target(Contract):
    target_ref: str
    sheet: str
    cell: str
    expected_value: Scalar
    field_hint: str | None = None
    formatted_value: str | None
    has_formula: bool = False


class SourceIR(Contract):
    schema_version: Literal[1] = 1
    source_id: UUID
    source_version_id: UUID
    source_kind: Literal["text", "hwp", "hwpx", "xlsx", "web"]
    source_url: str | None = None
    fingerprint: str
    extraction_status: Literal["complete", "partial", "failed"]
    units: list[Evidence | Target]
    diagnostics: list[str]


class CellAddress(Contract):
    sheet: str = Field(min_length=1, max_length=31)
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")


class RunCreate(CellAddress):
    workbook_id: UUID
    source_id: UUID
    additional_targets: list[CellAddress] = Field(default_factory=list, max_length=31)


class ChangeFields(Contract):
    op: Literal["set_cell_value"]
    target_ref: Reference
    evidence_refs: list[Reference] = Field(min_length=1, max_length=16)
    basis: Literal["direct", "derived"] = "direct"


class CellChange(ChangeFields):
    value: Scalar


class ReviewedChange(CellChange):
    origin: Literal["user", "model"] | None = None


class TypedToken(Contract):
    kind: Literal["token"]
    token: str
    as_type: Literal["string", "number", "boolean"]


class ModelChange(ChangeFields):
    value: Scalar | TypedToken


class ModelProposal(Contract):
    schema_version: Literal[1]
    changes: list[ModelChange] = Field(min_length=1, max_length=128)


class Proposal(Contract):
    schema_version: Literal[1]
    changes: list[CellChange] = Field(min_length=1, max_length=128)


class RunApprove(Contract):
    base_version_id: UUID
    confirm_unverified: bool = False


class RunExecute(Contract):
    engine: Literal[
        "local", "managed", "codex", "claude", "gemini", "claude-local", "claude-managed", "company"
    ]
    allow_external: bool = False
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
