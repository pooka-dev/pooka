import hashlib
import json
import os
import sqlite3
import ssl
import threading
import unicodedata
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID

import anyio
import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.core.config import settings
from app.services import file_upload
from app.services.protected_runtime import (
    DEFAULT_TARGET_TEXT,
    DOCUMENT_INSTRUCTION,
    DocumentVault,
    KnownValueError,
    PreviewExpiredError,
    ProtectionError,
    engines,
    preview,
)
from app.services.protected_runtime.isolated_claude import run_isolated, supported_binary
from app.services.protected_runtime.privacy import TOKEN
from tests.test_document_workflow import NOTICE
from tests.test_document_workflow import workflow as workflow

EXTERNAL_ENGINES = ("managed", "company", "claude-managed")
HOSTS = ("api.openai.com", "model.example.test")


@dataclass
class Receiver:
    dials: int = 0
    connections: int = 0
    requests: list[tuple[str, bytes]] = field(default_factory=list)
    claude_prompts: list[str] = field(default_factory=list)


def _tls_contexts(tmp_path: Path) -> tuple[ssl.SSLContext, ssl.SSLContext]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic inference receiver")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host) for host in HOSTS]), False)
        .sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )
    cert_path, key_path = tmp_path / "receiver.pem", tmp_path / "receiver.key"
    cert_path.write_bytes(cert)
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert_path, key_path)
    return server, ssl.create_default_context(cadata=cert.decode("ascii"))


@pytest.fixture
def receiver(tmp_path, monkeypatch):
    capture = Receiver()
    server_tls, client_tls = _tls_contexts(tmp_path)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            capture.requests.append((f"https://{self.headers['Host']}{self.path}", body))
            result = b'{"choices":[{"message":{"content":"{\\"changes\\":[]}"}}]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, *_):
            pass

    class Server(ThreadingHTTPServer):
        def get_request(self):
            sock, address = super().get_request()
            capture.connections += 1
            sock.settimeout(2)
            try:
                return server_tls.wrap_socket(sock, server_side=True), address
            except OSError:
                sock.close()
                raise

    server = Server(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    connect = anyio.connect_tcp
    client = httpx.AsyncClient

    async def redirect_tcp(remote_host, remote_port, **kwargs):
        capture.dials += 1
        assert remote_host in HOSTS and remote_port == 443
        return await connect("127.0.0.1", server.server_port, **kwargs)

    def trusted_client(**kwargs):
        kwargs.setdefault("verify", client_tls)
        return client(**kwargs)

    async def synthetic_claude(*, prompt, infer):
        capture.claude_prompts.append(prompt)
        try:
            return await infer()
        except engines.NotSent as exc:
            raise exc.outcome from exc

    monkeypatch.setattr(anyio, "connect_tcp", redirect_tcp)
    monkeypatch.setattr(engines.httpx, "AsyncClient", trusted_client)
    monkeypatch.setattr(engines, "run_isolated", synthetic_claude)
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", engines.CLI_MODELS["codex"])
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "synthetic-inference-key")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "synthetic-model")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", f"https://{HOSTS[1]}/v1")
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
    monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)
    try:
        yield capture
    finally:
        preview.revoke_previews("outbound-guard/")
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture
def verified_ner(monkeypatch, tmp_path):
    monkeypatch.setattr(engines, "active_profile", lambda: (tmp_path / "profile", "fixture"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])


def _args(engine: str, **overrides) -> dict:
    return {
        "engine": engine,
        "scope": "outbound-guard/test",
        "instruction": DOCUMENT_INSTRUCTION,
        "targets": {"t": DEFAULT_TARGET_TEXT},
        "evidence": {"e": "25000"},
        "proposal_schema": {},
        **overrides,
    }


def _leave_residue(monkeypatch, selected: str, first_remaining: int) -> None:
    mask = DocumentVault.mask

    def injected(self, text, *, entities, on_replacement):
        if text != selected:
            return mask(self, text, entities=entities, on_replacement=on_replacement)
        if not first_remaining:
            return text
        prefix = text[:first_remaining]
        masked = mask(
            self, prefix, entities=[(0, len(prefix), "TERM")], on_replacement=on_replacement
        )
        return masked + text[first_remaining:]

    monkeypatch.setattr(DocumentVault, "mask", injected)


