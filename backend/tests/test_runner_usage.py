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


CODEX_REPORT = {
    "ordinaryUsageAllowed": True,
    "accountId": "secret-account-id",
    "rateLimits": {
        "limitId": "codex",
        "limitName": None,
        "primary": {"usedPercent": 20, "windowDurationMins": 300, "resetsAt": 1798711016},
        "secondary": {"usedPercent": 45.5, "windowDurationMins": 10080, "resetsAt": 1799000000},
        "credits": {"hasCredits": False, "unlimited": False, "balance": "999"},
        "planType": "plus",
    },
    "rateLimitsByLimitId": {
        "codex": {
            "limitId": "codex",
            "limitName": None,
            "primary": {"usedPercent": 20, "windowDurationMins": 300, "resetsAt": 1798711016},
            "secondary": {"usedPercent": 45.5, "windowDurationMins": 10080, "resetsAt": 1799000000},
        }
    },
}


def test_codex_report_keeps_only_usage_windows() -> None:
    windows = runner_usage.parse_codex(CODEX_REPORT)
    assert [(w.id, w.label, w.used_percent, bool(w.resets_at)) for w in windows] == [
        ("primary-5h", "5h", 20.0, True),
        ("secondary-weekly", "weekly", 45.5, True),
    ]
    serialized = json.dumps([w.model_dump() for w in windows])
    assert "secret-account-id" not in serialized and "999" not in serialized

    multi = runner_usage.parse_codex(
        {
            "rateLimitsByLimitId": {
                "codex": {
                    "limitId": "codex",
                    "primary": {"usedPercent": 15, "windowDurationMins": 43200, "resetsAt": 0},
                },
                "codex_spark": {
                    "limitId": "codex_spark",
                    "limitName": "Spark",
                    "primary": {
                        "usedPercent": 120,
                        "windowDurationMins": 300,
                        "resetsAt": 1798711016,
                    },
                },
            }
        }
    )
    assert [(w.id, w.label, w.used_percent, w.resets_at) for w in multi] == [
        ("codex-primary", "30d", 15.0, None),
        ("codex-spark-primary", "Spark · 5h", 100.0, "2026-12-31T09:56:56+00:00"),
    ]

    # Non-finite numbers, bools, negative percentages, non-string metadata, and fallback.
    edge = runner_usage.parse_codex(
        {
            "rateLimitsByLimitId": {"codex": None},
            "rateLimits": {
                "limitId": 123,
                "limitName": True,
                "primary": {
                    "usedPercent": -5,
                    "windowDurationMins": float("inf"),
                    "resetsAt": float("nan"),
                },
                "secondary": {
                    "usedPercent": float("nan"),
                    "windowDurationMins": 300,
                    "resetsAt": 1798711016,
                },
            },
        }
    )
    assert [(w.id, w.label, w.used_percent, w.resets_at) for w in edge] == [
        ("primary-primary", "primary", 0.0, None),
    ]

    # Non-finite usedPercent and bool values are ignored cleanly; duplicate slugged IDs deduplicated.
    dedup = runner_usage.parse_codex(
        {
            "rateLimitsByLimitId": {
                "codex-a": {
                    "primary": {"usedPercent": True, "windowDurationMins": float("nan")},
                    "secondary": {"usedPercent": float("inf"), "windowDurationMins": 60},
                },
                "codex a": {
                    "primary": {"usedPercent": 42, "windowDurationMins": 60},
                },
                "codex_a": {
                    "primary": {"usedPercent": 99, "windowDurationMins": 60},
                },
            }
        }
    )
    assert [(w.id, w.used_percent) for w in dedup] == [("codex-a-primary", 42.0)]

    with pytest.raises(ValueError):
        runner_usage.parse_codex({})


