"""Render a local benchmark JSON report to Markdown on standard output."""

import argparse
import html
import json
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _cell(value: object) -> str:
    if value is None:
        return "—"
    return (
        html.escape(" ".join(str(value).split()), quote=False)
        .replace("\\", "&#92;")
        .replace("|", "&#124;")
        .replace("`", "&#96;")
    )


def _table(headers: tuple[str, ...], rows: Sequence[tuple[object, ...]]) -> str:
    return "\n".join(
        [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
            *("| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows),
        ]
    )


def render(report: dict[str, Any]) -> str:
    if report["schema_version"] != 1:
        raise ValueError("Unsupported benchmark schema")
    if "after_over_before" in report:
        return _comparison(report)
    method = report["method"]
    machine = report["environment"]
    rows = [
        (
            row["workload"],
            row["variant"],
            ", ".join(f"{name} {version}" for name, version in row["versions"].items()),
            row["status"],
            row.get("p50_ms"),
            row.get("p95_ms"),
            row.get("reason"),
        )
        for row in report["rows"]
    ]
    description = (
        f"{_cell(machine['os'])} {_cell(machine['release'])} · {_cell(machine['machine'])} "
        f"· {_cell(machine.get('cpu_model'))} · Python {_cell(machine['python_version'])}. "
        f"준비 {_cell(method['warmups'])}회, 측정 {_cell(method['samples'])}회."
    )
    observed_at = datetime.fromisoformat(report["recorded_at_utc"]).astimezone(
        timezone(timedelta(hours=9), "KST")
    )
    metadata = (
        f"기록 시각 {observed_at:%Y-%m-%d %H:%M:%S KST} · 실행 태그 {_cell(report.get('tag'))}"
    )
    results = _table(("워크로드", "구현", "버전", "판정", "p50 ms", "p95 ms", "사유"), rows)
    ratios = _table(
        ("워크로드", "기준", "후보", "판정", "p50 배율", "p95 배율", "사유"),
        [
            (
                row["workload"],
                row["baseline"],
                row["candidate"],
                row["status"],
                row.get("p50_ratio"),
                row.get("p95_ratio"),
                row.get("reason"),
            )
            for row in report["within_run_candidate_over_baseline"]
        ],
    )
    match = "p50과 p95는 워크로드 전체 시간이다. 배율은 후보/기준 시간이며 동일한 측정 범위에서만 집계한다."
    return (
        f"# POOKA 모듈 벤치마크\n\n{metadata}\n\n{description} {match}\n\n{results}"
        f"\n\n## 한 실행의 후보 비교\n\n{ratios}\n"
    )


def _comparison(report: dict[str, Any]) -> str:
    rows = [
        (
            row["workload"],
            row["variant"],
            row["status"],
            row.get("p50_ratio"),
            row.get("p95_ratio"),
            row.get("reason"),
        )
        for row in report["after_over_before"]
    ]
    explanation = "배율은 이후/이전 시간이다. 비교 가능한 경우에만 값을 표시한다."
    table = _table(("워크로드", "구현", "판정", "p50 배율", "p95 배율", "사유"), rows)
    return f"# POOKA 모듈 벤치마크 비교\n\n{explanation}\n\n{table}\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        with args.report.open(encoding="utf-8") as source:
            print(render(json.load(source)), end="")
    except (OSError, TypeError, KeyError, ValueError) as exc:
        parser.exit(2, f"benchmark report error: {type(exc).__name__}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
