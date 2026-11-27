"""Local agent wire and web comparison benchmarks over synthetic data."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any, TypeAlias, cast

from evals.benchmark_contract import Variant, Workload, fingerprint
from pipeline.runtime.cli import MAX_OUTPUT, LocalCliError, _read
from pipeline.web import compare_snapshots

AgentFrames: TypeAlias = list[tuple[int, str, int]]


def _agent_frames() -> Workload:
    size = 512
    frames = [
        {"method": "item/agentMessage/delta", "params": {"index": index, "delta": f"합성-{index}"}}
        for index in range(size)
    ]
    lines = [json.dumps(frame, ensure_ascii=False).encode() + b"\n" for frame in frames]
    data = b"".join(lines)
    expected = [(index, f"합성-{index}", len(lines[index])) for index in range(size)]

    def read_fixture(
        decode: Callable[[asyncio.subprocess.Process], Awaitable[tuple[dict[str, Any], int]]],
    ) -> Callable[[], AgentFrames]:
        async def read_frames() -> AgentFrames:
            stream = asyncio.StreamReader()
            stream.feed_data(data)
            stream.feed_eof()
            # The production reader only needs the stdout end of the child stream.
            process = cast("asyncio.subprocess.Process", SimpleNamespace(stdout=stream))
            observed = []
            for _ in range(size):
                frame, width = await decode(process)
                if frame["method"] != "item/agentMessage/delta":
                    raise ValueError("Unexpected synthetic agent frame")
                observed.append((frame["params"]["index"], frame["params"]["delta"], width))
            return observed

        def run() -> AgentFrames:
            return asyncio.run(read_frames())

        return run

    def prepare_alternative() -> Callable[[], AgentFrames]:
        import orjson

        async def decode(process: asyncio.subprocess.Process) -> tuple[dict[str, Any], int]:
            assert process.stdout is not None
            try:
                line = await process.stdout.readline()
                if not line or len(line) > MAX_OUTPUT:
                    raise LocalCliError()
                frame = orjson.loads(line)
            except ValueError as exc:
                raise LocalCliError() from exc
            if not isinstance(frame, dict):
                raise LocalCliError()
            return frame, len(line)

        return read_fixture(decode)

    return Workload(
        id="runtime.agent_ndjson_decode",
        timing_scope="512 framed reads and JSON object decoding, including event loop setup",
        fixture_sha256=hashlib.sha256(data).hexdigest(),
        operations=size,
        expected=expected,
        variants=(
            Variant(id="pooka_stdlib_json", prepare=lambda: read_fixture(_read)),
            Variant(id="orjson", prepare=prepare_alternative, packages=("orjson",)),
        ),
    )


def _web_diff() -> Workload:
    size = 2_000
    indices = (21, 391, 791, 1191, 1691, 1991)
    before_lines = [f"합성 공지 {index:04d} 예정" for index in range(size)]
    after_lines = before_lines.copy()
    for index in indices:
        after_lines[index] = f"합성 공지 {index:04d} 확정"
    before = "\n".join(before_lines)
    after = "\n".join(after_lines)
    scope = {"account": "synthetic", "selector": "main"}
    other = {"account": "different", "selector": "main"}
    expected = {
        "statuses": ["changed", "unchanged", "scope_mismatch"],
        "other_differences": ["", ""],
        "removed": [before_lines[index] for index in indices],
        "added": [after_lines[index] for index in indices],
    }

    def prepare() -> Callable[[], dict[str, object]]:
        def run() -> dict[str, object]:
            changed = compare_snapshots(scope, scope, scope, before, after)
            unchanged = compare_snapshots(scope, scope, scope, before, before)
            mismatch = compare_snapshots(scope, other, scope, before, after)
            lines = changed.difference.splitlines()[2:]
            return {
                "statuses": [changed.kind, unchanged.kind, mismatch.kind],
                "other_differences": [unchanged.difference, mismatch.difference],
                "removed": [line[1:] for line in lines if line.startswith("-")],
                "added": [line[1:] for line in lines if line.startswith("+")],
            }

        return run

    return Workload(
        id="web.scoped_snapshot_diff",
        timing_scope="Three product scope checks and snapshot comparisons on 2,000-line texts",
        fixture_sha256=fingerprint([before, after, scope, other]),
        operations=3,
        expected=expected,
        variants=(Variant(id="pooka_difflib", prepare=prepare),),
    )


def workloads() -> tuple[Workload, ...]:
    return _agent_frames(), _web_diff()
