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
    ReviewConfirmation,
    ReviewConfirmationError,
    engines,
    preview,
)
from app.services.protected_runtime.isolated_claude import run_isolated, supported_binary
from app.services.protected_runtime.outbound_guard import MaskedField, verify_masked_fields
from app.services.protected_runtime.privacy import TOKEN, RestoredStream, token_shaped
from tests.test_document_workflow import NOTICE
from tests.test_document_workflow import workflow as workflow

EXTERNAL_ENGINES = ("managed", "company", "claude-managed")
HOSTS = ("api.openai.com", "model.example.test")
IGNORED_CHARACTERS = [
    pytest.param("\u0600", id="format-only"),
    pytest.param("\u200b", id="zero-width-space"),
    pytest.param("\u034f", id="combining-grapheme-joiner"),
    pytest.param("\ufe00", id="first-variation-selector"),
    pytest.param("\ufe0f", id="last-variation-selector"),
    pytest.param("\u180b", id="first-mongolian-selector"),
    pytest.param("\u180c", id="second-mongolian-selector"),
    pytest.param("\u180d", id="third-mongolian-selector"),
    pytest.param("\u3164", id="hangul-filler"),
    pytest.param("\uffa0", id="halfwidth-hangul-filler"),
    pytest.param("\U000e0100", id="supplementary-variation-selector"),
]


@pytest.mark.parametrize("ignored", IGNORED_CHARACTERS)
def test_ignored_characters_in_protected_terms_and_aliases(ignored: str) -> None:
    office = f"o\ufb03{ignored}ce"
    saffron = f"sa{ignored}\ufb00ron"
    prefix, separator, suffix = f"L{ignored}!", "?", f"/{ignored}R"
    original = prefix + office + separator + saffron + suffix
    with DocumentVault({"office": "ORG", "saffron": "ORG"}, {"saffron": "Amber Orchard"}) as vault:
        field = MaskedField(original, [], {"evidence_ref": "synthetic"})
        with pytest.raises(KnownValueError):
            verify_masked_fields(vault, [(field, original)])

        projected = vault.mask(original, on_replacement=field.record_replacement)
        office_token, alias_token = TOKEN.findall(projected)
        second_start = len(prefix + office + separator)
        assert field.replacements == [
            (len(prefix), len(prefix + office), office_token),
            (second_start, second_start + len(saffron), alias_token),
        ]
        assert projected == prefix + office_token + separator + alias_token + suffix
        assert vault.restore(projected) == prefix + office + separator + "Amber Orchard" + suffix
        verify_masked_fields(vault, [(field, projected)])


@pytest.mark.parametrize("ignored", IGNORED_CHARACTERS)
def test_ignored_characters_inside_token_shapes(ignored: str) -> None:
    with DocumentVault({"office": "ORG"}) as vault:
        token = vault.mask("office")
        damaged = token.replace("#", ignored + "#")
        assert vault.restore(token) == "office"
        assert token_shaped(damaged)
        with pytest.raises(ProtectionError, match="예약된"):
            vault.mask(damaged)
        split = damaged.index("#")
        for fragment in (damaged, damaged[: split + 1], damaged[2:], damaged[1:-1]):
            with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
                vault.restore(fragment)

        stream = RestoredStream(vault)
        stream.feed(damaged[:split])
        stream.feed(damaged[split:])
        with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
            stream.finish()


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


RESIDUAL_TEXTS = [
    pytest.param("합성 회의에서 납품 일정을 논의했다", id="korean"),
    pytest.param("Synthetic minutes mention a delivery review", id="english"),
    pytest.param("합성 minutes: 납품 review 완료", id="mixed"),
]


