import ast
import asyncio
import builtins
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import replace
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from threading import Event
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.config import settings
from app.schemas.documents import TextReviewRange, TextReviewSelections
from app.services.protected_runtime import (
    DocumentVault,
    PreviewExpiredError,
    ProtectionError,
    ReviewConfirmation,
    ReviewConfirmationError,
    engines,
)
from app.services.protected_runtime.preview import revoke_previews
from app.services.protected_runtime.privacy import TOKEN


@pytest.fixture
def outbound_connection(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "manual")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "synthetic")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://model.example.test/v1")
    monkeypatch.setattr(engines, "active_profile", lambda: (Path("fixture-profile"), "fixture"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])
    yield {
        "scope": "review-test:owner:room:workbook:revision:protected-columns",
        "engine": "company",
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "targets": {"target": engines.DEFAULT_TARGET_TEXT},
        "evidence": {"evidence": "공개"},
        "proposal_schema": {},
    }
    revoke_previews("review-test:")


@pytest.fixture
def outbound(outbound_connection: dict[str, Any]) -> dict[str, Any]:
    veilkit = pytest.importorskip("veilkit")
    if not hasattr(veilkit, "project_text_review"):
        pytest.skip("VeilKit keyless text review is unavailable")
    return outbound_connection


def _select(segment: dict[str, Any], value: str) -> TextReviewRange:
    text = segment["text"]
    start = text.index(value)
    return TextReviewRange(
        segment_id=segment["segment_id"],
        start=len(text[:start].encode("utf-16-le")) // 2,
        end=len(text[: start + len(value)].encode("utf-16-le")) // 2,
    )


async def _apply(
    outbound: dict[str, Any], pending: dict[str, Any], **selections: Any
) -> dict[str, Any]:
    return await engines.preview_protected_document(
        **outbound, text_review=TextReviewSelections(review_id=pending["review_id"], **selections)
    )


def _evidence(preview: dict[str, Any]) -> dict[str, str]:
    projection = json.loads(preview["payload"]["messages"][1]["content"])
    return {entry["evidence_ref"]: entry["text"] for entry in projection["evidence"]}


def test_review_adapter_imports_only_public_veilkit_api() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "app/services/protected_runtime/text_review_experiment.py"
    )
    imports = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] != "veilkit" for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "veilkit":
            assert node.module == "veilkit"
            imports.update(alias.name for alias in node.names)
    assert {"project_text_review", "TextReviewValidationError"} <= imports
    assert "apply_text_review" not in imports
    assert all(name != "*" and not name.startswith("_") for name in imports)


