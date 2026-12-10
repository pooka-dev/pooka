"""Run the officecli binary as a sandboxed subprocess."""

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.office.errors import OfficeUnavailableError

logger = logging.getLogger(__name__)

_LOCAL_BIN = Path(__file__).resolve().parents[3] / ".bin" / "officecli"

# Disable updates and resident mode so each command saves before returning.
_FIXED_ENV = {
    "OFFICECLI_SKIP_UPDATE": "1",
    "OFFICECLI_NO_AUTO_INSTALL": "1",
    "OFFICECLI_NO_AUTO_RESIDENT": "1",
    "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
}
# Allowlist the child environment; OFFICECLI_MMDC would enable browser rendering.
_PASSTHROUGH_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "SystemRoot", "WINDIR")


def resolve_binary(configured: str) -> str | None:
    """Locate officecli: an explicit path, PATH lookup, then backend/.bin."""
    if os.sep in configured or configured.startswith("."):
        path = Path(configured).expanduser()
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    found = shutil.which(configured)
    if found:
        return found
    if _LOCAL_BIN.is_file() and os.access(_LOCAL_BIN, os.X_OK):
        return str(_LOCAL_BIN)
    return None


_VERSION = re.compile(r"v?(\d+(?:\.\d+){1,3}[\w.+-]*)")


async def officecli_version(binary: str) -> str | None:
    """The version officecli reports, read with the same fixed environment as real runs."""
    with tempfile.TemporaryDirectory(prefix="officecli-version-") as tmp:
        try:
            result = await OfficeCli(binary, timeout=5.0, home=Path(tmp)).run(
                ["--version"], cwd=Path(tmp)
            )
        except OfficeUnavailableError:
            return None
    if not result.ok:
        return None
    match = _VERSION.search(result.stdout.strip().splitlines()[0] if result.stdout.strip() else "")
    return match[1][:40] if match else None


@dataclass
class OfficeResult:
    """Outcome of one officecli invocation."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        # 0 = landed, 2 = landed with warnings (see `officecli help`).
        return not self.timed_out and self.exit_code in (0, 2)

    @property
    def envelope(self) -> dict[str, Any] | None:
        """The parsed ``--json`` envelope, when the command printed one."""
        text = self.stdout.strip()
        if not text.startswith("{"):
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None


class OfficeCli:
    """Thin async wrapper around the officecli executable."""

    def __init__(self, binary: str, *, timeout: float, home: Path) -> None:
        self.binary = binary
        self.timeout = timeout
        self.home = home

    def _env(self, tmpdir: Path | None) -> dict[str, str]:
        env = {k: os.environ[k] for k in _PASSTHROUGH_ENV if k in os.environ}
        env.update(_FIXED_ENV)
        # Redirect OfficeCLI's config and state to a dedicated home.
        self.home.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(self.home)
        env["OFFICECLI_STATE_DIR"] = str(self.home / "state")
        # Keep generated scratch files inside the per-run cleanup directory.
        if tmpdir is not None:
            env["TMPDIR"] = env["TMP"] = env["TEMP"] = str(tmpdir)
        return env

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process) -> None:
        """Kill officecli and anything it started (browsers, mmdc)."""
        if os.name == "posix":
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=5)

    async def run(
        self,
        args: list[str],
        *,
        cwd: Path,
        tmpdir: Path | None = None,
        timeout: float | None = None,
    ) -> OfficeResult:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.binary,
                *args,
                cwd=str(cwd),
                env=self._env(tmpdir),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=os.name == "posix",  # own process group → killpg reaches children
            )
        except OSError as e:
            raise OfficeUnavailableError(
                message=f"Could not start officecli: {e}", details={"binary": self.binary}
            ) from e
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout or self.timeout
            )
        except TimeoutError:
            await self._kill(proc)
            return OfficeResult(exit_code=-1, stdout="", stderr="", timed_out=True)
        except asyncio.CancelledError:
            await asyncio.shield(self._kill(proc))
            raise
        return OfficeResult(
            exit_code=proc.returncode if proc.returncode is not None else -1,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
        )