def _confirm(shown: dict, **changes: str) -> ReviewConfirmation:
    return ReviewConfirmation(
        changes.get("body_sha256", shown["body_sha256"]),
        changes.get("destination", shown["destination"]),
    )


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
    assert term not in str(blocked.value)
    assert blocked.value.details == {"evidence_ref": "selected"}
    for _ in range(2):
        with pytest.raises(KnownValueError, match=blocked.value.message) as rejected:
            await engines.run_protected_document(**args, allow_external=True)
        assert rejected.value.details == blocked.value.details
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
        pytest.param("Northwind Orchard", "North\u034fwind Orchard", id="grapheme-joiner"),
        pytest.param("Northwind Orchard", "North\ufe0fwind Orchard", id="variation-selector"),
        pytest.param("Northwind Orchard", "North\u180bwind Orchard", id="mongolian-selector"),
        pytest.param("Northwind Orchard", "North\u3164wind Orchard", id="hangul-filler"),
        pytest.param("Northwind Orchard", "North\uffa0wind Orchard", id="halfwidth-filler"),
        pytest.param(
            "Northwind Orchard", "North\U000e0100wind Orchard", id="supplementary-selector"
        ),
        pytest.param("Northwind Orchard", "North\U000e0061wind Orchard", id="tag"),
        pytest.param("Northwind Orchard", "Northwind_Orchard", id="underscore"),
        pytest.param("Northwind Orchard", "Northwind.Orchard", id="full-stop"),
        pytest.param("Northwind Orchard", "Northwind\u00b7Orchard", id="middle-dot"),
        pytest.param("Northwind Orchard", "Northwind/Orchard", id="slash"),
        pytest.param("Northwind Orchard", "Northwind\u3161Orchard", id="hangul-separator"),
        pytest.param("김금주", "김\u3161금주", id="separate-hangul-vowel-from-syllable"),
        pytest.param("Élodie Martin", "Elodie Martin", id="remove-explicit-accent"),
        pytest.param("Elodie Martin", "Élodie Martin", id="insert-explicit-accent"),
        pytest.param("Northwind Orchard", "xNORTHWIND ORCHARD", id="multiword-prefix"),
        pytest.param("Northwind Orchard", "NorthwindOrchard2026", id="multiword-suffix"),
        pytest.param("Northwind", "NorthWIND2026", id="single-token-variant-suffix"),
        pytest.param("가람", "가 람 씨", id="bounded-short-space"),
        pytest.param("가람", "가-람 씨", id="bounded-short-hyphen"),
        pytest.param("QX", "Qx 확인", id="bounded-short-case"),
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
@pytest.mark.parametrize("normalization", ["NFC", "NFD"])
@pytest.mark.parametrize(
    ("known", "public", "term_source"),
    [
        ("정다미", "정다민 확인", "explicit"),
        ("정다미", "정다민\u20dd 확인", "explicit"),
        ("서울시", "서울신문 보도", "explicit"),
        ("가나다", "가나닭", "explicit"),
        ("김가라", "김가람 참석", "ner"),
    ],
)
async def test_partial_hangul_cluster_passes_but_whole_known_value_blocks(
    known, public, term_source, normalization, receiver, verified_ner, monkeypatch
):
    public = unicodedata.normalize(normalization, public)
    known_field = {"evidence": {"public": public}}
    if term_source == "ner":
        monkeypatch.setattr(
            engines, "ner_spans", lambda text: [(0, len(text), "PER")] if text == known else []
        )
        known_field["evidence"]["known"] = known
    else:
        known_field["terms"] = {known: "TERM"}
    args = _args("company", **known_field)
    shown = await engines.preview_protected_document(**args)
    projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert projection["evidence"][0]["text"] == public
    await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
    )
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1

    residue = f"{unicodedata.normalize(normalization, known)} 확인"
    _leave_residue(monkeypatch, residue, 0)
    args["evidence"]["public"] = residue
    with pytest.raises(KnownValueError) as rejected:
        await engines.preview_protected_document(**args)
    assert rejected.value.details == {"evidence_ref": "public"}
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("known", "variant", "from_ner"),
    [
        pytest.param("Northwind Orchard", "NORTHWIND ORCHARD\u20dd", False, id="enclosing-circle"),
        pytest.param("Northwind Orchard", "NORTHWIND ORCHARD\u20e3", False, id="keycap"),
        pytest.param("김가람", "김 가람\u20dd", False, id="hangul-enclosing-circle"),
        pytest.param("Saffron Orchard", "SAFFRON ORCHARD\u0332", True, id="ner-underline"),
        pytest.param("가람", "가-람\u20dd 씨", False, id="bounded-short-enclosing-circle"),
    ],
)
async def test_attached_marks_keep_the_base_protected_value_blocked(
    known, variant, from_ner, receiver, verified_ner, monkeypatch
):
    evidence = {"variant": variant}
    terms = {known: "PER"}
    if from_ner:
        evidence = {"known": known, **evidence}
        terms = {}
        monkeypatch.setattr(
            engines, "ner_spans", lambda text: [(0, len(text), "PER")] if text == known else []
        )
    args = _args("managed", terms=terms, evidence=evidence)
    with pytest.raises(KnownValueError) as rejected:
        await engines.preview_protected_document(**args)
    assert rejected.value.details == {"evidence_ref": "variant"}
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert args["scope"] not in preview._held
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
async def test_ner_only_value_keeps_accents_and_blocks_exact_embedded_repeat(
    receiver, verified_ner, monkeypatch
):
    known = "ÉlodieMartin"
    monkeypatch.setattr(
        engines, "ner_spans", lambda text: [(0, len(text), "PER")] if text == known else []
    )
    args = _args("managed", evidence={"known": known, "public": "ElodieMartin 확인"})
    shown = await engines.preview_protected_document(**args)
    projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert projection["evidence"][1]["text"] == args["evidence"]["public"]
    await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
    )
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1

    args["evidence"]["public"] = "xÉlodieMartinLLC"
    with pytest.raises(KnownValueError) as rejected:
        await engines.preview_protected_document(**args)
    assert rejected.value.details == {"evidence_ref": "public"}
    with pytest.raises(KnownValueError):
        await engines.run_protected_document(**args, allow_external=True)
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
async def test_bounded_short_variants_keep_attached_public_values(receiver, verified_ner):
    public = {
        f"public_{index}": value
        for index, value in enumerate(
            ["가-람이", "이가-람", "3가-람", "가-람3", "이\u034f가-람", "가-람\u20dd이"]
        )
    }
    args = _args(
        "company", terms={"가람": "TERM"}, evidence=public | {"exact": "가람이", "prefix": "이가람"}
    )
    shown = await engines.preview_protected_document(**args)
    projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert [e["text"] for e in projection["evidence"][: len(public)]] == list(public.values())
    assert all(TOKEN.search(e["text"]) for e in projection["evidence"][len(public) :])
    await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
    )
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
async def test_exact_single_ascii_token_inside_public_word_is_exempt(
    receiver, verified_ner, monkeypatch
):
    _leave_residue(monkeypatch, "catalogue", 0)
    args = _args("company", terms={"cat": "TERM"}, evidence={"public": "catalogue"})
    shown = await engines.preview_protected_document(**args)
    await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
    )
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("contents", "details"),
    [
        ({"instruction": "Saffron.Orchard"}, {"field": "instruction"}),
        ({"targets": {"synthetic_target": "Saffron.Orchard"}}, {"target_ref": "synthetic_target"}),
    ],
)
async def test_residue_locations_expose_only_field_identifiers(
    contents, details, receiver, verified_ner
):
    args = _args("company", terms={"Saffron Orchard": "ORG"}, **contents)
    with pytest.raises(KnownValueError) as rejected:
        await engines.preview_protected_document(**args)
    assert rejected.value.details == details
    assert "Saffron" not in str(rejected.value)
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
    mixed_phone = "010-12\ufe0f34-5678"
    public_suffix = "\u200b123"
    args = _args(
        engine,
        terms={"target_ref": "TERM", "cdef": "TERM"},
        evidence={
            "number": amount,
            "telephone": "010-0000-0000",
            "mixed_telephone": mixed_phone + public_suffix,
        },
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
    mixed = projection["evidence"][2]["text"]
    assert TOKEN.fullmatch(mixed.removesuffix(public_suffix)) and mixed.endswith(public_suffix)
    assert mixed_phone.encode() not in body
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
        terms={"Cedar Orchard": "ORG", "QX": "TERM"},
        evidence={
            "short": "QZ",
            "explicit_short": "QX",
            "public": "Orchard catalogue / qz / qx701",
        },
    )
    shown = await engines.preview_protected_document(**args)
    shown_projection = json.loads(shown["payload"]["messages"][1]["content"])
    assert [e["text"] for e in shown_projection["evidence"]][-1] == args["evidence"]["public"]
    assert all(TOKEN.fullmatch(e["text"]) for e in shown_projection["evidence"][:2])
    await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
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
    altered = engines.encode_body(_projected_residue(held.item.body, value))
    held.item = replace(
        held.item, body=altered, consent=preview.consent_binding(shown["destination"], altered)
    )
    consent = {**args, "preview_id": shown["preview_id"], "allow_external": True}
    failed = await client.post(run_url + "/execute", json=consent)
    assert failed.status_code == 422 and failed.json()["error"]["code"] == KnownValueError.code
    assert value not in failed.text and held.item.vault._closed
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


