"""Public facade for the Privacy-Aware Tool Gateway."""

from app.services.tool_gateway.gateway import (
    TOOL_APPROVAL_SECONDS,
    TOOL_OUTPUT_MASK_TIMEOUT,
    TOOL_OUTPUT_MAX_CHARS,
    ToolGateway,
)
from app.services.tool_gateway.policy import (
    evaluate_tool_call,
    filter_allowed_tools,
    inspect_arguments_for_tokens,
    resolve_cli_permission_mode,
)
from app.services.tool_gateway.types import (
    ApprovalDecisionKind,
    CliPermissionResolution,
    PermissionLevel,
    TokenInspection,
    ToolActivityRecord,
    ToolApprovalPrompt,
    ToolApprovalResponse,
    ToolCallEvaluation,
    ToolDefinition,
    ToolGatewayError,
    ToolKind,
)

__all__ = [
    "TOOL_APPROVAL_SECONDS",
    "TOOL_OUTPUT_MASK_TIMEOUT",
    "TOOL_OUTPUT_MAX_CHARS",
    "ApprovalDecisionKind",
    "CliPermissionResolution",
    "PermissionLevel",
    "TokenInspection",
    "ToolActivityRecord",
    "ToolApprovalPrompt",
    "ToolApprovalResponse",
    "ToolCallEvaluation",
    "ToolDefinition",
    "ToolGateway",
    "ToolGatewayError",
    "ToolKind",
    "evaluate_tool_call",
    "filter_allowed_tools",
    "inspect_arguments_for_tokens",
    "resolve_cli_permission_mode",
]
