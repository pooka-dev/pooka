import os
import subprocess
from pathlib import Path

import pytest

from app.core.exceptions import ValidationError
from app.services.protected_runtime import cli_account, installers
from pipeline.runtime import executables
from pipeline.runtime.executables import refresh_search_path

SCRIPT = installers.SCRIPTS / "install-runner.sh"


@pytest.mark.parametrize(
    ("engine", "posix", "windows"),
    [
        (
            "claude",
            "curl -fsSL https://claude.ai/install.sh | bash",
            "irm https://claude.ai/install.ps1 | iex",
        ),
        (
            "codex",
            "curl -fsSL https://chatgpt.com/codex/install.sh | sh",
            "irm https://chatgpt.com/codex/install.ps1 | iex",
        ),
        (
            "agy",
            "curl -fsSL https://antigravity.google/cli/install.sh | bash",
            "irm https://antigravity.google/cli/install.ps1 | iex",
        ),
    ],
)
def test_install_command_uses_each_vendors_official_installer(engine, posix, windows):
    assert installers.install_command(engine, "macos") == posix
    assert installers.install_command(engine, "linux") == posix
    assert windows in (installers.install_command(engine, "windows") or "")


EGO_LITE = "https://raw.githubusercontent.com/citrolabs/ego-lite/main/skills/ego-browser/scripts/install.sh"


def test_ego_lite_installs_from_its_official_script_on_macos_only():
    assert installers.install_command("ego-lite", "macos") == f"curl -fsSL {EGO_LITE} | sh"
    # ego lite publishes no Windows or Linux script: those keep the download page.
    assert installers.install_command("ego-lite", "windows") is None
    assert installers.install_command("ego-lite", "linux") is None
    assert EGO_LITE in SCRIPT.read_text(encoding="utf8")


def test_ego_lite_install_is_refused_where_there_is_no_script(monkeypatch):
    monkeypatch.setattr(cli_account.sys, "platform", "win32")
    with pytest.raises(ValidationError):
        cli_account._install_command("ego-lite")


def test_install_script_refuses_ego_lite_outside_macos(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uname = bin_dir / "uname"
    uname.write_text("#!/bin/sh\necho Linux\n")
    uname.chmod(0o755)
    result = subprocess.run(
        ["/bin/sh", str(SCRIPT), "ego-lite"],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)},
        input="\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "lite.ego.app" in result.stderr


def test_bundled_scripts_name_the_same_installers():
    shell = SCRIPT.read_text(encoding="utf8")
    powershell = (installers.SCRIPTS / "install-runner.ps1").read_text(encoding="utf-8-sig")
    for engine in ("claude", "codex", "agy"):
        posix = (
            (installers.install_command(engine, "macos") or "")
            .removeprefix("curl -fsSL ")
            .split(" | ")[0]
        )
        windows = (
            (installers.install_command(engine, "windows") or "").split("irm ")[1].split(" | ")[0]
        )
        assert posix in shell
        assert windows in powershell


def test_install_script_rejects_unknown_runner_before_downloading():
    result = subprocess.run(
        ["/bin/sh", str(SCRIPT), "../evil"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "usage" in result.stderr


def test_install_script_asks_before_running_the_installer(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "curl.log"
    curl = bin_dir / "curl"
    curl.write_text(f'#!/bin/sh\necho "$@" >> {log}\necho "echo installed"\n')
    curl.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)}
    # Cancelled at the prompt (no input): nothing is downloaded.
    cancelled = subprocess.run(
        ["/bin/sh", str(SCRIPT), "codex"],
        env=env,
        input="",
        capture_output=True,
        text=True,
        check=False,
    )
    assert cancelled.returncode != 0
    assert not log.exists()
    confirmed = subprocess.run(
        ["/bin/sh", str(SCRIPT), "codex"],
        env=env,
        input="\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert confirmed.returncode == 0, confirmed.stderr
    assert log.read_text().strip() == "-fsSL https://chatgpt.com/codex/install.sh"
    assert "installed" in confirmed.stdout


def test_install_script_stops_when_the_download_fails(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text("#!/bin/sh\nexit 22\n")
    curl.chmod(0o755)
    result = subprocess.run(
        ["/bin/sh", str(SCRIPT), "claude"],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path)},
        input="\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "내려받지 못했습니다" in result.stderr
    assert "설치를 확인했습니다" not in result.stdout


def test_install_terminal_runs_the_bundled_script_on_macos(monkeypatch, tmp_path):
    monkeypatch.setattr(cli_account.sys, "platform", "darwin")
    monkeypatch.setattr(cli_account.tempfile, "tempdir", str(tmp_path))
    command = cli_account._install_command("claude")
    assert command[:3] == ["/usr/bin/open", "-a", "Terminal"]
    body = Path(command[3]).read_text(encoding="utf8")
    assert f"/bin/sh {SCRIPT} claude" in body


def test_install_terminal_runs_powershell_only_for_the_bundled_file_on_windows(monkeypatch):
    monkeypatch.setattr(cli_account.sys, "platform", "win32")
    command = cli_account._install_command("agy")
    assert command[:2] == ["powershell.exe", "-NoProfile"]
    assert command[-4:] == [
        "-File",
        str(installers.SCRIPTS / "install-runner.ps1"),
        "-Runner",
        "agy",
    ]


def test_refresh_adds_a_folder_an_installer_created_after_start(monkeypatch, tmp_path):
    installed = tmp_path / ".local" / "bin"
    monkeypatch.setattr(executables.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(executables, "_user_path", lambda: [])
    monkeypatch.setattr(executables, "_last_refresh", -executables._REFRESH_INTERVAL)
    monkeypatch.setenv("PATH", "/usr/bin")
    assert refresh_search_path() is False
    installed.mkdir(parents=True)
    monkeypatch.setattr(executables, "_last_refresh", -executables._REFRESH_INTERVAL)
    assert refresh_search_path() is True
    assert os.environ["PATH"] == os.pathsep.join(["/usr/bin", str(installed)])
    # Throttled: a second call within the interval does nothing.
    assert refresh_search_path() is False


def test_refresh_ignores_relative_folders_from_the_profile(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bin").mkdir()
    monkeypatch.setenv("PATH", "/usr/bin")
    assert executables._append_to_path([".", "", "bin"]) is False
    assert os.environ["PATH"] == "/usr/bin"


def test_login_shell_path_skips_profile_output(monkeypatch, tmp_path):
    shell = tmp_path / "shell"
    shell.write_text('#!/bin/sh\necho "welcome banner"\nprintf "__POOKA_PATH__/opt/a:/opt/b"\n')
    shell.chmod(0o755)
    monkeypatch.setattr(executables.sys, "platform", "darwin")
    monkeypatch.setenv("SHELL", str(shell))
    assert executables._user_path() == ["/opt/a", "/opt/b"]