@pytest.mark.anyio
@pytest.mark.parametrize("engine", EXTERNAL_ENGINES)
@pytest.mark.parametrize("text", RESIDUAL_TEXTS)
async def test_residual_free_text_sends_once_only_with_review_and_consent(
    engine, text, receiver, verified_ner
):
    args = _args(engine, evidence={"e": text})

    async def prepare() -> dict:
        shown = await engines.preview_protected_document(**args)
        assert shown["confirmation"] == "review-and-consent"
        assert shown["residual_text"] == [{"evidence_ref": "e"}]
        return shown

    async def rejected(preview_id: str, confirmation: ReviewConfirmation | None, error=None):
        with pytest.raises(error or ReviewConfirmationError):
            await engines.run_protected_document(
                **args,
                allow_external=True,
                preview_id=preview_id,
                review_confirmation=confirmation,
            )

    shown = await prepare()
    await rejected(shown["preview_id"], None)
    # Any attempt consumes the preview, so a later valid confirmation cannot reuse it.
    await rejected(shown["preview_id"], _confirm(shown), PreviewExpiredError)
    for changed in (
        {"body_sha256": "0" * 64},
        {"destination": shown["destination"].replace("/v1/", "/v2/")},
    ):
        shown = await prepare()
        await rejected(shown["preview_id"], _confirm(shown, **changed))
    replaced = await prepare()
    shown = await prepare()
    await rejected(replaced["preview_id"], _confirm(replaced), PreviewExpiredError)
    with pytest.raises(ReviewConfirmationError):
        await engines.run_protected_document(**args, allow_external=True)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **{**args, "scope": "outbound-guard/other-room"},
            allow_external=True,
            preview_id=shown["preview_id"],
            review_confirmation=_confirm(shown),
        )
    assert receiver.dials == receiver.connections == 0 and not receiver.requests

    shown = await prepare()
    result = await engines.run_protected_document(
        **args,
        allow_external=True,
        preview_id=shown["preview_id"],
        review_confirmation=_confirm(shown),
    )
    assert result == {"changes": []}
    ((url, body),) = receiver.requests
    assert url == shown["destination"] and body == shown["body"].encode()
    assert hashlib.sha256(body).hexdigest() == shown["body_sha256"]
    await rejected(shown["preview_id"], _confirm(shown), PreviewExpiredError)
    assert receiver.dials == receiver.connections == 1 and len(receiver.requests) == 1


