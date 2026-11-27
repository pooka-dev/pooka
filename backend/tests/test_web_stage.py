"""The isolated comparison cannot mix accounts or move a baseline across scoped edits."""

from pipeline.web import compare_snapshots


def test_comparison_distinguishes_first_unchanged_changed_and_stale():
    scope = {"room": "a", "account": "one", "url": "https://example.test/", "selector": "#content"}
    other = {**scope, "account": "two"}

    assert compare_snapshots(scope, scope, None, None, "first").kind == "first"
    assert compare_snapshots(scope, scope, scope, "same", "same").kind == "unchanged"
    changed = compare_snapshots(scope, scope, scope, "before", "after")
    assert changed.kind == "changed"
    assert "-before" in changed.difference and "+after" in changed.difference
    for current, baseline in ((other, scope), (scope, other)):
        rejected = compare_snapshots(scope, current, baseline, "original", "new")
        assert rejected.kind == "scope_mismatch" and not rejected.difference
