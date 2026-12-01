"""Locate the user's installed Google Chrome and POOKA's private browser profile."""

import os
import shutil
import sys
from pathlib import Path
from uuid import UUID

from app.core.config import settings


def executable() -> str | None:
    if sys.platform == "darwin":
        locations = [Path("/Applications"), Path.home() / "Applications"]
        candidates = [base / "Google Chrome.app/Contents/MacOS/Google Chrome" for base in locations]
    elif os.name == "nt":
        candidates = [
            Path(root) / "Google/Chrome/Application/chrome.exe"
            for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if (root := os.environ.get(key))
        ]
    else:
        return shutil.which("google-chrome-stable") or shutil.which("google-chrome")
    return next((str(path) for path in candidates if path.is_file()), None)


def profile(owner: UUID) -> Path:
    return settings.sqlite_db_path.parent / "chrome-profiles" / str(owner)
