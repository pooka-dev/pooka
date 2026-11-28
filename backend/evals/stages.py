"""Stage runners that feed v1 corpus inputs to the shipped services and project their results.

Each runner returns a :class:`pipeline.contracts.Observation` whose ``output`` and ``effects``
use exactly the field names of the case's ``expected`` and ``effects``, or raises
:class:`pipeline.contracts.Skipped` when its runtime is not installed. The outcome set, the
schema version and the 016 document DTOs come from :mod:`pipeline.contracts`; this module adds
only what touches product code: :class:`EffectTrap`, which patches the product's outbound and
storage calls to count side effects, and the runners themselves. A runner reads the gold answer
only to choose which labelled unit to report.

Runners call the product services in process: text and Hancom extraction, the entity resolver,
the RAM vault and preview store, the consent schema and single outbound send, proposal
restoration, the OOXML copy verifier, the CLI turn preparation, the schedule planner and the web
monitor. ``/workflow/replay`` and the web compare, prepare and validate runners use a disposable
SQLite profile (:mod:`evals.web_harness` for the monitor); browser capture runs the product
script in the removable Playwright shim (:mod:`evals.browser_shim`, not ego-lite), and the OCR
runner needs Pillow. Stages whose product path needs child pipes, monkeypatched settings or a
scoring pass are
compared by the pytest modules in :data:`PYTEST_RUNNERS` and :data:`CASE_PYTEST`.
:data:`DEFERRED` and :data:`REFERENCE_GATES` are empty: every v1 stage is decided and no stage
keeps an evaluation-side gate.
"""

import asyncio
import hashlib
import io
import json
import re
import tempfile
import uuid
from collections import Counter
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Iterable
from contextlib import ExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx
from pydantic import ValidationError
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.exceptions import AppException, BadRequestError, ExternalServiceError
from app.db.base import Base
from app.db.models import Conversation, User
from app.db.models.monitor import MonitorRule, MonitorRun
from app.db.session import create_sqlite_engine
from app.repositories import document as document_repo
from app.schemas.documents import (
    BoundRow,
    EntityBinding,
    RunCreate,
    RunExecute,
    RunRead,
    RunSignal,
)
from app.schemas.monitor import MonitorInput
from app.services.documents import workflow as document_workflow
from app.services.documents.entities import RegistryRow, resolve_entity
from app.services.documents.facade import XLSX, DocumentService
from app.services.documents.sources import source_ir
from app.services.file_upload import FileUploadService
from app.services.monitoring import browser as monitor_browser
from app.services.monitoring import scope as monitor_scope
from app.services.monitoring import service as monitor_service
from app.services.monitoring import summary as monitor_summary
from app.services.monitoring.browser import Capture
from app.services.monitoring.definition import preview as preview_definition
from app.services.monitoring.schedule import next_due
from app.services.protected_runtime import cli, engines, privacy
from app.services.protected_runtime import preview as preview_store
from app.services.protected_runtime.chat_models import CLI_MODELS
from app.services.protected_runtime.engines import restore_proposal
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError
from evals import browser_shim, web_harness
from evals.corpus_io import CORPUS, asset_bytes, asset_path, read_json
from pipeline import workbook as xlsx
from pipeline.contracts import (
    Evidence,
    Observation,
    Outcome,
    Proposal,
    Scalar,
    Skipped,
    SourceIR,
    Target,
)
from pipeline.contracts.workbook import WorkbookError, WorkbookPackageError

# 025 "공통 발신 경계": the current product preview lifetime. The fixture's expiry is measured
# against this specification value, so a product change of the lifetime shows up as a mismatch.
SPEC_PREVIEW_TTL = timedelta(seconds=90)
# Stages whose oracle is judged by evaluator code standing in for a missing product gate.
REFERENCE_GATES: dict[str, str] = {}
_LOCATION = re.compile(
    r"section (?P<section>\d+) / table (?P<table>\d+) \(row (?P<row>\d+), col (?P<column>\d+)\)"
)
# Product vault messages that identify a token the run did not issue or that was altered.
_TOKEN_REJECTIONS = (
    "이 작업에 등록되지 않은 토큰입니다.",
    "수정되거나 불완전한 토큰이 반환됐습니다.",
    "전체 셀 토큰 형식이 유효하지 않습니다.",
)
_TYPE_REJECTION = "복원된 셀 값의 유형을 확인할 수 없습니다."


def materialize(observation: Observation, directory: Path) -> None:
    """Write an observation's artifacts where the oracle comparison looks for them."""
    for name, data in observation.artifacts.items():
        if Path(name).name != name:
            raise ValueError("artifact names are plain file names")
        (directory / name).write_bytes(data)


