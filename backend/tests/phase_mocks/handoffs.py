"""Read the wire responses and UTF-8 evidence served by the desktop phase mock."""

import json
from pathlib import Path
from typing import Any

PHASE_FIXTURES = Path(__file__).resolve().parents[3] / "test-fixtures/phase-mocks"
PROTECTED_EVIDENCE = (PHASE_FIXTURES / "api/files/evidence.txt").read_text(encoding="utf-8")


def desktop_responses() -> dict[str, Any]:
    return json.loads((PHASE_FIXTURES / "wire.json").read_text(encoding="utf-8"))
