"""Connect and disconnect the device's Claude Code, Codex and Antigravity CLI accounts from the app.

POOKA starts each CLI's own sign-in command. The CLI opens the user's browser and keeps its
credentials in its usual place, so POOKA never reads or stores the tokens.
"""

import asyncio
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.core.exceptions import ExternalServiceError, ValidationError
from app.schemas.runtime import CliAccountStatus, CliEngine
from app.services.analytics import track
from app.services.protected_runtime import runner_accounts
from app.services.protected_runtime.executables import resolve_cli
from app.services.protected_runtime.installers import SCRIPTS, InstallTarget, can_install
from pipeline.runtime import ACCOUNT_VARIABLES, cli_environment

LOGIN_TIMEOUT = 600.0
_OUTPUT_LIMIT = 64 * 1024
_LOGIN_ARGS: dict[CliEngine, tuple[str, ...]] = {
    "codex": ("login",),
    "claude": ("auth", "login", "--claudeai"),
    # Google account sign-in: prints a link and reads the code the callback page shows from stdin.
    "agy": ("acp", "--login"),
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
    "agy": frozenset({"accounts.google.com"}),
}
# CLIs whose sign-in waits for a code the user pastes from the sign-in page.
_CODE_ENGINES: frozenset[CliEngine] = frozenset({"claude", "agy"})
_URL = re.compile(r"https://[^\s\"'<>\x1b]+")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_LABELS: dict[CliEngine, str] = {
    "codex": "Codex",
    "claude": "Claude Code",
    "agy": "Antigravity CLI",
}
# What the terminal button runs: the same sign-in, shown to the user in their own terminal.
_TERMINAL_ARGS: dict[CliEngine, tuple[str, ...]] = {
    "codex": ("login",),
    "claude": ("auth", "login", "--claudeai"),
    # Antigravity CLI signs in when it starts without arguments.
    "agy": (),
}


def _account_environment(engine: CliEngine, account: str | None) -> dict[str, str]:
    """The system default sign-in, or the folder of one added account."""
    environment = cli_environment()
    if account is not None:
        chosen = runner_accounts.get(engine, account)
        environment[ACCOUNT_VARIABLES[chosen.engine]] = str(runner_accounts.home(chosen))
    return environment


def _no_logout_command(engine: CliEngine) -> None:
    if engine not in _LOGOUT_ARGS:
        raise ValidationError(
            message="Antigravity CLI의 로그인 해제는 Antigravity CLI에서 직접 하세요.",
            details={"engine": engine},
        )


def _terminal_command(
    binary: str,
    args: tuple[str, ...],
    *,
    done: str = "로그인을 마쳤으면 이 창을 닫고 POOKA로 돌아가세요.",
) -> list[str]:
    """Open the platform terminal running one fixed command."""
    if sys.platform == "darwin":
        script = tempfile.NamedTemporaryFile(  # noqa: SIM115 - Terminal reads it after we return.
            "w", prefix="pooka-connect-", suffix=".command", delete=False, encoding="utf8"
        )
        with script:
            script.write(
                "#!/bin/zsh\n"
                f"rm -f {shlex.quote(script.name)}\n"
                f"{shlex.join([binary, *args])}\n"
                f"echo\necho {shlex.quote(done)}\n"
            )
        os.chmod(script.name, 0o700)
        return ["/usr/bin/open", "-a", "Terminal", script.name]
    if sys.platform == "win32":
        return ["cmd.exe", "/k", binary, *args]
    terminal = shutil.which("x-terminal-emulator") or shutil.which("gnome-terminal")
    if not terminal:
        raise ExternalServiceError(message="이 기기에서 열 수 있는 터미널을 찾지 못했습니다.")
    return [terminal, "--", binary, *args]


def _install_command(target: InstallTarget) -> list[str]:
    """Open the terminal on the bundled script, which shows the official installer and asks first."""
    if not can_install(target):
        raise ValidationError(
            message="이 운영체제에서는 앱에서 설치할 수 없습니다. 공식 안내에서 내려받으세요.",
            details={"target": target},
        )
    if sys.platform == "win32":
        script = str(SCRIPTS / "install-runner.ps1")
        return [
            "powershell.exe",
            "-NoProfile",
            "-NoExit",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            script,
            "-Runner",
            target,
        ]
    return _terminal_command(
        "/bin/sh", (str(SCRIPTS / "install-runner.sh"), target), done="이 창을 닫아도 됩니다."
    )


def _launch(command: list[str]) -> None:
    """Start a terminal command without waiting for the user to finish in it."""
    if sys.platform == "win32":
        # A new console window, started directly so no path passes through cmd.exe's `start` parsing.
        subprocess.Popen(
            command,
            env=cli_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10),
        )
        return
    subprocess.run(
        command,
        env=cli_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
        check=True,
    )


