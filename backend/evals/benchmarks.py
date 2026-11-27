"""Measure fixed local POOKA workloads with exact-result checks.

python -m evals.benchmarks list
python -m evals.benchmarks run [--workload ID] [--warmups 2] [--samples 15] [--out report.json]
python -m evals.benchmarks compare before.json after.json [--out comparison.json]
"""

import argparse
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from evals.benchmark_contract import FixtureMismatch, Unavailable, Variant, Workload, fingerprint
from evals.benchmark_workloads import workloads

_SCHEMA_VERSION = 1
_FAILED = {"mismatch", "error"}


def _catalog() -> tuple[Workload, ...]:
    from evals.benchmark_runtime_web import workloads as runtime_web_workloads

    return workloads() + runtime_web_workloads()


def _measure(workload: Workload, variant: Variant, warmups: int, samples: int) -> dict[str, Any]:
    versions: dict[str, str] = {}
    expected = fingerprint(workload.expected)
    row: dict[str, Any] = {
        "workload": workload.id,
        "variant": variant.id,
        "timing_scope": workload.timing_scope,
        "same_timing_scope": variant.same_timing_scope,
        "fixture_sha256": workload.fixture_sha256,
        "oracle_sha256": expected,
        "operations_per_sample": workload.operations,
        "versions": versions,
    }
    try:
        for package in variant.packages:
            versions[package] = version(package)
        engine = variant.version
        if isinstance(engine, str):
            versions["engine"] = engine
        elif engine is not None:
            versions["engine"] = engine()
        run = variant.prepare()
        durations: list[float] = []
        for repetition in range(warmups + samples):
            start = time.perf_counter_ns()
            observed = run()
            elapsed = time.perf_counter_ns() - start
            if fingerprint(observed) != expected:
                return {**row, "status": "mismatch", "checked_samples": repetition + 1}
            if repetition >= warmups:
                durations.append(elapsed / 1_000_000)
    except PackageNotFoundError as exc:
        return {**row, "status": "skipped", "reason": f"Optional distribution missing: {exc.name}"}
    except Unavailable as exc:
        return {**row, "status": "skipped", "reason": str(exc)}
    except FixtureMismatch:
        return {**row, "status": "error", "reason": "Synthetic fixture hash mismatch"}
    except Exception as exc:
        return {**row, "status": "error", "reason": type(exc).__name__}
    nearest_rank = math.ceil(0.95 * len(durations)) - 1
    return {
        **row,
        "status": "pass",
        "checked_samples": warmups + samples,
        "min_ms": round(min(durations), 6),
        "p50_ms": round(statistics.median(durations), 6),
        "p95_ms": round(sorted(durations)[nearest_rank], 6),
        "sample_ms": [round(duration, 6) for duration in durations],
    }