@pytest.mark.anyio
async def test_expired_review_and_consent_never_dials(receiver, verified_ner):
    args = _args("company", evidence={"e": "Synthetic minutes mention a delivery review"})
    shown = await engines.preview_protected_document(**args)
    (held,) = [item for item in preview._held.values() if item.identifier == shown["preview_id"]]
    held.item = replace(held.item, deadline=0.0)
    with pytest.raises(PreviewExpiredError):
        await engines.run_protected_document(
            **args,
            allow_external=True,
            preview_id=shown["preview_id"],
            review_confirmation=_confirm(shown),
        )
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
async def test_concurrent_confirmed_requests_send_at_most_once(receiver, verified_ner):
    args = _args("managed", evidence={"e": "합성 minutes: 납품 review 완료"})
    shown = await engines.preview_protected_document(**args)
    outcomes: list[object] = []

    async def submit() -> None:
        try:
            outcomes.append(
                await engines.run_protected_document(
                    **args,
                    allow_external=True,
                    preview_id=shown["preview_id"],
                    review_confirmation=_confirm(shown),
                )
            )
        except PreviewExpiredError as exc:
            outcomes.append(exc)

    async with anyio.create_task_group() as group:
        group.start_soon(submit)
        group.start_soon(submit)
    assert sum(outcome == {"changes": []} for outcome in outcomes) == 1
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("engine", EXTERNAL_ENGINES)
async def test_structured_only_projection_keeps_the_single_consent(engine, receiver, verified_ner):
    args = _args(engine, terms={"Saffron Orchard": "ORG"}, evidence={"e": "Saffron Orchard 25000"})
    shown = await engines.preview_protected_document(**args)
    assert shown["confirmation"] == "consent" and shown["residual_text"] == []
    mismatched = await engines.preview_protected_document(**args)
    with pytest.raises(ReviewConfirmationError):
        await engines.run_protected_document(
            **args,
            allow_external=True,
            preview_id=mismatched["preview_id"],
            review_confirmation=_confirm(mismatched, body_sha256="0" * 64),
        )
    assert receiver.dials == receiver.connections == 0
    shown = await engines.preview_protected_document(**args)
    await engines.run_protected_document(
        **args, allow_external=True, preview_id=shown["preview_id"]
    )
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
async def test_known_value_still_blocks_before_any_review(receiver, verified_ner, monkeypatch):
    term = "Northwind Orchard"
    args = _args("managed", terms={term: "TERM"}, evidence={"selected": f"{term} 검토"})
    _leave_residue(monkeypatch, f"{term} 검토", 0)
    with pytest.raises(KnownValueError):
        await engines.preview_protected_document(**args)
    assert args["scope"] not in preview._held
    assert receiver.dials == receiver.connections == 0 and not receiver.requests


