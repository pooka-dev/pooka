"""Compare the complete Seatbelt replay with the recorded 005 baseline."""

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .measure import check
from .transport import file_hash, sha256

BASELINE = Path(__file__).with_name("evidence-macos-arm64.json")


def stable_row(row: dict[str, Any]) -> dict[str, Any]:
    stable = {key: value for key, value in row.items() if key != "body_sha256"}
    if destination := stable.get("destination"):
        parsed = urlsplit(destination)
        stable["destination"] = (parsed.scheme, parsed.hostname, parsed.path)
    return stable


def compare(replay: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    check(replay["identity"] == baseline["identity"], "005 and 014 artifacts differ")
    comparisons = {}
    stable_digests = {}
    for name, fields in (
        ("observations", ("profile", "engine", "case_id")),
        ("remedies", ("engine", "case_id", "action")),
        ("preservation", ("profile", "engine", "case_id")),
    ):
        expected = [row for row in baseline[name] if row.get("engine") != "claude-managed"]
        indexed = {tuple(row.get(field) for field in fields): stable_row(row) for row in expected}
        for row in replay[name]:
            key = tuple(row.get(field) for field in fields)
            check(stable_row(row) == indexed.pop(key, None), f"005 differs in {name} {key}")
        check(not indexed, f"014 lacks 005 rows in {name}")
        comparisons[name] = len(expected)
        stable_rows = [stable_row(row) for row in replay[name]]
        stable_digests[name] = sha256(json.dumps(stable_rows, sort_keys=True).encode("ascii"))

    relay = replay["relay"]
    control_preserved = next(
        row
        for row in baseline["preservation"]
        if row["profile"] == "bundled-cpu" and row["case_id"] == relay["case_id"]
    )
    check(
        relay["preservation"]
        == {key: value for key, value in control_preserved.items() if key.endswith("_sha256")},
        "Claude control changed a source or approved file compared with 005",
    )
    requests_by_engine = Counter()
    for row in replay["observations"] + replay["remedies"]:
        requests_by_engine[row["engine"]] += row["requests"]
    requests = sum(requests_by_engine.values())
    check(
        replay["loopback_tcp_connections"] == replay["loopback_https_requests"] == requests,
        "014 receiver totals differ",
    )
    officecli_exits = Counter()
    for sidecar in replay["sidecars"].values():
        officecli_exits.update(sidecar["officecli_exits"])
    check(
        sum(officecli_exits.values()) == len(replay["preservation"]) + 1,
        "Expected one OfficeCLI attempt per XLSX upload including the relay control",
    )
    engine_totals = {}
    for engine in ("managed", "company"):
        bundled = [
            row
            for row in replay["observations"]
            if row["engine"] == engine and row["profile"] == "bundled-cpu"
        ]
        engine_totals[engine] = dict(
            Counter(span["status"] for row in bundled for span in row["wire"]["spans"])
        )
    return {
        "identity": replay["identity"],
        "native_egress": replay["native_egress"],
        "sidecars": replay["sidecars"],
        "officecli": replay["officecli"],
        "officecli_replay_exit_counts": dict(officecli_exits),
        "relay": relay,
        "baseline_loopback_https_requests": baseline["loopback_https_requests"],
        "loopback_tcp_connections": requests,
        "loopback_https_requests": requests,
        "loopback_https_requests_by_engine": dict(requests_by_engine),
        "matching_005_rows": comparisons,
        "stable_replay_rows_sha256": stable_digests,
        "blocked_observations_with_zero_requests": sum(
            row["requests"] == 0 for row in replay["observations"]
        ),
        "bundled_cpu_wire_verdicts": engine_totals,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path, help="result of the full macOS replay")
    args = parser.parse_args()
    report = compare(json.loads(args.replay.read_text()), json.loads(BASELINE.read_text()))
    report["baseline_evidence_sha256"] = file_hash(BASELINE)
    report["raw_replay_sha256"] = file_hash(args.replay)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
