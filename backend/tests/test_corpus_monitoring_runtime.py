"""Replay monitor lease and browser termination vectors through the production services."""

import asyncio
import sys
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.chat_file import ChatFile
from app.db.models.conversation import Message
from app.db.models.monitor import MonitorRule, MonitorRun
from app.services.file_upload import FileUploadService
from app.services.monitoring import browser, service, summary
from app.services.monitoring.browser import Capture
from evals.corpus_io import CORPUS, asset_path, read_json
from tests.test_monitoring import database as database

CASES = {row["case_id"]: row for row in read_json(CORPUS / "web/cases.json")}


class InvalidChildAccepted(AssertionError):
    """A failed or contradictory child produced the same capture as the successful control."""


class ExpiredRunPublished(AssertionError):
    """An expired run persisted its capture, message and new baseline together."""


def known(case_id: str, error: type[AssertionError], reason: str) -> Any:
    return pytest.param(
        case_id, id=case_id, marks=pytest.mark.xfail(strict=True, raises=error, reason=reason)
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case_id",
    [
        "web.child_ok",
        known("web.child_exit_error", InvalidChildAccepted, "WEB-07 accepts stdout after exit 1"),
        known(
            "web.child_two_results",
            InvalidChildAccepted,
            "WEB-07 accepts conflicting terminal frames",
        ),
    ],
)
async def test_browser_child_result(case_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES[case_id]
    incoming = case["input"]
    stdout_path = asset_path(incoming["stdout"]["$file"])
    exit_code = incoming["exit_code"]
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
    expected = Capture(case["expected"]["status"], case["expected"]["text"] or "")
    control = Capture(**CASES["web.child_ok"]["expected"])
    if expected.status == "BROWSER_ERROR" and actual == control:
        raise InvalidChildAccepted(f"{case_id}: expected {expected!r}, got {actual!r}")
    assert actual == expected


async def saved_counts(db: AsyncSession) -> tuple[int, int]:
    files = await db.scalar(select(func.count()).select_from(ChatFile))
    messages = await db.scalar(select(func.count()).select_from(Message))
    return files, messages


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case_id",
    [
        "schedule.lease_before",
        known("schedule.lease_at", ExpiredRunPublished, "SCH-08 publishes at lease expiry"),
        known("schedule.lease_after", ExpiredRunPublished, "SCH-08 publishes after lease expiry"),
        known(
            "schedule.expires_after_dispatch",
            ExpiredRunPublished,
            "SCH-08 publishes a summary returned after expiry",
        ),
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
    clock.now.return_value = deadline - timedelta(seconds=1) if is_summary else finish_at
    monkeypatch.setattr(service, "datetime", clock)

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
        report = None
        if is_summary:
            rule.summary_engine = "local"
            request = await summary.prepare(db, run_id, capture.text)
            assert request is not None
            report = await summary.summarize(request)
            assert report == incoming["summary"]
        assert run.status == prior["status"]
        before_calls = model.await_count
        assert before_calls == prior.get("dispatch_count_before", 0)
        before_files, before_messages = await saved_counts(db)

    # No cleanup or new claim intervenes between model completion and the late publication.
    assert incoming["cleanup_ran"] is False
    assert clock.now.return_value == finish_at
    async with factory.begin() as db:
        await service.publish(db, run_id, capture, report)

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
        if (
            expected["publication"] == "expired"
            and run.status == rule.last_status == published_status
            and run.source_file_id == rule.baseline_id
            and current_text == capture.text
            and effects == CASES["schedule.lease_before"]["effects"]
        ):
            raise ExpiredRunPublished(f"{case_id}: {run.status}, observed {effects}")
        assert effects == case["effects"]
        assert current_text == expected["current_snapshot_text"]
        if expected["publication"] == "published":
            assert run.status == rule.last_status == published_status
            assert rule.baseline_id == run.source_file_id
        else:
            # The reaper may mark this run EXPIRED later. Its result must never be visible.
            assert run.status in {prior["status"], "EXPIRED"}
            assert run.source_file_id is None
