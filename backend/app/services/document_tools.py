"""Whether OfficeCLI, kordoc and Archify are enabled and found on this device."""

import asyncio
import os
from pathlib import Path

from app.core.config import settings
from app.schemas.document_tools import DocumentToolRead, DocumentToolState
from app.services.diagram import archify_version, resolve_archify
from app.services.kordoc import kordoc_status
from app.services.office import officecli_version, resolve_binary

# Reading the OfficeCLI version starts the binary, so keep it per path and modification time.
_OFFICE_VERSIONS: dict[tuple[str, int], str | None] = {}
_OFFICE_VERSION_LOCK = asyncio.Lock()


def _state(enabled: bool, installed: bool) -> DocumentToolState:
    if not enabled:
        return "disabled"
    return "ready" if installed else "missing"


class DocumentToolService:
    async def _office_version(self, binary: str) -> str | None:
        try:
            key = (binary, os.stat(binary).st_mtime_ns)
        except OSError:
            return None
        async with _OFFICE_VERSION_LOCK:
            if key not in _OFFICE_VERSIONS:
                _OFFICE_VERSIONS[key] = await officecli_version(binary)
            return _OFFICE_VERSIONS[key]

    async def statuses(self) -> list[DocumentToolRead]:
        office_binary = resolve_binary(settings.OFFICECLI_BIN)
        office_enabled = settings.OFFICE_TOOLS_ENABLED
        kordoc_found, kordoc_version = await asyncio.to_thread(kordoc_status)
        located = await asyncio.to_thread(resolve_archify, settings.ARCHIFY_DIR, settings.NODE_BIN)
        return [
            DocumentToolRead(
                id="officecli",
                label="OfficeCLI",
                state=_state(office_enabled, office_binary is not None),
                enabled=office_enabled,
                installed=office_binary is not None,
                version=await self._office_version(office_binary) if office_binary else None,
                setting="OFFICE_TOOLS_ENABLED",
                install_target="make officecli",
            ),
            DocumentToolRead(
                id="kordoc",
                label="kordoc",
                state=_state(settings.KORDOC_ENABLED, kordoc_found),
                enabled=settings.KORDOC_ENABLED,
                installed=kordoc_found,
                version=kordoc_version,
                setting="KORDOC_ENABLED",
                install_target="make kordoc",
            ),
            DocumentToolRead(
                id="archify",
                label="Archify",
                state=_state(settings.ARCHIFY_ENABLED, located is not None),
                enabled=settings.ARCHIFY_ENABLED,
                installed=located is not None,
                version=archify_version(Path(located[1])) if located else None,
                setting="ARCHIFY_ENABLED",
                install_target="make archify",
            ),
        ]
