"""Start the local Archify tool server for a CLI agent."""

from pathlib import Path

import click

from app.commands import command
from app.services.diagram import DiagramUnavailableError


@command("archify-mcp", help="Serve the local Archify tools over MCP stdio.")
@click.option(
    "--workspace",
    required=True,
    type=click.Path(file_okay=False, exists=True, resolve_path=True, path_type=Path),
    help="Existing local folder for this agent's diagrams.",
)
def archify_mcp(workspace: Path) -> None:
    try:
        from app.services.diagram.mcp import create_mcp_server
    except ModuleNotFoundError as error:
        if error.name != "mcp":
            raise
        raise click.ClickException(
            "Install the archify-mcp extra (uv sync --extra archify-mcp)."
        ) from error

    try:
        server = create_mcp_server(workspace)
    except DiagramUnavailableError as error:
        raise click.ClickException(error.message) from error
    server.run(transport="stdio")
