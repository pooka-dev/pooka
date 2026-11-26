"""Locate a user's installed CLI, including official GUI bundles on macOS."""

import os
import platform
import re
import shutil
import sys
from pathlib import Path


def resolve_cli(command: str) -> str | None:
    executable = shutil.which(command)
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
