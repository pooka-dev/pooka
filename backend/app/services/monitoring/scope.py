"""Read scope of a monitor snapshot: room, opaque account label, URL, selector and JSON scope.

The agent or user supplies the account label; this module only compares scopes for equality.
A capture is compared with the baseline, or summarized, only when both scopes are identical.
Otherwise the product fails closed: no diff, no outbound summary and no baseline change. A
confirmed account change goes through ``service.edit``, which clears the baseline so that the
next success under the new label is saved as the first baseline of that scope.

A run's scope is the one recorded when it was queued, never the rule's current fields: an edit
that lands while the run is reading cannot relabel what the run read.
"""

from typing import Any

from app.db.models.monitor import MonitorRule, MonitorRun
from pipeline import web

Scope = dict[str, Any]


def of_run(rule: MonitorRule, run: MonitorRun) -> Scope:
    """The scope a run reads: its room and the account, URL and ranges it was queued with."""
    # Runs written without a recorded selector (hand-built rows; migration 0038 backfills the
    # rest) read the rule's ranges, as every run did before scopes were recorded.
    recorded = run.selector is not None
    return {
        "room": str(rule.conversation_id),
        "browser": run.browser,
        "account": run.account,
        "url": run.source_url,
        "selector": run.selector if recorded else rule.selector,
        "response_scope": run.response_scope if recorded else rule.response_scope,
    }


def of_baseline(rule: MonitorRule) -> Scope | None:
    """The scope the current baseline was captured under, or ``None`` without a baseline.

    Baselines saved before scopes were recorded belong to the rule's own room, URL, selector and
    response scope and to no account, which is how those snapshots were read.
    """
    if rule.baseline_id is None:
        return None
    if rule.baseline_scope:
        return {"browser": "ego-lite", **rule.baseline_scope}
    return {
        "browser": "ego-lite",
        "room": str(rule.conversation_id),
        "account": None,
        "url": rule.url,
        "selector": rule.selector,
        "response_scope": rule.response_scope,
    }


def of_rule(rule: MonitorRule) -> Scope:
    """The scope the rule reads now, after every committed edit."""
    return {
        "room": str(rule.conversation_id),
        "browser": rule.browser,
        "account": rule.account,
        "url": rule.url,
        "selector": rule.selector,
        "response_scope": rule.response_scope,
    }


def comparable(rule: MonitorRule, run: MonitorRun) -> bool:
    """True when the run may be published, compared and summarized.

    A run whose scope is no longer the rule's (queued from a copy older than an edit) is stale:
    it never becomes a baseline, not even the first one, and is never compared.
    """
    return web.comparable(of_run(rule, run), of_rule(rule), of_baseline(rule))


def compare(
    rule: MonitorRule, run: MonitorRun, before: str | None, after: str
) -> web.SnapshotComparison:
    return web.compare_snapshots(of_run(rule, run), of_rule(rule), of_baseline(rule), before, after)
