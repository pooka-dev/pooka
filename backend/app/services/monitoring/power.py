"""Read the power boundary published by the Electron main process."""

import os
from datetime import UTC, datetime
from pathlib import Path


def read_power_state() -> tuple[bool, datetime | None]:
    """Return whether scheduling is paused and the last recorded wake time."""
    name = os.environ.get("POOKA_MONITOR_POWER_STATE")
    if not name:
        return False, None
    try:
        value = Path(name).read_text("ascii").strip()
        if value == "suspended":
            return True, None
        return False, datetime.fromtimestamp(int(value) / 1000, UTC)
    except FileNotFoundError:
        return False, None
    except (OSError, ValueError, OverflowError):
        # File access is a desktop dependency. Wait for it to be readable before dispatching.
        return True, None
