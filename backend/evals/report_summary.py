"""Read the most recent complete development report without returning its raw content."""

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from evals import stages
from pipeline.contracts import ERROR_STATUS, OUTCOMES, SCHEMA_VERSION

_STATUS = {"pass", "fail", "skipped", "pytest", "deferred", "error"}
_MISMATCH_DETAILS = {
    "expected an observed artifact",
    "invalid artifact location",
    "artifact mismatch",
    "field set mismatch",
    "length mismatch",
    "type mismatch",
    "value mismatch",
}
_FIELDS = re.compile(r"\.([a-zA-Z0-9_-]+)|\[([0-9]{1,5})\]")
_MAX_REPORT = 1_000_000
_RUNTIME_UNAVAILABLE = {
    "CHROMIUM_UNAVAILABLE",
    "KORDOC_UNAVAILABLE",
    "NODE_UNAVAILABLE",
    "PILLOW_UNAVAILABLE",
    "PLAYWRIGHT_UNAVAILABLE",
}


class ReportCorpusMismatch(ValueError):
    """The report was written against another evaluation corpus."""


def _path_is_known(path: str, case: dict[str, Any]) -> bool:
    if not path.startswith("$") or len(path) > 220:
        return False
    node: Any = {"case_id": case["case_id"], "output": case["expected"], "effects": case["effects"]}
    position = 1
    while position < len(path):
        part = _FIELDS.match(path, position)
        if part is None:
            return False
        field, index = part.groups()
        if field is not None and isinstance(node, dict) and field in node:
            node = node[field]
        elif index is not None and isinstance(node, list) and int(index) < len(node):
            node = node[int(index)]
        else:
            return False
        position = part.end()
    return True


def _duration(value: Any) -> float:
    if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid duration.")
    return float(value)


def read_summary(root: Path, cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    report_path = root / "latest.json"
    if report_path.is_symlink() or (report_path.exists() and not report_path.is_file()):
        raise ValueError("Invalid report file.")
    with report_path.open("rb") as file:
        data = file.read(_MAX_REPORT + 1)
    if len(data) > _MAX_REPORT:
        raise ValueError("Invalid report length.")
    content = json.loads(data)
    if (
        not isinstance(content, dict)
        or type(content.get("schema_version")) is not int
        or content["schema_version"] != SCHEMA_VERSION
        or not isinstance(content.get("rows"), list)
        or type(content.get("cases")) is not int
        or content["cases"] != len(content["rows"])
        or not 0 < len(content["rows"]) <= len(cases)
    ):
        raise ValueError("Invalid report structure.")

    rows = []
    seen: set[str] = set()
    counts: Counter[str] = Counter()
    for row in content["rows"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid report row.")
        case_id, status = row.get("case_id"), row.get("status")
        if (
            not isinstance(case_id, str)
            or case_id in seen
            or not isinstance(status, str)
            or status not in _STATUS
        ):
            raise ValueError("Invalid report row.")
        if case_id not in cases:
            raise ReportCorpusMismatch("Unrecognized case.")
        case = cases[case_id]
        kind, detail = stages.disposition(case)
        if (
            row.get("disposition") != kind
            or row.get("stage") != case["stage"]
            or row.get("route") != stages.ROUTES[case["stage"]]
            or (kind in {"pytest", "deferred"} and status != kind)
            or (kind == "runner" and status in {"pytest", "deferred"})
        ):
            raise ReportCorpusMismatch("Report does not match the installed corpus.")
        seen.add(case_id)
        counts[status] += 1
        summary: dict[str, Any] = {
            "case_id": case_id,
            "stage": case["stage"],
            "status": status,
            "disposition": kind,
            "effects": sorted(case["effects"]),
        }
        observed_effects = row.get("observed_effects")
        if isinstance(observed_effects, dict):
            summary["observed_effects"] = {
                key: observed_effects[key]
                for key in case["effects"]
                if key in observed_effects
                and type(observed_effects[key]) is int
                and 0 <= observed_effects[key] <= 1_000_000
            }
        if kind == "pytest":
            summary["runner"] = detail
        outcome = row.get("outcome")
        if outcome in OUTCOMES:
            summary["outcome"] = outcome
        reason = row.get("reason_code")
        if isinstance(reason, str) and (
            reason in ERROR_STATUS
            or reason in _RUNTIME_UNAVAILABLE
            or reason == case["expected"].get("reason_code")
            or reason == detail
        ):
            summary["reason_code"] = reason
        mismatch = row.get("mismatch")
        if isinstance(mismatch, str):
            field, _, message = mismatch.partition(": ")
            if message in _MISMATCH_DETAILS and _path_is_known(field, case):
                summary["mismatch"] = mismatch
            else:
                raise ValueError("Invalid mismatch path.")
        if "elapsed_ms" in row:
            summary["elapsed_ms"] = _duration(row["elapsed_ms"])
        rows.append(summary)
    expected_counts = content.get("summary")
    if (
        not isinstance(expected_counts, dict)
        or any(type(count) is not int for count in expected_counts.values())
        or dict(counts) != expected_counts
    ):
        raise ValueError("Report counts do not agree.")
    return {
        "schema_version": SCHEMA_VERSION,
        "cases": len(rows),
        "summary": dict(sorted(counts.items())),
        "elapsed_ms": _duration(content.get("elapsed_ms")),
        "rows": rows,
    }