@pytest.mark.anyio
async def test_product_route_requires_review_and_consent_for_residual_text(
    workflow, receiver, verified_ner
):
    client, path, inputs, _, _ = workflow
    prose = "Synthetic minutes mention a delivery review"
    source = await client.post(
        "/api/v1/files/upload", files={"file": ("minutes.txt", prose.encode(), "text/plain")}
    )
    assert source.status_code == 201, source.text
    created = await client.post(path, json={**inputs, "source_id": source.json()["id"]})
    assert created.status_code == 201, created.text
    run = created.json()
    run_url = f"{path}/{run['id']}"
    (ref,) = [item["evidence_ref"] for item in run["evidence"] if item["text"] == prose]
    args = {"engine": "managed", "evidence_refs": [ref]}

    async def prepare() -> dict:
        response = await client.post(run_url + "/preview", json=args)
        assert response.status_code == 200, response.text
        shown = response.json()
        assert shown["confirmation"] == "review-and-consent"
        assert {"field": None, "target_ref": None, "evidence_ref": ref} in shown["residual_text"]
        return shown

    def execution(shown: dict, **confirmation: object) -> dict:
        body = {**args, "allow_external": True, "preview_id": shown["preview_id"]}
        if confirmation:
            body["review_confirmation"] = {
                "reviewed": True,
                "body_sha256": shown["body_sha256"],
                "destination": shown["destination"],
                **confirmation,
            }
        return body

    shown = await prepare()
    missing = await client.post(run_url + "/execute", json=execution(shown))
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == ReviewConfirmationError.code
    assert (await client.get(run_url)).json()["status"] == "READY"
    reused = await client.post(run_url + "/execute", json=execution(shown, reviewed=True))
    assert reused.status_code == 422
    assert reused.json()["error"]["code"] == PreviewExpiredError.code
    shown = await prepare()
    unreviewed = await client.post(run_url + "/execute", json=execution(shown, reviewed=False))
    assert unreviewed.status_code == 422
    stale = await client.post(run_url + "/execute", json=execution(shown, body_sha256="0" * 64))
    assert stale.json()["error"]["code"] == ReviewConfirmationError.code
    assert receiver.dials == receiver.connections == 0 and not receiver.requests

    shown = await prepare()
    sent = await client.post(run_url + "/execute", json=execution(shown, reviewed=True))
    # The synthetic receiver answers with an empty, schema-less proposal, so the run fails after
    # the single confirmed send instead of drafting.
    assert sent.json()["error"]["code"] == "INVALID_PROPOSAL", sent.text
    ((url, body),) = receiver.requests
    assert url == shown["destination"] and body == shown["body"].encode()
    again = await client.post(run_url + "/execute", json=execution(shown, reviewed=True))
    assert again.status_code in {409, 422}
    assert receiver.dials == receiver.connections == len(receiver.requests) == 1