@pytest.mark.anyio
async def test_review_projects_multiple_tokens_without_writing_files(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    outbound["evidence"] = {"evidence": "📎 가상내부명 / Private Record 010-2345-6789"}
    writes = []
    file_open = builtins.open
    io_open = io.open
    fd_open = os.open
    sqlite_connect = sqlite3.connect

    def record(open_file: Any) -> Any:
        def open_with_tracking(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
            if any(flag in mode for flag in "wax+"):
                writes.append("file")
            return open_file(file, mode, *args, **kwargs)

        return open_with_tracking

    def open_fd(file: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if flags & (os.O_CREAT | os.O_WRONLY | os.O_RDWR):
            writes.append("descriptor")
        return fd_open(file, flags, *args, **kwargs)

    def connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        writes.append("keyset database")
        return sqlite_connect(*args, **kwargs)

    with monkeypatch.context() as track:
        track.setattr(tempfile, "tempdir", str(tmp_path))
        track.setattr(builtins, "open", record(file_open))
        track.setattr(io, "open", record(io_open))
        track.setattr(os, "open", open_fd)
        track.setattr(sqlite3, "connect", connect)
        pending = await engines.preview_protected_document(**outbound)
        segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
        final = await _apply(
            outbound,
            pending,
            add=[_select(segment, "Private Record"), _select(segment, "가상내부명")],
        )

    assert writes == []
    assert list(tmp_path.iterdir()) == []
    masked = _evidence(final)["evidence"]
    first, second, phone = TOKEN.findall(masked)
    assert first.startswith("[W1#") and second.startswith("[W2#") and phone.startswith("[T1#")
    assert masked == f"📎 {first} / {second} {phone}"


@pytest.mark.anyio
async def test_keyless_approval_validation_maps_to_an_expired_preview(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from veilkit import project_text_review

    from app.services.protected_runtime import text_review_experiment as adapter

    pending = await engines.preview_protected_document(**outbound)
    issue = Mock()
    monkeypatch.setattr(DocumentVault, "issue_review_token", issue)

    def invalidate(text: str, approval: Any, *, policy_version: str, replace: Any) -> Any:
        return project_text_review(
            text, approval, policy_version=policy_version + "-changed", replace=replace
        )

    monkeypatch.setattr(adapter, "project_text_review", invalidate)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
    with pytest.raises(PreviewExpiredError) as error:
        await _apply(outbound, pending, add=[_select(segment, "공개")])
    assert error.value.code == "PREVIEW_EXPIRED"
    issue.assert_not_called()
    with pytest.raises(PreviewExpiredError):
        await _apply(outbound, pending)


@pytest.mark.anyio
@pytest.mark.parametrize("invalid", ["", "raw original", "[W0#00]", None])
async def test_review_rejects_non_pooka_replacements_before_007c(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, invalid: str | None
) -> None:
    from app.services.protected_runtime import text_review_experiment as adapter

    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
    monkeypatch.setattr(DocumentVault, "issue_review_token", Mock(return_value=invalid))
    guard = Mock()
    monkeypatch.setattr(adapter, "verify_masked_fields", guard)
    with pytest.raises(ProtectionError, match="검토 토큰 형식"):
        await _apply(outbound, pending, add=[_select(segment, "공개")])
    guard.assert_not_called()


@pytest.mark.anyio
async def test_callback_failure_closes_partial_vault_without_dispatch(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    outbound["evidence"] = {"evidence": "첫표현 공개 둘째표현"}
    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
    issue = DocumentVault.issue_review_token
    issued: list[tuple[DocumentVault, str]] = []

    def fail_second(vault: DocumentVault, kind: str, original: str) -> str:
        if issued:
            raise RuntimeError("synthetic-sensitive-callback")
        token = issue(vault, kind, original)
        issued.append((vault, token))
        return token

    monkeypatch.setattr(DocumentVault, "issue_review_token", fail_second)
    sent = AsyncMock()
    monkeypatch.setattr(engines, "send_approved", sent)
    with pytest.raises(ProtectionError) as error:
        await _apply(
            outbound, pending, add=[_select(segment, "첫표현"), _select(segment, "둘째표현")]
        )
    assert error.value.code == "PROTECTION_BLOCKED"
    assert "synthetic-sensitive-callback" not in error.value.message
    [(vault, token)] = issued
    with pytest.raises(ProtectionError, match="금고가 만료"):
        vault.restore(token)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **outbound, preview_id=pending["review_id"], allow_external=True
        )
    sent.assert_not_awaited()


@pytest.mark.anyio
async def test_enabled_review_without_011_fails_closed(
    outbound_connection: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    if find_spec("veilkit") is not None and hasattr(
        import_module("veilkit"), "project_text_review"
    ):
        monkeypatch.setitem(
            sys.modules, "app.services.protected_runtime.text_review_experiment", None
        )
    sent = AsyncMock()
    monkeypatch.setattr(engines, "send_approved", sent)
    with pytest.raises(ProtectionError, match="실험용 VeilKit 검토 기능을 사용할 수 없습니다"):
        await engines.preview_protected_document(**outbound_connection)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(**outbound_connection, allow_external=True)
    sent.assert_not_awaited()


@pytest.mark.anyio
async def test_disabled_review_rejects_explicit_selections(
    outbound_connection: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "off")
    with pytest.raises(PreviewExpiredError):
        await engines.preview_protected_document(
            **outbound_connection, text_review=TextReviewSelections(review_id="synthetic")
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "raw",
    [
        "가상거래처의 연락은 ０１０-２３４５-６７８９. 공개 항목은 유지합니다.",  # noqa: RUF001
        "📎 Private Vendor via someone@example.test. Keep public quantities 45.",
        "📎 가상거래처 Private Vendor 010-2345-6789. Attach the public estimate.",
    ],
)
async def test_010_off_preserves_exact_body_without_edits(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    outbound["evidence"] = {"evidence": raw}
    outbound["terms"] = {"가상거래처": "ORG", "Private Vendor": "ORG"}
    outbound["aliases"] = {"가상거래처": "합성대표표기"}
    monkeypatch.setattr(DocumentVault, "_new_scope", staticmethod(lambda: "123456789abc"))
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "off")
    legacy = await engines.preview_protected_document(**outbound)
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "manual")
    pending = await engines.preview_protected_document(**outbound)
    assert "preview_id" not in pending and "body" not in pending
    assert all(not segment["candidates"] for segment in pending["segments"])
    final = await _apply(outbound, pending)
    assert final["body"] == legacy["body"]
    assert final["body_sha256"] == legacy["body_sha256"]


@pytest.mark.anyio
@pytest.mark.parametrize("keep_candidate", [True, False])
async def test_candidates_and_manual_add_use_one_vault_and_send_exact_bytes(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, keep_candidate: bool
) -> None:
    monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "candidates")
    outbound["evidence"] = {
        "evidence": "📎 김가람 씨는 오후에 제출했습니다. 공개 내부표현 연락 010-2345-6789"
    }
    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence" and s["candidates"])
    assert segment["candidates"] == [{"start": 3, "end": 6, "kind": "PER", "sources": ("builtin",)}]
    assert all("010-2345-6789" not in s["text"] for s in pending["segments"])
    keep = [_select(segment, "김가람")] if keep_candidate else []
    final = await _apply(outbound, pending, keep=keep, add=[_select(segment, "내부표현")])
    masked = _evidence(final)["evidence"]
    assert ("김가람" in masked) is keep_candidate
    assert "내부표현" not in masked and "010-2345-6789" not in masked and "공개" in masked
    token = next(value for value in TOKEN.findall(masked) if value.startswith("[W"))
    sent = AsyncMock(return_value=json.dumps({"changes": [{"value": token}]}))
    monkeypatch.setattr(engines, "send_approved", sent)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **outbound, preview_id=pending["review_id"], allow_external=True
        )
    # The kept public prose still needs the 007-A review confirmation with the consent.
    assert final["confirmation"] == "review-and-consent"
    with pytest.raises(ReviewConfirmationError):
        await engines.run_protected_document(
            **outbound, preview_id=final["preview_id"], allow_external=True
        )
    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence" and s["candidates"])
    keep = [_select(segment, "김가람")] if keep_candidate else []
    final = await _apply(outbound, pending, keep=keep, add=[_select(segment, "내부표현")])
    token = next(value for value in TOKEN.findall(_evidence(final)["evidence"]) if value[1] == "W")
    sent.return_value = json.dumps({"changes": [{"value": token}]})
    result = await engines.run_protected_document(
        **outbound,
        preview_id=final["preview_id"],
        allow_external=True,
        review_confirmation=ReviewConfirmation(final["body_sha256"], final["destination"]),
    )
    assert result == {"changes": [{"value": "내부표현"}]}
    sent.assert_awaited_once()
    assert sent.call_args.args[2] == final["body"].encode()
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **outbound, preview_id=final["preview_id"], allow_external=True
        )


@pytest.mark.anyio
@pytest.mark.parametrize("start,end", [(1, 2), (3, 4), (0, 64_000), (5, 4)])
async def test_rejects_surrogate_grapheme_and_invalid_bounds(
    outbound: dict[str, Any], start: int, end: int
) -> None:
    outbound["evidence"] = {"evidence": "📎e\u0301 공개"}
    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
    with pytest.raises(ProtectionError):
        await _apply(
            outbound,
            pending,
            add=[TextReviewRange(segment_id=segment["segment_id"], start=start, end=end)],
        )
    with pytest.raises(PreviewExpiredError):
        await _apply(outbound, pending)


@pytest.mark.anyio
async def test_007c_checks_reviewed_output_before_a_final_preview(outbound: dict[str, Any]) -> None:
    outbound["evidence"] = {"first": "📎 Internal Vendor", "second": "Internal Vendor"}
    pending = await engines.preview_protected_document(**outbound)
    first = next(s for s in pending["segments"] if s["ref"] == "first")
    second = next(s for s in pending["segments"] if s["ref"] == "second")
    with pytest.raises(ProtectionError) as error:
        await _apply(outbound, pending, add=[_select(first, "Internal Vendor")])
    assert error.value.code == "KNOWN_VALUE_REMAINS"
    assert error.value.details == {"evidence_ref": "second"}
    pending = await engines.preview_protected_document(**outbound)
    final = await _apply(
        outbound,
        pending,
        add=[_select(first, "Internal Vendor"), _select(second, "Internal Vendor")],
    )
    tokens = [TOKEN.findall(text) for text in _evidence(final).values()]
    assert len(tokens[0]) == 1 and tokens[0] == tokens[1]


@pytest.mark.anyio
async def test_normalized_guard_requires_coverage_on_original_offsets(
    outbound: dict[str, Any],
) -> None:
    ignored = "가상\u034f업체"
    outbound["evidence"] = {"evidence": f"📎 {ignored} 공개"}
    outbound["terms"] = {"가상업체": "ORG"}
    pending = await engines.preview_protected_document(**outbound)
    assert all(ignored not in segment["text"] for segment in pending["segments"])
    automatic = await _apply(outbound, pending)
    assert _evidence(automatic)["evidence"].startswith("📎 [")
    assert ignored not in automatic["body"]

    raw = "가상\u034f-업체"
    outbound["evidence"] = {"evidence": f"📎 {raw} 공개"}
    pending = await engines.preview_protected_document(**outbound)
    with pytest.raises(ProtectionError) as blocked:
        await _apply(outbound, pending)
    assert blocked.value.code == "KNOWN_VALUE_REMAINS"
    pending = await engines.preview_protected_document(**outbound)
    segment = next(s for s in pending["segments"] if s["ref"] == "evidence")
    final = await _apply(outbound, pending, add=[_select(segment, raw)])
    assert _evidence(final)["evidence"].startswith("📎 [W")
    assert "공개" in _evidence(final)["evidence"] and raw not in final["body"]


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["policy", "revision", "source", "terms", "expiry"])
async def test_stale_review_is_rejected(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    from app.services.protected_runtime import preview

    pending = await engines.preview_protected_document(**outbound)
    if change == "policy":
        monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "candidates")
    elif change == "revision":
        revoke_previews("review-test:owner:room:workbook:")
    elif change == "source":
        outbound["evidence"] = {"evidence": "다른 자료"}
    elif change == "terms":
        outbound["terms"] = {"공개": "TERM"}
    else:
        monkeypatch.setattr(
            preview, "time", type("Clock", (), {"monotonic": lambda: time.monotonic() + 100})
        )
    with pytest.raises(PreviewExpiredError):
        await _apply(outbound, pending)