def _ratios(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    for metric in ("p50_ms", "p95_ms"):
        left, right = baseline[metric], candidate[metric]
        valid = (
            type(left) in (float, int)
            and type(right) in (float, int)
            and math.isfinite(left)
            and math.isfinite(right)
            and left > 0
            and right >= 0
        )
        result[metric.replace("_ms", "_ratio")] = round(right / left, 4) if valid else None
    return result


def _cpu_model(system: str) -> str | None:
    try:
        if system == "Darwin":
            result = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
                timeout=2,
            )
            return result.stdout.strip() or None
        if system == "Linux":
            with Path("/proc/cpuinfo").open(encoding="utf-8") as source:
                for line in source:
                    key, _, value = line.partition(":")
                    if key.strip() in {"model name", "Hardware"}:
                        return value.strip() or None
        if sys.platform == "win32":
            import winreg

            key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as cpu:
                value, _ = winreg.QueryValueEx(cpu, "ProcessorNameString")
            return str(value).strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _environment(context: str | None) -> dict[str, Any]:
    system = platform.system()
    return {
        "os": system,
        "release": platform.release(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(system),
        "logical_cpu_count": os.cpu_count(),
        "temporary_storage_device": Path(tempfile.gettempdir()).stat().st_dev,
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "context": context,
    }


def build_report(
    catalog: Sequence[Workload],
    warmups: int = 2,
    samples: int = 15,
    tag: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    if not 0 <= warmups <= 30 or not 1 <= samples <= 200:
        raise ValueError("require 0-30 warmups and 1-200 samples")
    environment = _environment(context)
    rows = []
    in_run_comparisons = []
    for workload in catalog:
        group = [_measure(workload, variant, warmups, samples) for variant in workload.variants]
        rows.extend(group)
        if not group or group[0]["status"] != "pass":
            continue
        baseline = group[0]
        for candidate in group[1:]:
            if candidate["status"] != "pass":
                continue
            row = {
                "workload": workload.id,
                "baseline": baseline["variant"],
                "candidate": candidate["variant"],
            }
            if baseline["same_timing_scope"] and candidate["same_timing_scope"]:
                row.update(status="comparable", **_ratios(baseline, candidate))
            else:
                row.update(status="incomparable", reason="Implementations time different work")
            in_run_comparisons.append(row)

    return {
        "schema_version": _SCHEMA_VERSION,
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "tag": tag,
        "environment": environment,
        "method": {
            "warmups": warmups,
            "samples": samples,
            "clock": "perf_counter_ns",
            "p95": "nearest_rank",
        },
        "summary": dict(sorted(Counter(row["status"] for row in rows).items())),
        "rows": rows,
        "within_run_candidate_over_baseline": in_run_comparisons,
    }


def _by_key(report: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    if (
        report["schema_version"] != _SCHEMA_VERSION
        or not isinstance(report["environment"], dict)
        or not isinstance(report["method"], dict)
        or not isinstance(report["rows"], list)
    ):
        raise ValueError("unsupported benchmark report")
    indexed = {(row["workload"], row["variant"]): row for row in report["rows"]}
    if len(indexed) != len(report["rows"]):
        raise ValueError("duplicate benchmark rows")
    return indexed


def compare_reports(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    left, right = _by_key(before), _by_key(after)
    environment = before["environment"]
    environment_matches = bool(
        environment == after["environment"]
        and environment.get("context")
        and "temporary_storage_device" in environment
    )
    method_matches = before["method"] == after["method"]
    comparable_fields = (
        "fixture_sha256",
        "oracle_sha256",
        "operations_per_sample",
        "timing_scope",
        "same_timing_scope",
    )
    differences = []
    for workload, variant in sorted(left.keys() | right.keys()):
        baseline = left.get((workload, variant))
        candidate = right.get((workload, variant))
        row: dict[str, Any] = {"workload": workload, "variant": variant}
        if baseline is None or candidate is None:
            row.update(status="unavailable", reason="Variant absent in one report")
        elif baseline["status"] != "pass" or candidate["status"] != "pass":
            row.update(status="unavailable", reason="Both measurements must pass the oracle")
        elif (
            not environment_matches
            or not method_matches
            or any(baseline[field] != candidate[field] for field in comparable_fields)
        ):
            row.update(
                status="incomparable",
                reason="Environment, method, fixture, oracle, or timing scope changed",
            )
        else:
            row.update(
                status="comparable",
                before_versions=baseline["versions"],
                after_versions=candidate["versions"],
                **_ratios(baseline, candidate),
            )
        differences.append(row)
    return {
        "schema_version": _SCHEMA_VERSION,
        "environment_matches": environment_matches,
        "method_matches": method_matches,
        "after_over_before": differences,
    }


def _write(report: dict[str, Any], out: Path | None) -> None:
    content = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if out is None:
        print(content)
        return
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=out.parent, mode="w", encoding="utf-8", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content + "\n")
        temporary.replace(out)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    summary = report.get("summary") or dict(
        Counter(row["status"] for row in report.get("after_over_before", []))
    )
    print(json.dumps(summary, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("list", help="list built-in synthetic workloads and candidates")
    run = subcommands.add_parser("run", help="check output and measure a local workload")
    run.add_argument("--workload", action="append", help="repeat to choose more than one workload")
    run.add_argument("--samples", type=int, default=15)
    run.add_argument("--warmups", type=int, default=2)
    run.add_argument("--tag", help="optional commit or experiment identifier")
    run.add_argument(
        "--context", help="short identifier for the same machine, power and test setup"
    )
    run.add_argument("--out", type=Path)
    compare = subcommands.add_parser(
        "compare", help="compare two reports with matching methods and workloads"
    )
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "compare":
            with (
                args.before.open(encoding="utf-8") as before,
                args.after.open(encoding="utf-8") as after,
            ):
                report = compare_reports(json.load(before), json.load(after))
            _write(report, args.out)
            return 0
        catalog = _catalog()
        if args.command == "list":
            for workload in catalog:
                print(f"{workload.id}\t{', '.join(variant.id for variant in workload.variants)}")
            return 0
        selected = set(args.workload or ())
        unknown = selected - {item.id for item in catalog}
        if unknown:
            parser.error(f"unknown workload: {', '.join(sorted(unknown))}")
        for flag, label in (("--tag", args.tag), ("--context", args.context)):
            if label is not None and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", label) is None:
                parser.error(f"{flag} must be a short alphanumeric identifier")
        report = build_report(
            [item for item in catalog if not selected or item.id in selected],
            args.warmups,
            args.samples,
            args.tag,
            args.context,
        )
        _write(report, args.out)
        return 1 if _FAILED.intersection(report["summary"]) else 0
    except (OSError, TypeError, KeyError, ValueError, OverflowError) as exc:
        print(f"benchmark harness error: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