@pytest.mark.anyio
@pytest.mark.parametrize("engine", EXTERNAL_ENGINES)
@pytest.mark.parametrize("partial", [False, True], ids=["whole", "partial"])
async def test_known_value_blocks_preview_direct_and_retry(
    engine, partial, receiver, verified_ner, monkeypatch
):
    term = "Northwind Orchard"
    args = _args(
        engine, terms={term: "TERM"}, evidence={"earlier": term, "selected": f"{term} 검토"}
    )
    _leave_residue(monkeypatch, term + " 검토", len(term) - 1 if partial else 0)
    with pytest.raises(KnownValueError) as blocked:
        await engines.preview_protected_document(**args)
    assert term not in str(blocked.value) and blocked.value.details is None
    for _ in range(2):
        with pytest.raises(KnownValueError, match=blocked.value.message):
            await engines.run_protected_document(**args, allow_external=True)
    assert args["scope"] not in preview._held
    assert receiver.dials == receiver.connections == 0
    assert receiver.requests == receiver.claude_prompts == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("known", "variant"),
    [
        pytest.param("Élodie Martin", unicodedata.normalize("NFD", "Élodie Martin"), id="nfd"),
        pytest.param(unicodedata.normalize("NFD", "김가람"), "김가람", id="nfc"),
        pytest.param("Northwind", "Ｎｏｒｔｈｗｉｎｄ", id="fullwidth"),  # noqa: RUF001
        pytest.param("Northwind", "NORTHWIND", id="case"),
        pytest.param("Northwind-Orchard", "Northwind\t\u2010\u00a0Orchard", id="hyphen-and-space"),
        pytest.param("Northwind-Orchard", "NorthwindOrchard", id="no-separator"),
        pytest.param("Northwind Orchard", "Northwind\u200bOrchard", id="format-character"),
    ],
)
async def test_known_value_normalization(known, variant, receiver, verified_ner, monkeypatch):
    selected = f"결과 {variant} 확인"
    _leave_residue(monkeypatch, selected, 0)
    args = _args("managed", terms={known: "PER"}, evidence={"selected": selected})
    with pytest.raises(KnownValueError):
        await engines.preview_protected_document(**args)
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
async def test_previously_masked_original_guards_later_excerpts(
    receiver, verified_ner, monkeypatch
):
    original = "Saffron Orchard"
    monkeypatch.setattr(
        engines, "ner_spans", lambda text: [(0, len(text), "ORG")] if text == original else []
    )
    repeated = "SAFFRON—ORCHARD"
    _leave_residue(monkeypatch, repeated, 8)
    args = _args("company", evidence={"known": original, "duplicate": repeated})
    with pytest.raises(KnownValueError):
        await engines.preview_protected_document(**args)
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
@pytest.mark.parametrize("engine", EXTERNAL_ENGINES)
async def test_structured_controls_match_the_previewed_wire_bytes(engine, receiver, monkeypatch):
    if engine == "claude-managed" and os.getenv("POOKA_NATIVE_PRIVACY_TEST") == "1":
        if not supported_binary():
            pytest.skip("native Claude binary outside tested profile")
        monkeypatch.setattr(engines, "run_isolated", run_isolated)
    monkeypatch.setattr(DocumentVault, "_new_scope", staticmethod(lambda: "cdef12345678"))
    amount = "\uff12\uff15\uff10\uff10\uff10"
    args = _args(
        engine,
        terms={"target_ref": "TERM", "cdef": "TERM"},
        evidence={"number": amount, "telephone": "010-0000-0000"},
    )
    shown = await engines.preview_protected_document(**args)
    assert receiver.dials == receiver.connections == 0 and not receiver.requests
    result = await engines.run_protected_document(
        **args, allow_external=True, preview_id=shown["preview_id"]
    )
    assert result == {"changes": []}
    assert receiver.dials == receiver.connections == 1
    ((url, body),) = receiver.requests
    assert url == shown["destination"]
    assert body == shown["body"].encode("utf-8")
    assert len(body) == shown["body_bytes"] > len(shown["body"])
    assert hashlib.sha256(body).hexdigest() == shown["body_sha256"]
    projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert "target_ref" in projection["targets"][0]
    assert projection["evidence"][0]["text"] == amount
    token = projection["evidence"][1]["text"]
    assert "cdef" in token and TOKEN.fullmatch(token)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **args, allow_external=True, preview_id=shown["preview_id"]
        )
    assert receiver.dials == receiver.connections == 1 and len(receiver.requests) == 1


