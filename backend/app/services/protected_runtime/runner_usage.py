"""Read a CLI runner's plan usage through the CLI's own command, without a model request.

Claude Code answers ``/usage`` in print mode as a local command (no turns, no cost) and Antigravity
CLI has ``agy usage --json``. POOKA never reads their tokens. A Claude Code reply that is not that
local command means the version changed its behaviour: usage checks stop for that version for good,
so a renamed command can never turn polling into billed model requests. Results are cached briefly,
and only the usage windows are kept; the rest of the CLI's report is discarded.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.protected_runtime.executables import resolve_cli
from pipeline.runtime import ACCOUNT_VARIABLES, LocalCliError, cli_environment, open_cli_process

UsageEngine = Literal["claude", "agy"]
CACHE_SECONDS = 60.0
TIMEOUT_SECONDS = 30.0
OUTPUT_LIMIT = 256 * 1024
# The first Claude Code version where `/usage` was measured to run locally in print mode.
CLAUDE_MINIMUM = (2, 1, 332)
_CLAUDE_ARGS = [
    "-p",
    "/usage",
    "--output-format",
    "json",
    "--no-session-persistence",
    # Without user or project settings, a custom `usage` command cannot replace the built-in one.
    "--setting-sources",
    "",
]
_AGY_ARGS = ["usage", "--json"]
_CLAUDE_LINE = re.compile(
    r"^(Current [^:]{1,80}):\s*(\d{1,3}(?:\.\d+)?)% used(?:\s*·\s*resets (.{1,80}))?$"
)
_VERSION = re.compile(r"\b(\d+)\.(\d+)\.(\d+)\b")


class UsageWindow(BaseModel):
    id: str = Field(max_length=80)
    label: str = Field(max_length=120)
    used_percent: float = Field(ge=0, le=100)
    # ISO time when the CLI reports one; otherwise the CLI's own wording.
    resets_at: str | None = None
    resets_text: str | None = None


class RunnerUsage(BaseModel):
    engine: UsageEngine
    available: bool
    windows: list[UsageWindow] = Field(default_factory=list)
    checked_at: str
    detail: str | None = None


class NotLocalCommand(ValueError):
    """Claude Code did not answer `/usage` as a local command."""


_cache: dict[tuple[str, str], tuple[float, RunnerUsage]] = {}
_locks: dict[str, asyncio.Lock] = {}


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:80] or "window"


def parse_claude(output: str) -> list[UsageWindow]:
    report = json.loads(output)
    if not isinstance(report, dict):
        raise ValueError("unexpected /usage report")
    turns, cost = report.get("num_turns"), report.get("total_cost_usd")
    if (
        report.get("local_command") != "usage"
        or type(turns) is not int
        or turns != 0
        or type(cost) not in (int, float)
        or cost != 0
    ):
        raise NotLocalCommand("/usage was not answered locally")
    if report.get("is_error") or not isinstance(report.get("result"), str):
        raise ValueError("unexpected /usage report")
    windows = []
    for line in report["result"].splitlines():
        match = _CLAUDE_LINE.match(line.strip())
        if not match:
            continue
        label, used, resets = match.groups()
        name = label.removeprefix("Current ").strip()
        windows.append(
            UsageWindow(
                id=_slug(name),
                label=name,
                used_percent=min(float(used), 100.0),
                resets_text=resets.strip() if resets else None,
            )
        )
    return windows


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def parse_agy(output: str) -> list[UsageWindow]:
    report = _dict(json.loads(output))
    groups = _dict(_dict(report.get("command")).get("data")).get("groups")
    if not isinstance(groups, list):
        raise ValueError("unexpected agy usage report")
    windows = []
    for group in map(_dict, groups):
        buckets = group.get("buckets")
        for bucket in map(_dict, buckets if isinstance(buckets, list) else []):
            remaining = bucket.get("remaining_fraction")
            if not isinstance(remaining, (int, float)) or isinstance(remaining, bool):
                continue
            reset = bucket.get("reset_time")
            resets_at = None
            if isinstance(reset, str):
                try:
                    moment = datetime.fromisoformat(reset.replace("Z", "+00:00"))
                except ValueError:
                    moment = None
                # An untouched window reports the epoch: there is no reset to show.
                if moment is not None and moment.year > 2000:
                    resets_at = moment.isoformat()
            name = str(group.get("name") or "").strip()
            window = str(bucket.get("window") or "").strip()
            windows.append(
                UsageWindow(
                    id=_slug(str(bucket.get("id") or f"{name}-{window}")),
                    label=" · ".join(part for part in (name, window) if part)[:120] or "usage",
                    used_percent=round(min(max(1 - float(remaining), 0.0), 1.0) * 100, 1),
                    resets_at=resets_at,
                )
            )
    return windows


def _blocked_path() -> Path:
    return settings.sqlite_db_path.parent / "runner-usage-blocked.json"


# Versions stopped in this process, kept even when the file cannot be written.
_blocked_here: set[str] = set()


def _blocked_versions() -> set[str]:
    try:
        data = json.loads(_blocked_path().read_text(encoding="utf8"))
    except (OSError, ValueError):
        data = {}
    listed = data.get("claude") if isinstance(data, dict) else None
    saved = {v for v in listed if isinstance(v, str)} if isinstance(listed, list) else set()
    return saved | _blocked_here


def _block_version(version: str, *, persist: bool = True) -> None:
    _blocked_here.add(version)
    if not persist:
        return
    blocked = sorted(_blocked_versions())
    folder = _blocked_path().parent
    with contextlib.suppress(OSError):
        folder.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".runner-usage-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf8") as stream:
                json.dump({"claude": blocked}, stream)
            os.replace(temporary, _blocked_path())
        finally:
            Path(temporary).unlink(missing_ok=True)


async def _read_all(stream: asyncio.StreamReader) -> bytes:
    """Read to the end; a single read() may return only the first chunk."""
    output = bytearray()
    while chunk := await stream.read(65536):
        output.extend(chunk)
        if len(output) > OUTPUT_LIMIT:
            raise ValueError("usage report too large")
    return bytes(output)


async def _output(binary: str, args: list[str], engine: str) -> tuple[int, str]:
    """Run through the shared launcher, so account folders being removed or in use are honoured."""
    with tempfile.TemporaryDirectory(prefix="pooka-usage-") as cwd:
        async with open_cli_process(binary, args, cwd, engine=engine) as proc:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.close()
            async with asyncio.timeout(TIMEOUT_SECONDS):
                output = await _read_all(proc.stdout)
                code = await proc.wait()
        return code, output.decode(errors="replace")


async def _claude_version(binary: str) -> str | None:
    with tempfile.TemporaryDirectory(prefix="pooka-usage-") as cwd:
        async with open_cli_process(binary, ["--version"], cwd, engine="claude") as proc:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.close()
            async with asyncio.timeout(10):
                text = (await _read_all(proc.stdout)).decode(errors="replace")
                await proc.wait()
    match = _VERSION.search(text)
    return ".".join(match.groups()) if match else None


async def _read(engine: UsageEngine, binary: str) -> list[UsageWindow] | str:
    """Windows, or the reason usage is not shown."""
    if engine == "agy":
        code, text = await _output(binary, _AGY_ARGS, engine)
        if code != 0:
            raise ValueError("usage command failed")
        return parse_agy(text)
    version = await _claude_version(binary)
    if version is None or tuple(map(int, version.split("."))) < CLAUDE_MINIMUM:
        return "이 Claude Code 버전에서는 사용량을 조회하지 않습니다. Claude Code를 업데이트하세요."
    if version in _blocked_versions():
        return "이 Claude Code 버전은 사용량을 안전하게 알려 주지 않아 조회를 멈췄습니다."
    try:
        code, text = await _output(binary, _CLAUDE_ARGS, engine)
    except TimeoutError:
        # A slow reply may be a model turn; skip this version until the app restarts.
        _block_version(version, persist=False)
        raise
    try:
        # A failed exit is parsed too: a model turn that ends in an error must still stop checks.
        windows = parse_claude(text)
    except NotLocalCommand:
        _block_version(version)
        return "이 Claude Code 버전은 사용량을 안전하게 알려 주지 않아 조회를 멈췄습니다."
    if code != 0:
        raise ValueError("usage command failed")
    return windows


async def read_usage(engine: UsageEngine, *, refresh: bool = False) -> RunnerUsage:
    env = cli_environment(engine)
    key = (engine, env.get(ACCOUNT_VARIABLES.get(engine, ""), ""))
    async with _locks.setdefault(engine, asyncio.Lock()):
        cached = _cache.get(key)
        if cached and not refresh and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        now = datetime.now(UTC).isoformat(timespec="seconds")
        binary = resolve_cli(engine)
        try:
            result = await _read(engine, binary) if binary else "실행기를 찾을 수 없습니다."
        except LocalCliError as exc:
            result = str(exc) or "사용량을 확인하지 못했습니다. 다시 시도하세요."
        except (OSError, ValueError, TypeError, TimeoutError):
            result = "사용량을 확인하지 못했습니다. 로그인 상태를 점검한 뒤 다시 시도하세요."
        if isinstance(result, str):
            usage = RunnerUsage(engine=engine, available=False, checked_at=now, detail=result)
        elif not result:
            usage = RunnerUsage(
                engine=engine,
                available=False,
                checked_at=now,
                detail="이 계정의 사용량 정보를 받지 못했습니다.",
            )
        else:
            usage = RunnerUsage(engine=engine, available=True, windows=result, checked_at=now)
        _cache[key] = (time.monotonic(), usage)
        return usage
