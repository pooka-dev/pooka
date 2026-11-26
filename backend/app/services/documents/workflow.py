"""Document-run signals and the run states they move between.

`DocumentService` names every state change with one of these signals. A signal the current state
cannot take raises the version conflict: a model result that arrives after the user rejected the
run, a second claim, or an approval of a run that was never drafted changes nothing.

| Signal | Meaning |
| --- | --- |
| `claim` | The run claim is committed before any request leaves the device. |
| `start` | 022 `start`: the request to the selected executor begins. |
| `result` | The executor returned a complete answer. |
| `verified` | Every change passed reference, type and direct-evidence checks. |
| `review` | A change lacks direct evidence for its target row and field. |
| `done` | 022 `done`: the verified draft copy is stored. |
| `error` | 022 `error`: the executor, its answer or the draft failed. |
| `expired` | The previewed request expired before it was sent. |
| `rejected` | The user rejected the run. |
| `approved` | The user approved the draft and the workbook head moved. |
"""

from app.repositories.document import conflict
from app.schemas.documents import RunSignal, RunState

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


def advance(state: str, signal: RunSignal) -> RunState:
    """Return the state after `signal`, or raise the conflict when `state` cannot take it."""
    following = TRANSITIONS.get(state, {}).get(signal)
    if following is None:
        raise conflict()
    return following
