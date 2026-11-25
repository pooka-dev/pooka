"""DiagramService — native diagrams (Archify) rendered into conversation workspaces."""

import asyncio
import json
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.diagram.errors import DiagramSpecError, DiagramUnavailableError
from app.services.diagram.runner import ArchifyCli, resolve_archify
from app.services.diagram.spec import (
    DIAGRAM_TYPES,
    build_reference,
    collect_warnings,
    diagram_name,
    format_failure,
    load_example,
    prepare_spec,
)
from app.services.storage_budget import reserve_bytes

logger = logging.getLogger(__name__)

# Each render is a short Node process (~0.3 s, ~120 MB); cap them per worker.
_MAX_CONCURRENT_RENDERS = 2
SPEC_SUFFIX = ".archify.json"


@dataclass
class DiagramRender:
    """Outcome of one ``render`` call, formatted for the model."""

    ok: bool
    message: str
    html: str | None = None
    svg: str | None = None
    warnings: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


class DiagramService:
    """Render Archify diagrams with ``deliver`` and ``export-svg`` (no browser needed)."""

    def __init__(
        self,
        *,
        located: tuple[str, Path] | None,
        timeout: float,
        quality: str,
        home: Path,
    ) -> None:
        self.quality = quality
        self._cli = (
            ArchifyCli(located[0], located[1], timeout=timeout, home=home) if located else None
        )
        self._slots = asyncio.Semaphore(_MAX_CONCURRENT_RENDERS)

    @property
    def available(self) -> bool:
        return self._cli is not None

    def _require_cli(self) -> ArchifyCli:
        if self._cli is None:
            raise DiagramUnavailableError(
                message="The diagram renderer is not installed on this server. Install Node.js 18+ "
                "and run `make archify` (or set ARCHIFY_DIR), then restart the backend."
            )
        return self._cli

    # ------------------------------------------------------------- reference

    def reference(self, diagram_type: str) -> str:
        cli = self._require_cli()
        if diagram_type not in DIAGRAM_TYPES:
            raise DiagramSpecError(
                message=f"Unknown diagram type '{diagram_type}'. Choose one of: "
                + ", ".join(DIAGRAM_TYPES)
            )
        return build_reference(cli.package_dir, diagram_type)

    @staticmethod
    def saved_spec(workspace: Path, name: str) -> str:
        """The spec a diagram was last rendered from, for revisions in later turns."""
        stem = diagram_name(name)
        path = workspace / f"{stem}{SPEC_SUFFIX}"
        if not path.is_file() or path.is_symlink():
            raise DiagramSpecError(message=f"No saved diagram named '{stem}' in this conversation.")
        return path.read_text(encoding="utf-8")

    # ---------------------------------------------------------------- render

    async def render(
        self,
        workspace: Path,
        diagram_type: str,
        spec: Any,
        name: str,
        title: str | None = None,
    ) -> DiagramRender:
        """Validate and render ``spec``; on success the workspace holds ``<name>.html``/``.svg``."""
        cli = self._require_cli()
        if diagram_type not in DIAGRAM_TYPES:
            raise DiagramSpecError(
                message=f"Unknown diagram type '{diagram_type}'. Choose one of: "
                + ", ".join(DIAGRAM_TYPES)
            )
        stem = diagram_name(name)
        example_version = load_example(cli.package_dir, diagram_type).get("schema_version")
        prepared, removed = prepare_spec(
            spec,
            diagram_type=diagram_type,
            name=stem,
            title=title,
            quality=self.quality,
            schema_version=example_version if isinstance(example_version, int) else None,
        )

        workspace.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".tmp-diagram-", dir=workspace))
        try:
            spec_path = tmp / "spec.json"
            spec_path.write_text(
                json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            html, svg = f"{stem}.html", f"{stem}.svg"
            quality = ["--quality", self.quality]
            async with self._slots:
                delivered = await cli.run(
                    ["deliver", diagram_type, spec_path.name, html, "--json", *quality], cwd=tmp
                )
                if not delivered.ok or not (tmp / html).is_file():
                    return self._failed(delivered, removed)
                exported = await cli.run(
                    [
                        "export-svg",
                        diagram_type,
                        spec_path.name,
                        svg,
                        "--theme",
                        "light",
                        "--json",
                        *quality,
                    ],
                    cwd=tmp,
                )
            has_svg = exported.ok and (tmp / svg).is_file()
            if not has_svg:
                logger.warning(
                    "archify export-svg failed: %s", (exported.stderr or exported.stdout)[:300]
                )
            with reserve_bytes(0):
                pass  # Outputs already count towards usage in the adjacent staging directory.
            # Publish atomically: readers never see a half-written file.
            os.replace(tmp / html, workspace / html)
            if has_svg:
                os.replace(tmp / svg, workspace / svg)
            os.replace(spec_path, workspace / f"{stem}{SPEC_SUFFIX}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        logger.info("archify %s → %s", diagram_type, html)
        return DiagramRender(
            ok=True,
            message="rendered",
            html=html,
            svg=svg if has_svg else None,
            warnings=collect_warnings(delivered.receipt),
            removed=removed,
        )

    def _failed(self, result: Any, removed: list[str]) -> DiagramRender:
        if result.timed_out:
            message = (
                f"The renderer timed out after {self._require_cli().timeout:.0f}s. "
                "Simplify the diagram or split it."
            )
        else:
            message = format_failure(result.receipt, result.stderr or result.stdout)
        return DiagramRender(ok=False, message=message, removed=removed)


@lru_cache
def get_diagram_service() -> DiagramService:
    located = resolve_archify(settings.ARCHIFY_DIR, settings.NODE_BIN)
    if located is None and settings.ARCHIFY_ENABLED:
        logger.warning(
            "Archify not found (NODE_BIN=%s, ARCHIFY_DIR=%s). Diagram tools are disabled — "
            "install Node.js 18+ and run `make archify`.",
            settings.NODE_BIN,
            settings.ARCHIFY_DIR or "<backend/.bin/archify>",
        )
    return DiagramService(
        located=located,
        timeout=settings.ARCHIFY_TIMEOUT_SECONDS,
        quality=settings.ARCHIFY_QUALITY,
        home=settings.OFFICE_WORKSPACE_DIR / ".archify-home",
    )
