"""Office documents via OfficeCLI (https://github.com/iOfficeAI/OfficeCLI, Apache-2.0).

Thick domain: the facade (`OfficeService`) is the public API; the CLI runner,
argument guard and workspace manager are package-internal.
"""

from app.services.office.cli import officecli_version, resolve_binary
from app.services.office.errors import OfficeArgumentError, OfficeUnavailableError
from app.services.office.facade import PREVIEW_CSP, OfficeRun, OfficeService, get_office_service
from app.services.office.workspace import MEDIA_TYPES, WorkspaceFile

__all__ = [
    "MEDIA_TYPES",
    "PREVIEW_CSP",
    "OfficeArgumentError",
    "OfficeRun",
    "OfficeService",
    "OfficeUnavailableError",
    "WorkspaceFile",
    "get_office_service",
    "officecli_version",
    "resolve_binary",
]