@pytest.mark.anyio
async def test_codex_reads_via_app_server_and_handles_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    count = tmp_path / "codex-count"
    seen_args = tmp_path / "codex-args.json"
    server = tmp_path / "fake-codex.py"
    server.write_text(
        f"""#!{sys.executable}
import json, os, sys
with open({str(count)!r}, "a") as f:
    f.write(os.environ.get("CODEX_HOME", "system") + "\\n")
with open({str(seen_args)!r}, "w") as f:
    json.dump(sys.argv[1:], f)
saw_initialized = False
for line in sys.stdin:
    req = json.loads(line)
    if req["method"] == "initialize":
        print("non-json startup warning", flush=True)
        print(json.dumps({{"jsonrpc": "2.0", "method": "notice"}}), flush=True)
        print(json.dumps({{"jsonrpc": "2.0", "id": True, "result": {{}}}}), flush=True)
        print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "error": None, "result": {{"userAgent": "codex"}}}}), flush=True)
    elif req["method"] == "initialized":
        saw_initialized = True
    elif req["method"] == "account/rateLimits/read":
        assert saw_initialized, "missing initialized notification"
        print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "error": None, "result": json.loads({json.dumps(CODEX_REPORT)!r})}}), flush=True)
""",
        encoding="utf8",
    )
    server.chmod(server.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(runner_usage, "resolve_cli", lambda engine: str(server))

    first = await runner_usage.read_usage("codex")
    cached = await runner_usage.read_usage("codex")
    assert first.available and cached is first
    assert len(first.windows) == 2 and len(count.read_text().splitlines()) == 1
    args = json.loads(seen_args.read_text())
    assert "mcp_servers={}" in args and 'web_search="disabled"' in args
    assert 'model_provider="openai"' in args and 'forced_login_method="chatgpt"' in args
    assert "--disable" in args and "hooks" in args and "plugins" in args

    # Active added Codex account uses its CODEX_HOME, caches separately, and honours block_folder.
    from pipeline.runtime import block_folder, set_account_home, unblock_folder

    acct_dir = tmp_path / "codex-acct-2"
    acct_dir.mkdir()
    set_account_home("codex", str(acct_dir))
    try:
        second = await runner_usage.read_usage("codex")
        assert second.available and second is not first
        assert count.read_text().splitlines() == ["system", str(acct_dir)]

        block_folder(str(acct_dir))
        try:
            blocked = await runner_usage.read_usage("codex", refresh=True)
        finally:
            unblock_folder(str(acct_dir))
        assert not blocked.available and blocked.detail and "지우는 중" in blocked.detail
    finally:
        set_account_home("codex", None)

    # RPC error degrades gracefully without raising.
    err_server = tmp_path / "err-codex.py"
    err_server.write_text(
        f"""#!{sys.executable}
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    if req["method"] == "initialize":
        print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "result": {{}}}}), flush=True)
    elif req["method"] == "account/rateLimits/read":
        print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "error": {{"code": -32000, "message": "not signed in"}}}}), flush=True)
""",
        encoding="utf8",
    )
    err_server.chmod(err_server.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(runner_usage, "resolve_cli", lambda engine: str(err_server))
    failed = await runner_usage.read_usage("codex", refresh=True)
    assert not failed.available and failed.windows == [] and failed.detail

    # Server-initiated request with matching id, EOF, and oversized output all degrade cleanly.
    for name, body in (
        (
            "server-req",
            'print(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), flush=True)',
        ),
        ("eof", "break"),
        ("oversize", 'print("x" * 300000, flush=True)'),
        (
            "empty-buckets",
            'print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"rateLimits": {"limitId": "codex"}}}), flush=True)',
        ),
    ):
        bad = tmp_path / f"bad-{name}.py"
        if name == "empty-buckets":
            script = f"""#!{sys.executable}
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    if req["method"] == "initialize":
        print(json.dumps({{"jsonrpc": "2.0", "id": req["id"], "result": {{}}}}), flush=True)
    elif req["method"] == "account/rateLimits/read":
        {body}
"""
        else:
            script = f"""#!{sys.executable}
import json, sys
for line in sys.stdin:
    {body}
"""
        bad.write_text(script, encoding="utf8")
        bad.chmod(bad.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setattr(runner_usage, "resolve_cli", lambda engine, p=bad: str(p))
        res = await runner_usage.read_usage("codex", refresh=True)
        assert not res.available and res.windows == [] and res.detail