@pytest.mark.anyio
@pytest.mark.parametrize("stage", ["analyze", "apply"])
async def test_privacy_deadline_closes_late_review_vault(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    from app.services.protected_runtime import text_review_experiment as adapter

    if stage == "analyze":
        original = adapter.analyze_draft
        vaults: list[DocumentVault] = []

        def late(vault: DocumentVault, *args: Any, **kwargs: Any) -> Any:
            vaults.append(vault)
            time.sleep(1.65)
            return original(vault, *args, **kwargs)

        monkeypatch.setattr(adapter, "analyze_draft", late)
        request = engines.preview_protected_document(**outbound)
    else:
        pending = await engines.preview_protected_document(**outbound)
        original_project = adapter.TextReviewDraft.project
        vaults = []

        def late_project(draft: adapter.TextReviewDraft, *args: Any, **kwargs: Any) -> Any:
            vaults.append(draft.vault)
            time.sleep(1.65)
            return original_project(draft, *args, **kwargs)

        monkeypatch.setattr(adapter.TextReviewDraft, "project", late_project)
        request = _apply(outbound, pending)

    with pytest.raises(ProtectionError, match="검사 시간이 초과"):
        await request
    await asyncio.sleep(0.25)
    assert len(vaults) == 1
    with pytest.raises(ProtectionError, match="금고가 만료"):
        vaults[0].restore("public")


@pytest.mark.anyio
async def test_mutated_body_is_rejected_before_approval(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pending = await engines.preview_protected_document(**outbound)
    encode = engines.encode_body

    def mutate(data: dict[str, Any]) -> bytes:
        data["messages"][1]["content"] = "{}"
        return encode(data)

    monkeypatch.setattr(engines, "encode_body", mutate)
    with pytest.raises(ProtectionError) as error:
        await _apply(outbound, pending)
    assert error.value.code == "KNOWN_VALUE_REMAINS"


@pytest.mark.anyio
async def test_review_requires_007c_body_digest_after_consuming_consent(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pending = await engines.preview_protected_document(**outbound)
    final = await _apply(outbound, pending)
    consume = engines.consume

    def strip_checked_digest(scope: str, identifier: str, binding: bytes) -> engines.Approved:
        return replace(consume(scope, identifier, binding), checked_document_digest=None)

    monkeypatch.setattr(engines, "consume", strip_checked_digest)
    sent = AsyncMock(return_value='{"changes": []}')
    monkeypatch.setattr(engines, "send_approved", sent)
    with pytest.raises(ProtectionError) as error:
        await engines.run_protected_document(
            **outbound, preview_id=final["preview_id"], allow_external=True
        )
    assert error.value.code == "KNOWN_VALUE_REMAINS"
    sent.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["flag", "profile"])
async def test_review_checks_current_policy_and_profile_after_consuming_consent(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    pending = await engines.preview_protected_document(**outbound)
    final = await _apply(outbound, pending)
    sent = AsyncMock(return_value='{"changes": []}')
    monkeypatch.setattr(engines, "send_approved", sent)

    async def before_send() -> None:
        if change == "flag":
            monkeypatch.setattr(settings, "DOCUMENT_TEXT_REVIEW_EXPERIMENT", "off")
        else:
            monkeypatch.setattr(engines, "active_profile", lambda: (Path("new-profile"), "new"))

    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **outbound, preview_id=final["preview_id"], allow_external=True, before_send=before_send
        )
    sent.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "stage,failure", [("analyze_text", RuntimeError), ("project_text_review", AttributeError)]
)
async def test_veilkit_failures_are_safe_protection_errors(
    outbound: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    failure: type[Exception],
) -> None:
    from app.services.protected_runtime import text_review_experiment as adapter

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise failure("synthetic-sensitive-error")

    if stage == "analyze_text":
        request = engines.preview_protected_document(**outbound)
    else:
        pending = await engines.preview_protected_document(**outbound)
        request = _apply(outbound, pending)
    monkeypatch.setattr(adapter, stage, fail)
    with pytest.raises(ProtectionError) as error:
        await request
    assert error.value.code == "PROTECTION_BLOCKED"
    assert "synthetic-sensitive-error" not in error.value.message


@pytest.mark.anyio
async def test_new_review_supersedes_an_in_progress_apply(
    outbound: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.protected_runtime import text_review_experiment as adapter

    pending = await engines.preview_protected_document(**outbound)
    original = adapter.TextReviewDraft.project
    entered, proceed = Event(), Event()

    def pause(draft: adapter.TextReviewDraft, *args: Any, **kwargs: Any) -> Any:
        entered.set()
        assert proceed.wait(1)
        return original(draft, *args, **kwargs)

    monkeypatch.setattr(adapter.TextReviewDraft, "project", pause)
    previous = asyncio.create_task(_apply(outbound, pending))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        newest = await engines.preview_protected_document(**outbound)
    finally:
        proceed.set()
    with pytest.raises(PreviewExpiredError):
        await previous
    assert "preview_id" in await _apply(outbound, newest)
