"""MCP connector parsing, validation, and stdio/HTTP client (Phase 3)."""

from app.services.mcp.client import (
    McpProbeResult,
    build_mcp_gateway_tools,
    build_unprobed_stdio_gateway_tool,
    call_http_mcp_tool,
    call_stdio_mcp_tool,
    command_label,
    connect_and_call_stdio_mcp,
    probe_http_mcp,
    probe_stdio_mcp,
)
from app.services.mcp.validator import (
    ParsedConnectorCandidate,
    ParsedSkillCandidate,
    SingleBoxPreview,
    make_slug,
    parse_single_box_input,
    validate_remote_mcp_url,
)

__all__ = [
    "McpProbeResult",
    "ParsedConnectorCandidate",
    "ParsedSkillCandidate",
    "SingleBoxPreview",
    "build_mcp_gateway_tools",
    "build_unprobed_stdio_gateway_tool",
    "call_http_mcp_tool",
    "call_stdio_mcp_tool",
    "command_label",
    "connect_and_call_stdio_mcp",
    "make_slug",
    "parse_single_box_input",
    "probe_http_mcp",
    "probe_stdio_mcp",
    "validate_remote_mcp_url",
]
