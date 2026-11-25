"""OfficeService — the one entry point the rest of the app uses for documents."""

import asyncio
import contextlib
import logging
import os
import shutil
import tempfile
import uuid
import weakref
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.services.storage_budget import StorageFull, reserve_bytes

try:  # POSIX: serialize officecli runs across worker processes too
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]
from app.services.office.cli import OfficeCli, OfficeResult, resolve_binary
from app.services.office.errors import OfficeArgumentError, OfficeUnavailableError
from app.services.office.guard import ArgumentGuard, safe_workspace_name
from app.services.office.workspace import WorkspaceFile, WorkspaceManager

logger = logging.getLogger(__name__)

# Applied to every rendered preview. The preview HTML is OfficeCLI's own
# renderer output, but the document it renders may come from an untrusted
# upload, so it runs in an opaque-origin sandbox that cannot reach the app or
# make network requests beyond the renderer's KaTeX/font CDNs.
PREVIEW_CSP = "; ".join(
    [
        "sandbox allow-scripts",
        "default-src 'none'",
        "script-src 'unsafe-inline' https://d.officecli.ai",
        "style-src 'unsafe-inline' https://d.officecli.ai https://fonts.googleapis.com",
        "font-src data: https://d.officecli.ai https://fonts.gstatic.com",
        "img-src data: blob:",
        "media-src data: blob:",
        "connect-src 'none'",
        "form-action 'none'",
        "base-uri 'none'",
        "frame-ancestors 'self'",
    ]
)

_TEXT_EXTRACT_MAX_CHARS = 60_000
_MAX_CONCURRENT_RENDERS = 2
_MAX_CONCURRENT_EXTRACTS = 2
_EXTRACT_TIMEOUT_SECONDS = 30.0


@dataclass
class OfficeRun:
    """A command's outcome, formatted for the model."""

    ok: bool
    output: str
    result: OfficeResult


