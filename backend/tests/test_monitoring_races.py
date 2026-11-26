"""Monitor races, lease sizing, the send-time recheck and the rules-only summary gate."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.models.monitor import MonitorRule, MonitorRun
from app.schemas.monitor import MonitorEdit
from app.services.monitoring import browser, service, summary
from app.services.monitoring.browser import Capture
from app.services.monitoring.definition import preview
from app.services.protected_runtime import engines
from app.services.protected_runtime.privacy import ProtectionError
from tests.test_monitoring import database as database
from tests.test_monitoring_scope import claim, counts, publish

FREE_TEXT = "공통 제목\n12000\n담당 부서가 변경되었습니다"


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """A synthetic managed endpoint answered below the HTTP client; requests are recorded."""
    sent: list[httpx.Request] = []

    async def handle(_transport, request: httpx.Request) -> httpx.Response:
        await request.aread()
        sent.append(request)
        reply = {"role": "assistant", "content": "변경 요약"}
        return httpx.Response(200, json={"choices": [{"message": reply}]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(engines, "managed_model_ready", lambda: True)
    monkeypatch.setattr(engines.settings, "OPENAI_API_KEY", "test-synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    return sent


async def finish(factory, job, text: str) -> MonitorRun:
    async with factory.begin() as db:
        await service.publish(db, job[0], Capture("COLLECTED", text))
        return await db.get(MonitorRun, job[0])


async def summarized_rule(factory, rule_id, engine: str = "managed") -> None:
    await publish(factory, rule_id, "공통 제목\n12000")
    async with factory.begin() as db:
        rule = await db.get(MonitorRule, rule_id)
        rule.summary_engine, rule.allow_external = engine, engine in {"managed", "company"}


async def run_with(factory, job, text: str) -> MonitorRun:
    async def captured(*_job):
        return Capture("COLLECTED", text)

    await service.run_job(job, factory.begin, capture=captured)
    async with factory.begin() as db:
        return await db.get(MonitorRun, job[0])


# ------------------------------------------------------------------ consent and run recheck


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["edit", "consent_only", "none"])
async def test_summary_is_rechecked_at_the_send(database, wire, change):
    factory, _room, rule = database
    await summarized_rule(factory, rule.id)
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        request = await summary.prepare(db, job[0], "공통 제목\n15000")
    assert request is not None
    # The user changes the rule while the worker is masking or starting the send.
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        if change == "edit":
            patch = MonitorEdit(summary_engine="diff", allow_external=False)
            await service.edit(db, current, patch)
        elif change == "consent_only":
            current.allow_external = False  # a write that does not cancel the run
    if change == "none":
        assert await summary.summarize(request) == "변경 요약"
        assert len(wire) == 1
        return
    with pytest.raises(ProtectionError) as refused:
        await summary.summarize(request)
    assert refused.value.code == "SUMMARY_REVOKED"
    assert wire == []


# ------------------------------------------------------------------- edits racing the worker


@pytest.mark.anyio
async def test_edit_cancels_a_run_claimed_after_the_rule_was_read(database):
    factory, room, rule = database
    api = factory()
    await api.begin()
    try:
        loaded = await service.get_rule(api, room.id, rule.id)  # the PATCH reads the rule
        job = await claim(factory, rule.id)  # the scheduler claims a run meanwhile
        assert job[2] == "main"
        await service.edit(api, loaded, MonitorEdit(selector="article"))
        await api.commit()
    finally:
        await api.close()
    run = await finish(factory, job, "MAIN-ONLY text")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert run.status == "CANCELLED" and run.source_file_id is None
        assert current.active_id is None and current.baseline_id is None
    following = await claim(factory, rule.id)
    assert following[2] == "article"
    assert (await finish(factory, following, "ARTICLE text")).status == "BASELINE_SAVED"
    async with factory.begin() as db:
        assert (await db.get(MonitorRule, rule.id)).baseline_scope["selector"] == "article"


@pytest.mark.anyio
async def test_edit_clears_a_baseline_published_after_the_rule_was_read(database):
    factory, room, rule = database
    async with factory.begin() as db:
        (await db.get(MonitorRule, rule.id)).account = "acct-a"
    job = await claim(factory, rule.id)
    api = factory()
    await api.begin()
    try:
        loaded = await service.get_rule(api, room.id, rule.id)
        # The worker publishes the first acct-a baseline before the PATCH writes.
        assert (await finish(factory, job, "acct-a page")).status == "BASELINE_SAVED"
        await service.edit(api, loaded, MonitorEdit(account="acct-b"))
        await api.commit()
    finally:
        await api.close()
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert (current.account, current.baseline_id, current.baseline_scope) == (
            "acct-b",
            None,
            None,
        )
    statuses = [(await publish(factory, rule.id, "acct-b page")).status for _ in range(2)]
    assert statuses == ["BASELINE_SAVED", "SKIPPED_NO_CHANGE"]


@pytest.mark.anyio
async def test_a_run_is_labelled_with_the_scope_it_was_queued_for(database):
    factory, _room, rule = database
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        run = await db.get(MonitorRun, job[0])
        assert (run.selector, run.response_scope) == ("main", None)
        # Injected: the rule changes without an edit while the run reads <main>.
        (await db.get(MonitorRule, rule.id)).selector = "article"
    await finish(factory, job, "MAIN-ONLY text")
    async with factory.begin() as db:
        assert (await db.get(MonitorRule, rule.id)).baseline_scope["selector"] == "main"
    assert (await publish(factory, rule.id, "ARTICLE text")).status == "SCOPE_MISMATCH"


@pytest.mark.anyio
async def test_response_scope_is_part_of_the_compared_scope(database):
    factory, _room, rule = database
    await publish(factory, rule.id, "12000")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.response_scope = {"path": "/api/notices", "field": "notices[].amount"}
    assert (await publish(factory, rule.id, "12000\n15000")).status == "SCOPE_MISMATCH"


# ------------------------------------------------------------------------------ run lease


def test_run_lease_covers_capture_and_the_slowest_summary():
    worst = summary.completion_bound("claude-managed")
    assert timedelta(seconds=browser.CAPTURE_TIMEOUT) + worst <= service.RUN_LEASE
    assert summary.completion_bound("managed") < worst


@pytest.mark.anyio
@pytest.mark.parametrize(("short", "sent", "status"), [(False, 1, "CHANGED"), (True, 0, None)])
async def test_summary_is_sent_only_while_the_lease_covers_it(database, wire, short, sent, status):
    factory, _room, rule = database
    await summarized_rule(factory, rule.id)
    left = summary.completion_bound("managed") - timedelta(seconds=1 if short else -5)
    async with factory.begin() as db:
        await service.act(db, await db.get(MonitorRule, rule.id), "run")
        job = await service.claim_job(db, datetime.now(UTC) - (service.RUN_LEASE - left))
    before = await counts(factory)
    run = await run_with(factory, job, "공통 제목\n15000")
    assert len(wire) == sent
    if short:
        assert run.status == "SUMMARY_LEASE_SHORT" and run.source_file_id is None
        assert await counts(factory) == before
    else:
        assert run.status == status


# -------------------------------------------------------------------- rules-only summaries


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "verified", "text", "sent", "status"),
    [
        pytest.param("managed", False, FREE_TEXT, 0, "RULES_ONLY_FREE_TEXT", id="free-text"),
        pytest.param("company", False, FREE_TEXT, 0, "RULES_ONLY_FREE_TEXT", id="company"),
        pytest.param("managed", True, FREE_TEXT, 1, "CHANGED", id="verified-profile"),
        pytest.param("managed", False, "공통 제목\n15000", 1, "CHANGED", id="digits-only"),
        pytest.param("local", False, FREE_TEXT, 1, "CHANGED", id="local-engine"),
    ],
)
async def test_external_summary_without_ner_carries_no_free_text(
    database, wire, monkeypatch, engine, verified, text, sent, status
):
    factory, _room, rule = database
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "company-fixture")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://inference.example.test/v1")
    profile = (Path("verified-ner"), "synthetic") if verified else (None, "")
    monkeypatch.setattr(summary, "active_profile", lambda: profile)
    await summarized_rule(factory, rule.id, engine)
    job = await claim(factory, rule.id)
    before = await counts(factory)
    run = await run_with(factory, job, text)
    assert (len(wire), run.status) == (sent, status)
    if not sent:
        async with factory.begin() as db:
            current = await db.get(MonitorRule, rule.id)
            assert current.last_status == status and current.active_id is None
        assert await counts(factory) == before


@pytest.mark.anyio
async def test_rules_only_gate_runs_before_an_endpoint_is_chosen(monkeypatch):
    connection = Mock()
    monkeypatch.setattr(summary, "connection", connection)
    monkeypatch.setattr(summary, "active_profile", lambda: (None, ""))
    request = summary.SummaryRequest("claude-managed", True, "이전", FREE_TEXT, {}, {}, None)
    with pytest.raises(ProtectionError) as refused:
        async with summary.prepared_summary(request):
            pass
    assert refused.value.code == "RULES_ONLY_FREE_TEXT"
    assert "NER" in refused.value.message
    connection.assert_not_called()


# ---------------------------------------------------------------- agent-written definitions

DEFINITION = """
Task: {name: notices, url: 'https://vendor.example/notices', selector: main, account: acct-a, skill: ego-browser}
Skill: {name: ego-browser}
Trigger: {task: notices, interval_minutes: 5, timezone: UTC}
"""


@pytest.mark.anyio
async def test_yaml_definition_carries_the_account_into_the_rule(database):
    factory, room, _rule = database
    body = preview(DEFINITION)
    assert body.account == "acct-a"
    async with factory.begin() as db:
        rule = await service.create(db, room.id, body)
    assert rule.account == "acct-a"
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        assert (await db.get(MonitorRun, job[0])).account == "acct-a"


@pytest.mark.parametrize("label", ["''", "'   '", "'" + "x" * 121 + "'", "[acct]"])
def test_yaml_definition_rejects_an_invalid_account(label):
    with pytest.raises(BadRequestError):
        preview(DEFINITION.replace("account: acct-a", f"account: {label}"))