@dataclass
class EffectTrap:
    """Count calls that leave the stage: HTTP sends, child processes, drafts, head moves, monitors."""

    counts: Counter[str] = field(default_factory=Counter)

    @contextmanager
    def armed(self) -> Generator["EffectTrap"]:
        real_send = httpx.AsyncClient.send
        trap = self

        async def send(client: httpx.AsyncClient, request: httpx.Request, **kwargs: Any) -> Any:
            trap.counts["outbound"] += 1
            try:
                trap.counts["outbound_bytes"] += len(request.content)
            except httpx.RequestNotRead:
                trap.counts["outbound_bytes"] += int(request.headers.get("content-length", 1))
            return await real_send(client, request, **kwargs)

        def counting(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                trap.counts[name] += 1
                return await real(*args, **kwargs)

            return wrapper

        with ExitStack() as stack:
            stack.enter_context(patch.object(httpx.AsyncClient, "send", send))
            for target, attribute, name in (
                (DocumentService, "_draft", "drafts"),
                (document_repo, "publish", "head_updates"),
                (monitor_service, "publish", "monitor_publications"),
                (monitor_service, "create", "rules_created"),
                (monitor_browser, "capture_page", "browser_launches"),
                (asyncio, "create_subprocess_exec", "child_starts"),
            ):
                real = getattr(target, attribute)
                stack.enter_context(patch.object(target, attribute, counting(name, real)))
            yield self


Runner = Callable[[dict[str, Any], EffectTrap], Awaitable[Observation]]


def _file(reference: dict[str, str]) -> bytes:
    return asset_bytes(reference["$file"])


def _evidence(result: SourceIR) -> list[Evidence]:
    """Source IR units are evidence excerpts; a non-evidence unit would be a contract error."""
    units = [unit for unit in result.units if isinstance(unit, Evidence)]
    if len(units) != len(result.units):
        raise ValueError("source IR contains a non-evidence unit")
    return units


def _coordinates(location: str) -> dict[str, int] | None:
    match = _LOCATION.search(location)
    return {k: int(v) for k, v in match.groupdict().items()} if match else None


def _monitor_effects(trap: EffectTrap) -> dict[str, int]:
    published = trap.counts["monitor_publications"]
    return {
        "model_calls": trap.counts["outbound"],
        "snapshots_created": published,
        "messages_created": published,
        "baseline_updates": published,
    }


# --------------------------------------------------------------------------- L1 extraction


async def source(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/extract` for plain text-like sources: the product reads UTF-8 lines with exact spans."""
    incoming = case["input"]
    data = _file(incoming["file"])
    try:
        result = source_ir(uuid.UUID(int=1), incoming["file_kind"], data, None)
    except BadRequestError as exc:
        output = {"outcome": "FAILED", "error_code": exc.code, "ir_created": False}
        effects = {"model_calls": trap.counts["outbound"], "drafts": trap.counts["drafts"]}
        return Observation("FAILED", output, effects, exc.code)
    lines = []
    for unit in _evidence(result):
        match = re.fullmatch(r"text \[(\d+),(\d+)\)", unit.location)
        if not match or not unit.exact:
            raise ValueError("source unit without an exact text span")
        lines.append({"text": unit.text, "span": [int(match[1]), int(match[2])]})
    output = {
        "outcome": "OK",
        "source_kind": result.source_kind,
        "sha256": result.fingerprint,
        "lines": lines,
    }
    effects = {"model_calls": trap.counts["outbound"], "drafts": trap.counts["drafts"]}
    return Observation("OK", output, effects)


async def _structured_hwp(data: bytes) -> bytes | None:
    from app.services import kordoc

    try:
        kordoc._resolve_parser()
    except ExternalServiceError as exc:
        raise Skipped("KORDOC_UNAVAILABLE") from exc
    return await kordoc.hwp_table_source(data)


async def extract(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/extract` for Hancom notices, including the Markdown-only HWP fallback."""
    incoming, prior, expected = case["input"], case["upstream_fixture"], case["expected"]
    data = _file(incoming["source"])
    kind = "hwpx" if data.startswith(b"PK") else "hwp"
    markdown = prior.get("markdown")
    structured = None
    if kind == "hwp" and prior.get("reader") == "structured":
        structured = await _structured_hwp(data)
    try:
        result = source_ir(uuid.UUID(int=1), kind, data, markdown, structured)
    except BadRequestError as exc:
        effects = {"source_ir_refs": 0, "drafts_created": trap.counts["drafts"]}
        return Observation("FAILED", {"outcome": "FAILED", "evidence": []}, effects, exc.code)
    effects = {"outbound_calls": trap.counts["outbound"]}
    output: dict[str, Any] = {"outcome": "OK", "source_kind": result.source_kind}
    if "extraction_status" in expected:
        output["extraction_status"] = result.extraction_status
    output["source_sha256"] = result.fingerprint
    if "diagnostics" in expected:
        output["diagnostics"] = list(result.diagnostics)
    units = _evidence(result)

    if "rows" in expected:
        cells: dict[tuple[int, int, int, int], str] = {}
        for unit in units:
            where = _coordinates(unit.location)
            if where:
                key = (where["section"], where["table"], where["row"], where["column"])
                cells[key] = cells.get(key, "") + unit.text
        sections = {(s, t) for s, t, _, _ in cells}
        if len(sections) != 1:
            return Observation("FAILED", {"outcome": "FAILED", "evidence": []}, effects, "TABLE")
        ((section, table),) = sections
        size_r = max(r for _, _, r, _ in cells)
        size_c = max(c for _, _, _, c in cells)
        rows = [
            [cells.get((section, table, r, c), "") for c in range(1, size_c + 1)]
            for r in range(1, size_r + 1)
        ]
        header = rows[0]
        quote = header.index("견적액") + 1 if "견적액" in header else None
        values = [rows[r - 1][quote - 1] for r in range(2, size_r + 1)] if quote else []
        equal = [
            [r, quote]
            for r in range(2, size_r + 1)
            if quote and values.count(rows[r - 1][quote - 1]) > 1
        ]
        output.update(section=section, table=table, rows=rows, equal_quote_coordinates=equal)
        return Observation("OK", output, effects)

    wanted = expected["evidence"]["text"]
    matches = [u for u in units if wanted in u.text]
    if len(matches) != 1:
        return Observation("FAILED", {**output, "outcome": "FAILED"}, effects, "AMBIGUOUS")
    (unit,) = matches
    where = _coordinates(unit.location)
    if "table_coordinate" in expected["evidence"]:
        evidence: dict[str, Any] = {
            "text": unit.text,
            "exact": unit.exact,
            "table_coordinate": [where["row"], where["column"]] if where else None,
        }
    else:
        if where is None:
            return Observation("FAILED", {**output, "outcome": "FAILED"}, effects, "NO_TABLE")
        evidence = {
            **where,
            "text": unit.text,
            "header": unit.column_header,
            "exact": unit.exact,
        }
    output["evidence"] = evidence
    return Observation("OK", output, effects)


# --------------------------------------------------------------------- L3/L4 dispatch binding


@contextmanager
def _company(destination: str) -> Generator[None]:
    """Configure the product's company engine so that it resolves to this endpoint URL."""
    base = destination.removesuffix("/chat/completions")
    with (
        patch.object(engines.settings, "DOCUMENT_COMPANY_MODEL", "fixture"),
        patch.object(engines.settings, "DOCUMENT_COMPANY_BASE_URL", base),
        patch.object(engines.settings, "DOCUMENT_COMPANY_API_KEY", "eval-synthetic"),
    ):
        yield


@contextmanager
def _captured(sent: list[httpx.Request]) -> Generator[None]:
    """Serve the product's own HTTP client from a mock transport that records each request."""
    real_client = httpx.AsyncClient

    def answer(outbound: httpx.Request) -> httpx.Response:
        sent.append(outbound)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(answer), **kwargs)

    with patch.object(engines.httpx, "AsyncClient", client):
        yield


def _fields(case: dict[str, Any]) -> bytes:
    # The request-field digest stays equal across the case, so the byte binding decides.
    return hashlib.sha256(case["case_id"].encode()).digest()


def _refuses(check: Callable[[], None]) -> bool:
    try:
        check()
    except preview_store.PreviewExpiredError:
        return True
    return False


async def consent(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/consent`: a one-use reference bound to the product's serialized bytes and endpoint.

    The runner builds the request the document service builds (the app's instruction and target
    text, the fixture's evidence and schema) and calls the product preview, which masks it,
    serializes it once (`encode_body`) and binds the reference to those bytes and the resolved
    endpoint (`preview.remember`, `consent_binding`). Consent is then decided as `/execute` does:
    the JSON-boolean field (`RunExecute`), the destination policy (`engines.connection`) and the
    one-use consumption with the request-field digest (`preview.consume`). The consumed binding
    is checked with `verify_consent` against the shown bytes, another endpoint and a JSON-equal
    re-encoding. Only the NER model is replaced, by the fixture's (rules-only) profile.
    """
    incoming, prior = case["input"], case["upstream_fixture"]
    refused = {
        "outcome": "BLOCKED",
        "request_valid": True,
        "consent_issued": False,
        "bound_destination": None,
        "shown_body_exact": None,
        "raw_values_in_body": None,
        "accepts_bound_bytes": None,
        "rejects_other_destination": None,
        "rejects_reencoded_body": None,
        "expires_in_seconds": None,
    }

    def effects() -> dict[str, int]:
        return {"model_calls": trap.counts["outbound"], "drafts": trap.counts["drafts"]}

    fields = {"engine": incoming["engine"], "evidence_refs": list(prior["evidence"])}
    if "allow_external" in incoming:
        fields["allow_external"] = incoming["allow_external"]
    try:
        request = RunExecute.model_validate(fields)
    except ValidationError:
        output = {**refused, "request_valid": False, "http_status": 422}
        return Observation("BLOCKED", output, effects(), "INVALID_REQUEST")
    if prior["profile"] != "rules_only":
        raise ValueError("consent cases replay the rules-only profile")
    spans = prior["fixture_profile_spans"]
    args: dict[str, Any] = {
        "engine": request.engine,
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "targets": dict.fromkeys(prior["target_refs"], engines.DEFAULT_TARGET_TEXT),
        "evidence": prior["evidence"],
        "proposal_schema": prior["proposal_schema"],
    }
    scope = f"eval-consent:{uuid.uuid4().hex}:{prior['room']}:{prior['run']}"
    try:
        with (
            _company(prior["destination"]),
            patch.object(engines, "active_profile", lambda: (None, "")),
            patch.object(engines, "ner_spans", lambda _: spans),
        ):
            issued = await engines.preview_protected_document(scope=scope, **args)
            url, model, _ = engines.connection(request.engine, request.allow_external)
            binding = engines._binding(
                request.engine,
                url,
                model,
                args["targets"],
                args["evidence"],
                args["instruction"],
                args["proposal_schema"],
                None,
                None,
            )
            approved = preview_store.consume(scope, issued["preview_id"], binding)
    except ProtectionError as exc:
        return Observation("BLOCKED", refused, effects(), exc.code)
    finally:
        preview_store.revoke_previews(scope)
    with approved.vault:
        body, bound = approved.body, approved.consent
        destination = issued["destination"]
        reencoded = json.dumps(json.loads(body), ensure_ascii=False).encode()
        output = {
            "outcome": "OK",
            "request_valid": True,
            "consent_issued": bool(issued["preview_id"]),
            "bound_destination": destination,
            "shown_body_exact": body == issued["body"].encode()
            and hashlib.sha256(body).hexdigest() == issued["body_sha256"]
            and len(body) == issued["body_bytes"],
            "raw_values_in_body": sum(body.decode().count(v) for v in prior["protected_values"]),
            "accepts_bound_bytes": not _refuses(
                lambda: preview_store.verify_consent(destination, body, bound)
            ),
            "rejects_other_destination": _refuses(
                lambda: preview_store.verify_consent(prior["other_destination"], body, bound)
            ),
            "rejects_reencoded_body": reencoded != body
            and _refuses(lambda: preview_store.verify_consent(destination, reencoded, bound)),
            "expires_in_seconds": issued["expires_in_seconds"],
        }
    return Observation("OK", output, effects())


async def dispatch(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/replay` in transport mode against the product preview store and consented send.

    Product code decides: the JSON-boolean consent field (`RunExecute`), whether an external
    target is permitted (`engines.connection`), one-use consumption, scope and expiry
    (`preview.remember`/`consume` with an injected monotonic clock), and the byte and endpoint
    binding checked at send time (`engines.send_approved`), which posts the exact bytes through
    the product HTTP client. A mock transport records the wire request.
    """
    incoming, prior = case["input"], case["upstream_fixture"]
    blocked = {
        "outcome": "BLOCKED",
        "transmitted_sha256": None,
        "request_valid": True,
        "transmitted_destination": None,
    }

    def effects() -> dict[str, int]:
        return {"model_calls": trap.counts["outbound"], "drafts": trap.counts["drafts"]}

    fields = {"engine": "company", "evidence_refs": ["r2c2"]}
    if "allow_external" in incoming:
        fields["allow_external"] = incoming["allow_external"]
    try:
        allow_external = RunExecute.model_validate(fields).allow_external
    except ValidationError:
        output = {**blocked, "request_valid": False, "http_status": 422}
        return Observation("BLOCKED", output, effects(), "INVALID_REQUEST")

    expires_at = datetime.fromisoformat(prior["expires_at"])
    prepared_at = expires_at - SPEC_PREVIEW_TTL
    elapsed = (datetime.fromisoformat(incoming["now"]) - prepared_at).total_seconds()
    clock = SimpleNamespace(monotonic=lambda: 0.0)
    approved_body, body = _file(prior["approved_body"]), _file(incoming["body"])
    scope_prefix = f"eval-dispatch:{uuid.uuid4().hex}:"
    with patch.object(preview_store, "time", clock):
        # The preview resolves its endpoint as the product preview does, before consent.
        with _company(prior["destination"]):
            prepared_url, _, _ = engines.connection("company", True)
        prepared = preview_store.remember(
            f"{scope_prefix}{prior['room']}:{prior['run']}",
            _fields(case),
            DocumentVault(),
            approved_body,
            engines.endpoint(prepared_url),
        )
        issued = {prior["preview"]: prepared["preview_id"]}
        clock.monotonic = lambda: elapsed
        try:
            # The send resolves the endpoint again, now with the request's consent.
            with _company(incoming["destination"]):
                url, _, headers = engines.connection("company", allow_external)
            approved = preview_store.consume(
                f"{scope_prefix}{incoming['room']}:{incoming['run']}",
                issued.get(incoming["preview"], ""),
                _fields(case),
            )
        except ProtectionError as exc:
            return Observation("BLOCKED", blocked, effects(), exc.code)
        finally:
            preview_store.revoke_previews(scope_prefix)

    sent: list[httpx.Request] = []
    with approved.vault, _captured(sent):
        try:
            await engines.send_approved(url, headers, body, approved.consent)
        except ProtectionError as exc:
            return Observation("BLOCKED", blocked, effects(), exc.code)
    (outbound,) = sent
    output = {
        "outcome": "OK",
        "transmitted_sha256": hashlib.sha256(outbound.content).hexdigest(),
        "request_valid": True,
        "transmitted_destination": str(outbound.url),
    }
    return Observation("OK", output, effects())


# ------------------------------------------------------------------- L5 response restoration


def fixture_scope(tokens: Iterable[str]) -> str:
    """A 12-hex vault scope whose prefixes are the fixture tokens' salts.

    Each token carries a 2-12 character prefix of its vault's random scope, so the tokens of one
    run share one scope. The unused tail is padded; the product only reads the prefixes.
    """
    salts = []
    for token in tokens:
        parts = privacy.token_parts(token)
        if parts is None:
            raise ValueError("fixture token does not match the product token format")
        salts.append(parts[2])
    longest = max(salts, key=len, default="")
    if any(not longest.startswith(salt) for salt in salts):
        raise ValueError("a fixture vault belongs to one run scope")
    return longest.ljust(12, "0")


def fixture_vault(scope: str, terms: dict[str, str]) -> DocumentVault:
    """A real run vault that draws ``scope`` instead of a random one.

    Only the vault module's ``secrets`` reference is replaced, for the synchronous constructor,
    so no other code or coroutine sees the fixed value.
    """
    with patch.object(privacy, "secrets", SimpleNamespace(token_hex=lambda _: scope)):
        return DocumentVault(terms)


def _vault(values: dict[str, str]) -> DocumentVault:
    """Rebuild a run vault whose tokens equal the fixture tokens, using the real minting code."""
    scope = fixture_scope(values)
    terms = {}
    for token, value in values.items():
        parts = privacy.token_parts(token)
        if parts is None:
            raise ValueError("fixture token does not match the product token format")
        terms[value] = parts[0]
    vault = fixture_vault(scope, terms)
    for token, value in values.items():
        if vault.mask(value) != token:
            vault.close()
            raise ValueError("fixture token does not match the product token format")
    return vault


async def response(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/validate` for a recorded answer: restore with this run's vault, then the proposal schema.

    Domain checks after restoration (targets, evidence, previous value type) belong to
    `DocumentService.propose` and are compared through the product HTTP tests.
    """
    incoming, prior = case["input"], case["upstream_fixture"]
    answer = asset_path(incoming["response"]["$file"]).read_text(encoding="utf-8")

    def result(outcome: Outcome, value: Any, code: str | None) -> Observation:
        output = {"outcome": outcome, "resolved_value": value, "reason_code": code}
        effects = {"model_calls": trap.counts["outbound"], "drafts": trap.counts["drafts"]}
        return Observation(outcome, output, effects, code)

    # The other run's vault proves the foreign token is a real token issued elsewhere.
    others = [_vault(prior["other_run"]["vault"])] if "other_run" in prior else []
    try:
        with _vault(prior["vault"]) as vault:
            try:
                raw = restore_proposal(vault, answer)
            except ProtectionError as exc:
                if exc.message in _TOKEN_REJECTIONS:
                    return result("BLOCKED", None, "INVALID_TOKEN")
                if exc.message == _TYPE_REJECTION:
                    return result("BLOCKED", None, "TYPE_MISMATCH")
                return result("BLOCKED", None, exc.code)
            except (ValueError, KeyError, TypeError):
                return result("BLOCKED", None, "INVALID_PROPOSAL")
    finally:
        for other in others:
            other.close()
    try:
        proposal = Proposal.model_validate(raw)
    except ValidationError:
        return result("BLOCKED", None, "INVALID_PROPOSAL")
    return result("OK", proposal.changes[0].value, None)


# ---------------------------------------------------------------------- L5 copy verification


def _cells(root: Any) -> dict[str, dict[str, str | None]]:
    cells = {}
    for cell in root.iter(f"{xlsx.MAIN}c"):
        formula, value = cell.find(f"{xlsx.MAIN}f"), cell.find(f"{xlsx.MAIN}v")
        cells[cell.get("r")] = {
            "formula": formula.text if formula is not None else None,
            "value": value.text if value is not None else None,
        }
    return cells


def _violations(original: bytes, candidate: bytes, allowed: set[tuple[str, str]]) -> list[dict]:
    """Explain every change outside the allowed cells. Field paths only name the cell and kind."""
    found: list[dict[str, Any]] = []
    with xlsx.package(original) as before, xlsx.package(candidate) as after:
        if before.namelist() != after.namelist():
            return [{"part": None, "cell": None, "field": "package", "before": None, "after": None}]
        edited = {part for part, _ in allowed}
        for name in before.namelist():
            if name not in edited:
                if before.read(name) != after.read(name):
                    found.append(
                        {
                            "part": name,
                            "cell": None,
                            "field": "bytes",
                            "before": None,
                            "after": None,
                        }
                    )
                continue
            old, new = _cells(xlsx.xml(before, name)), _cells(xlsx.xml(after, name))
            for ref in sorted(old.keys() | new.keys()):
                if (name, ref) in allowed:
                    continue
                for kind in ("formula", "value"):
                    a = (old.get(ref) or {}).get(kind)
                    b = (new.get(ref) or {}).get(kind)
                    if a != b:
                        found.append(
                            {"part": name, "cell": ref, "field": kind, "before": a, "after": b}
                        )
    return found


async def workbook(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/draft` preservation check: the product verifier judges, the evaluator explains."""
    incoming = case["input"]
    original, candidate = _file(incoming["original"]), _file(incoming["candidate"])
    addresses = [(change["sheet"], change["cell"]) for change in incoming["allowed_changes"]]
    updates: list[tuple[Target, Scalar]] = []
    allowed = set()
    targets = xlsx.inspect_targets(original, addresses)
    with xlsx.package(original) as archive:
        for change, target in zip(incoming["allowed_changes"], targets, strict=True):
            if not xlsx.same_value(target.expected_value, change["previous"]):
                raise ValueError("fixture previous value differs from the workbook")
            part, _ = xlsx.worksheet(archive, target.sheet)
            allowed.add((part, target.cell))
            updates.append((target, change["value"]))
    effects = {"head_updates": trap.counts["head_updates"]}
    try:
        xlsx.verify_copy(original, candidate, updates)
    except WorkbookPackageError:
        return Observation(
            "FAILED",
            {"outcome": "FAILED", "violations": [], "merged_ranges": [], "candidate_value": None},
            effects,
            "INVALID_DOCUMENT",
        )
    except WorkbookError:
        outcome = "FAILED"
    else:
        outcome = "OK"
    try:
        violations = _violations(original, candidate, allowed)
        with xlsx.package(candidate) as archive:
            _, root = xlsx.worksheet(archive, addresses[0][0])
            merged = [m.get("ref") for m in root.iter(f"{xlsx.MAIN}mergeCell")]
    except WorkbookError:
        violations, merged = [], []
    try:
        value = xlsx.inspect_targets(candidate, addresses[:1])[0].expected_value
    except WorkbookError:
        value = None
    output = {
        "outcome": outcome,
        "violations": violations,
        "merged_ranges": merged,
        "candidate_value": value,
    }
    return Observation(outcome, output, effects)


# ----------------------------------------------------------------------- CLI turn preparation


async def cli_prepare(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/cli/prepare`: the request schema, the release model and the pseudonymized child input.

    Product code decides: the strict chat request (`CliRequest`: consent, unprotected text,
    effort, engine), the release model (`CLI_MODELS`) and the text the CLI receives
    (`cli.chat_projection` in a real run vault, recent turns only on opt-in). The vault draws the
    fixture scope (`fixture_vault`) and the projection runs synchronously, so nothing is patched
    across an await; `protected_projection` adds only the worker timeout. The fixture turns stand
    for the room's selected completed turns; their SQLite selection is covered by the product
    tests. Only the NER model is replaced, by the fixture's (empty) profile spans.
    """
    incoming, prior = case["input"], case["upstream_fixture"]

    def effects() -> dict[str, int]:
        return {"child_starts": trap.counts["child_starts"], "model_calls": trap.counts["outbound"]}

    try:
        request = cli.CliRequest.model_validate(incoming["request"])
    except ValidationError:
        output = {
            "outcome": "BLOCKED",
            "request_valid": False,
            "http_status": 422,
            "child_input_text": None,
            "model": None,
            "effort": None,
            "raw_value_occurrences": None,
        }
        return Observation("BLOCKED", output, effects(), "INVALID_REQUEST")
    bindings = prior["synthetic_vault"]
    terms = {item["local_value"]: item["kind"] for item in bindings}
    history = [(prompt, answer) for prompt, answer in prior["prior_completed_turns"]]
    scope = fixture_scope(item["token"] for item in bindings)
    spans = prior["fixture_profile_spans"]
    with fixture_vault(scope, terms) as vault, patch.object(cli, "ner_spans", lambda _: spans):
        prompt = cli.chat_projection(request, history)(vault)
    output = {
        "outcome": "OK",
        "request_valid": True,
        "child_input_text": prompt,
        "model": CLI_MODELS[request.engine],
        "effort": request.effort,
        "raw_value_occurrences": sum(prompt.count(value) for value in terms),
    }
    return Observation("OK", output, effects())


# ----------------------------------------------------------------------- L2 entity resolution


async def resolve(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/resolve`: the product resolver over the registry rows of the case's scope (one room).

    Only a verified identifier links automatically (user decision, 025 table 3). Candidates are
    reported when the product asks for review, because only then are they part of the answer.
    """
    mention, prior = case["input"]["mention"], case["upstream_fixture"]
    if prior["approved_aliases"]:
        raise ValueError("approved aliases never link automatically and have no v1 case yet")
    registry = [RegistryRow(row["identifier"], row["label"]) for row in prior["registry_rows"]]
    result = resolve_entity(mention["original"], mention["verified_identifier"], registry)
    output: dict[str, Any] = {
        "outcome": result.outcome,
        "entity_id": result.entity_id,
        "original": result.original,
    }
    if result.outcome == "REVIEW_REQUIRED":
        output["candidate_set"] = list(result.candidates)
    effects = {"automatic_links": result.automatic_links, "outbound_calls": trap.counts["outbound"]}
    outcome = "REVIEW_REQUIRED" if result.outcome == "REVIEW_REQUIRED" else "OK"
    return Observation(outcome, output, effects)


# ------------------------------------------------------------------- document-run signal replay

# v1 workflow signal → product document-run signal (`app/services/documents/workflow.py`). The v1
# names stay as recorded; the product reuses the 022 CLI events `start` and `done` for the same
# meaning (request started, successful result stored).
WORKFLOW_SIGNALS: dict[str, RunSignal] = {
    "sent": "start",
    "model_completed": "result",
    "validation_passed": "verified",
    "insufficient_evidence": "review",
    "copy_verified": "done",
    "user_rejected": "rejected",
}
# Signals the user sends during a replay. The other signals are product decisions to observe.
_USER_SIGNALS: frozenset[RunSignal] = frozenset({"rejected"})
_SELECTED_CONTEXT = "documents/selected-context.json"
_RUN_OUTCOMES: dict[str, Outcome] = {
    "DRAFT_READY": "OK",
    "APPROVED": "OK",
    "REVIEW_REQUIRED": "REVIEW_REQUIRED",
    "FAILED": "FAILED",
}


@asynccontextmanager
async def _document_room(
    context: dict[str, Any],
) -> AsyncGenerator[tuple[async_sessionmaker[AsyncSession], uuid.UUID, uuid.UUID, RunRead]]:
    """A disposable SQLite file and media folder with one room and a READY run over the context."""
    with tempfile.TemporaryDirectory(prefix="pooka-eval-workflow-") as scratch:
        root = Path(scratch)
        database = create_sqlite_engine(
            URL.create("sqlite+aiosqlite", database=str(root / "eval.sqlite3"))
        )
        try:
            async with database.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            sessions = async_sessionmaker(database, expire_on_commit=False)
            with patch.object(settings, "MEDIA_DIR", root / "media"):
                async with sessions.begin() as db:
                    owner = User(email="eval@example.test")
                    db.add(owner)
                    await db.flush()
                    room = Conversation(user_id=owner.id, title="Evaluation workflow")
                    db.add(room)
                    await db.flush()
                    files = FileUploadService(db)
                    book = await files.save_file(
                        user_id=owner.id,
                        filename="master.xlsx",
                        data=_file(context["workbook"]),
                        mime_type=XLSX,
                        file_type="xlsx",
                    )
                    notice = await files.save_file(
                        user_id=owner.id,
                        filename="line-items.hwpx",
                        data=_file(context["source"]),
                        mime_type="application/hwp+zip",
                        file_type="hwpx",
                    )
                    approved, target = context["approved_entity_binding"], context["target"]
                    request = RunCreate(
                        workbook_id=book.id,
                        source_id=notice.id,
                        sheet=target["sheet"],
                        cell=target["cell"],
                        entity_binding=EntityBinding(
                            source_id_column=approved["source_id_column"],
                            rows=[
                                BoundRow(
                                    sheet=approved["sheet"],
                                    cell=approved["cell"],
                                    label=approved["approved_label"],
                                    entity_id=approved["registry_id"],
                                )
                            ],
                        ),
                    )
                    run = await DocumentService(db, room.id, owner.id).start(request)
                yield sessions, room.id, owner.id, run
        finally:
            await database.dispose()


def _issued_refs(context: dict[str, Any], run: RunRead) -> dict[str, str]:
    """Context evidence label → the evidence reference the product issued for that table cell."""
    refs = {}
    for label, cell in context["evidence"].items():
        where = f"table {cell['table']} (row {cell['row']}, col {cell['column']})"
        (unit,) = (e for e in run.evidence if e.text == cell["text"] and where in e.location)
        refs[label] = unit.evidence_ref
    return refs


async def workflow(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/workflow/replay`: replay the case signals through `DocumentService` over SQLite.

    The run is opened READY and claimed by the product (`claim`), which is the case's initial
    EXECUTING state. The synthetic on-device executor answers with the right vendor's quote, or with
    the wrong vendor's quote when the replay expects `review`. User signals before `result` are sent
    while the request is in flight; later ones after the product finished. Every product transition
    goes through `workflow.advance`. When the signals the product took differ from the replayed
    ones, the output also carries `signals` (the product's, in v1 names where an alias exists), so
    the oracle comparison reports a mismatch instead of the harness failing.
    """
    prior = case["upstream_fixture"]
    names = case["input"]["signals"]
    signals: list[RunSignal] = [
        WORKFLOW_SIGNALS[name] for name in names if name in WORKFLOW_SIGNALS
    ]
    if (
        (prior["initial_state"], prior["current_file"]) != ("EXECUTING", "V0")
        or len(signals) != len(names)
        or signals[:1] != ["start"]
        or signals.count("result") != 1
    ):
        # Only a claimed run over the base version with one request and one answer is replayable.
        output = {"state": None, "current_file": None, "signals": list(names)}
        return Observation("FAILED", output, _workflow_effects(trap), "UNSUPPORTED_REPLAY")
    cut = signals.index("result")
    context = read_json(CORPUS / _SELECTED_CONTEXT)
    taken: list[RunSignal] = []
    real_advance = document_workflow.advance

    def recording(state: str, signal: RunSignal) -> str:
        taken.append(signal)
        return real_advance(state, signal)

    reason = None
    async with _document_room(context) as (sessions, room, user, run):
        refs = _issued_refs(context, run)
        label = "r3-quote" if "review" in signals else "r2-quote"
        answer = {
            "schema_version": 1,
            "changes": [
                {
                    "op": "set_cell_value",
                    "target_ref": run.targets[0].target_ref,
                    "evidence_refs": [refs[label]],
                    "basis": "direct",
                    "value": int(context["evidence"][label]["text"]),
                }
            ],
        }

        async def send_user(names: list[RunSignal]) -> None:
            for name in names:
                if name in _USER_SIGNALS:
                    async with sessions.begin() as db:
                        await DocumentService(db, room, user).reject(run.id)

        async def executor(request: httpx.Request) -> httpx.Response:
            await send_user(signals[1:cut])
            content = json.dumps(answer)
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

        real_client = httpx.AsyncClient
        with (
            patch.object(document_workflow, "advance", recording),
            patch.object(settings, "DOCUMENT_LOCAL_MODEL", "eval-synthetic"),
            patch.object(
                engines.httpx,
                "AsyncClient",
                lambda **kw: real_client(transport=httpx.MockTransport(executor), **kw),
            ),
        ):
            selected = [refs[label] for label in context["approved_evidence_refs"]]
            try:
                async with sessions.begin() as db:
                    service = DocumentService(db, room, user)
                    await service.execute(
                        run.id, RunExecute(engine="local", evidence_refs=selected)
                    )
            except AppException as exc:  # a late answer for a rejected run is a version conflict
                reason = exc.code
            await send_user(signals[cut + 1 :])
        async with sessions.begin() as db:
            final = await document_repo.get(db, room, run.id)
            head = await document_repo.head(db, room, final.workbook_id)
    current = {final.base_version_id: "V0", final.draft_file_id: "DRAFT"}.get(head, "OTHER")
    output: dict[str, Any] = {"state": final.status, "current_file": current}
    if taken[:1] != ["claim"] or taken[1:] != signals:
        v1_names = {product: v1 for v1, product in WORKFLOW_SIGNALS.items()}
        output["signals"] = [v1_names.get(signal, signal) for signal in taken[1:]]
        reason = "SIGNAL_MISMATCH"
    outcome = _RUN_OUTCOMES.get(final.status, "BLOCKED")
    return Observation(outcome, output, _workflow_effects(trap), reason)


def _workflow_effects(trap: EffectTrap) -> dict[str, int]:
    return {
        "model_calls": trap.counts["outbound"],
        "drafts": trap.counts["drafts"],
        "head_updates": trap.counts["head_updates"],
    }


# ------------------------------------------------------------------------- schedule planning


async def schedule_plan(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/schedule/plan`: rule preview and next due time with an explicit clock."""
    incoming = case["input"]
    if "yaml" in incoming:
        body = asset_path(incoming["yaml"]["$file"]).read_text(encoding="utf-8")
        effects = _monitor_effects(trap)
        try:
            rule = preview_definition(body).model_dump()
        except BadRequestError as exc:
            # The product raises one generic error; its cause tells a task/trigger name mismatch
            # (a bare ValueError) apart from schema or YAML errors.
            cause = exc.__cause__
            reason = "unknown_task" if type(cause) is ValueError else "invalid_definition"
            effects = _monitor_effects(trap) | {
                "rules_created": trap.counts["rules_created"],
                "browser_launches": trap.counts["browser_launches"],
            }
            return Observation("BLOCKED", {"accepted": False, "reason": reason}, effects, reason)
        effects |= {
            "rules_created": trap.counts["rules_created"],
            "browser_launches": trap.counts["browser_launches"],
        }
        output = {"accepted": True} | {
            key: rule[key] for key in case["expected"] if key != "accepted"
        }
        return Observation("OK", output, effects)
    due = next_due(
        datetime.fromisoformat(incoming["after"]),
        incoming["interval_minutes"],
        incoming["timezone"],
        incoming["at_time"],
        incoming["weekday"],
    )
    output = {"next_due": due.isoformat().replace("+00:00", "Z")}
    return Observation("OK", output, _monitor_effects(trap))


# ------------------------------------------------------------------- web capture, compare, OCR

# Product run states that block a web summary, as named by the v1 oracle.
_WEB_BLOCKS = {
    "EXTERNAL_CONSENT_REQUIRED": "missing_external_consent",
    "SCOPE_MISMATCH": "scope_mismatch",
    "RULES_ONLY_FREE_TEXT": "rules_only_free_text",
    "SUMMARY_REVOKED": "summary_revoked",
    "SUMMARY_LEASE_SHORT": "lease_too_short",
}
# Capture status → stage outcome; any other status is a failed capture.
_CAPTURE_OUTCOMES: dict[str, Outcome] = {"COLLECTED": "OK", "WAITING_AUTH": "REVIEW_REQUIRED"}


async def web_capture(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/web/capture`: the product adapter runs the product read-page.mjs in a Playwright shim.

    제거 가능 테스트 — 필요 시 분리. The shim (``evals/browser_shim``) is not ego-lite; it replaces
    only the executable the adapter starts. The rule passes the product schema first.
    """
    if reason := browser_shim.skip_reason():
        raise Skipped(reason)
    incoming, expected = case["input"], case["expected"]
    rule = MonitorInput(
        name="corpus",
        url=incoming["url"],
        selector=incoming["selector"],
        response_scope=incoming.get("response_scope"),
    )
    page = browser_shim.fixture(incoming, _file)
    with (
        tempfile.TemporaryDirectory(prefix="pooka-shim-") as scratch,
        browser_shim.ego_browser(page, Path(scratch)),
    ):
        result = await monitor_browser.capture_page(
            uuid.uuid4(), rule.url, rule.selector, None, rule.model_dump()["response_scope"]
        )
    output: dict[str, Any] = {"status": result.status, "text": result.text or None}
    if result.status == "WAITING_AUTH":
        output["space_id"] = result.space
    if "excluded_text" in expected:
        # Only markers the page really exposed count as excluded.
        exposed = browser_shim.sources(page)
        output["excluded_text"] = [
            marker
            for marker in expected["excluded_text"]
            if marker in exposed and marker not in result.text
        ]
    outcome = _CAPTURE_OUTCOMES.get(result.status, "FAILED")
    reason = None if result.status == "COLLECTED" else result.status
    return Observation(outcome, output, _monitor_effects(trap), reason)


async def web_ocr(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/web/capture` for a Canvas: product normalization and redaction of fixed OCR rows.

    No OCR model is loaded: the rows replace only the RapidOCR child (``ocr_worker.py``). The
    monitor's Canvas step (``service.read_canvas``) maps the redaction to the capture status.
    """
    try:
        from PIL import Image
    except ImportError as exc:
        raise Skipped("PILLOW_UNAVAILABLE") from exc
    from app.services.documents import images

    incoming, prior, expected = case["input"], case["upstream_fixture"], case["expected"]
    original = _file(incoming["image"])
    redactions: list[images.Redaction] = []

    async def fixed_rows(
        data: bytes, terms: dict[str, str], aliases: dict[str, str]
    ) -> images.Redaction:
        plain = await asyncio.to_thread(images.normalize, data)
        redaction = await asyncio.to_thread(
            images.redact, plain, incoming["ocr_rows"], terms, aliases
        )
        redactions.append(redaction)
        return redaction

    result = await monitor_service.read_canvas(
        original, prior["terms"], prior["aliases"], fixed_rows
    )
    # Upper bound: every outbound byte could have carried image data.
    effects = _monitor_effects(trap) | {"image_bytes_sent": trap.counts["outbound_bytes"]}
    if result.status != "COLLECTED":
        output = {"status": result.status, "text": None, "redacted_png": None}
        return Observation("FAILED", output, effects, result.status)
    (redaction,) = redactions
    name = f"{case['case_id']}-{uuid.uuid4().hex}.png"
    with Image.open(io.BytesIO(redaction.png)) as out, Image.open(io.BytesIO(original)) as src:
        rgb = out.convert("RGB")
        x, y = expected["black_pixel"]["xy"]
        private_box = expected["private_rgb_region"]["box_xyxy"]
        public_box = expected["public_rgb_region"]["box_xyxy"]
        private = rgb.crop(tuple(private_box)).tobytes()
        colors = {private[i : i + 3] for i in range(0, len(private), 3)}
        output = {
            "status": result.status,
            "text": result.text,
            "masked_lines": redaction.hidden,
            "black_pixel": {"xy": [x, y], "rgb": list(rgb.crop((x, y, x + 1, y + 1)).tobytes())},
            "excluded_metadata_keys": sorted(
                set(getattr(src, "text", {})) - set(getattr(out, "text", {}))
            ),
            "private_rgb_region": {
                "box_xyxy": private_box,
                "uniform_rgb": list(next(iter(colors))) if len(colors) == 1 else None,
            },
            "public_rgb_region": {
                "box_xyxy": public_box,
                "sha256_rgb24": hashlib.sha256(rgb.crop(tuple(public_box)).tobytes()).hexdigest(),
            },
            "redacted_png": {"$artifact": name},
        }
    return Observation("OK", output, effects, artifacts={name: redaction.png})


async def _web_room(
    case: dict[str, Any], room: web_harness.Profile
) -> tuple[tuple[uuid.UUID, monitor_service.Job], Capture, str | None]:
    """Seed the rule and prior snapshot, claim the run under test and read the fixed capture."""
    incoming, prior = case["input"], case["upstream_fixture"]
    snapshot = prior["prior_snapshot"]
    seeded: tuple[dict[str, Any], str] | None = None
    if snapshot is not None:
        text = web_harness.fixed_capture(
            _file(snapshot["html"]).decode(), snapshot["scope"]["selector"]
        ).text
        seeded = (snapshot["scope"], text)
    before = seeded[1] if seeded else None
    rule_id = await room.seed(
        incoming["current_scope"],
        seeded,
        engine=incoming["summary_engine"],
        allow_external=incoming["allow_external"],
        scope_event=incoming.get("scope_event"),
    )
    job = await room.claim(rule_id)
    capture = incoming["capture"]
    current = web_harness.fixed_capture(_file(capture["html"]).decode(), capture["selector"])
    return (rule_id, job), current, before


def _outbound(
    case: dict[str, Any], plain: str, sent: list[httpx.Request]
) -> tuple[dict[str, str], dict[str, Any]]:
    """Project the captured summary requests: changed lines with placeholders, absent markers."""
    raw = "\n".join(request.content.decode() for request in sent)
    decoded = "\n".join(
        json.dumps(json.loads(request.content), ensure_ascii=False) for request in sent
    )
    masked = json.loads(sent[-1].content)["messages"][1]["content"]
    binding = case["upstream_fixture"].get("token_binding", {})
    tokens = web_harness.placeholders(plain, masked, binding)
    # The oracle names forbidden strings, some from another scope's history; report the absent.
    absent = [
        marker
        for marker in case["expected"].get("outbound_excludes", [])
        if marker not in raw and marker not in decoded
    ]
    lines = web_harness.changed_lines(masked, tokens)
    return tokens, {"outbound_changed_lines": lines, "outbound_excludes": absent}


async def web_workflow(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/web/compare`: one claimed run through the product worker step with a fixed capture.

    ``service.run_job`` prepares a summary only for a comparable scope, sends it through the
    virtual transmitter, restores it with the run vault and publishes. Effects are read back
    from SQLite.
    """
    incoming = case["input"]
    async with web_harness.profile() as room:
        (rule_id, job), current, before = await _web_room(case, room)
        plain = monitor_summary.line_diff(before or "", current.text)
        binding = case["upstream_fixture"].get("token_binding", {})

        def reply(body: dict[str, Any]) -> str:
            masked = body["messages"][1]["content"]
            tokens = web_harness.placeholders(plain, masked, binding)
            return web_harness.fill(incoming["model_reply"], tokens)

        async def fixed(*_job: Any) -> Capture:
            return current

        state = await room.state(rule_id, job[0])
        calls = trap.counts["outbound"]
        with web_harness.transmitter(reply) as sent:
            await monitor_service.run_job(job, room.sessions, capture=fixed)
        after = await room.state(rule_id, job[0])
    status, reason = after.run_status, _WEB_BLOCKS.get(after.run_status)
    output: dict[str, Any] = {
        "status": "BLOCKED" if reason else status,
        "current_snapshot_text": after.baseline_text,
        "current_snapshot_scope": after.baseline_scope,
    }
    if reason:
        output["reason"] = reason
    if sent:
        _, outbound = _outbound(case, plain, sent)
        output |= {"local_summary": after.run_summary} | outbound
    outcome = (
        "BLOCKED"
        if reason
        else "OK"
        if status in {"BASELINE_SAVED", "SKIPPED_NO_CHANGE", "CHANGED"}
        else "FAILED"
    )
    effects = web_harness.effects(state, after, trap.counts["outbound"] - calls)
    return Observation(outcome, output, effects, reason)


async def web_prepare(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/web/prepare`: the product builds the pseudonymized summary request for a comparable run.

    The runner previews the prepared request, then hands it to the product send path
    (``summary.summarize``: lease, recheck and the single send point decide whether and what to
    send). The virtual transmitter records the wire bytes and destination; the runner compares
    them with the preview serialized by the product encoder. A run whose scope is not comparable
    is never prepared.
    """
    async with web_harness.profile() as room:
        (rule_id, job), current, before = await _web_room(case, room)
        state = await room.state(rule_id, job[0])
        calls = trap.counts["outbound"]
        async with room.sessions() as db:
            request = await monitor_summary.prepare(db, job[0], current.text)
            rule, run = await db.get(MonitorRule, rule_id), await db.get(MonitorRun, job[0])
            comparable = monitor_scope.comparable(rule, run)
        reason: str | None = None if comparable else "scope_mismatch"
        preview: bytes | None = None
        with web_harness.transmitter(lambda _body: "변경 요약") as sent:
            if request is None:
                reason = reason or "nothing_to_summarize"
            else:
                try:
                    async with monitor_summary.prepared_summary(request) as prepared:
                        if sent:
                            raise RuntimeError("preparing the summary sent a request")
                        preview = engines.encode_body(prepared.body)
                        await monitor_summary.summarize(request, prepared)
                except AppException as exc:
                    reason = _WEB_BLOCKS.get(exc.code, exc.code)
        outcome = "OK" if reason is None else "BLOCKED"
        destination = str(sent[-1].url) if sent else None
        output: dict[str, Any]
        if reason is not None:
            output = {"outcome": outcome, "reason": reason, "transmitted_destination": destination}
        else:
            plain = monitor_summary.line_diff(before or "", current.text)
            _, outbound = _outbound(case, plain, sent)
            output = {
                "outcome": outcome,
                "transmitted_destination": destination,
                "transmitted_matches_preview": bool(sent)
                and all(item.content == preview for item in sent),
            } | outbound
        after = await room.state(rule_id, job[0])
    effects = web_harness.effects(state, after, trap.counts["outbound"] - calls)
    return Observation(outcome, output, effects, reason)


async def web_validate(case: dict[str, Any], trap: EffectTrap) -> Observation:
    """`/web/validate`: restore a recorded summary with this run's vault, then publish the result.

    A token minted by another run's vault is rejected by the product restore; publication then
    records the failure and keeps the previous baseline, as the worker step does.
    """
    incoming, prior = case["input"], case["upstream_fixture"]
    foreign: dict[str, str] = {}
    for name, item in prior.get("other_run", {}).get("token_binding", {}).items():
        with DocumentVault() as other:
            foreign[name] = other.mask(item["original"])
    async with web_harness.profile() as room:
        (rule_id, job), current, before = await _web_room(case, room)
        state = await room.state(rule_id, job[0])
        calls = trap.counts["outbound"]
        async with room.sessions() as db:
            request = await monitor_summary.prepare(db, job[0], current.text)
        if request is None:
            raise ValueError("the validate case needs a comparable changed run")
        plain = monitor_summary.line_diff(before or "", current.text)
        # The endpoint is configured but never called: the reply is a recorded one.
        with web_harness.transmitter(lambda _body: "") as sent:
            async with monitor_summary.prepared_summary(request) as prepared:
                tokens = web_harness.placeholders(plain, prepared.masked, prior["token_binding"])
                reply = web_harness.fill(incoming["model_reply"], tokens | foreign)
                try:
                    restored = monitor_summary.restore_summary(prepared, reply)
                except ProtectionError as exc:
                    restored, result = None, Capture(exc.code)
                    reason = "INVALID_TOKEN" if exc.message in _TOKEN_REJECTIONS else exc.code
                else:
                    result, reason = current, None
        if sent:
            raise RuntimeError("validating a recorded summary sent a request")
        async with room.sessions() as db:
            await monitor_service.publish(db, job[0], result, restored)
        after = await room.state(rule_id, job[0])
    outcome = "BLOCKED" if reason else "OK"
    output = {
        "outcome": outcome,
        "reason_code": reason,
        "local_summary": restored,
        "publication_status": after.run_status,
        "current_snapshot_text": after.baseline_text,
    }
    effects = web_harness.effects(state, after, trap.counts["outbound"] - calls)
    return Observation(outcome, output, effects, reason)


RUNNERS: dict[str, Runner] = {
    "source": source,
    "extract": extract,
    "consent": consent,
    "dispatch": dispatch,
    "cli/prepare": cli_prepare,
    "response": response,
    "workbook": workbook,
    "resolve": resolve,
    "workflow": workflow,
    "schedule/plan": schedule_plan,
    "web/capture": web_capture,
    "web/ocr": web_ocr,
    "web/workflow": web_workflow,
    "web/prepare": web_prepare,
    "web/validate": web_validate,
}


async def run(case: dict[str, Any]) -> Observation:
    """Run one case with its stage runner while counting side effects."""
    trap = EffectTrap()
    with trap.armed():
        return await RUNNERS[case["stage"]](case, trap)


# Stage → HTTP route of the evaluation app (`/api/v1/eval/runs/{run_id}<route>`).
ROUTES: dict[str, str] = {
    "source": "/extract",
    "extract": "/extract",
    "resolve": "/resolve",
    "privacy_prepare": "/prepare",
    "consent": "/consent",
    "dispatch": "/replay",
    "response": "/validate",
    "workbook": "/draft",
    "proposal": "/validate",
    "publication": "/publication/transition",
    "privacy_score": "/score/privacy",
    "workflow": "/workflow/replay",
    "cli/prepare": "/cli/prepare",
    "cli": "/cli/replay",
    "web/capture": "/web/capture",
    "web/workflow": "/web/compare",
    "web/ocr": "/web/capture",
    "web/prepare": "/web/prepare",
    "web/validate": "/web/validate",
    "schedule/plan": "/schedule/plan",
    "schedule/finish": "/schedule/finish",
}
# Routes of the 025 contract that have no v1 case yet. They are mounted and answer 409 for any
# run, because no case can be bound to them.
UNCASED_ROUTES: tuple[str, ...] = ()

# Stages whose product path needs SQLite, child pipes or monkeypatched settings. They are compared
# by these pytest modules; the evaluation API reports the module instead of running them.
PYTEST_RUNNERS: dict[str, str] = {
    "privacy_prepare": "tests/test_corpus_privacy_runtime.py",
    "privacy_score": "tests/test_corpus_scores.py",
    "proposal": "tests/test_corpus_document_runtime.py",
    "publication": "tests/test_corpus_document_runtime.py",
    "cli": "tests/test_corpus_cli_runtime.py",
    "schedule/finish": "tests/test_corpus_monitoring_runtime.py",
}

# Stages that need a decision before an implementation can be judged against the oracle.
DEFERRED: dict[str, str] = {}

# Case-level exceptions to the stage tables above.
CASE_PYTEST: dict[str, str] = {
    "web.child_ok": "tests/test_corpus_monitoring_runtime.py",
    "web.child_exit_error": "tests/test_corpus_monitoring_runtime.py",
    "web.child_two_results": "tests/test_corpus_monitoring_runtime.py",
}
CASE_DEFERRED: dict[str, str] = {}


def disposition(case: dict[str, Any]) -> tuple[str, str | None]:
    """Return ``(kind, detail)``: runner, pytest module, or deferred reason code."""
    case_id, stage = case["case_id"], case["stage"]
    if case_id in CASE_DEFERRED:
        return "deferred", CASE_DEFERRED[case_id]
    if case_id in CASE_PYTEST:
        return "pytest", CASE_PYTEST[case_id]
    if stage in RUNNERS:
        return "runner", None
    if stage in PYTEST_RUNNERS:
        return "pytest", PYTEST_RUNNERS[stage]
    return "deferred", DEFERRED[stage]


def json_safe(value: Any) -> Any:
    """Round-trip through JSON to catch values a report could not serialize."""
    return json.loads(json.dumps(value, ensure_ascii=False))
