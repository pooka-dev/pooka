import json
from copy import deepcopy
from pathlib import Path

import pytest

from evals import benchmark_markdown, benchmark_runtime_web, benchmark_workloads, benchmarks
from evals.benchmark_contract import Variant, Workload, fingerprint


def _workload(value: int, *variants: Variant) -> Workload:
    return Workload("unit.fixture", "one local operation", fingerprint([1, 2]), 1, value, variants)


def test_timings_drop_warmup_and_use_nearest_rank_p95(monkeypatch: pytest.MonkeyPatch) -> None:
    times = iter([0, 90_000_000, 100_000_000, 101_000_000, 110_000_000, 115_000_000])
    monkeypatch.setattr(benchmarks.time, "perf_counter_ns", lambda: next(times))
    block = _workload(7, Variant("valid", lambda: lambda: 7))
    row = benchmarks.build_report([block], warmups=1, samples=2)["rows"][0]
    assert row["sample_ms"] == [1.0, 5.0]
    assert (row["min_ms"], row["p50_ms"], row["p95_ms"], row["checked_samples"]) == (
        1.0,
        3.0,
        5.0,
        3,
    )


def test_mismatch_and_unavailable_distribution_have_no_rank() -> None:
    block = _workload(
        7,
        Variant("valid", lambda: lambda: 7),
        Variant("mismatch", lambda: lambda: "synthetic-value-do-not-serialize"),
        Variant("absent", lambda: lambda: 7, ("pooka-intentionally-uninstalled-benchmark-test",)),
    )
    report = benchmarks.build_report([block], warmups=0, samples=1)
    assert report["summary"] == {"mismatch": 1, "pass": 1, "skipped": 1}
    assert not report["within_run_candidate_over_baseline"]
    assert "synthetic-value-do-not-serialize" not in json.dumps(report)
    assert all("p50_ms" not in row for row in report["rows"] if row["status"] != "pass")


@pytest.mark.parametrize("changed", ["fixture_sha256", "oracle_sha256", "timing_scope"])
def test_compare_rejects_changed_workload(changed: str) -> None:
    before = benchmarks.build_report(
        [_workload(7, Variant("valid", lambda: lambda: 7))],
        warmups=0,
        samples=1,
        context="test-device",
    )
    after = deepcopy(before)
    after["rows"][0][changed] = "changed"
    row = benchmarks.compare_reports(before, after)["after_over_before"][0]
    assert row["status"] == "incomparable"
    assert "p50_ratio" not in row


def test_compare_ratios_apply_only_to_matching_method_and_platform() -> None:
    before = benchmarks.build_report(
        [_workload(7, Variant("valid", lambda: lambda: 7))],
        warmups=0,
        samples=1,
        context="test-device",
    )
    before["rows"][0].update(p50_ms=3.0, p95_ms=4.0)
    after = deepcopy(before)
    after["rows"][0].update(p50_ms=6.0, p95_ms=7.0)
    matching = benchmarks.compare_reports(before, after)["after_over_before"][0]
    assert (matching["status"], matching["p50_ratio"], matching["p95_ratio"]) == (
        "comparable",
        2.0,
        1.75,
    )
    after["environment"]["machine"] = "different-machine"
    assert (
        benchmarks.compare_reports(before, after)["after_over_before"][0]["status"]
        == "incomparable"
    )


def test_cli_records_and_compares_a_pinned_workload(tmp_path: Path) -> None:
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    output = tmp_path / "comparison.json"
    for report in (first, second):
        assert (
            benchmarks.main(
                [
                    "run",
                    "--samples",
                    "1",
                    "--warmups",
                    "0",
                    "--workload",
                    "schedule.recurrence",
                    "--context",
                    "test-device",
                    "--out",
                    str(report),
                ]
            )
            == 0
        )
    assert benchmarks.main(["compare", str(first), str(second), "--out", str(output)]) == 0
    assert json.loads(output.read_text())["after_over_before"][0]["status"] == "comparable"


@pytest.mark.parametrize(
    ("key", "value"),
    [("cpu_model", "different CPU"), ("temporary_storage_device", -1), ("context", "new-setup")],
)
def test_compare_rejects_changed_measurement_context(key: str, value: str | int) -> None:
    before = benchmarks.build_report(
        [_workload(7, Variant("baseline", lambda: lambda: 7))],
        warmups=0,
        samples=1,
        context="test-device",
    )
    after = deepcopy(before)
    after["environment"][key] = value
    row = benchmarks.compare_reports(before, after)["after_over_before"][0]
    assert row["status"] == "incomparable"
    assert "p50_ratio" not in row


def test_fixture_hash_rejects_a_changed_workbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = tmp_path / "master.xlsx"
    fixture.write_bytes(b"private-data-must-not-be-used")
    monkeypatch.setattr(benchmark_workloads, "asset_path", lambda _name: fixture)
    report = benchmarks.build_report([benchmark_workloads._workbook()], warmups=0, samples=1)
    current = report["rows"][0]
    assert current["status"] == "error"
    assert current["reason"] == "Synthetic fixture hash mismatch"
    assert "private-data-must-not-be-used" not in json.dumps(report)


def test_snapshot_scope_disagreement_cannot_publish_a_diff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.web import Scope, SnapshotComparison, compare_snapshots

    def corrupted(
        queued: Scope, current: Scope, baseline: Scope | None, before: str | None, after: str
    ) -> SnapshotComparison:
        outcome = compare_snapshots(queued, current, baseline, before, after)
        if outcome.kind == "scope_mismatch":
            return SnapshotComparison("scope_mismatch", "wrong-scope-change")
        return outcome

    monkeypatch.setattr(benchmark_runtime_web, "compare_snapshots", corrupted)
    report = benchmarks.build_report([benchmark_runtime_web._web_diff()], warmups=0, samples=1)
    assert report["rows"][0]["status"] == "mismatch"
    assert "wrong-scope-change" not in json.dumps(report)


def test_markdown_explicitly_explains_different_timing_scopes() -> None:
    block = _workload(
        7,
        Variant("baseline", lambda: lambda: 7),
        Variant("narrower", lambda: lambda: 7, same_timing_scope=False),
    )
    report = benchmarks.build_report([block], warmups=0, samples=1)
    comparison = report["within_run_candidate_over_baseline"][0]
    assert comparison["status"] == "incomparable"
    assert "p50_ratio" not in comparison
    assert "Implementations time different work" in benchmark_markdown.render(report)


def test_compare_requires_an_explicit_measurement_context() -> None:
    report = benchmarks.build_report(
        [_workload(7, Variant("baseline", lambda: lambda: 7))],
        warmups=0,
        samples=1,
    )
    report["environment"]["cpu_model"] = "Synthetic CPU name"
    row = benchmarks.compare_reports(report, deepcopy(report))["after_over_before"][0]
    assert row["status"] == "incomparable"
    assert "p50_ratio" not in row