@pytest.mark.anyio
async def test_target_field_provenance_exempts_app_scaffolding_but_checks_user_values(
    receiver, verified_ner
):
    from app.services.protected_runtime.engines import TargetField

    # Allowlisted field_hint alone and numeric or fully masked edit-revision values stay single-consent.
    clean = await engines.preview_protected_document(
        **_args(
            "managed",
            terms={"Saffron Orchard": "ORG"},
            targets={
                "t1": TargetField(label="견적액"),
                "t2": TargetField(label="단가", current_value="12000"),
                "t3": TargetField(label="거래처", current_value="Saffron Orchard"),
            },
            evidence={"e": "25000"},
        )
    )
    assert clean["confirmation"] == "consent"
    assert clean["residual_text"] == []
    assert "견적액" in clean["body"]
    assert "단가 · 현재 값: 12000" in clean["body"]
    assert "거래처 · 현재 값: [" in clean["body"]
    assert "Saffron Orchard" not in clean["body"]

    # Free text inside current_value still requires review-and-consent.
    free_value = await engines.preview_protected_document(
        **_args(
            "managed",
            targets={"t1": TargetField(label="견적액", current_value="긴급 수정 메모")},
            evidence={"e": "25000"},
        )
    )
    assert free_value["confirmation"] == "review-and-consent"
    assert free_value["residual_text"] == [{"target_ref": "t1"}]

    # Untrusted non-allowlisted label and raw string callers fail closed.
    untrusted_label = await engines.preview_protected_document(
        **_args(
            "managed",
            targets={"t1": TargetField(label="사용자 임의 헤더", current_value="12000")},
            evidence={"e": "25000"},
        )
    )
    assert untrusted_label["confirmation"] == "review-and-consent"
    assert untrusted_label["residual_text"] == [{"target_ref": "t1"}]

    raw_string = await engines.preview_protected_document(
        **_args(
            "managed",
            targets={"t1": "단가 · 현재 값: 12000"},
            evidence={"e": "25000"},
        )
    )
    assert raw_string["confirmation"] == "review-and-consent"
    assert raw_string["residual_text"] == [{"target_ref": "t1"}]


@pytest.mark.anyio
async def test_target_field_masks_trusted_label_when_label_is_a_protected_term(
    receiver, verified_ner
):
    from app.services.protected_runtime.engines import TargetField

    # C0 regression: if a room term matches a FIELD_LABELS entry ("거래처" / "단가"),
    # TargetField must STILL mask and verify the label instead of leaking it raw.
    preview = await engines.preview_protected_document(
        **_args(
            "managed",
            terms={"거래처": "ORG", "단가": "TERM"},
            targets={
                "t1": TargetField(label="거래처", current_value="12000"),
                "t2": TargetField(label="단가"),
            },
            evidence={"e": "25000"},
        )
    )
    assert "거래처" not in preview["body"]
    assert "단가" not in preview["body"]
    assert preview["confirmation"] == "consent"
    assert preview["residual_text"] == []


@pytest.mark.anyio
async def test_target_field_offset_based_residual_and_whole_field_verification(
    receiver, verified_ner
):
    from app.services.protected_runtime.engines import TargetField
    from app.services.protected_runtime.outbound_guard import KnownValueError

    # R2-M1 (false-negative bypass): user current_value containing the app separator must still
    # be flagged as residual free text even when a term spans label + app separator.
    bypass = await engines.preview_protected_document(
        **_args(
            "managed",
            terms={"거래처 · 현재 값: 비밀": "TERM"},
            targets={
                "t1": TargetField(label="거래처", current_value="비밀 · 현재 값: 12345"),
            },
            evidence={"e": "25000"},
        )
    )
    assert bypass["confirmation"] == "review-and-consent"
    assert bypass["residual_text"] == [{"target_ref": "t1"}]

    # R2-M1 (false-positive DoS): a room term matching part of the separator ("현재") must NOT
    # mark a purely numeric cell value as residual free text.
    numeric = await engines.preview_protected_document(
        **_args(
            "managed",
            terms={"현재": "TERM"},
            targets={"t1": TargetField(label="단가", current_value="12000")},
            evidence={"e": "25000"},
        )
    )
    assert numeric["confirmation"] == "consent"
    assert numeric["residual_text"] == []

    # R2-L1: 1-character case-folded protected term occupying the full current_value of a
    # TargetField is still caught as whole_field by verify_masked_fields.
    with pytest.raises(KnownValueError):
        await engines.preview_protected_document(
            **_args(
                "managed",
                terms={"A": "ORG"},
                targets={"t1": TargetField(label="거래처", current_value="a")},
                evidence={"e": "25000"},
            )
        )
