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
from pipeline.publication import TRANSITIONS as TRANSITIONS
from pipeline.publication import RunSignal, RunState, next_state


def advance(state: str, signal: RunSignal) -> RunState:
    """Return the state after `signal`, or raise the conflict when `state` cannot take it."""
    following = next_state(state, signal)
    if following is None:
        raise conflict()
    return following
