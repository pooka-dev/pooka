"""Independent transition rules for a protected document run."""

from typing import Literal

RunState = Literal[
    "READY", "EXECUTING", "FAILED", "REVIEW_REQUIRED", "DRAFT_READY", "APPROVED", "REJECTED"
]
# Named document-run signals. `start`, `done` and `error` keep the meaning of the 022 CLI stream
# events: the request leaves for the executor, the successful result is stored, the run failed.
RunSignal = Literal[
    "claim",
    "start",
    "result",
    "verified",
    "review",
    "done",
    "error",
    "expired",
    "rejected",
    "approved",
]

_VALIDATED: dict[str, RunState] = {
    "verified": "EXECUTING",
    "review": "REVIEW_REQUIRED",
    "done": "DRAFT_READY",
    "rejected": "REJECTED",
}
TRANSITIONS: dict[str, dict[str, RunState]] = {
    # A user proposal is validated from READY; a model answer from EXECUTING.
    "READY": {**_VALIDATED, "claim": "EXECUTING", "verified": "READY"},
    "EXECUTING": {
        **_VALIDATED,
        "start": "EXECUTING",
        "result": "EXECUTING",
        "error": "FAILED",
        "expired": "READY",
    },
    "FAILED": {"rejected": "REJECTED"},
    "REVIEW_REQUIRED": {"approved": "APPROVED", "rejected": "REJECTED"},
    "DRAFT_READY": {"approved": "APPROVED", "rejected": "REJECTED"},
    "APPROVED": {},
    "REJECTED": {},
}


def next_state(state: str, signal: RunSignal) -> RunState | None:
    """Return the new state for an accepted signal."""
    return TRANSITIONS.get(state, {}).get(signal)
