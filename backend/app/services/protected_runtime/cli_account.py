"""Connect and disconnect the device's Claude Code and Codex accounts from the app.

POOKA starts each CLI's own sign-in command. The CLI opens the user's browser and keeps its
credentials in its usual place, so POOKA never reads or stores the tokens.
"""

import asyncio
import os
import re
import shutil
import signal
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.core.exceptions import ExternalServiceError, ValidationError
from app.schemas.runtime import CliAccountStatus, CliEngine
from app.services.analytics import track
from app.services.protected_runtime.executables import resolve_cli
from pipeline.runtime import cli_environment

LOGIN_TIMEOUT = 600.0
_OUTPUT_LIMIT = 64 * 1024
_LOGIN_ARGS: dict[CliEngine, tuple[str, ...]] = {
    "codex": ("login",),
    "claude": ("auth", "login", "--claudeai"),
}
_LOGOUT_ARGS: dict[CliEngine, tuple[str, ...]] = {
    "codex": ("logout",),
    "claude": ("auth", "logout"),
}
# The sign-in page link is shown only when it points at the vendor's own sign-in host.
_SIGN_IN_HOSTS: dict[CliEngine, frozenset[str]] = {
    "codex": frozenset({"auth.openai.com"}),
    "claude": frozenset(
        {"claude.ai", "claude.com", "platform.claude.com", "console.anthropic.com"}
    ),
}
_URL = re.compile(r"https://[^\s\"'<>\x1b]+")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_LABELS: dict[CliEngine, str] = {"codex": "Codex", "claude": "Claude Code"}


@dataclass
class _Login:
    proc: asyncio.subprocess.Process
    workdir: str
    state: str = "waiting"
    url: str | None = None
    detail: str | None = None
    watcher: asyncio.Task[None] | None = field(default=None, repr=False)


_LOGINS: dict[CliEngine, _Login] = {}
_STARTING: dict[CliEngine, asyncio.Lock] = {}


def sign_in_url(engine: CliEngine, output: str) -> str | None:
    for match in _URL.finditer(_ANSI.sub("", output)):
        url = match.group(0).rstrip(".,;)")
        parts = urlsplit(url)
        if parts.hostname in _SIGN_IN_HOSTS[engine] and not parts.username and not parts.password:
            return url
    return None


