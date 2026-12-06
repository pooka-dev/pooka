"""Compare the protected document transport with the v1 privacy cases in CI."""

import json
import re

import httpx
import pytest

from app.core.config import settings
from app.schemas.documents import ModelProposal
from app.services.protected_runtime import engines
from app.services.protected_runtime.privacy import ProtectionError
from evals.corpus_io import asset_path, compare, load_cases

CASES = [row for row in load_cases("core").values() if row["stage"] == "privacy_prepare"]
PERSON_TOKEN = re.compile(r"\[P[1-9][0-9]{0,5}#[0-9a-f]{2,12}\]")


@pytest.mark.anyio
@pytest.mark.parametrize("case", [pytest.param(row, id=row["case_id"]) for row in CASES])
async def test_protected_excerpt_across_managed_transport(case, monkeypatch, tmp_path):
    source = case["input"]
    original = asset_path(source["file"]["$file"]).read_text(encoding="utf-8")
    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
    monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "synthetic-key")
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", engines.CLI_MODELS["codex"])
    assert source["target"] == "external"
    if source["profile"] == "verified_test_profile":
        # Only the NER model is replaced. The real protection code mints and restores tokens.
        labels = case["upstream_fixture"]["fixture_profile_spans"]
        spans = [(*item["span"], item["label"]) for item in labels]
        monkeypatch.setattr(engines, "active_profile", lambda: (tmp_path / "fixture", "synthetic"))
        monkeypatch.setattr(engines, "ner_spans", lambda text: spans if text == original else [])
    else:
        assert source["profile"] == "rules_only"

    sent_bodies = []
    sent_excerpts = []
    shown_bodies = []

    def model(request):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        # The wire carries the previewed bytes themselves, not a re-serialization of them.
        assert request.content == shown_bodies[-1].encode()
        body = json.loads(request.content)
        message = body["messages"][1]
        projection = json.loads(message["content"])
        # Decode the nested projection before counting protected values across the entire request.
        message["content"] = projection
        sent_bodies.append(json.dumps(body, ensure_ascii=False))
        (evidence,) = projection["evidence"]
        excerpt = evidence["text"]
        sent_excerpts.append(excerpt)
        response = ModelProposal.model_validate(
            {
                "schema_version": 1,
                "changes": [
                    {
                        "op": "set_cell_value",
                        "value": excerpt,
                        "target_ref": "cell_b4",
                        "evidence_refs": [evidence["evidence_ref"]],
                        "basis": "direct",
                    }
                ],
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": response.model_dump_json()}}]}
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(model), **kw),
    )
    # The request the document service builds: only the selected evidence is user data, so the
    # evidence alone decides whether the rules-only profile may send it.
    args = {
        "scope": case["case_id"],
        "engine": "managed",
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "evidence": {"notice": original},
        "targets": {"cell_b4": engines.DEFAULT_TARGET_TEXT},
        "proposal_schema": ModelProposal.model_json_schema(),
    }
    restored = None
    try:
        shown = await engines.preview_protected_document(**args)
        assert not sent_bodies
        shown_bodies.append(shown["body"])
        # A consenting user also confirms the residual-text review in the same preview (007-A).
        reviewed = source["consent"] and shown["confirmation"] == "review-and-consent"
        reply = await engines.run_protected_document(
            **args,
            preview_id=shown["preview_id"],
            allow_external=source["consent"],
            review_confirmation=(
                engines.ReviewConfirmation(shown["body_sha256"], shown["destination"])
                if reviewed
                else None
            ),
        )
    except ProtectionError:
        outcome = "BLOCKED"
    else:
        outcome = "OK"
        (change,) = reply["changes"]
        restored = change["value"]

    wire_text = "\n".join(sent_bodies)
    observation = {
        "case_id": case["case_id"],
        "output": {
            "outcome": outcome,
            "protected_raw_occurrences_sent": wire_text.count("김가람"),
            "public_item_occurrences_sent": wire_text.count("TEST-ITEM-003"),
            "masked_name_occurrences_sent": len(PERSON_TOKEN.findall(wire_text)),
            "sent_excerpt": PERSON_TOKEN.sub("$PER1", sent_excerpts[0]) if sent_excerpts else None,
            "restored_excerpt": restored,
        },
        "effects": {"model_calls": len(sent_bodies)},
    }
    mismatch = compare(case, observation, tmp_path)
    assert mismatch is None, mismatch
