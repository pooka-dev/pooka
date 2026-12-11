"""Whether OfficeCLI, kordoc and Archify are enabled and found on this device."""

import asyncio
import os
import time
from pathlib import Path

from app.core.config import settings
from app.schemas.document_tools import DocumentToolRead, DocumentToolState
from app.services.diagram import archify_version, resolve_archify
from app.services.kordoc import kordoc_status
from app.services.office import officecli_version, resolve_binary

# Reading the OfficeCLI version starts the binary, so keep a version per path and modification
# time. A failed read (timeout, crash) is retried after a short pause instead of being kept.
_OFFICE_VERSIONS: dict[tuple[str, int], str] = {}
_OFFICE_FAILURES: dict[tuple[str, int], float] = {}
_FAILURE_RETRY_SECONDS = 60.0
_OFFICE_VERSION_LOCK = asyncio.Lock()
_now = time.monotonic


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
            if key in _OFFICE_VERSIONS:
                return _OFFICE_VERSIONS[key]
            failed = _OFFICE_FAILURES.get(key)
            if failed is not None and _now() - failed < _FAILURE_RETRY_SECONDS:
                return None
            version = await officecli_version(binary)
            if version is None:
                _OFFICE_FAILURES[key] = _now()
            else:
                _OFFICE_VERSIONS[key] = version
                _OFFICE_FAILURES.pop(key, None)
            return version

    async def statuses(self) -> list[DocumentToolRead]:
        office_binary = resolve_binary(settings.OFFICECLI_BIN)
        office_enabled = settings.OFFICE_TOOLS_ENABLED
        kordoc_found, kordoc_version = await asyncio.to_thread(kordoc_status)
        located = await asyncio.to_thread(resolve_archify, settings.ARCHIFY_DIR, settings.NODE_BIN)
        items = [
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
        ]
        # PD-12: Exclude Archify from release builds in Settings -> Document Tools.
        is_release = (
            os.environ.get("POOKA_RELEASE_BUILD") == "1" or settings.ENVIRONMENT == "production"
        )
        if not is_release:
            items.append(
                DocumentToolRead(
                    id="archify",
                    label="Archify",
                    state=_state(settings.ARCHIFY_ENABLED, located is not None),
                    enabled=settings.ARCHIFY_ENABLED,
                    installed=located is not None,
                    version=archify_version(Path(located[1])) if located else None,
                    setting="ARCHIFY_ENABLED",
                    install_target="make archify",
                )
            )
        return items
