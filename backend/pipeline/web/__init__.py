"""Local scope checks and deterministic snapshot comparison."""

from collections.abc import Mapping
from dataclasses import dataclass
from difflib import unified_diff
from typing import Literal

Scope = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class SnapshotComparison:
    kind: Literal["first", "unchanged", "changed", "scope_mismatch"]
    difference: str = ""


def comparable(queued_scope: Scope, current_scope: Scope, baseline_scope: Scope | None) -> bool:
    """Approve a comparison only inside the original read and account boundary."""
    return queued_scope == current_scope and (
        baseline_scope is None or baseline_scope == queued_scope
    )


def line_diff(before: str, after: str) -> str:
    return "\n".join(unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm=""))


def compare_snapshots(
    queued_scope: Scope,
    current_scope: Scope,
    baseline_scope: Scope | None,
    before: str | None,
    after: str,
) -> SnapshotComparison:
    if not comparable(queued_scope, current_scope, baseline_scope):
        return SnapshotComparison("scope_mismatch")
    if before is None:
        return SnapshotComparison("first")
    if before == after:
        return SnapshotComparison("unchanged")
    return SnapshotComparison("changed", line_diff(before, after))
