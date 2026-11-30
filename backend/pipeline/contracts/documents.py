"""016 document contracts: source IR, model proposals and reviewed changes.

Raw values keep their JSON types: ``12000``, ``"0012"``, ``false``, ``""`` and ``null`` stay
distinct. The product re-exports these models from :mod:`app.schemas.documents`; the product's
request and read models (``RunCreate``, ``RunRead`` …) stay there.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

Scalar = Annotated[StrictStr, Field(max_length=32767)] | StrictInt | StrictFloat | StrictBool | None
Reference = Annotated[str, Field(min_length=1, max_length=80)]
# How a change's direct evidence was tied to the target's row and column.
# - `verified`: value, column header and approved row identifier all match.
# - `unverified_row` / `unverified_column`: drafted, but a row identifier or a column header is
#   missing on the evidence or the target side; `grounding_issues` names the cause.
# - `unbound`: value and column match; the run has no approved identifier column, so rows are
#   not compared (one run notice, `ROW_KEY_UNBOUND`, instead of a warning per change).
# - `unsupported`: the change waits for review and no draft is made.
Grounding = Literal["verified", "unverified_row", "unverified_column", "unbound", "unsupported"]
# Why a unit's row identifier cannot prove its row although the run has an approved identifier
# column. Empty, unapproved or absent identifiers are drafted with a warning; a stale binding, an
# ambiguous identifier column or an identifier shared by several records of one table sends the
# change to review. No binding at all leaves it unset.
RowKeyIssue = Literal[
    "ROW_KEY_EMPTY",
    "ROW_KEY_NOT_APPROVED",
    "ROW_KEY_NO_COLUMN",
    "ROW_KEY_STALE_BINDING",
    "ROW_KEY_AMBIGUOUS_COLUMN",
    "ROW_KEY_AMBIGUOUS_RECORD",
]
GroundingIssue = (
    RowKeyIssue
    | Literal[
        "ROW_KEY_MISMATCH",
        "COLUMN_HEADER_MISSING",
        "COLUMN_HEADER_MISMATCH",
        "COLUMN_HEADER_AMBIGUOUS",
        "COLUMN_LAYOUT_UNCLEAR",
    ]
)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class NoticeSource(Contract):
    id: UUID
    sha256: str
    revision: str
    origin: str
    vendor: str
    item: str


class Evidence(Contract):
    notice_source: NoticeSource | None = Field(default=None, exclude_if=lambda value: value is None)
    evidence_ref: str
    text: str
    location: str
    exact: bool = True
    web_snapshot_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    # The recognized header of the unit's column (or form row); privacy rules read it.
    column_header: str | None = None
    # Value of the user-approved identifier column (e.g. 거래처코드) in the same table row.
    row_key: str | None = None
    row_key_issue: RowKeyIssue | None = None
    # Header cells above a table data cell, outermost group first and the leaf last, e.g.
    # `["변경 전", "견적액"]`; a form table gives the row label. Header cells and text have none.
    header_path: list[str] = Field(default_factory=list)
    # Another column (or form row) of the same table has the same leaf header.
    header_ambiguous: bool = False
    # The table record of a data cell: `section:table:row`, or `section:table` for a form table.
    record_ref: str | None = None
    # The unit's place in the recognized table layout: a `data` cell, or a `header` cell (header
    # rows, form labels, or any cell of a table whose layout is unclear). None outside tables.
    cell_role: Literal["header", "data"] | None = None


class Target(Contract):
    target_ref: str
    sheet: str
    cell: str
    expected_value: Scalar
    field_hint: str | None = None
    formatted_value: str | None
    has_formula: bool = False
    # Identifier the user approved for the target row's label cell (e.g. A4 가상거래처 → V-001).
    row_key: str | None = None
    row_key_issue: RowKeyIssue | None = None
    # The column's header as written (e.g. `견적액(천원)`), compared with the evidence header on
    # the device. Unlike `field_hint` it is never sent to a model.
    column_header: str | None = None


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


class ChangeFields(Contract):
    op: Literal["set_cell_value"]
    target_ref: Reference
    evidence_refs: list[Reference] = Field(min_length=1, max_length=16)
    basis: Literal["direct", "derived"] = "direct"


class CellChange(ChangeFields):
    value: Scalar


class ReviewedChange(CellChange):
    evidence_refs: list[Reference] = Field(max_length=16)
    origin: Literal["user", "model", "notice"] | None = None
    # Set by the app, never by a proposal: the matched row identifier and the grounding result.
    row_key: str | None = None
    grounding: Grounding | None = None
    grounding_issues: list[GroundingIssue] = Field(default_factory=list)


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
