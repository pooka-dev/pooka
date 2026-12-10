"""Run the Archify CLI (Node.js) as a sandboxed subprocess."""

import asyncio
import contextlib
import json
import os
import shutil
import signal
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.diagram.errors import DiagramUnavailableError

# backend/.bin/archify — where `make archify` installs the pinned package.
_LOCAL_DIR = Path(__file__).resolve().parents[3] / ".bin" / "archify"
_ENTRY = Path("bin") / "archify.mjs"

_FIXED_ENV = {
    # No background update checks and no browser: deliver/export-svg render
    # without Chrome, and the browser-based gates (finalize, browser-check,
    # captures) are not used on the server.
    "ARCHIFY_UPDATE_CHECK_DISABLED": "1",
    "ARCHIFY_CHROME": "/nonexistent",
    "NODE_OPTIONS": "--max-old-space-size=512",
    "NO_COLOR": "1",
}
# Only these variables of the server's environment reach Node — API keys and
# database credentials never do.
_PASSTHROUGH_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "SystemRoot", "WINDIR")


def resolve_archify(configured_dir: str, node_bin: str) -> tuple[str, Path] | None:
    """Locate ``node`` and the Archify package; None when either is missing."""
    if os.sep in node_bin or node_bin.startswith("."):
        node_path = Path(node_bin).expanduser()
        node = str(node_path) if node_path.is_file() and os.access(node_path, os.X_OK) else None
    else:
        node = shutil.which(node_bin)
    if node is None:
        return None
    for candidate in (Path(configured_dir).expanduser() if configured_dir else None, _LOCAL_DIR):
        if candidate is not None and (candidate / _ENTRY).is_file():
            return node, candidate.resolve()
    return None


def archify_version(package_dir: Path) -> str | None:
    """The installed package's own version, read from its package.json without running Node."""
    try:
        version = json.loads((package_dir / "package.json").read_text("utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version[:40] if isinstance(version, str) and version else None


@dataclass
class ArchifyResult:
    """Outcome of one Archify invocation."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return not self.timed_out and self.exit_code == 0

    @property
    def receipt(self) -> dict[str, Any] | None:
        """The ``--json`` receipt Archify prints on stdout."""
        text = self.stdout.strip()
        start = text.find("{")
        if start == -1:
            return None
        try:
            data = json.loads(text[start:])
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None


class ArchifyCli:
    """Thin async wrapper around ``node <archify>/bin/archify.mjs``."""

    def __init__(self, node: str, package_dir: Path, *, timeout: float, home: Path) -> None:
        self.node = node
        self.package_dir = package_dir
        self.timeout = timeout
        self.home = home

    def _env(self, tmpdir: Path) -> dict[str, str]:
        env = {k: os.environ[k] for k in _PASSTHROUGH_ENV if k in os.environ}
        env.update(_FIXED_ENV)
        self.home.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(self.home)
        env["TMPDIR"] = env["TMP"] = env["TEMP"] = str(tmpdir)
        return env

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process) -> None:
        if os.name == "posix":
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=5)

    async def run(self, args: list[str], *, cwd: Path) -> ArchifyResult:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.node,
                str(self.package_dir / _ENTRY),
                *args,
                cwd=str(cwd),
                env=self._env(cwd),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=os.name == "posix",  # own process group → killpg reaches children
            )
        except OSError as e:
            raise DiagramUnavailableError(
                message=f"Could not start the diagram renderer: {e}", details={"node": self.node}
            ) from e
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self.timeout)
        except TimeoutError:
            await self._kill(proc)
            return ArchifyResult(exit_code=-1, stdout="", stderr="", timed_out=True)
        except asyncio.CancelledError:
            await asyncio.shield(self._kill(proc))
            raise
        return ArchifyResult(
            exit_code=proc.returncode if proc.returncode is not None else -1,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
        )
