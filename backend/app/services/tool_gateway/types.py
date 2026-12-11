"""Core types for the Privacy-Aware Tool Gateway (Phase 0, PD-19, PD-24)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Literal

from app.core.exceptions import BadRequestError

ToolKind = Literal["local_read", "local_write", "browser", "external_mcp"]
ApprovalDecisionKind = Literal[
    "auto",
    "ask",
    "deny_readonly",
    "deny_unissued_token",
    "deny_browser_url_token",
]


class PermissionLevel(IntEnum):
    """POOKA 5-level tool permission hierarchy (PD-19)."""

    READ_ONLY = 1
    ALWAYS_ASK = 2
    AUTO = 3
    AUTO_TRUSTED = 4
    AUTO_ALL = 5

    @classmethod
    def coerce(cls, value: int | None, *, default: int = 3) -> "PermissionLevel":
        raw = default if value is None else value
        try:
            return cls(int(raw))
        except (TypeError, ValueError):
            raise BadRequestError(message="권한 단계는 1에서 5 사이의 값이어야 합니다.") from None


class ToolGatewayError(BadRequestError):
    """Domain error raised for blocked or invalid tool gateway operations."""


@dataclass(frozen=True)
class ToolDefinition:
    """One tool exposed to runners through POOKA's single gateway bridge."""

    name: str
    description: str
    input_schema: dict[str, Any]
    kind: ToolKind
    connector_id: str = "pooka"
    connector_name: str = "POOKA"
    remote_host: str | None = None
    # Command file a local connector runs, shown on its approval card (PD-46).
    source_detail: str | None = None
    # Current shown connector name; it can change after the first call in the same run (PD-47).
    shown_name: Callable[[], str] | None = None
    # True while an unprobed local command still requires explicit user approval before first spawn (PD-47).
    require_first_approval: Callable[[], bool] | None = None
    handler: Callable[[dict[str, Any]], Awaitable[str]] | None = None

    def display_name(self) -> str:
        return self.shown_name() if self.shown_name is not None else self.connector_name

    def mcp_spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


@dataclass(frozen=True)
class TokenInspection:
    """Result of scanning tool arguments for pseudonym tokens."""

    issued_tokens: tuple[str, ...]
    unissued_tokens: tuple[str, ...]
    real_value_count: int
    restored_arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolCallEvaluation:
    """Policy verdict for a single tool invocation."""

    decision: ApprovalDecisionKind
    reason: str = ""
    real_value_count: int = 0
    restored_arguments: dict[str, Any] = field(default_factory=dict)
    issued_tokens: tuple[str, ...] = ()
    unissued_tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class CliPermissionResolution:
    """Result of mapping POOKA permission level to a runner CLI permission mode (PD-24)."""

    requested_level: PermissionLevel
    effective_level: PermissionLevel
    cli_mode: str | None
    fallback_level: int | None = None
    blocked: bool = False
    reason: str = ""


@dataclass(frozen=True)
class ToolApprovalPrompt:
    """Approval prompt emitted to the chat UI (local level-2 or external connector)."""

    request_id: str
    tool_name: str
    tool_kind: ToolKind
    connector_id: str
    connector_name: str
    remote_host: str | None
    arguments_preview: dict[str, Any]
    real_value_count: int
    seconds: int = 60
    queue_index: int = 1
    queue_total: int = 1
    can_trust: bool = False
    already_trusted: bool = False
    source_detail: str | None = None


@dataclass(frozen=True)
class ToolApprovalResponse:
    """User's response to a ToolApprovalPrompt."""

    allow: bool
    reason: str = ""
    trust_connector: bool = False
    timed_out: bool = False
    stopped: bool = False


@dataclass(frozen=True)
class ToolActivityRecord:
    """Structured activity line emitted for chat UI display."""

    tool_name: str
    tool_kind: ToolKind
    connector_id: str
    connector_name: str
    status: Literal[
        "running",
        "done",
        "denied",
        "timeout",
        "stopped",
        "blocked",
        "error",
    ]
    summary: str
    pseudonymized: bool = False
    detail: dict[str, Any] | str = ""