class OfficeService:
    """Run officecli inside conversation workspaces."""

    def __init__(
        self,
        *,
        binary: str | None,
        workspace_root: Path,
        timeout: float,
        max_output_chars: int,
        allow_remote: bool,
        max_file_bytes: int,
    ) -> None:
        self.binary = binary
        self.workspaces = WorkspaceManager(workspace_root)
        self.max_output_chars = max_output_chars
        self.allow_remote = allow_remote
        self.max_file_bytes = max_file_bytes
        self._cli = (
            OfficeCli(binary, timeout=timeout, home=workspace_root / ".officecli-home")
            if binary
            else None
        )
        # Commands on one workspace run one at a time: without resident mode
        # every command rewrites the file, so overlapping writes would race.
        # Weak maps: an entry lives only while someone holds or waits on it.
        self._locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        # Previews render from a snapshot outside the workspace lock, so a slow
        # render never stalls the agent; one render per document version, and
        # a few at a time per process.
        self._render_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )
        self._render_slots = asyncio.Semaphore(_MAX_CONCURRENT_RENDERS)
        self._extract_slots = asyncio.Semaphore(_MAX_CONCURRENT_EXTRACTS)

    # ---------------------------------------------------------------- status

    @property
    def available(self) -> bool:
        return self._cli is not None

    def _require_cli(self) -> OfficeCli:
        if self._cli is None:
            raise OfficeUnavailableError(
                message="officecli is not installed on this server. Run `make officecli` "
                "(or set OFFICECLI_BIN) and restart the backend."
            )
        return self._cli

    def _lock(self, workspace: Path) -> asyncio.Lock:
        key = str(workspace)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    @contextlib.asynccontextmanager
    async def _workspace_lock(self, workspace: Path) -> AsyncIterator[None]:
        """One officecli run per workspace — in this process and across workers.

        Without resident mode every command rewrites the document, so two
        overlapping runs (a second tab, another worker) would corrupt it.
        """
        async with self._lock(workspace):
            if fcntl is None:
                yield
                return
            workspace.mkdir(parents=True, exist_ok=True)
            fd = os.open(workspace / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
            try:
                while True:  # non-blocking polling keeps cancellation safe
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        await asyncio.sleep(0.05)
                try:
                    yield
                finally:
                    fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    # ------------------------------------------------------------- workspace

    def workspace_for(self, conversation_id: object) -> Path:
        return self.workspaces.path_for(conversation_id)

    def existing_workspace(self, conversation_id: object) -> Path:
        return self.workspaces.path_for(conversation_id, create=False)

    def delete_workspace(self, conversation_id: object) -> None:
        """Remove a conversation's documents (called when it is deleted)."""
        try:
            path = self.workspaces.path_for(conversation_id, create=False)
        except Exception:
            return
        shutil.rmtree(path, ignore_errors=True)

    def list_files(self, workspace: Path) -> list[WorkspaceFile]:
        return self.workspaces.list_files(workspace)

    def resolve_file(self, workspace: Path, name: str) -> Path:
        return self.workspaces.resolve_file(workspace, name)

    def import_file(self, workspace: Path, filename: str, data: bytes) -> str:
        return self.workspaces.add_file(workspace, filename, data)

    # -------------------------------------------------------------- commands

    def _redact(self, text: str, workspace: Path) -> str:
        """Hide server paths: the model only ever sees workspace-relative names."""
        for root in {str(workspace.resolve()), str(workspace.absolute()), str(workspace)}:
            text = text.replace(root + "/", "").replace(root, ".")
        return text

    def _format(self, result: OfficeResult, workspace: Path) -> str:
        if result.timed_out:
            return f"officecli timed out after {self._require_cli().timeout:.0f}s. Split the work into smaller steps."
        parts = [result.stdout.strip()]
        if result.stderr.strip():
            parts.append(f"[stderr]\n{result.stderr.strip()}")
        text = self._redact("\n".join(p for p in parts if p), workspace) or "(no output)"
        if not result.ok:
            text = f"[exit code {result.exit_code}]\n{text}"
        if len(text) > self.max_output_chars:
            omitted = len(text) - self.max_output_chars
            text = (
                text[: self.max_output_chars]
                + f"\n… [{omitted} more characters truncated — narrow the query, e.g. --max-lines, "
                "--start/--end, a path, or --range]"
            )
        return text

    async def run(self, workspace: Path, args: list[str]) -> OfficeRun:
        """Validate and run one officecli command inside ``workspace``."""
        cli = self._require_cli()
        guard = ArgumentGuard(workspace, allow_remote=self.allow_remote)
        args = guard.check(list(args))
        workspace.mkdir(parents=True, exist_ok=True)
        async with self._workspace_lock(workspace):
            tmp = workspace / f".tmp-{uuid.uuid4().hex}"
            tmp.mkdir()
            try:
                snapshot = self._snapshot(workspace, guard, tmp)
                try:
                    if guard.mutates:
                        with reserve_bytes(0):
                            pass
                    result = await cli.run(args, cwd=workspace, tmpdir=tmp)
                    if guard.mutates:
                        with reserve_bytes(0):
                            pass
                except (asyncio.CancelledError, StorageFull):
                    self._restore(workspace, guard, snapshot)
                    raise
                if result.timed_out:
                    self._restore(workspace, guard, snapshot)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        logger.info("officecli %s → exit %s", args[0], result.exit_code)
        return OfficeRun(ok=result.ok, output=self._format(result, workspace), result=result)

    @staticmethod
    def _snapshot(workspace: Path, guard: ArgumentGuard, tmp: Path) -> Path | None:
        """Copy the document before a write, so a killed run cannot leave it half-saved."""
        if not guard.mutates or not guard.document:
            return None
        doc = workspace / guard.document
        if not doc.is_file() or doc.is_symlink():
            return None
        backup = tmp / "snapshot"
        shutil.copy2(doc, backup)
        return backup

    @staticmethod
    def _restore(workspace: Path, guard: ArgumentGuard, snapshot: Path | None) -> None:
        if snapshot is not None and guard.document and snapshot.exists():
            os.replace(snapshot, workspace / guard.document)
            logger.warning("officecli run interrupted; restored %s", guard.document)
        elif guard.mutates and guard.document:
            (workspace / guard.document).unlink(missing_ok=True)

    # --------------------------------------------------------------- preview

    async def render_preview(self, workspace: Path, name: str) -> str:
        """Render a document to standalone HTML (cached until the file changes).

        A workspace ``.html`` file (e.g. an Archify diagram viewer) is already
        standalone: it is returned as is, under the same sandboxing CSP.
        """
        path = self.resolve_file(workspace, name)
        if path.suffix.lower() == ".html":
            if path.stat().st_size > self.max_file_bytes:
                raise OfficeArgumentError(message="File is too large to preview.")
            return inject_csp(path.read_text(encoding="utf-8", errors="replace"))
        cli = self._require_cli()
        safe_workspace_name(name, extensions={".docx", ".xlsx", ".pptx"})
        if path.stat().st_size > self.max_file_bytes:
            raise OfficeArgumentError(message="Document is too large to preview.")

        cache = self.workspaces.preview_cache_path(workspace, name)
        if cache.exists():
            return inject_csp(cache.read_text(encoding="utf-8", errors="replace"))

        render_lock = self._render_locks.get(str(cache))
        if render_lock is None:
            render_lock = asyncio.Lock()
            self._render_locks[str(cache)] = render_lock
        async with render_lock:
            if cache.exists():  # rendered while we waited
                return inject_csp(cache.read_text(encoding="utf-8", errors="replace"))
            scratch = Path(tempfile.mkdtemp(prefix="render-", dir=cache.parent))
            try:
                # Snapshot under the workspace lock (a quick copy), so the render
                # never reads a file the agent is rewriting — and never blocks it.
                async with self._workspace_lock(workspace):
                    shutil.copy2(path, scratch / name)
                async with self._render_slots:
                    result = await cli.run(
                        ["view", name, "html", "-o", "preview.html"], cwd=scratch, tmpdir=scratch
                    )
                rendered = scratch / "preview.html"
                if not result.ok or not rendered.exists():
                    raise OfficeUnavailableError(
                        message="Could not render a preview of this document.",
                        details={
                            "output": self._redact(result.stderr or result.stdout, scratch)[:500]
                        },
                    )
                with reserve_bytes(0):
                    os.replace(rendered, cache)
                self.workspaces.drop_stale_previews(workspace, name, keep=cache)
            finally:
                shutil.rmtree(scratch, ignore_errors=True)
        return inject_csp(cache.read_text(encoding="utf-8", errors="replace"))

    # ---------------------------------------------------------- text extract

    async def extract_text(self, data: bytes, filename: str) -> str | None:
        """Plain-text view of an Office file (used to give uploads to the model)."""
        if self._cli is None:
            return None
        suffix = Path(filename).suffix.lower()
        if suffix not in {".docx", ".xlsx", ".pptx"}:
            return None
        if len(data) > self.max_file_bytes:
            return None
        # Bounded: uploads run this on the request path, so cap concurrency
        # and time rather than starting one .NET process per upload.
        async with self._extract_slots:
            with tempfile.TemporaryDirectory(prefix="officecli-extract-") as tmp:
                target = Path(tmp) / f"upload{suffix}"
                target.write_bytes(data)
                result = await self._cli.run(
                    ["view", target.name, "text", "--max-lines", "2000"],
                    cwd=Path(tmp),
                    tmpdir=Path(tmp),
                    timeout=_EXTRACT_TIMEOUT_SECONDS,
                )
        if not result.ok:
            return None
        text = result.stdout.strip()
        return text[:_TEXT_EXTRACT_MAX_CHARS] if text else None


def inject_csp(html: str) -> str:
    """Add the preview CSP as a <meta> tag too (defence in depth for srcdoc use)."""
    meta_csp = PREVIEW_CSP.replace("sandbox allow-scripts; ", "").replace(
        "; frame-ancestors 'self'", ""
    )
    meta = f'<meta http-equiv="Content-Security-Policy" content="{meta_csp}">'
    lower = html[:2000].lower()
    idx = lower.find("<head>")
    if idx != -1:
        return html[: idx + 6] + meta + html[idx + 6 :]
    return meta + html


@lru_cache
def get_office_service() -> OfficeService:
    binary = resolve_binary(settings.OFFICECLI_BIN)
    if binary is None:
        logger.warning(
            "officecli not found (OFFICECLI_BIN=%s). Document tools are disabled — run `make officecli`.",
            settings.OFFICECLI_BIN,
        )
    return OfficeService(
        binary=binary,
        workspace_root=settings.OFFICE_WORKSPACE_DIR,
        timeout=settings.OFFICECLI_TIMEOUT_SECONDS,
        max_output_chars=settings.OFFICE_MAX_OUTPUT_CHARS,
        allow_remote=settings.OFFICE_ALLOW_REMOTE_RESOURCES,
        max_file_bytes=settings.OFFICE_MAX_FILE_MB * 1024 * 1024,
    )
