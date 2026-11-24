"""Office document tools (OfficeCLI) for the assistant agent."""

from pathlib import Path

from app.services.office import OfficeArgumentError, OfficeService, OfficeUnavailableError


def _fmt_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


async def run_office_command(service: OfficeService, workspace: Path, args: list[str]) -> str:
    """Run one command; refusals and failures come back as text the model can act on."""
    try:
        run = await service.run(workspace, args)
    except OfficeArgumentError as e:
        return f"Refused: {e.message}"
    except OfficeUnavailableError as e:
        return f"Document tools are unavailable: {e.message}"
    return run.output


def list_workspace(service: OfficeService, workspace: Path) -> str:
    files = service.list_files(workspace)
    if not files:
        return "The workspace is empty. Create a document with office(['create', '<name>.docx|.xlsx|.pptx'])."
    lines = [
        f"- {f.name} ({_fmt_size(f.size)}, modified {f.modified_at:%Y-%m-%d %H:%M} UTC)"
        for f in files
    ]
    return "Workspace files:\n" + "\n".join(lines)


def check_document(service: OfficeService, workspace: Path, file: str) -> str | None:
    """Return an error message when ``file`` is not a document in the workspace."""
    if Path(file).suffix.lower() not in {".docx", ".xlsx", ".pptx"}:
        return f"'{file}' is not a .docx, .xlsx or .pptx file."
    try:
        service.resolve_file(workspace, file)
    except Exception:
        return f"'{file}' is not in the workspace. Call office_files to see what is there."
    return None
