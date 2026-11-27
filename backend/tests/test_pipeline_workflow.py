"""Exercise the standalone coordinator and its real HTTP send boundary."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.core.config import settings
from app.repositories import document as document_repo
from app.schemas.documents import ColumnRuleInput, RunCreate, RunExecute
from app.schemas.runtime import AliasChoice
from app.services.documents.facade import DocumentService
from app.services.protected_runtime import engines, preferences, preview
from evals import stages
from evals.corpus_io import read_json
from pipeline.workflow import DocumentStages, execute
from tests.test_document_workflow import workflow as workflow


async def _relay(*, prompt, infer):
    try:
        return await infer()
    except engines.NotSent as declined:
        raise declined.outcome from declined


@pytest.mark.anyio
@pytest.mark.parametrize("evidence_matches", [True, False])
async def test_replay_can_replace_one_stage(evidence_matches):
    events = []

    async def prepare():
        events.append("prepare")
        return ("B4", b"chosen synthetic evidence")

    async def claim():
        events.append("claim")
        return "local-run"

    async def dispatch(prepared, run):
        assert prepared == ("B4", b"chosen synthetic evidence") and run == "local-run"
        events.append("dispatch")
        return "B4:15000"

    def decode(answer):
        events.append("decode")
        cell, value = answer.split(":")
        return (cell, int(value))

    async def complete(proposal):
        assert proposal == ("B4", 15000)
        events.append("complete")
        return "DRAFT_READY"

    async def require_review(proposal):
        assert proposal == ("B4", 15000)
        events.append("complete")
        return "REVIEW_REQUIRED"

    async def record_failure(exc):
        pytest.fail(f"Unexpected failure: {exc}")

    stages = DocumentStages(prepare, claim, dispatch, decode, complete, record_failure)
    if not evidence_matches:
        stages = replace(stages, complete=require_review)
    assert await execute(stages) == ("DRAFT_READY" if evidence_matches else "REVIEW_REQUIRED")
    assert events == ["prepare", "claim", "dispatch", "decode", "complete"]
    events.clear()
    with pytest.raises(ValueError, match="Unsupported document workflow version"):
        await execute(replace(stages, schema_version=2))
    assert events == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failure_at", "failure", "events_after"),
    [
        ("prepare", ValueError("invalid evidence"), []),
        ("claim", ValueError("duplicate"), ["prepare"]),
        ("dispatch", asyncio.CancelledError(), ["prepare", "claim", "record_failure"]),
        ("decode", ValueError("bad answer"), ["prepare", "claim", "dispatch", "record_failure"]),
        (
            "complete",
            ValueError("late answer"),
            ["prepare", "claim", "dispatch", "decode", "record_failure"],
        ),
    ],
)
async def test_replay_drops_failed_and_late_effects(failure_at, failure, events_after):
    events = []

    def step(name):
        if failure_at == name:
            raise failure
        events.append(name)

    async def prepare():
        step("prepare")

    async def claim():
        step("claim")

    async def dispatch(_prepared, _claim):
        step("dispatch")

    def decode(_answer):
        step("decode")

    async def complete(_proposal):
        step("complete")

    async def record_failure(exc):
        assert exc is failure
        events.append("record_failure")

    with pytest.raises(type(failure)) as rejected:
        await execute(DocumentStages(prepare, claim, dispatch, decode, complete, record_failure))
    assert rejected.value is failure
    assert events == events_after


@pytest.mark.anyio
async def test_rejection_after_prepare_blocks_the_product_send(
    workflow, sqlite_db_path, monkeypatch
):
    client, path, create, _, _ = workflow
    opened = await client.post(path, json=create)
    assert opened.status_code == 201, opened.text
    run = opened.json()
    url = f"{path}/{run['id']}"
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")
    real_payload = engines._document_payload
    saw_rejection = False

    async def reject_after_projection(*args, **kwargs):
        nonlocal saw_rejection
        payload = await real_payload(*args, **kwargs)
        rejected = await client.post(url + "/reject")
        assert rejected.status_code == 200, rejected.text
        saw_rejection = True
        return payload

    async def unexpected_send(*args, **kwargs):
        pytest.fail("A rejected document claim sent a model request")

    monkeypatch.setattr(engines, "_document_payload", reject_after_projection)
    monkeypatch.setattr(engines, "completion", unexpected_send)
    response = await client.post(
        url + "/execute",
        json={"engine": "local", "evidence_refs": [run["evidence"][0]["evidence_ref"]]},
    )
    assert saw_rejection
    assert response.status_code == 409 and response.json()["error"]["code"] == "VERSION_CONFLICT"
    final = (await client.get(url)).json()
    assert final["status"] == "REJECTED" and final["draft_file_id"] is None
    with closing(sqlite3.connect(sqlite_db_path)) as database:
        (head,) = database.execute("SELECT current_file_id FROM workbook_heads").fetchone()
    assert head == UUID(run["base_version_id"]).hex


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "with_preview"),
    [("managed", True), ("claude-local", True), ("local", False)],
)
async def test_consumed_preview_must_still_be_current_at_send(engine, with_preview, monkeypatch):
    clock = 10.0
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: clock))
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", engines.CLI_MODELS["codex"])
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "synthetic")
    context = {
        "engine": engine,
        "targets": {"target": engines.DEFAULT_TARGET_TEXT},
        "evidence": {"source": "15000"},
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "proposal_schema": {},
        "scope": "replay/delayed-send",
    }
    preview_id = None
    if with_preview:
        prepared = await engines.preview_protected_document(**context)
        preview_id = prepared["preview_id"]
    outbound = []

    async def before_send():
        # Consent was consumed already. A delayed claim check reaches the exact expiry.
        nonlocal clock
        clock += preview._TTL

    async def completion(url, headers, body):
        outbound.append(body)
        return '{"changes":[]}', {}

    monkeypatch.setattr(engines, "completion", completion)
    monkeypatch.setattr(engines, "run_isolated", _relay)
    if with_preview:
        with pytest.raises(preview.PreviewExpiredError):
            await engines.run_protected_document(
                **context,
                allow_external=engine == "managed",
                preview_id=preview_id,
                before_send=before_send,
            )
        assert outbound == []
    else:
        await engines.run_protected_document(**context, before_send=before_send)
        assert len(outbound) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("changed", ["dictionary", "column"])
async def test_changed_room_protection_blocks_the_relay_before_send(changed, monkeypatch):
    context = read_json(stages.CORPUS / stages._SELECTED_CONTEXT)
    async with stages._document_room(context) as (sessions, room, owner, run):
        reference = stages._issued_refs(context, run)["r2-quote"]
        value = next(item.text for item in run.evidence if item.evidence_ref == reference)
        assert value == "17000"
        request = RunExecute(
            engine="claude-managed", evidence_refs=[reference], allow_external=True
        )
        monkeypatch.setattr(engines, "managed_model_ready", lambda: True)
        monkeypatch.setattr(engines, "active_profile", lambda: ("synthetic-profile", ""))
        async with sessions.begin() as db:
            prepared = await DocumentService(db, room, owner).preview(run.id, request)
        assert value in prepared["body"]

        async def delay_relay(*, prompt, infer):
            async with sessions.begin() as db:
                if changed == "dictionary":
                    await preferences.save_alias(
                        db, room, AliasChoice(alias=value, canonical=value, kind="TERM")
                    )
                else:
                    service = DocumentService(db, room, owner)
                    target = run.targets[0]
                    editable = await service.start(
                        RunCreate(
                            workbook_id=run.workbook_id,
                            source_id=run.source_id,
                            sheet=target.sheet,
                            cell=target.cell,
                        )
                    )
                    await service.column_rules(
                        editable.id, editable.targets[0].target_ref, ColumnRuleInput(kind="AMT")
                    )
            return await _relay(prompt=prompt, infer=infer)

        async def unexpected_send(*args, **kwargs):
            pytest.fail("An outdated protection scope sent a model request")

        monkeypatch.setattr(engines, "run_isolated", delay_relay)
        monkeypatch.setattr(engines, "completion", unexpected_send)
        with pytest.raises(preview.PreviewExpiredError):
            async with sessions.begin() as db:
                await DocumentService(db, room, owner).execute(
                    run.id, request.model_copy(update={"preview_id": prepared["preview_id"]})
                )
        async with sessions.begin() as db:
            saved = await document_repo.get(db, room, run.id)
            assert saved.status == "READY" and saved.draft_file_id is None
            assert await document_repo.head(db, room, saved.workbook_id) == run.base_version_id


@pytest.mark.anyio
@pytest.mark.parametrize("changed", ["destination", "profile"])
async def test_changed_engine_configuration_blocks_the_approved_send(changed, monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://first.example.test/v1")
    profile = ("synthetic-profile", "")
    monkeypatch.setattr(engines, "active_profile", lambda: profile)
    context = {
        "engine": "company",
        "targets": {"target": engines.DEFAULT_TARGET_TEXT},
        "evidence": {"source": "15000"},
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "proposal_schema": {},
        "scope": "replay/changed-configuration",
    }
    prepared = await engines.preview_protected_document(**context)
    assert json.loads(prepared["body"])["model"] == "synthetic"

    async def before_send():
        nonlocal profile
        if changed == "destination":
            monkeypatch.setattr(
                settings, "DOCUMENT_COMPANY_BASE_URL", "https://other.example.test/v1"
            )
        else:
            profile = (None, "")

    async def unexpected_send(*args, **kwargs):
        pytest.fail("An outdated model configuration sent a request")

    monkeypatch.setattr(engines, "completion", unexpected_send)
    with pytest.raises(preview.PreviewExpiredError):
        await engines.run_protected_document(
            **context,
            allow_external=True,
            preview_id=prepared["preview_id"],
            before_send=before_send,
        )