def _kill(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with suppress(ProcessLookupError):
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
                return
            except PermissionError:
                pass
        proc.kill()


async def _watch(engine: CliEngine, login: _Login) -> None:
    assert login.proc.stdout is not None
    output = bytearray()

    async def read() -> None:
        assert login.proc.stdout is not None
        while chunk := await login.proc.stdout.read(4096):
            if len(output) < _OUTPUT_LIMIT:
                output.extend(chunk[: _OUTPUT_LIMIT - len(output)])
                if login.url is None:
                    login.url = sign_in_url(engine, output.decode(errors="replace"))

    reader = asyncio.create_task(read())
    try:
        async with asyncio.timeout(LOGIN_TIMEOUT):
            code = await login.proc.wait()
        # A browser helper may inherit the pipe; stop reading shortly after the CLI exits.
        with suppress(TimeoutError):
            await asyncio.wait_for(asyncio.shield(reader), 1)
        if code == 0:
            login.state = "connected"
            track("runner_connected", engine=engine)
        else:
            login.state = "failed"
            login.detail = f"{_LABELS[engine]} 로그인을 마치지 못했습니다. 다시 연결하세요."
    except TimeoutError:
        _kill(login.proc)
        login.state = "failed"
        login.detail = "로그인 시간이 지났습니다. 다시 연결하세요."
    except asyncio.CancelledError:
        _kill(login.proc)
        raise
    finally:
        reader.cancel()
        with suppress(ProcessLookupError, asyncio.CancelledError):
            await login.proc.wait()
        shutil.rmtree(login.workdir, ignore_errors=True)


def _status(engine: CliEngine) -> CliAccountStatus:
    login = _LOGINS.get(engine)
    if login is None:
        return CliAccountStatus(engine=engine, state="idle")
    return CliAccountStatus(
        engine=engine,
        state=login.state,  # type: ignore[arg-type]
        url=login.url if login.state == "waiting" else None,
        detail=login.detail,
    )


def _executable(engine: CliEngine) -> str:
    path = resolve_cli(engine)
    if not path:
        raise ValidationError(
            message=f"{_LABELS[engine]}를 찾을 수 없습니다. 공식 CLI를 설치한 뒤 다시 점검하세요.",
            details={"engine": engine},
        )
    return path


async def _cancel(engine: CliEngine) -> None:
    login = _LOGINS.pop(engine, None)
    if login is None:
        return
    _kill(login.proc)
    if login.watcher is not None:
        login.watcher.cancel()
        with suppress(asyncio.CancelledError):
            await login.watcher


class CliAccountService:
    """Device-wide sign-in for the installed CLIs; one sign-in per CLI at a time."""

    def status(self, engine: CliEngine) -> CliAccountStatus:
        return _status(engine)

    async def start_login(self, engine: CliEngine) -> CliAccountStatus:
        async with _STARTING.setdefault(engine, asyncio.Lock()):
            return await self._start_login(engine)

    async def _start_login(self, engine: CliEngine) -> CliAccountStatus:
        current = _LOGINS.get(engine)
        if current is not None and current.state == "waiting":
            return _status(engine)
        binary = _executable(engine)
        await _cancel(engine)
        workdir = tempfile.mkdtemp(prefix="pooka-login-")
        try:
            # stdin stays open: a CLI may wait for a pasted code instead of exiting at EOF.
            proc = await asyncio.create_subprocess_exec(
                binary,
                *_LOGIN_ARGS[engine],
                cwd=workdir,
                env=cli_environment(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=os.name == "posix",
            )
        except OSError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise ExternalServiceError(
                message=f"{_LABELS[engine]} 로그인을 시작하지 못했습니다.",
                details={"engine": engine},
            ) from exc
        login = _Login(proc=proc, workdir=workdir)
        login.watcher = asyncio.create_task(_watch(engine, login), name=f"cli-login-{engine}")
        _LOGINS[engine] = login
        return _status(engine)

    async def submit_code(self, engine: CliEngine, code: str) -> CliAccountStatus:
        """Pass the code a sign-in page shows when it cannot return to the CLI by itself."""
        login = _LOGINS.get(engine)
        value = code.strip()
        if (
            engine != "claude"
            or login is None
            or login.state != "waiting"
            or login.proc.stdin is None
            or not value
            or any(ch.isspace() for ch in value)
        ):
            raise ValidationError(
                message="로그인 코드를 보낼 수 없습니다. 연결을 다시 시작하세요.",
                details={"engine": engine},
            )
        try:
            login.proc.stdin.write(value.encode() + b"\n")
            await login.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise ValidationError(
                message="로그인 코드를 보낼 수 없습니다. 연결을 다시 시작하세요.",
                details={"engine": engine},
            ) from exc
        return _status(engine)

    async def cancel_login(self, engine: CliEngine) -> CliAccountStatus:
        await _cancel(engine)
        return _status(engine)

    async def logout(self, engine: CliEngine) -> CliAccountStatus:
        binary = _executable(engine)
        await _cancel(engine)
        with tempfile.TemporaryDirectory(prefix="pooka-logout-") as cwd:
            proc = await asyncio.create_subprocess_exec(
                binary,
                *_LOGOUT_ARGS[engine],
                cwd=cwd,
                env=cli_environment(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=os.name == "posix",
            )
            try:
                async with asyncio.timeout(15):
                    code = await proc.wait()
            except TimeoutError:
                code = None
            finally:
                _kill(proc)
                with suppress(ProcessLookupError):
                    await proc.wait()
        if code != 0:
            raise ExternalServiceError(
                message=f"{_LABELS[engine]} 연결을 해제하지 못했습니다. 다시 점검하세요.",
                details={"engine": engine},
            )
        return _status(engine)


async def stop_cli_logins() -> None:
    for engine in list(_LOGINS):
        await _cancel(engine)
