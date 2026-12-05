"""Official installers for the chat runners and ego lite, and the bundled scripts that run them.

The scripts only call the vendor's own installer. The user sees the command and confirms it
in their terminal before anything is downloaded.
"""

import sys
from pathlib import Path
from typing import Literal

InstallTarget = Literal["claude", "codex", "agy", "ego-lite"]
Platform = Literal["macos", "linux", "windows"]

SCRIPTS = Path(__file__).with_name("runner_install")

# (POSIX installer, its shell, PowerShell installer or None, platforms with an installer)
_INSTALLERS: dict[InstallTarget, tuple[str, str, str | None, frozenset[Platform]]] = {
    "claude": (
        "https://claude.ai/install.sh",
        "bash",
        "https://claude.ai/install.ps1",
        frozenset({"macos", "linux", "windows"}),
    ),
    "codex": (
        "https://chatgpt.com/codex/install.sh",
        "sh",
        "https://chatgpt.com/codex/install.ps1",
        frozenset({"macos", "linux", "windows"}),
    ),
    "agy": (
        "https://antigravity.google/cli/install.sh",
        "bash",
        "https://antigravity.google/cli/install.ps1",
        frozenset({"macos", "linux", "windows"}),
    ),
    # The script ego lite ships in its public repository: macOS only. Windows uses the download page.
    "ego-lite": (
        "https://raw.githubusercontent.com/citrolabs/ego-lite/main/skills/ego-browser/scripts/install.sh",
        "sh",
        None,
        frozenset({"macos"}),
    ),
}


def current_platform() -> Platform:
    if sys.platform == "win32":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def can_install(target: InstallTarget, platform: Platform | None = None) -> bool:
    return (platform or current_platform()) in _INSTALLERS[target][3]


def install_command(target: InstallTarget, platform: Platform | None = None) -> str | None:
    """The official one-line install command a user can copy and run themselves."""
    platform = platform or current_platform()
    script, shell, powershell, platforms = _INSTALLERS[target]
    if platform not in platforms:
        return None
    if platform == "windows":
        return f'powershell -ExecutionPolicy ByPass -c "irm {powershell} | iex"'
    return f"curl -fsSL {script} | {shell}"
