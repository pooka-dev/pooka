"""Run the officecli binary as a sandboxed subprocess."""

import asyncio
import contextlib
import json
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.office.errors import OfficeUnavailableError

logger = logging.getLogger(__name__)

# backend/.bin/officecli — where `make officecli` installs the pinned build.
_LOCAL_BIN = Path(__file__).resolve().parents[3] / ".bin" / "officecli"

# Server-side defaults, mirroring what `officecli mcp` sets for itself:
# no background update checks, no self-install, no resident processes (every
# command opens, edits and saves the file, so other readers always see it).
_FIXED_ENV = {
    "OFFICECLI_SKIP_UPDATE": "1",
    "OFFICECLI_NO_AUTO_INSTALL": "1",
    "OFFICECLI_NO_AUTO_RESIDENT": "1",
    "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
}
# Only these variables of the server's environment reach the child process —
# API keys and database credentials never do.
_PASSTHROUGH_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "TMPDIR", "OFFICECLI_MMDC")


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

    def _env(self) -> dict[str, str]:
        env = {k: os.environ[k] for k in _PASSTHROUGH_ENV if k in os.environ}
        env.update(_FIXED_ENV)
        # officecli keeps config/state under $HOME/.officecli; keep it out of
        # the real home directory and away from the workspaces.
        self.home.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(self.home)
        env["OFFICECLI_STATE_DIR"] = str(self.home / "state")
        return env

    async def run(self, args: list[str], *, cwd: Path, stdin: bytes | None = None) -> OfficeResult:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.binary,
                *args,
                cwd=str(cwd),
                env=self._env(),
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            raise OfficeUnavailableError(
                message=f"Could not start officecli: {e}", details={"binary": self.binary}
            ) from e
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(stdin), timeout=self.timeout)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            with contextlib.suppress(Exception):
                await proc.wait()
            return OfficeResult(exit_code=-1, stdout="", stderr="", timed_out=True)
        except asyncio.CancelledError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            raise
        return OfficeResult(
            exit_code=proc.returncode if proc.returncode is not None else -1,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
        )
