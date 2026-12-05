"""Locate a user's installed CLI, including official GUI bundles on macOS."""

import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

_REFRESH_INTERVAL = 15.0
_last_refresh = -_REFRESH_INTERVAL
_PATH_MARKER = "__POOKA_PATH__"
_lock = threading.Lock()
_reading = False


def _installer_dirs() -> list[str]:
    """Where the official Claude Code, Codex and Antigravity installers put their binaries."""
    dirs = [Path.home() / ".local" / "bin"]
    local = os.environ.get("LOCALAPPDATA")
    if sys.platform == "win32" and local:
        dirs.append(Path(local) / "agy" / "bin")
    return [str(d) for d in dirs]


def _user_path() -> list[str]:
    """The PATH a new terminal would get, which may have changed since the app started."""
    if sys.platform == "win32":
        import winreg

        entries = []
        for root, key in (
            (winreg.HKEY_CURRENT_USER, "Environment"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        ):
            try:
                with winreg.OpenKey(root, key) as handle:
                    value, _ = winreg.QueryValueEx(handle, "Path")
            except OSError:
                continue
            entries.extend(os.path.expandvars(part) for part in str(value).split(os.pathsep))
        return entries
    shell = os.environ.get("SHELL", "")
    if not os.path.isabs(shell) or not os.access(shell, os.X_OK):
        return []
    env = {
        key: os.environ[key]
        for key in ("HOME", "USER", "LOGNAME", "SHELL", "LANG", "PATH")
        if key in os.environ
    }
    try:
        # A login shell reads the profile an installer edits; the marker skips any banner it prints.
        result = subprocess.run(
            [shell, "-ilc", f'printf "{_PATH_MARKER}%s" "$PATH"'],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            # No controlling terminal, so a profile that prompts cannot take over the developer's tty.
            start_new_session=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    _, found, value = result.stdout.rpartition(_PATH_MARKER)
    return value.strip().split(os.pathsep) if found else []


def _append_to_path(parts: list[str]) -> bool:
    with _lock:
        current = [part for part in os.environ.get("PATH", "").split(os.pathsep) if part]
        extra = []
        for part in parts:
            if (
                os.path.isabs(part)
                and part not in current
                and part not in extra
                and os.path.isdir(part)
            ):
                extra.append(part)
        if extra:
            os.environ["PATH"] = os.pathsep.join([*current, *extra])
        return bool(extra)


def _read_user_path() -> None:
    global _reading
    try:
        _append_to_path(_user_path())
    finally:
        with _lock:
            _reading = False


def refresh_search_path() -> bool:
    """Append folders that installers added after the app started. At most once every 15 seconds.

    The login shell can take seconds, so it is read on a background thread and its folders apply
    from the next lookup. The installers' own folders are checked at once.
    """
    global _last_refresh, _reading
    with _lock:
        now = time.monotonic()
        if now - _last_refresh < _REFRESH_INTERVAL:
            return False
        _last_refresh = now
        start_reader = not _reading
        _reading = True
    if start_reader:
        threading.Thread(target=_read_user_path, name="pooka-user-path", daemon=True).start()
    return _append_to_path(_installer_dirs())


def resolve_cli(command: str) -> str | None:
    executable = shutil.which(command) or (shutil.which(command) if refresh_search_path() else None)
    if executable or command != "codex" or sys.platform != "darwin":
        return executable

    # Finder doesn't load the user's shell startup files. Prefer the standalone
    # app, then the matching native binary shipped by the official VS Code extension.
    candidates = [
        root / "Codex.app/Contents/Resources/codex"
        for root in (Path.home() / "Applications", Path("/Applications"))
    ]
    arch = {"arm64": "aarch64", "x86_64": "x86_64"}.get(platform.machine())
    if arch:
        suffix = "darwin-" + ("arm64" if arch == "aarch64" else "x64")
        releases = []
        for entry in (Path.home() / ".vscode/extensions").glob(f"openai.chatgpt-*-{suffix}"):
            version = entry.name.removeprefix("openai.chatgpt-").removesuffix("-" + suffix)
            if re.fullmatch(r"\d+(?:\.\d+){2,3}", version):
                releases.append((tuple(map(int, version.split("."))), entry))
        candidates.extend(
            entry / "bin" / f"macos-{arch}" / "codex" for _, entry in sorted(releases, reverse=True)
        )
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)