async def open_installer(target: InstallTarget) -> None:
    """Run the vendor's official installer in the user's terminal, after the user confirms there."""
    command = _install_command(target)
    try:
        await asyncio.to_thread(_launch, command)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ExternalServiceError(
            message="터미널을 열지 못했습니다. 설치 명령을 복사해 터미널에서 직접 실행하세요.",
            details={"target": target},
        ) from exc


@dataclass
class _Login:
    proc: asyncio.subprocess.Process
    workdir: str
    account: str | None = None
    state: str = "waiting"
    url: str | None = None
    detail: str | None = None
    watcher: asyncio.Task[None] | None = field(default=None, repr=False)


_LOGINS: dict[CliEngine, _Login] = {}
_STARTING: dict[CliEngine, asyncio.Lock] = {}


def sign_in_url(engine: CliEngine, output: str, *, partial: bool = False) -> str | None:
    """The vendor sign-in link in ``output``; with ``partial``, a link may still be arriving."""
    text = _ANSI.sub("", output)
    for match in _URL.finditer(text):
        if partial and match.end() == len(text):
            continue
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
                    login.url = sign_in_url(engine, output.decode(errors="replace"), partial=True)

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
        account=login.account,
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


def _busy_with_other(engine: CliEngine, account: str | None) -> None:
    """One sign-in per CLI: refuse rather than silently end another account's sign-in."""
    current = _LOGINS.get(engine)
    if current is not None and current.state == "waiting" and current.account != account:
        raise ValidationError(
            message="다른 계정의 로그인이 진행 중입니다. 그 로그인을 마치거나 취소한 뒤 다시 시도하세요.",
            details={"engine": engine},
        )


_ANY_ACCOUNT = object()


async def _cancel(engine: CliEngine, account: object = _ANY_ACCOUNT) -> None:
    """Cancel the sign-in in progress; with ``account``, only when it belongs to that account."""
    current = _LOGINS.get(engine)
    if current is not None and account is not _ANY_ACCOUNT and current.account != account:
        return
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

    async def start_login(self, engine: CliEngine, account: str | None = None) -> CliAccountStatus:
        async with _STARTING.setdefault(engine, asyncio.Lock()):
            return await self._start_login(engine, account)

    async def _start_login(self, engine: CliEngine, account: str | None) -> CliAccountStatus:
        env = _account_environment(engine, account)
        current = _LOGINS.get(engine)
        if current is not None and current.state == "waiting" and current.account == account:
            return _status(engine)
        _busy_with_other(engine, account)
        binary = _executable(engine)
        await _cancel(engine)
        workdir = tempfile.mkdtemp(prefix="pooka-login-")
        try:
            # stdin stays open: a CLI may wait for a pasted code instead of exiting at EOF.
            proc = await asyncio.create_subprocess_exec(
                binary,
                *_LOGIN_ARGS[engine],
                cwd=workdir,
                env=env,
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
        login = _Login(proc=proc, workdir=workdir, account=account)
        login.watcher = asyncio.create_task(_watch(engine, login), name=f"cli-login-{engine}")
        _LOGINS[engine] = login
        return _status(engine)

    async def submit_code(self, engine: CliEngine, code: str) -> CliAccountStatus:
        """Pass the code a sign-in page shows when it cannot return to the CLI by itself."""
        login = _LOGINS.get(engine)
        value = code.strip()
        if (
            engine not in _CODE_ENGINES
            or login is None
            or login.state != "waiting"
            or login.proc.stdin is None
            or not value
            or any(ch.isspace() for ch in value)
            or not value.isprintable()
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

    async def open_terminal(self, engine: CliEngine) -> CliAccountStatus:
        """Run the CLI's sign-in in the user's terminal, for flows that need typing there."""
        binary = _executable(engine)
        _busy_with_other(engine, None)
        await _cancel(engine)
        try:
            await asyncio.to_thread(_launch, _terminal_command(binary, _TERMINAL_ARGS[engine]))
        except (OSError, subprocess.SubprocessError) as exc:
            raise ExternalServiceError(
                message="터미널을 열지 못했습니다. 터미널에서 직접 로그인하세요.",
                details={"engine": engine},
            ) from exc
        return _status(engine)

    async def open_install_terminal(self, engine: CliEngine) -> CliAccountStatus:
        _busy_with_other(engine, None)
        await _cancel(engine, None)
        await open_installer(engine)
        return _status(engine)

    async def cancel_login(self, engine: CliEngine) -> CliAccountStatus:
        await _cancel(engine)
        return _status(engine)

    async def logout(self, engine: CliEngine, account: str | None = None) -> CliAccountStatus:
        _no_logout_command(engine)
        env = _account_environment(engine, account)
        binary = _executable(engine)
        await _cancel(engine, account)
        with tempfile.TemporaryDirectory(prefix="pooka-logout-") as cwd:
            proc = await asyncio.create_subprocess_exec(
                binary,
                *_LOGOUT_ARGS[engine],
                cwd=cwd,
                env=env,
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
