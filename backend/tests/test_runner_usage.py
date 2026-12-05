"""Runner plan usage read through each CLI's own command."""

import json
import stat
from pathlib import Path

import pytest

from app.services.protected_runtime import runner_usage

CLAUDE_REPORT = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "num_turns": 0,
    "total_cost_usd": 0,
    "local_command": "usage",
    "result": "\n".join(
        [
            "You are currently using your subscription to power your Claude Code usage",
            "",
            "Current session: 12% used · resets Dec 6 at 6:49am (Asia/Seoul)",
            "Current week (all models): 7% used · resets Dec 12 at 4:59pm (Asia/Seoul)",
            "Current week (Opus): 0% used",
            "",
            "What's contributing to your usage?",
            "  93%  Top skills: /private-skill 10%",
        ]
    ),
}

AGY_REPORT = {
    "status": "SUCCESS",
    "num_turns": 0,
    "command": {
        "name": "usage",
        "data": {
            "groups": [
                {
                    "name": "Gemini Models",
                    "buckets": [
                        {
                            "id": "gemini-5h",
                            "name": "Five Hour Limit Remaining",
                            "window": "5h",
                            "remaining_fraction": 0.818,
                            "reset_time": "2026-12-05T21:12:00Z",
                        },
                        {
                            "id": "gemini-weekly",
                            "name": "Weekly Limit Remaining",
                            "window": "weekly",
                            "remaining_fraction": 1,
                            "reset_time": "1970-01-01T00:00:00Z",
                        },
                    ],
                }
            ]
        },
    },
}


def test_claude_report_keeps_only_usage_windows() -> None:
    windows = runner_usage.parse_claude(json.dumps(CLAUDE_REPORT))
    assert [(w.id, w.label, w.used_percent, w.resets_text) for w in windows] == [
        ("session", "session", 12.0, "Dec 6 at 6:49am (Asia/Seoul)"),
        ("week-all-models", "week (all models)", 7.0, "Dec 12 at 4:59pm (Asia/Seoul)"),
        ("week-opus", "week (Opus)", 0.0, None),
    ]
    assert "private-skill" not in json.dumps([w.model_dump() for w in windows])
    with pytest.raises(ValueError):
        runner_usage.parse_claude(json.dumps({"is_error": True, "result": "x"}))


def test_agy_report_turns_remaining_into_used() -> None:
    windows = runner_usage.parse_agy(json.dumps(AGY_REPORT))
    assert [(w.id, w.label, w.used_percent, w.resets_at) for w in windows] == [
        ("gemini-5h", "Gemini Models · 5h", 18.2, "2026-12-05T21:12:00+00:00"),
        ("gemini-weekly", "Gemini Models · weekly", 0.0, None),
    ]
    with pytest.raises(ValueError):
        runner_usage.parse_agy(json.dumps({"command": {}}))


@pytest.fixture(autouse=True)
def empty_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "SQLITE_DB_PATH", tmp_path / "data" / "pooka.sqlite3")
    runner_usage._cache.clear()
    runner_usage._blocked_here.clear()
    yield
    runner_usage._cache.clear()


def fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, version: str = "2.1.332"
) -> Path:
    count = tmp_path / "count"
    script = tmp_path / f"cli-{abs(hash(body + version))}"
    script.write_text(
        f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo "{version} (Claude Code)"; exit 0; fi\n'
        f"echo x >> {count}\n{body}"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(runner_usage, "resolve_cli", lambda engine: str(script))
    return count


@pytest.mark.anyio
async def test_reads_are_cached_and_failures_never_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps(CLAUDE_REPORT))
    count = fake(tmp_path, monkeypatch, f"cat {report}\n")
    first = await runner_usage.read_usage("claude")
    again = await runner_usage.read_usage("claude")
    assert first.available and again is first
    assert len(count.read_text().splitlines()) == 1
    refreshed = await runner_usage.read_usage("claude", refresh=True)
    assert refreshed.available and len(count.read_text().splitlines()) == 2

    for body in (
        "echo not-json\n",
        "exit 3\n",
        "echo '\"s\"'\n",
        'echo \'{"command": {"data": {"groups": ["x", {"buckets": [1]}]}}}\'\n',
    ):
        fake(tmp_path, monkeypatch, body)
        broken = await runner_usage.read_usage("agy", refresh=True)
        assert not broken.available and broken.windows == [] and broken.detail

    monkeypatch.setattr(runner_usage, "resolve_cli", lambda engine: None)
    assert not (await runner_usage.read_usage("claude", refresh=True)).available


@pytest.mark.anyio
async def test_a_billed_reply_stops_usage_checks_for_that_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    billed = tmp_path / "billed.json"
    billed.write_text(json.dumps({**CLAUDE_REPORT, "local_command": None, "num_turns": 1}))
    count = fake(tmp_path, monkeypatch, f"cat {billed}\n", version="2.1.400")
    stopped = await runner_usage.read_usage("claude", refresh=True)
    assert not stopped.available and "멈췄습니다" in stopped.detail
    again = await runner_usage.read_usage("claude", refresh=True)
    assert not again.available
    assert len(count.read_text().splitlines()) == 1  # never run again for that version
    assert "2.1.400" in (tmp_path / "data" / "runner-usage-blocked.json").read_text()


@pytest.mark.anyio
async def test_older_claude_code_is_never_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = fake(tmp_path, monkeypatch, "echo should-not-run\n", version="2.1.300")
    usage = await runner_usage.read_usage("claude", refresh=True)
    assert not usage.available and "업데이트" in usage.detail
    assert not count.exists()


@pytest.mark.anyio
async def test_a_report_written_in_pieces_is_read_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = json.dumps(CLAUDE_REPORT)
    half = len(report) // 2
    first, second = tmp_path / "a", tmp_path / "b"
    first.write_text(report[:half])
    second.write_text(report[half:])
    fake(tmp_path, monkeypatch, f"cat {first}\nsleep 0.3\ncat {second}\n")
    usage = await runner_usage.read_usage("claude", refresh=True)
    assert usage.available and len(usage.windows) == 3


@pytest.mark.anyio
async def test_a_billed_reply_that_fails_still_blocks_and_bad_block_files_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    billed = tmp_path / "billed.json"
    billed.write_text(json.dumps({"num_turns": 1, "total_cost_usd": 0.01, "local_command": None}))
    count = fake(tmp_path, monkeypatch, f"cat {billed}\nexit 1\n", version="2.1.401")
    for _ in range(3):
        assert not (await runner_usage.read_usage("claude", refresh=True)).available
    assert len(count.read_text().splitlines()) == 1

    runner_usage._blocked_here.clear()
    (tmp_path / "data" / "runner-usage-blocked.json").write_text('{"claude": 5}')
    report = tmp_path / "report.json"
    report.write_text(json.dumps(CLAUDE_REPORT))
    fake(tmp_path, monkeypatch, f"cat {report}\n", version="2.1.402")
    assert (await runner_usage.read_usage("claude", refresh=True)).available

    falsy = dict(CLAUDE_REPORT, num_turns=False, total_cost_usd=False)
    with pytest.raises(runner_usage.NotLocalCommand):
        runner_usage.parse_claude(json.dumps(falsy))
