"""Run every v1 case through the evaluation app and write a JSON report.

    python -m evals.report [--out report.json] [--case CASE_ID ...]

Exit codes: 0 when every runnable case matches its oracle, 1 when any case mismatches, 2 when
the harness itself fails. The report lists case, stage, route, disposition, outcome, reason
code, the first mismatching field path and elapsed time. It never contains inputs, restored
values, vault entries or keys: only the field paths produced by ``corpus_io.difference``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from evals.eval_app import PREFIX, create_eval_app
from pipeline.contracts import SCHEMA_VERSION


async def build_report(case_ids: list[str] | None = None) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pooka-eval-") as scratch:
        app = create_eval_app(token, Path(scratch))
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(
            transport=transport, base_url="http://eval.local", headers=headers
        ) as client:
            listing = (await client.get(PREFIX + "/cases")).json()["items"]
            wanted = set(case_ids or [])
            unknown = wanted - {item["case_id"] for item in listing}
            if unknown:
                raise KeyError(f"unknown case IDs: {sorted(unknown)}")
            for item in listing:
                if wanted and item["case_id"] not in wanted:
                    continue
                row = {
                    "case_id": item["case_id"],
                    "stage": item["stage"],
                    "route": item["route"],
                    "disposition": item["disposition"],
                }
                created = (await client.post(f"{PREFIX}/cases/{item['case_id']}/runs")).json()
                response = await client.post(f"{PREFIX}/runs/{created['run_id']}{item['route']}")
                body = response.json()
                if response.status_code == 501:
                    row.update(status=item["disposition"], reason_code=body["error"]["code"])
                    if item["disposition"] == "pytest":
                        row["runner"] = item["detail"]
                elif response.status_code != 200:
                    row.update(status="error", reason_code=body["error"]["code"])
                elif body["outcome"] == "SKIPPED":
                    row.update(status="skipped", reason_code=body["reason_code"])
                else:
                    row.update(
                        status="pass" if body["matches_oracle"] else "fail",
                        outcome=body["outcome"],
                        reason_code=body["reason_code"],
                        mismatch=body["mismatch"],
                        observed_effects={
                            field: int(value)
                            for field, value in body["result"]["effects"].items()
                            if field in item["effects"] and type(value) in {bool, int}
                        },
                        elapsed_ms=body["elapsed_ms"],
                    )
                rows.append(row)
    summary: dict[str, int] = {}
    for row in rows:
        summary[row["status"]] = summary.get(row["status"], 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "cases": len(rows),
        "summary": dict(sorted(summary.items())),
        "elapsed_ms": round(1000 * (time.perf_counter() - started), 2),
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write the JSON report to this path")
    parser.add_argument("--case", action="append", dest="cases", help="limit to a case ID")
    args = parser.parse_args(argv)
    try:
        report = asyncio.run(build_report(args.cases))
    except Exception as exc:  # The harness failed: report the type only, never input data.
        print(f"evaluation harness error: {type(exc).__name__}", file=sys.stderr)
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with tempfile.NamedTemporaryFile(
            dir=args.out.parent, mode="w", encoding="utf-8", delete=False
        ) as handle:
            temporary = Path(handle.name)
            try:
                with handle:
                    handle.write(text + "\n")
                temporary.replace(args.out)
            finally:
                temporary.unlink(missing_ok=True)
    print(json.dumps({"cases": report["cases"], "summary": report["summary"]}, ensure_ascii=False))
    failed = report["summary"].get("fail", 0) + report["summary"].get("error", 0)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
