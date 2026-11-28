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
from app.services.monitoring import browser, consent, service, summary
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
        if rule.allow_external:
            consent.grant(rule)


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
async def test_a_stale_run_never_becomes_the_first_baseline(database):
    factory, _room, rule = database
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        run = await db.get(MonitorRun, job[0])
        assert (run.selector, run.response_scope) == ("main", None)
        # Injected: the rule changes without an edit while the run reads <main>.
        (await db.get(MonitorRule, rule.id)).selector = "article"
    stale = await finish(factory, job, "MAIN-ONLY text")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        assert stale.status == "SCOPE_MISMATCH" and current.baseline_id is None
    run = await publish(factory, rule.id, "ARTICLE text")
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
    assert run.status == "BASELINE_SAVED" and current.baseline_scope["selector"] == "article"


@pytest.mark.anyio
@pytest.mark.parametrize("action", ["run", "confirm", "schedule"])
async def test_a_run_queued_from_a_stale_rule_copy_reads_the_committed_scope(database, action):
    """A request read the rule, an edit committed, then the request queued the run."""
    factory, room, rule = database
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        current.next_due = datetime(2026, 11, 25, tzinfo=UTC)
        current.missed_count = 1 if action == "confirm" else 0
    api = factory()
    await api.begin()
    try:
        loaded = await service.get_rule(api, room.id, rule.id)
        async with factory.begin() as db:
            edited = MonitorEdit(selector="article", account="acct-b")
            await service.edit(db, await service.get_rule(db, room.id, rule.id), edited)
        if action == "schedule":
            await service.advance_due(api, loaded.next_due)
        else:
            await service.act(api, loaded, action)
        await api.commit()
    finally:
        await api.close()
    async with factory.begin() as db:
        current = await db.get(MonitorRule, rule.id)
        run = await db.get(MonitorRun, current.active_id)
        assert (run.selector, run.account) == ("article", "acct-b")
        job = await service.claim_job(db, datetime.now(UTC))
    assert job[2] == "article"
    assert (await finish(factory, job, "ARTICLE text")).status == "BASELINE_SAVED"
    assert (await publish(factory, rule.id, "ARTICLE text v2")).status == "CHANGED"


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


# ------------------------------------------------- refusals through the isolated Claude relay

FAKE_CLI = """
import json, os, sys, urllib.request
prompt = sys.stdin.read()
content = [{"type": "text", "text": prompt}]
body = json.dumps({"model": "x", "messages": [{"role": "user", "content": content}]}).encode()
request = urllib.request.Request(
    os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages", data=body, method="POST",
    headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "content-type": "application/json"},
)
try:
    raw = urllib.request.urlopen(request, timeout=30).read().decode()
except Exception:
    print(json.dumps({"is_error": True, "result": ""}))
    sys.exit(1)
text = "".join(
    json.loads(line[6:])["delta"]["text"]
    for line in raw.splitlines()
    if line.startswith("data: ") and json.loads(line[6:]).get("type") == "content_block_delta"
)
print(json.dumps({"is_error": False, "result": text}))
"""


@pytest.fixture
def isolated_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stand in for the pinned Claude binary and its sandbox with a relay client in Python."""
    import sys

    from app.services.protected_runtime import isolated_claude

    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLI)
    monkeypatch.setattr(isolated_claude, "supported_binary", lambda: Path(sys.executable))
    monkeypatch.setattr(
        isolated_claude, "sandbox_argv", lambda _binary, _work, _port: [sys.executable, str(script)]
    )


@pytest.mark.anyio
@pytest.mark.parametrize(("short", "sent", "status"), [(False, 1, "CHANGED"), (True, 0, None)])
async def test_isolated_engine_reports_a_short_lease_as_such(
    database, wire, isolated_cli, short, sent, status
):
    factory, _room, rule = database
    await summarized_rule(factory, rule.id, "claude-managed")
    async with factory.begin() as db:
        saved = await db.get(MonitorRule, rule.id)
        saved.allow_external = True
        consent.grant(saved)
    left = summary.completion_bound("claude-managed") - timedelta(seconds=1 if short else -5)
    async with factory.begin() as db:
        await service.act(db, await db.get(MonitorRule, rule.id), "run")
        job = await service.claim_job(db, datetime.now(UTC) - (service.RUN_LEASE - left))
    run = await run_with(factory, job, "공통 제목\n15000")
    assert len(wire) == sent
    assert run.status == (status or "SUMMARY_LEASE_SHORT")


@pytest.mark.anyio
async def test_isolated_engine_reports_a_revoked_summary_as_such(database, wire, isolated_cli):
    factory, _room, rule = database
    await summarized_rule(factory, rule.id, "claude-managed")
    async with factory.begin() as db:
        saved = await db.get(MonitorRule, rule.id)
        saved.allow_external = True
        consent.grant(saved)
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        request = await summary.prepare(db, job[0], "공통 제목\n15000")
    async with factory.begin() as db:
        await service.act(db, await db.get(MonitorRule, rule.id), "cancel")
    with pytest.raises(ProtectionError) as refused:
        await summary.summarize(request)
    assert refused.value.code == "SUMMARY_REVOKED" and wire == []


@pytest.mark.anyio
async def test_isolated_engine_keeps_upstream_failures_generic(
    database, wire, isolated_cli, monkeypatch
):
    from app.core.exceptions import ExternalServiceError

    async def failing(*_args):
        raise RuntimeError("provider detail that must not surface")

    monkeypatch.setattr(summary, "complete_request", failing)
    factory, _room, rule = database
    await summarized_rule(factory, rule.id, "claude-managed")
    async with factory.begin() as db:
        saved = await db.get(MonitorRule, rule.id)
        saved.allow_external = True
        consent.grant(saved)
    job = await claim(factory, rule.id)
    async with factory.begin() as db:
        request = await summary.prepare(db, job[0], "공통 제목\n15000")
    with pytest.raises(ExternalServiceError) as failed:
        await summary.summarize(request)
    assert failed.value.code == "EXTERNAL_SERVICE_ERROR"
    assert "provider detail" not in failed.value.message
