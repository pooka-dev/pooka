"""Expose the existing diagram service to a single local MCP workspace."""

import asyncio
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.core.config import settings
from app.services.diagram.errors import DiagramSpecError, DiagramUnavailableError
from app.services.diagram.facade import DiagramRender, get_diagram_service
from app.services.diagram.spec import DiagramType

_PACKAGED_SKILL = Path(__file__).with_name("archify_skill.md")
_SOURCE_SKILL = Path(__file__).resolve().parents[3] / "skills" / "archify" / "SKILL.md"


def create_mcp_server(workspace: Path) -> MCPServer[None]:
    """Expose diagram tools, bound to the folder selected when the process starts."""
    if settings.ENVIRONMENT not in {"local", "development"}:
        raise DiagramUnavailableError(
            message="Archify MCP is available only in local or development."
        )
    if settings.PII_MODE != "off":
        raise DiagramUnavailableError(message="Use the app's Archify tools for PII-protected work.")
    if not settings.ARCHIFY_ENABLED:
        raise DiagramUnavailableError(message="Archify is disabled (ARCHIFY_ENABLED=false).")
    service = get_diagram_service()
    if not service.available:
        raise DiagramUnavailableError(
            message="Archify is unavailable. Install Node.js and run make archify."
        )

    server = MCPServer[None](
        "archify",
        instructions=(
            "For a new diagram, use diagram_reference to get the schema and example, then call "
            "diagram. The returned HTML and optional SVG are files in the configured local "
            "workspace. Call diagram_source to revise a rendered diagram. The full Archify "
            "authoring skill is available at archify://skill."
        ),
    )
    workspace_lock = asyncio.Lock()

    @server.resource("archify://skill", mime_type="text/markdown")
    def archify_skill() -> str:
        """Bundled Archify diagram authoring instructions."""
        path = _PACKAGED_SKILL if _PACKAGED_SKILL.is_file() else _SOURCE_SKILL
        return path.read_text(encoding="utf-8")

    @server.tool()
    def diagram_reference(diagram_type: DiagramType) -> str:
        """Get the schema, authoring rules and an example for the requested diagram type."""
        try:
            return service.reference(diagram_type)
        except (DiagramSpecError, DiagramUnavailableError) as error:
            raise ToolError(error.message) from error

    @server.tool()
    async def diagram(
        diagram_type: DiagramType, spec: dict[str, Any], name: str, title: str | None = None
    ) -> DiagramRender:
        """Render an interactive HTML diagram and, when available, a static SVG.

        Use a plain name with no directories. A successful render replaces files of
        the same name in the configured workspace. Returned file names are relative
        to that workspace.
        """
        # Keep each render and its matching saved spec together for this client.
        async with workspace_lock:
            try:
                result = await service.render(workspace, diagram_type, spec, name, title)
            except (DiagramSpecError, DiagramUnavailableError) as error:
                raise ToolError(error.message) from error
        if not result.ok:
            raise ToolError(result.message)
        return result

    @server.tool()
    async def diagram_source(name: str) -> str:
        """Get the saved spec for an earlier diagram in this workspace."""
        async with workspace_lock:
            try:
                return service.saved_spec(workspace, name)
            except DiagramSpecError as error:
                raise ToolError(error.message) from error

    return server
