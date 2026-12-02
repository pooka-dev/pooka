"""Replay monitor lease and browser termination vectors through the production services."""

import asyncio
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.services.file_upload import FileUploadService
from app.services.monitoring import browser, service, summary
from app.services.monitoring.browser import Capture
from evals.corpus_io import CORPUS, asset_path, read_json
from tests.test_monitoring import database as database

CASES = {row["case_id"]: row for row in read_json(CORPUS / "web/cases.json")}


async def capture_child_output(
    stdout_path: Path, exit_code: int, monkeypatch: pytest.MonkeyPatch
) -> Capture:
    launch = asyncio.create_subprocess_exec
    children = []

    async def start_child(binary: str, command: str, **kwargs: Any) -> asyncio.subprocess.Process:
        assert (binary, command) == ("corpus-browser", "nodejs")
        # Keep real stdin, stdout, EOF and the OS exit status; replace only the browser executable.
        script = (
            "from pathlib import Path\nimport sys\n"
            "sys.stdin.buffer.read()\n"
            "sys.stdout.buffer.write(Path(sys.argv[1]).read_bytes())\n"
            "sys.exit(int(sys.argv[2]))"
        )
        child = await launch(
            sys.executable, "-c", script, str(stdout_path), str(exit_code), **kwargs
        )
        children.append(child)
        return child

    monkeypatch.setattr(
        browser.shutil, "which", lambda name: "corpus-browser" if name == "ego-browser" else None
    )
    monkeypatch.setattr(browser.asyncio, "create_subprocess_exec", start_child)
    actual = await browser.capture_page(uuid4(), "https://vendor.example/notices", "main", None)
    (child,) = children
    assert child.returncode == exit_code
    return actual


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case_id",
    ["web.child_ok", "web.child_exit_error", "web.child_two_results"],
)
async def test_browser_child_result(case_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES[case_id]
    incoming = case["input"]
    actual = await capture_child_output(
        asset_path(incoming["stdout"]["$file"]), incoming["exit_code"], monkeypatch
    )
    expected = Capture(case["expected"]["status"], case["expected"]["text"] or "")
    assert actual == expected


@pytest.mark.anyio
async def test_browser_child_rejects_array_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "array.stdout"
    output.write_bytes(b"POOKA_RESULT []\n")
    assert await capture_child_output(output, 0, monkeypatch) == Capture("BROWSER_ERROR")


# Execute the product script in Node with only the ego Space API replaced.
_PROFILE_SPACE_PROBE = """\
import assert from "node:assert/strict";

const scenario = process.argv[1];
const calls = [];
const space = {
  spaceId: 73,
  page: () => ({
    goto: async () => {},
    evaluate: async () => scenario === "resume" ? { text: "notice" } : { auth: true },
  }),
  tabs: async () => [],
  handOff: async () => {},
  finish: async () => {},
};
globalThis.profiles = async () => {
  calls.push(["profiles"]);
  return scenario === "missing" ? [] : [{ id: "first-profile" }, { id: "second-profile" }];
};
globalThis.taskSpace = async (_name, options) => {
  calls.push(["taskSpace", options]);
  if (scenario === "rejected") throw new Error("Profile not found");
  return space;
};
globalThis.takeOverTaskSpace = async (...args) => {
  calls.push(["takeOverTaskSpace", ...args]);
  return space;
};

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
await import("data:text/javascript;base64," + Buffer.concat(chunks).toString("base64"));
const expected = scenario === "resume" ? [["takeOverTaskSpace", 73]] : [["profiles"]];
if (scenario === "fresh" || scenario === "rejected") {
  expected.push(["taskSpace", { profileId: "first-profile" }]);
}
assert.deepEqual(calls, expected);
"""


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("scenario", "space_id", "expected"),
    [
        ("fresh", None, Capture("WAITING_AUTH", space=73)),
        ("missing", None, Capture("BROWSER_ERROR")),
        ("rejected", None, Capture("BROWSER_ERROR")),
        ("resume", 73, Capture("COLLECTED", "notice")),
    ],
)
async def test_browser_space_selects_profile_only_for_fresh_runs(
    scenario: str, space_id: int | None, expected: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is needed to run the monitor capture script")
    run_id = uuid4()
    launch = asyncio.create_subprocess_exec
    children = []

    async def start_child(binary: str, command: str, **kwargs: Any) -> asyncio.subprocess.Process:
        assert (binary, command) == ("profile-browser", "nodejs")
        child = await launch(
            node,
            "--input-type=module",
            "--eval",
            _PROFILE_SPACE_PROBE,
            scenario,
            **kwargs,
        )
        children.append(child)
        return child

    monkeypatch.setattr(
        browser.shutil, "which", lambda name: "profile-browser" if name == "ego-browser" else None
    )
    monkeypatch.setattr(browser.asyncio, "create_subprocess_exec", start_child)
    actual = await browser.capture_page(run_id, "https://vendor.example/notices", "main", space_id)

    (child,) = children
    assert child.returncode == 0
    assert actual == expected
    assert actual.reason == {"missing": "no_profile", "rejected": "browser_script"}.get(scenario)


async def saved_counts(db: AsyncSession) -> tuple[int, int]:
    files = await db.scalar(select(func.count()).select_from(ChatFile))
    messages = await db.scalar(select(func.count()).select_from(Message))
    return files, messages


@pytest.fixture
async def leased_summary_run(database: tuple, monkeypatch: pytest.MonkeyPatch) -> tuple:
    factory, room, rule = database
    deadline = datetime(2026, 11, 25, 0, 2, tzinfo=UTC)
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    async with factory.begin() as db:
        rule = await service.get_rule(db, room.id, rule.id)
        rule.summary_engine = "local"
        source = await FileUploadService(db).upload(
            user_id=room.user_id,
            file_data=b"12000",
            filename="prior.txt",
            content_type="text/plain",
        )
        rule.baseline_id = source.id
        await service.act(db, rule, "run")
        job = await service.claim_job(db, deadline - service.RUN_LEASE)
        assert job is not None
    return factory, job[0], deadline


@pytest.mark.anyio
@pytest.mark.parametrize("phase", ["before_prepare", "before_send"])
async def test_expired_monitor_summary_sends_nothing(
    phase: str, leased_summary_run: tuple, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, run_id, deadline = leased_summary_run
    clock = Mock(wraps=datetime)
    clock.now.return_value = deadline - timedelta(seconds=1) if phase == "before_send" else deadline
    monkeypatch.setattr(summary, "datetime", clock)
    model = AsyncMock(return_value="변경 요약")
    monkeypatch.setattr(summary, "complete_request", model)

    async with factory.begin() as db:
        request = await summary.prepare(db, run_id, "15000", now=clock.now.return_value)
        run = await db.get(MonitorRun, run_id)
        assert run is not None
        if phase == "before_prepare":
            assert request is None and run.status == "RUNNING"
        else:
            assert request is not None and run.status == "SUMMARIZING"
    if request is not None:
        clock.now.return_value = deadline
        with pytest.raises(ExternalServiceError, match="만료"):
            await summary.summarize(request)
    model.assert_not_awaited()


@pytest.mark.anyio
async def test_summary_prepare_rechecks_expiry_after_waiting_for_sqlite_writer(
    leased_summary_run: tuple, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, run_id, deadline = leased_summary_run
    clock = Mock(wraps=datetime)
    clock.now.return_value = deadline - timedelta(seconds=1)
    monkeypatch.setattr(summary, "datetime", clock)
    write_attempted = asyncio.Event()

    def observe_write(_conn, _cursor, _statement, _params, context, _many) -> None:
        if context.isupdate:
            write_attempted.set()

    async def prepare_while_locked() -> summary.SummaryRequest | None:
        async with factory.begin() as db:
            connection = await db.connection()
            event.listen(connection.sync_connection, "before_cursor_execute", observe_write)
            return await summary.prepare(db, run_id, "15000")

    async with asyncio.TaskGroup() as group, factory.begin() as writer:
        await writer.execute(
            update(MonitorRule)
            .where(MonitorRule.active_id == run_id)
            .values(last_status=MonitorRule.last_status)
        )
        preparation = group.create_task(prepare_while_locked())
        await asyncio.wait_for(write_attempted.wait(), timeout=3)
        clock.now.return_value = deadline
    assert preparation.result() is None
    async with factory.begin() as db:
        run = await db.get(MonitorRun, run_id)
        assert run is not None and run.status == "RUNNING"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case_id",
    [
        "schedule.lease_before",
        "schedule.lease_at",
        "schedule.lease_after",
        "schedule.expires_after_dispatch",
    ],
)
async def test_publish_observes_lease_before_cleanup(
    case_id: str,
    database: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = CASES[case_id]
    incoming, prior = case["input"], case["upstream_fixture"]
    capture = Capture(**incoming["capture"])
    run_id = uuid5(NAMESPACE_URL, prior["run_id"])
    factory, room, seeded_rule = database
    deadline = datetime.fromisoformat(prior["lease_until"])
    finish_at = datetime.fromisoformat(incoming["now"])
    is_summary = incoming["operation"] == "publish_summary"
    clock = Mock(wraps=datetime)
    # A summary is sent only while the lease still covers its worst-case completion; the late
    # arrival comes from the publication after it (for example a wait for the SQLite writer).
    sent_at = deadline - summary.completion_bound("local")
    clock.now.return_value = sent_at if is_summary else finish_at
    monkeypatch.setattr(summary, "datetime", clock)

    async def model_reply(_url: str, _headers: dict, _body: dict) -> str:
        assert clock.now.return_value < deadline <= finish_at
        clock.now.return_value = finish_at
        return incoming["summary"]

    model = AsyncMock(side_effect=model_reply)
    monkeypatch.setattr(summary, "complete_request", model)
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")

    async with factory.begin() as db:
        rule = await db.get(MonitorRule, seeded_rule.id)
        if prior["prior_snapshot"] is not None:
            prior_file = await FileUploadService(db).upload(
                user_id=room.user_id,
                file_data=prior["prior_snapshot"]["text"].encode(),
                filename="prior.txt",
                content_type="text/plain",
            )
            rule.baseline_id = prior_file.id
        before_baseline = rule.baseline_id
        rule.active_id = uuid5(NAMESPACE_URL, prior["active_run_id"])
        run = MonitorRun(
            id=run_id,
            rule_id=rule.id,
            occurrence="corpus",
            source_url=rule.url,
            status="RUNNING",
            lease_until=deadline,
        )
        db.add(run)
        await db.flush()
        request = None
        if is_summary:
            rule.summary_engine = "local"
            request = await summary.prepare(db, run_id, capture.text, now=clock.now.return_value)
            assert request is not None
    # The send re-reads the committed run in a fresh session, as the worker does.
    report = None
    if request is not None:
        report = await summary.summarize(request)
        assert report == incoming["summary"]
    async with factory.begin() as db:
        run = await db.get(MonitorRun, run_id)
        assert run.status == prior["status"]
        before_calls = model.await_count
        assert before_calls == prior.get("dispatch_count_before", 0)
        before_files, before_messages = await saved_counts(db)

    # No cleanup or new claim intervenes between model completion and the late publication.
    assert incoming["cleanup_ran"] is False
    assert clock.now.return_value == finish_at
    async with factory.begin() as db:
        await service.publish(db, run_id, capture, report, now=finish_at)

    async with factory.begin() as db:
        rule = await db.get(MonitorRule, seeded_rule.id)
        run = await db.get(MonitorRun, run_id)
        after_files, after_messages = await saved_counts(db)
        current = await db.get(ChatFile, rule.baseline_id) if rule.baseline_id else None
        current_text = current.parsed_content if current else None
        effects = {
            "model_calls": model.await_count - before_calls,
            "snapshots_created": after_files - before_files,
            "messages_created": after_messages - before_messages,
            "baseline_updates": int(rule.baseline_id != before_baseline),
        }
        expected = case["expected"]
        published_status = "BASELINE_SAVED" if before_baseline is None else "CHANGED"
        if "total_model_calls" in expected:
            assert model.await_count == expected["total_model_calls"]
        assert effects == case["effects"]
        assert current_text == expected["current_snapshot_text"]
        if expected["publication"] == "published":
            assert run.status == rule.last_status == published_status
            assert rule.baseline_id == run.source_file_id
        else:
            assert run.source_file_id is None
            assert await service.claim_job(db, finish_at) is None
            assert run.status == rule.last_status == "EXPIRED"
            assert rule.active_id is None