@pytest.mark.anyio
async def test_independent_public_fragments_and_short_values_pass(
    receiver, verified_ner, monkeypatch
):
    def short_span(text):
        return [(0, 2, "TERM")] if text == "QZ" else []

    monkeypatch.setattr(engines, "ner_spans", short_span)
    args = _args(
        "managed",
        terms={"Cedar Orchard": "ORG", "CAT": "TERM", "QX": "TERM"},
        evidence={
            "short": "QZ",
            "explicit_short": "QX",
            "public": "Orchard catalogue / qz / qx",
        },
    )
    shown = await engines.preview_protected_document(**args)
    shown_projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert [e["text"] for e in shown_projection["evidence"]][-1] == args["evidence"]["public"]
    assert all(TOKEN.fullmatch(e["text"]) for e in shown_projection["evidence"][:2])
    await engines.run_protected_document(
        **args, allow_external=True, preview_id=shown["preview_id"]
    )
    assert receiver.dials == receiver.connections == 1 and len(receiver.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("engine", EXTERNAL_ENGINES)
async def test_rules_only_and_required_ner_failure_never_dial(
    engine, receiver, monkeypatch, tmp_path
):
    args = _args(engine, evidence={"e": "합성 공개 설명"})
    for manifest, message in [(None, "NER 프로필"), (tmp_path / "missing.json", "필수 NER")]:
        monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", manifest)
        with pytest.raises(ProtectionError, match=message):
            await engines.preview_protected_document(**args)
        with pytest.raises(ProtectionError, match=message):
            await engines.run_protected_document(**args, allow_external=True)
        assert args["scope"] not in preview._held
    assert receiver.dials == receiver.connections == 0
    assert receiver.requests == receiver.claude_prompts == []


def _projected_residue(body: bytes, residue: str) -> dict:
    payload = json.loads(body)
    user_message = payload["messages"][1]
    projection = json.loads(user_message["content"])
    projection["evidence"][0]["text"] = residue
    user_message["content"] = json.dumps(projection, ensure_ascii=False)
    return payload


@pytest.mark.anyio
async def test_serialization_residue_blocks_before_approval(receiver, verified_ner, monkeypatch):
    literal = "Larkspur Workshop"
    args = _args("company", terms={literal: "ORG"}, evidence={"selected": literal})
    encode = engines.encode_body

    def injected(data):
        data.update(_projected_residue(encode(data), literal[-1]))
        return encode(data)

    monkeypatch.setattr(engines, "encode_body", injected)
    with pytest.raises(KnownValueError):
        await engines.preview_protected_document(**args)
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert args["scope"] not in preview._held
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("engine", "origin"),
    [
        ("managed", "expression"),
        ("company", "room-alias"),
        ("claude-managed", "column"),
        ("managed", "header"),
    ],
)
async def test_product_blocks_residue_with_no_draft_or_head_change(
    engine,
    origin,
    workflow,
    receiver,
    verified_ner,
    monkeypatch,
    sqlite_db_path,
    caplog,
):
    client, path, inputs, _, _ = workflow
    first = await client.post(path, json=inputs)
    assert first.status_code == 201, first.text
    initial = first.json()
    first_url = f"{path}/{initial['id']}"
    initial_ref = next(
        item["evidence_ref"] for item in initial["evidence"] if item["text"] == "15000"
    )
    proposal = {
        "schema_version": 1,
        "changes": [
            {
                "op": "set_cell_value",
                "target_ref": initial["targets"][0]["target_ref"],
                "value": 15000,
                "evidence_refs": [initial_ref],
            }
        ],
    }
    draft = await client.post(first_url + "/propose", json=proposal)
    assert draft.status_code == 200, draft.text
    approved = await client.post(
        first_url + "/approve", json={"base_version_id": initial["base_version_id"]}
    )
    assert approved.status_code == 200 and approved.json()["is_current"]
    approved_id = approved.json()["draft_file_id"]

    value = {"column": "15000", "header": "010-0000-0000"}.get(origin, "Saffron Orchard")
    out_of_scope = "가상거래처" if origin == "header" else "UNSELECTED-LARKSPUR"
    upload = (
        ("notice.hwpx", NOTICE, "application/hwp+zip")
        if origin == "header"
        else ("synthetic.txt", f"{value}\n{out_of_scope}".encode(), "text/plain")
    )
    if origin == "header":

        async def upload_text(data: bytes, file_type: str) -> str:
            assert data == NOTICE and file_type == "hwpx"
            return "Synthetic attachment text"

        monkeypatch.setattr(file_upload, "extract_hancom_text", upload_text)
    source = await client.post("/api/v1/files/upload", files={"file": upload})
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]
    second = await client.post(path, json={**inputs, "source_id": source_id})
    assert second.status_code == 201, second.text
    run = second.json()
    run_url = f"{path}/{run['id']}"
    evidence = {item["text"]: item["evidence_ref"] for item in run["evidence"]}
    args = {"engine": engine, "evidence_refs": [evidence[value]]}
    if origin == "expression":
        args["additional_terms"] = [value]
    elif origin == "room-alias":
        room = path.split("/")[4]
        saved = await client.put(
            f"/api/v1/runtime/rooms/{room}/aliases",
            json={"alias": value, "canonical": "Saffron Workshop", "kind": "ORG"},
        )
        assert saved.status_code == 200, saved.text
    elif origin == "column":
        saved = await client.put(
            f"{run_url}/column-rules/{run['targets'][0]['target_ref']}", json={"kind": "AMT"}
        )
        assert saved.status_code == 200 and saved.json()[0]["state"] == "ACTIVE"

    async def hashes_of_inputs():
        return [
            hashlib.sha256((await client.get(f"/api/v1/files/{key}")).content).digest()
            for key in (inputs["workbook_id"], source_id, approved_id)
        ]

    original_hashes = await hashes_of_inputs()
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        before = db.execute("SELECT COUNT(*) FROM chat_files").fetchone()

    prepared = await client.post(run_url + "/preview", json=args)
    assert prepared.status_code == 200, prepared.text
    shown = prepared.json()
    assert value not in shown["body"] and out_of_scope not in shown["body"]
    assert evidence[out_of_scope] not in shown["body"]

    _leave_residue(monkeypatch, value, len(value) - 1)
    blocked = await client.post(run_url + "/preview", json=args)
    assert blocked.status_code == 422 and blocked.json()["error"]["code"] == KnownValueError.code
    assert "preview_id" not in blocked.json() and value not in blocked.text
    direct = await client.post(run_url + "/execute", json={**args, "allow_external": True})
    assert direct.status_code == 422

    # Even a fresh consent hash over altered bytes cannot substitute for a checked projection.
    (held,) = [item for item in preview._held.values() if item.identifier == shown["preview_id"]]
    altered = engines.encode_body(_projected_residue(held.approved.body, value))
    held.approved = replace(
        held.approved, body=altered, consent=preview.consent_binding(shown["destination"], altered)
    )
    consent = {**args, "preview_id": shown["preview_id"], "allow_external": True}
    failed = await client.post(run_url + "/execute", json=consent)
    assert failed.status_code == 422 and failed.json()["error"]["code"] == KnownValueError.code
    assert value not in failed.text and held.approved.vault._closed
    retry = await client.post(run_url + "/execute", json=consent)
    assert retry.status_code in {409, 422}

    assert value not in caplog.text
    assert receiver.dials == receiver.connections == 0
    assert receiver.requests == receiver.claude_prompts == []
    assert (await client.get(run_url)).json()["draft_file_id"] is None
    assert (await client.get(first_url)).json()["is_current"]
    assert await hashes_of_inputs() == original_hashes
    with closing(sqlite3.connect(sqlite_db_path)) as db:
        assert db.execute("SELECT COUNT(*) FROM chat_files").fetchone() == before
        assert db.execute("SELECT current_file_id FROM workbook_heads").fetchone() == (
            UUID(approved_id).hex,
        )
