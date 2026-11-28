"""025 stage contract: the body, run and result envelope of a stage call, and the runner result.

A stage call answers with ``schema_version``, ``run_id``, ``stage``, ``outcome``, ``reason_code``
and ``result``. Every envelope field is present; ``reason_code`` and ``result`` are ``null``
when there is nothing to report, and omitting them is a contract error. Requests and results
reject unknown fields and any ``schema_version`` other than the integer ``1``.

A stage runner returns an :class:`Observation` with one of :data:`OUTCOMES`, or raises
:class:`Skipped` when its runtime is not installed; the evaluation app reports that as the
``SKIPPED`` outcome with the runner's reason code.
"""

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict

SCHEMA_VERSION: Literal[1] = 1

Outcome = Literal["OK", "REVIEW_REQUIRED", "BLOCKED", "FAILED"]
OUTCOMES: tuple[Outcome, ...] = get_args(Outcome)
# Outcomes a stage response can carry: a runner outcome, or SKIPPED for a missing runtime.
ReportedOutcome = Literal["OK", "REVIEW_REQUIRED", "BLOCKED", "FAILED", "SKIPPED"]

# Fixed error codes of a stage API and their HTTP status. A stage whose contract is still open
# answers 501 with its own reason code instead of `DEFERRED` when it has one.
ErrorCode = Literal[
    "UNAUTHORIZED",
    "NOT_FOUND",
    "STAGE_MISMATCH",
    "RUN_CONSUMED",
    "VALIDATION_ERROR",
    "PYTEST_RUNNER",
    "DEFERRED",
]
ERROR_STATUS: dict[ErrorCode, int] = {
    "UNAUTHORIZED": 401,
    "NOT_FOUND": 404,
    "STAGE_MISMATCH": 409,
    "RUN_CONSUMED": 409,
    "VALIDATION_ERROR": 422,
    "PYTEST_RUNNER": 501,
    "DEFERRED": 501,
}


def _exact_version(value: Any) -> Any:
    # Literal[1] alone also accepts JSON `true`, which the generated JSON Schema rejects.
    if isinstance(value, bool):
        raise ValueError("schema_version must be the integer 1")
    return value


SchemaVersion = Annotated[Literal[1], BeforeValidator(_exact_version)]


class StageContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StageRequest(StageContract):
    """The only accepted stage body. Answers, paths and URLs are not part of the contract."""

    schema_version: SchemaVersion = 1


class RunCreated(StageContract):
    """A run bound to one case and its stage route."""

    schema_version: SchemaVersion = 1
    run_id: str
    case_id: str
    stage: str
    route: str


class StageResult(StageContract):
    """The stage response envelope."""

    schema_version: SchemaVersion = 1
    run_id: str
    stage: str
    outcome: ReportedOutcome
    reason_code: str | None
    result: dict[str, Any] | None


class ErrorBody(StageContract):
    code: str
    message: str
    details: dict[str, Any]


class ErrorResponse(StageContract):
    """Error answer of a stage API. ``details`` never echoes submitted keys or values."""

    error: ErrorBody


class Skipped(Exception):
    """The case needs a runtime that is not installed here. The reason is a stable code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Observation:
    """One stage result. ``output``/``effects`` mirror the case oracle's field sets."""

    outcome: Outcome
    output: dict[str, Any]
    effects: dict[str, Any]
    reason_code: str | None = None
    # Files named in ``output`` as ``{"$artifact": name}``, written next to the comparison.
    artifacts: dict[str, bytes] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.outcome not in OUTCOMES:
            raise ValueError(f"unsupported stage outcome: {self.outcome!r}")
