# ruff: noqa: RUF001 - fullwidth characters exercise Unicode normalization
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError as SchemaError
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.core.exceptions import ExternalServiceError
from app.db.base import Base
from app.db.models import Conversation, User
from app.db.session import create_sqlite_engine
from app.services.protected_runtime import (
    AliasChoice,
    DocumentVault,
    PriorityUpdate,
    ProtectionError,
    ReviewConfirmation,
    ReviewConfirmationError,
    alias_candidates,
    cli,
    doctor,
    engines,
    ner,
    read_priorities,
    room_dictionary,
    run_protected_document,
    save_alias,
    update_priority,
)
from app.services.protected_runtime.models import CliTurn, RuntimePriority
from app.services.protected_runtime.privacy import TOKEN, RestoredStream
from pipeline.privacy import document
from pipeline.privacy.normalization import strip_ignorable_with_offsets
from pipeline.runtime import cli as runtime_cli


@pytest.fixture(autouse=True)
def _isolated_cli_workdirs(monkeypatch, tmp_path):
    """CLI turns create a per-room working directory under the temporary directory."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


@pytest.fixture
def verified_ner(monkeypatch, tmp_path):
    """Use the synthetic profile and deterministic rules for these wire contract cases."""
    monkeypatch.setattr(engines, "active_profile", lambda: (tmp_path / "manifest.json", "fixture"))
    monkeypatch.setattr(engines, "ner_spans", lambda _: [])


def test_legacy_tool_output_masks_field_names_and_turn_disposes_keys():
    from app.services.pii import PiiGuard, PiiUnavailableError, PiiVault

    guard = PiiGuard(PiiVault(None, "unused"))
    fields = {"010-1234-5678": "synthetic"}
    protected = guard.mask_obj(fields)
    assert "010-1234-5678" not in protected and guard.unmask_obj(protected) == fields
    with pytest.raises(PiiUnavailableError):
        guard.mask_obj({**fields, "[PII_PHONE_1]": "collision"})
    guard.vault.clear()
    assert guard.unmask_obj(protected) == protected


def test_modified_binary_loses_its_protected_capability_even_with_original_mtime(
    tmp_path, monkeypatch
):
    from app.services.protected_runtime import isolated_claude

    binary = tmp_path / "claude"
    binary.write_bytes(b"verified")
    metadata = binary.stat()
    monkeypatch.setattr(isolated_claude, "_TESTED_SHA256", hashlib.sha256(b"verified").hexdigest())
    monkeypatch.setattr(isolated_claude, "_SANDBOX", binary)
    monkeypatch.setattr(isolated_claude.shutil, "which", lambda _: str(binary))
    monkeypatch.setattr(isolated_claude.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(isolated_claude.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(isolated_claude.platform, "mac_ver", lambda: ("26.0", (), "arm64"))
    assert isolated_claude.supported_binary() == binary
    binary.write_bytes(b"modified")
    os.utime(binary, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    assert isolated_claude.supported_binary() is None


def test_union_mask_priority_crossing_terms_and_nfkc_offsets():
    raw = "한빛 ０１０-２３４５-６７８９ 김 가 람 대리에게 전달"
    with DocumentVault({"한빛 ０１０": "ORG", "빛 ０１０-２": "TERM"}) as vault:
        masked = vault.mask(raw)
        assert "한빛" not in masked and "６７８９" not in masked and "김 가 람" not in masked
        assert len(TOKEN.findall(masked)) == 2
        assert vault.restore(masked) == raw
        assert vault.restore(vault.mask("검토자: 가람", header=" 담당자 ")) == "검토자: 가람"


@pytest.mark.parametrize(
    ("prefix", "value", "suffix", "kind"),
    [
        pytest.param("", "010-1234-5678", "\u3164123", "T", id="phone-before-hangul-filler"),
        pytest.param("", "010-1234-5678", "\uffa0123", "T", id="phone-before-halfwidth-filler"),
        pytest.param("7\u3164", "010-1234-5678", "", "T", id="phone-after-hangul-filler"),
        pytest.param("", "900101-1234567", "\u31649", "R", id="resident-number"),
        pytest.param("", "010-1234-5678", "\u200b123", "T", id="zero-width-space"),
        pytest.param("", "4111-1111-1111-1111", "\u31649", "C", id="payment-card"),
        pytest.param(
            "\ufb03!", "０１０-１２\u200b３４-５６７８", "\uffa0123", "T", id="mixed-ignorable"
        ),
        pytest.param(
            "", "010-12\u316434-5678", "\u3164123", "T", id="mixed-boundaries-hangul-filler"
        ),
        pytest.param(
            "", "010-12\u200b34-5678", "\u200b123", "T", id="mixed-boundaries-zero-width-space"
        ),
        pytest.param(
            "", "010-12\u316434-5678", "\u200b123", "T", id="mixed-boundaries-filler-and-space"
        ),
        pytest.param(
            "", "010-12\ufe0f34-5678", "\u200b123", "T", id="mixed-boundaries-selector-and-space"
        ),
        pytest.param("7\u3164", "010-12\u200b34-5678", "", "T", id="mixed-boundaries-left-only"),
        pytest.param(
            "", "4111-11\u316411-1111-1111", "\u31649", "C", id="mixed-boundaries-payment-card"
        ),
        pytest.param(
            "\ufb03 7\u200b",
            "９００１\ufe000１-１２３４５６７",
            "\u3164986",
            "R",
            id="mixed-boundaries-resident-number",
        ),
    ],
)
def test_rule_matches_keep_numeric_boundaries_and_source_offsets(
    prefix: str, value: str, suffix: str, kind: str
) -> None:
    original = prefix + value + suffix
    replacements = []

    def record(start: int, end: int, token: str) -> None:
        replacements.append((start, end, token))

    with DocumentVault() as vault:
        masked = vault.mask(original, on_replacement=record)
        (token,) = TOKEN.findall(masked)
        assert token.startswith(f"[{kind}1#")
        assert replacements == [(len(prefix), len(prefix + value), token)]
        assert masked == prefix + token + suffix
        assert vault.restore(masked) == original


@pytest.mark.parametrize(
    "public",
    ["2026-1\u31641-30\u200b12", "12,3\u200b45\u3164원", "999\u3164999\u200b99999"],
)
def test_mixed_numeric_boundaries_preserve_public_values(public: str) -> None:
    with DocumentVault() as vault:
        assert vault.mask(public) == public


def test_numeric_comparison_budget_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(document, "_MAX_NUMERIC_COMPARISONS", 1)
    replacements = []
    with (
        DocumentVault() as vault,
        pytest.raises(ProtectionError, match="정형값 경계 비교"),
    ):
        vault.mask(
            "7\u200b010-12\u316434-5678\ufe0f123",
            on_replacement=lambda *span: replacements.append(span),
        )
    assert replacements == []


def test_rule_matches_cover_an_email_that_may_continue_across_an_ignorable() -> None:
    original = "합성 abc\u3164alias@example.test 공개"
    with DocumentVault() as vault:
        masked = vault.mask(original)
        (token,) = TOKEN.findall(masked)
        assert token.startswith("[E1#")
        assert masked == f"합성 {token} 공개"
        assert vault.restore(masked) == original


def test_alias_review_only_and_vault_scope_collision_ttl_cleanup():
    a, b = "한빛테크", "㈜한빛 테크"
    assert alias_candidates(a, [b], "ORG") == [(b, 100)]
    with DocumentVault({a: "ORG", b: "ORG"}) as separate:
        assert separate.mask(a) != separate.mask(b)
    with DocumentVault({a: "ORG"}, {a: b}) as vault:
        token = vault.mask(a)
        assert token == vault.mask(b)
        assert vault.restore(token) == b
        for literal in (
            token,
            "[PII:PER_01]",
            "［ＰＩＩ：既存］",
            "[P1#a7] 회신",
            "［Ｔ１＃ａ７ｆ３］",
            "[ o12 # 0F ]",
        ):
            with pytest.raises(ProtectionError):
                vault.mask(literal)
        with DocumentVault() as other, pytest.raises(ProtectionError):
            other.restore(token)
    with pytest.raises(ProtectionError):
        vault.restore(token)
    expired = DocumentVault(ttl=0)
    with pytest.raises(ProtectionError):
        expired.mask("본문")


def test_stream_roundtrip_at_every_character_boundary():
    value = "연락 010-1900-2200 끝"
    with DocumentVault() as vault:
        masked = vault.mask(value)
        for i in range(len(masked) + 1):
            stream = RestoredStream(vault)
            assert stream.feed(masked[:i]) + stream.feed(masked[i:]) + stream.finish() == value
        with pytest.raises(ProtectionError):
            vault.restore(masked.replace("[T", "[t"))


@pytest.mark.anyio
async def test_real_serialized_http_request_contains_only_masked_fields(monkeypatch, verified_ner):
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "unit-test-key")
    captured = []

    def handle(request):
        captured.append(request)
        data = json.loads(request.content)
        projection = json.loads(data["messages"][1]["content"])
        assert (
            "홍길동" not in data["messages"][1]["content"]
            and "010-2345-6789" not in data["messages"][1]["content"]
        )
        assert "홍길동" not in data["messages"][0]["content"]
        masked = projection["evidence"][0]["text"]
        answer = {
            "schema_version": 1,
            "changes": [{"target_ref": "t123", "evidence_refs": ["e123"], "value": masked}],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    client_cls = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: client_cls(transport=httpx.MockTransport(handle), **kw),
    )
    args = {
        "engine": "managed",
        "allow_external": True,
        "targets": {"t123": "셀"},
        "evidence": {"e123": "홍길동 010-2345-6789"},
        "terms": {"홍길동": "PER"},
        "instruction": "홍길동의 변경안",
        "proposal_schema": {"type": "object"},
    }
    with pytest.raises(ReviewConfirmationError):
        await run_protected_document(**args)
    assert not captured
    preview_args = {key: value for key, value in args.items() if key != "allow_external"}
    shown = await engines.preview_protected_document(scope="room/serialized", **preview_args)
    assert shown["confirmation"] == "review-and-consent"
    result = await run_protected_document(
        scope="room/serialized",
        preview_id=shown["preview_id"],
        review_confirmation=ReviewConfirmation(shown["body_sha256"], shown["destination"]),
        **args,
    )
    assert (
        len(captured) == 1 and str(captured[0].url) == "https://api.openai.com/v1/chat/completions"
    )
    assert result["changes"][0]["value"] == "홍길동 010-2345-6789"
    for overrides in (
        {"allow_external": False},
        {"engine": "codex"},
        {"engine": "claude"},
        {"engine": "gemini"},
        {"instruction": "[PII:stale]"},
        {"instruction": "[P1#a7]의 변경안"},
    ):
        with pytest.raises(ProtectionError):
            await run_protected_document(**(args | overrides))
    assert len(captured) == 1
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "retired-model")
    with pytest.raises(ProtectionError):
        await run_protected_document(**args)
    assert len(captured) == 1


@pytest.mark.anyio
async def test_failed_model_never_falls_back_or_follows_redirect(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "local-test")
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", "http://localhost:3333/v1")
    seen = []

    def redirect(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://example.org"})

    actual = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: actual(transport=httpx.MockTransport(redirect), **kw),
    )
    args = {
        "engine": "local",
        "targets": {"t": "셀"},
        "evidence": {"e": "기준"},
        "instruction": "정리",
        "proposal_schema": {},
    }
    with pytest.raises(ExternalServiceError):
        await run_protected_document(**args)
    assert seen == ["http://127.0.0.1:3333/v1/chat/completions"]
    for url in (
        "http://localhost.example.com/v1",
        "https://127.0.0.1@remote.test/v1",
        "http://192.168.0.1/v1",
    ):
        monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", url)
        with pytest.raises(ProtectionError):
            await run_protected_document(**args)
    assert len(seen) == 1


@pytest.mark.anyio
async def test_required_ner_digest_mismatch_blocks_before_request(tmp_path, monkeypatch):
    profile = tmp_path / "manifest.json"
    profile.write_text("{}")
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", profile)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "0" * 64)
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "test")
    call = AsyncMock()
    monkeypatch.setattr(engines, "read_json", call)
    with pytest.raises(ProtectionError):
        await run_protected_document(
            engine="local",
            targets={"t": "셀"},
            evidence={"e": "시트"},
            instruction="선택",
            proposal_schema={},
        )
    call.assert_not_awaited()


@pytest.fixture
def synthetic_cpu_ner_profile(tmp_path, monkeypatch):
    if find_spec("onnxruntime") is None:
        pytest.skip("The korean-ner extra is required")
    tokenizers = pytest.importorskip("tokenizers")
    # ONNX OneHot(input_ids, depth=2, [0,1]); a synthetic classifier with no learned weights.
    model = base64.b64decode(
        "CAkSHGFnZW50LWtpdCByZWdyZXNzaW9uIGZpeHR1cmU6ywEKQAoJaW5wdXRfaWRzCgVkZXB0aAoGdmFsdWVzEgZzY29yZXMiBk9uZUhvdCoUCgRheGlzGP///////////wGgAQISGnN5bnRoZXRpYyB0b2tlbiBjbGFzc2lmaWVyKgwQBzoBAkIFZGVwdGgqFggCEAEiCAAAAAAAAIA/QgZ2YWx1ZXNaIQoJaW5wdXRfaWRzEhQKEggHEg4KAggBCggSBnRva2Vuc2IiCgZzY29yZXMSGAoWCAESEgoCCAEKCBIGdG9rZW5zCgIIAkIECgAQDQ=="
    )
    tokenizer = tokenizers.Tokenizer(
        tokenizers.models.WordLevel({"[UNK]": 0, "청명": 1}, unk_token="[UNK]")
    )
    tokenizer.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tokenbytes = tokenizer.to_str().encode()
    (tmp_path / "model.onnx").write_bytes(model)
    (tmp_path / "tokenizer.json").write_bytes(tokenbytes)
    profile = tmp_path / "manifest.json"
    profile.write_text(
        json.dumps(
            {
                "model_sha256": hashlib.sha256(model).hexdigest(),
                "tokenizer_sha256": hashlib.sha256(tokenbytes).hexdigest(),
                "labels": ["O", "B-ORG"],
            }
        )
    )
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", profile)
    digest = hashlib.sha256(profile.read_bytes()).hexdigest()
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", digest)
    yield profile, digest
    ner._expire(ner._GENERATION)


def test_cpu_ner_profile_cache_requires_same_path(tmp_path, synthetic_cpu_ner_profile) -> None:
    profile, digest = synthetic_cpu_ner_profile
    ner.ensure_ner_profile(profile, digest)
    other = tmp_path / "other" / "manifest.json"
    other.parent.mkdir()
    other.write_bytes(profile.read_bytes())
    with pytest.raises(ProtectionError, match="필수 NER 검사"):
        ner.ensure_ner_profile(other, digest)


def test_pinned_cpu_ner_real_inference_and_reload(synthetic_cpu_ner_profile):
    for _ in range(2):
        assert ner.ner_spans("계약 청명 검토") == [(3, 5, "ORG")]
        ner._expire(ner._GENERATION)
        assert ner._STATE is None


@pytest.mark.parametrize(
    "ignored", ["\uffa0", "\u3164", "\u200b", "\u00ad", "\u2060", "\u034f", "\U000e0100"]
)
def test_cpu_ner_maps_normalized_word_spans(synthetic_cpu_ner_profile, ignored: str) -> None:
    value = f"청{ignored}명"
    prefix, separator = "계약 \u200b", "\uffa0, 검토 "
    second_start = len(prefix + value + separator)
    original = prefix + value + separator + value + "."
    expected = [
        (len(prefix), len(prefix + value), "ORG"),
        (second_start, second_start + len(value), "ORG"),
    ]
    assert ner.ner_spans(original) == expected
    assert ner.ner_spans(value) == [(0, len(value), "ORG")]


def test_cpu_ner_maps_overflowing_token_windows(synthetic_cpu_ner_profile) -> None:
    prefix = "검토 " * 600
    value = "청\uffa0명"
    assert ner.ner_spans(prefix + value + " 확인") == [(len(prefix), len(prefix + value), "ORG")]


@pytest.mark.parametrize(
    ("gap_position", "expected_words"),
    [
        pytest.param(448 * 3, (300, 600), id="before-overflow-window"),
        pytest.param(703 * 3 + 2, (600, 800), id="after-overflow-window"),
    ],
)
def test_cpu_ner_compares_only_windows_touching_an_ignored_character(
    synthetic_cpu_ner_profile, gap_position: int, expected_words: tuple[int, ...]
) -> None:
    # The middle overflow window covers words 448 through 703.
    words = ["검토"] * 940
    for index in (100, 300, 600, 800, 935):
        words[index] = "청명"
    text = " ".join(words)
    original = text[:gap_position] + "\uffa0" + text[gap_position:]
    comparable, offsets = strip_ignorable_with_offsets(original)
    path, digest = ner.active_profile()
    assert path is not None
    session, tokenizer, labels = ner._load(path, digest)

    spans = ner._infer_spans(
        comparable, session, tokenizer, labels, None, source_edges=[-1, *offsets, len(original)]
    )
    assert spans == [(index * 3, index * 3 + 2, "ORG") for index in expected_words]


def test_desktop_sidecar_forces_onnx_telemetry_off() -> None:
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """import os, runpy, sys
def check_import(event, args):
    if event == 'import' and args[0] == 'uvicorn':
        assert os.environ.get('ORT_DISABLE_TELEMETRY') == '1'

sys.addaudithook(check_import)
runpy.run_path(sys.argv[1])
assert os.environ.get('ORT_DISABLE_TELEMETRY') == '1'
""",
            str(backend.parent / "desktop/sidecar.py"),
        ],
        cwd=backend,
        env={**os.environ, "ORT_DISABLE_TELEMETRY": "0"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def _run_without_ort_telemetry(home: Path, args: list[str], *, image: bytes | None = None) -> bytes:
    import pwd

    home.mkdir()
    env = {**os.environ, "HOME": str(home), "CFFIXED_USER_HOME": str(home)}
    env.pop("ORT_DISABLE_TELEMETRY", None)
    real_library = Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library"
    result = subprocess.run(
        [
            "/usr/bin/sandbox-exec",
            "-D",
            f"USER_LIBRARY={real_library}",
            "-p",
            """(version 1)
(allow default)
(deny network*)
(deny file-read* file-write* (subpath (param "USER_LIBRARY")))
(deny mach-lookup
    (global-name "com.apple.dnssd.service")
    (global-name "com.apple.nsurlsessiond")
    (global-name "com.apple.coreservices.launchservicesd")
    (global-name "com.apple.networkd"))
""",
            sys.executable,
            *args,
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        input=image,
        capture_output=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    store = home / "Library/Application Support/Microsoft/DeveloperTools/.onnxruntime"
    assert not store.exists(), "ONNX Runtime created its telemetry store"
    return result.stdout


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS ONNX Runtime telemetry store")
def test_cpu_ner_creates_no_onnx_telemetry_store(tmp_path, synthetic_cpu_ner_profile):
    profile, digest = synthetic_cpu_ner_profile
    _run_without_ort_telemetry(
        tmp_path / "home",
        [
            "-c",
            "from pathlib import Path; import sys; "
            "from app.services.protected_runtime.ner import _load; "
            "_load(Path(sys.argv[1]), sys.argv[2]); "
            "assert 'onnxruntime' in sys.modules",
            str(profile),
            digest,
        ],
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS ONNX Runtime telemetry store")
def test_ocr_worker_creates_no_onnx_telemetry_store(tmp_path):
    if not all(find_spec(name) for name in ("rapidocr", "onnxruntime", "PIL")):
        pytest.skip("The image-ocr extra is required")
    backend = Path(__file__).resolve().parents[1]
    worker = backend / "app/services/documents/ocr_worker.py"
    image = backend / "tests/fixtures/documents/notice-image.png"
    result = _run_without_ort_telemetry(
        tmp_path / "home", ["-I", str(worker)], image=image.read_bytes()
    )
    assert json.loads(result)


@pytest.mark.anyio
async def test_real_sqlite_room_alias_and_priorities_survive_restart_and_do_not_cross_rooms(
    tmp_path,
):
    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "state.sqlite3"))
    )
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(dbengine, expire_on_commit=False)
        async with sessions.begin() as db:
            a, b = User(email="a@test.invalid"), User(email="b@test.invalid")
            db.add_all([a, b])
            await db.flush()
            room = Conversation(user_id=a.id)
            other = Conversation(user_id=b.id)
            db.add_all([room, other])
            await db.flush()
            await save_alias(db, room.id, AliasChoice(alias="가람", canonical="가람기업"))
            db.add(
                RuntimePriority(
                    user_id=a.id, task="chat", engines=["gemini", "local", "codex", "claude"]
                )
            )
            for i in range(4):
                db.add(
                    CliTurn(conversation_id=room.id, engine="codex", prompt=str(i), answer=str(i))
                )
            db.add(
                CliTurn(
                    conversation_id=other.id, engine="claude", prompt="private", answer="private"
                )
            )
            await update_priority(
                db, a.id, PriorityUpdate(task="document", order=["claude", "local"])
            )
        async with sessions.begin() as db:
            terms, aliases = await room_dictionary(db, room.id)
            assert (terms, aliases) == ({"가람": "ORG"}, {"가람": "가람기업"})
            with DocumentVault(terms, aliases) as vault:
                token = vault.mask("가\u180b람")
                assert TOKEN.fullmatch(token)
                assert vault.restore(token) == "가람기업"
            assert await room_dictionary(db, other.id) == ({}, {})
            assert (await read_priorities(db, a.id))["document"] == ["claude", "local"]
            assert (await read_priorities(db, b.id))["document"][0] == "local"
            assert (await read_priorities(db, b.id))["chat"] == ["claude", "codex", "agy"]
            # A runner added after the order was saved follows the saved ones.
            assert (await read_priorities(db, a.id))["chat"] == ["codex", "claude", "agy"]
            assert await cli.recent_cli_turns(db, room.id) == [
                (str(i), str(i)) for i in range(1, 4)
            ]
            assert await cli.recent_cli_turns(db, room.id, limit=1) == [("3", "3")]
            db.add(
                CliTurn(
                    conversation_id=room.id, engine="claude", prompt="oversized", answer="a" * 12000
                )
            )
            await db.flush()
            assert await cli.recent_cli_turns(db, room.id) == []
    finally:
        await dbengine.dispose()


@pytest.mark.anyio
async def test_completed_cli_turn_updates_room_recency_and_cannot_revive_a_deleted_room(
    tmp_path, monkeypatch
):
    from uuid import uuid4

    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "rooms.sqlite3"))
    )
    sessions = async_sessionmaker(dbengine, expire_on_commit=False)

    async def reply(binary, cwd, text, effort, **_kwargs):
        yield "완료"

    monkeypatch.setattr(cli, "_claude", reply)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    req = cli.CliRequest(engine="claude", text="합성", allow_external=True, protected=False)
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            room = Conversation(title="임시 방")
            db.add(room)
            await db.flush()
            assert room.updated_at is None

        async def run(target):
            return [
                json.loads(line)["type"]
                async for line in cli.stream_cli(target, req, "fake", {}, {}, [])
            ]

        assert (await run(room.id))[-1] == "done"
        async with sessions.begin() as db:
            saved = await db.get(Conversation, room.id)
            assert saved.updated_at is not None and await cli.recent_cli_turns(db, room.id) == [
                ("합성", "완료")
            ]
        assert (await run(uuid4()))[-1] == "error"
    finally:
        await dbengine.dispose()


@pytest.mark.anyio
async def test_doctor_distinguishes_missing_protocol_and_logged_out(monkeypatch):
    monkeypatch.setattr(doctor, "resolve_cli", lambda name: None)
    assert not (await doctor._cli("codex")).installed
    monkeypatch.setattr(doctor, "resolve_cli", lambda name: "/test/bin/codex")
    monkeypatch.setattr(doctor, "_probe", AsyncMock(return_value=(0, "old help")))
    assert (await doctor._cli("codex")).protocol == "unsupported"
    monkeypatch.setattr(
        doctor,
        "_probe",
        AsyncMock(side_effect=[(0, "0.172.0"), (0, "stdio://"), (1, "Not logged in")]),
    )
    state = await doctor._cli("codex")
    assert state.auth == "not_configured" and not state.protected and not state.available


@pytest.mark.anyio
@pytest.mark.parametrize("engine", ["codex", "claude"])
async def test_cli_protocol_uses_text_only_and_scopes_delta_to_current_turn(tmp_path, engine):
    binary = tmp_path / engine
    if engine == "codex":
        program = """import sys,json
def read(): return json.loads(sys.stdin.readline())
def send(event): print(json.dumps(event),flush=True)
assert read()['method']=='initialize'
send({'id':1,'result':{}})
assert read()['method']=='initialized'
assert 'model_provider="openai"' in sys.argv
auth=read()
assert auth['method']=='account/read'
send({'id':auth['id'],'result':{'account':{'type':'chatgpt'}}})
catalog=read()
assert catalog['method']=='model/list' and not catalog['params']['includeHidden']
send({'id':catalog['id'],'result':{'data':[{'model':'gpt-5','isDefault':True}],'nextCursor':'page2'}})
catalog=read()
assert catalog['params']['cursor']=='page2'
send({'id':catalog['id'],'result':{'data':[{'model':'gpt-6.2-astra','supportedReasoningEfforts':[{'reasoningEffort':'high'}]}]}})
start=read()
assert start['params']['model']=='gpt-6.2-astra' and start['params']['modelProvider']=='openai'
assert start['params']['ephemeral'] and start['params']['sandbox']=='read-only'
send({'id':start['id'],'result':{'thread':{'id':'t'},'model':'gpt-6.2-astra','modelProvider':'openai'}})
turn=read()
assert turn['params']['model']=='gpt-6.2-astra' and turn['params']['effort']=='high'
assert turn['params']['input']==[{'type':'text','text':'synthetic'}]
send({'id':turn['id'],'result':{'turn':{'id':'new'}}})
for ident in ('other','new'):
 send({'method':'item/agentMessage/delta','params':{'threadId':'t','turnId':ident,'delta':ident}})
send({'method':'turn/completed','params':{'threadId':'t','turn':{'id':'new','status':'completed'}}})
"""
    else:
        program = """import sys,json
assert '--no-session-persistence' in sys.argv and sys.argv[sys.argv.index('--tools')+1]==''
assert sys.argv[sys.argv.index('--model')+1]=='claude-opus-5-5'
assert sys.argv[sys.argv.index('--effort')+1]=='high'
assert sys.stdin.read()=='synthetic'
print(json.dumps({'type':'system','subtype':'init','model':'claude-opus-5-5','tools':[]}))
print(json.dumps({'type':'stream_event','event':{'type':'message_start','message':{'model':'claude-opus-5-5'}}}))
print(json.dumps({'type':'stream_event','event':{'type':'content_block_delta','delta':{'type':'text_delta','text':'new'}}}))
print(json.dumps({'type':'result','subtype':'success','result':'new'}))
"""
    import sys

    binary.write_text("#!" + sys.executable + "\n" + program)
    binary.chmod(0o700)
    runner = cli._codex if engine == "codex" else cli._claude
    assert [part async for part in runner(str(binary), str(tmp_path), "synthetic", "high")] == [
        "new"
    ]
    with pytest.raises(SchemaError):
        cli.CliRequest.model_validate(
            {"engine": engine, "text": "hello", "allow_external": True, "protected": True}
        )


@pytest.mark.anyio
async def test_cli_doctor_requires_subscriber_login_and_current_claude(monkeypatch):
    monkeypatch.setattr(doctor, "resolve_cli", lambda command: "/tmp/" + command)
    monkeypatch.setattr(doctor, "_probe", AsyncMock(return_value=(0, "2.1.71 (Claude Code)")))
    stale = await doctor._cli("claude")
    assert not stale.available and "2.1.280" in stale.detail
    flags = (
        "--effort --model --tools --strict-mcp-config --no-session-persistence --setting-sources"
        " --append-system-prompt"
    )
    monkeypatch.setattr(
        doctor,
        "discover_cli_models",
        AsyncMock(
            return_value=[
                {
                    "value": "default",
                    "displayName": "Default",
                    "supportedEffortLevels": ["medium", "max"],
                },
                {
                    "value": "claude-new-model",
                    "displayName": "New model",
                    "supportedEffortLevels": ["high"],
                },
            ]
        ),
    )
    for method, ready in [("api_key", False), ("claude.ai", True)]:
        status = json.dumps({"loggedIn": True, "authMethod": method, "apiProvider": "firstParty"})
        monkeypatch.setattr(
            doctor, "_probe", AsyncMock(side_effect=[(0, "2.1.280"), (0, flags), (0, status)])
        )
        state = await doctor._cli("claude")
        assert state.available is ready
        if ready:
            assert state.version == "2.1.280"
            assert state.model == "default"
            assert [(model.id, model.efforts) for model in state.models] == [
                ("default", ["medium", "max"]),
                ("claude-new-model", ["high"]),
            ]
    monkeypatch.setattr(
        doctor,
        "_probe",
        AsyncMock(side_effect=[(0, "0.172.0"), (0, "stdio://"), (0, "Logged in using an API key")]),
    )
    assert not (await doctor._cli("codex")).available


def _claude_help(
    *,
    drop: str = "",
    described_only: str = "",
    prompts: str | None = "host",
    route: str = "--permission-prompt-tool",
) -> str:
    options = [
        "--effort <level>",
        "--model <model>",
        "--tools <tools...>",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources <sources>",
        "--append-system-prompt <prompt>",
        "--input-format <format>",
        "--disallowedTools, --disallowed-tools <tools...>",
        "--mcp-config <configs...>",
        "--no-chrome",
        "--include-partial-messages",
        '--permission-mode <mode>   Mode (choices: "acceptEdits", "manual",\n'
        '                           "dontAsk", "plan")',
    ]
    if prompts is not None:
        options.append(
            f'--permission-prompts <target>   "host" (the SDK host or {route})\n'
            f'                                (choices: "host", "none", default: "{prompts}")'
        )
    lines = [f"  {option}" for option in options if not drop or not option.startswith(drop)]
    if described_only:
        lines.append(f"  --bare   Skips {described_only} and more")
    return "Usage: claude [options]\n\nOptions:\n" + "\n".join(lines) + "\n"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("version", "help_text", "system", "enabled"),
    [
        ("2.1.332", _claude_help(), "Darwin", True),
        ("2.1.339 (Claude Code)", _claude_help(), "Darwin", True),
        ("3.0.0", _claude_help(), "Darwin", True),
        ("2.1.331", _claude_help(), "Darwin", False),
        ("2.1.340-beta.1", _claude_help(), "Darwin", False),
        # A flag named only inside another option's description does not count as offered.
        (
            "2.1.339",
            _claude_help(drop="--mcp-config", described_only="--mcp-config"),
            "Darwin",
            False,
        ),
        ("2.1.339", _claude_help(prompts="none"), "Darwin", False),
        # The live path still sends --permission-prompt-tool, so a release that drops it is out.
        ("2.1.339", _claude_help(route="--permission-prompt-bridge"), "Darwin", False),
        ("Update available\n2.1.339 (Claude Code)", _claude_help(), "Darwin", True),
        # Before --permission-prompts existed the tool flag itself had to be listed.
        ("2.1.332", _claude_help(prompts=None), "Darwin", False),
        (
            "2.1.332",
            _claude_help(prompts=None) + "  --permission-prompt-tool <tool>\n",
            "Darwin",
            True,
        ),
        ("2.1.339", _claude_help(), "Linux", False),
    ],
)
async def test_claude_page_tool_follows_the_live_input_protocol_not_one_release(
    monkeypatch, version, help_text, system, enabled
):
    monkeypatch.setattr(doctor, "resolve_cli", lambda command: "/tmp/" + command)
    monkeypatch.setattr(doctor.platform, "system", lambda: system)
    monkeypatch.setattr(doctor.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(
        doctor,
        "discover_cli_models",
        AsyncMock(
            return_value=[
                {"value": "default", "displayName": "Default", "supportedEffortLevels": ["high"]}
            ]
        ),
    )
    status = json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"})
    monkeypatch.setattr(
        doctor, "_probe", AsyncMock(side_effect=[(0, version), (0, help_text), (0, status)])
    )
    state = await doctor._cli("claude")
    assert state.available
    assert (state.live_input, state.page_tool) == (enabled, enabled)


@pytest.mark.anyio
async def test_claude_live_argv_only_uses_checked_or_base_print_options(monkeypatch):
    sent: list[str] = []

    def capture(binary, opts, cwd, **kwargs):
        sent.extend(opts)
        raise runtime_cli.LocalCliError("captured")

    monkeypatch.setattr(runtime_cli, "open_cli_process", capture)
    continuation = runtime_cli.ClaudeContinuation(page_tool=True)
    with pytest.raises(runtime_cli.LocalCliError):
        async for _ in runtime_cli.stream_claude_live(
            "/tmp/claude",
            "/tmp",
            approved_text="x",
            model="m",
            effort="high",
            continuation=continuation,
        ):
            pass
    # Live options, the base protocol flags the Doctor requires for every run, the prompt route
    # it reads from --permission-prompts, and print-mode options older than any supported release.
    checked = set(doctor._CLAUDE_LIVE_INPUT_OPTIONS) | {
        "--effort",
        "--model",
        "--tools",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources",
        "--append-system-prompt",
        "--permission-prompt-tool",
        "--print",
        "--verbose",
        "--output-format",
        "--disable-slash-commands",
    }
    assert {item for item in sent if item.startswith("--")} <= checked


def test_cli_environment_keeps_keychain_account_and_drops_app_secrets(monkeypatch):
    monkeypatch.setenv("HOME", "/Users/fixture")
    monkeypatch.setenv("USER", "fixture")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "app-provider-key")
    monkeypatch.setenv("SQLITE_DB_PATH", "/tmp/app.db")
    env = cli.cli_environment()
    # Claude Code finds a macOS Keychain subscription login under the USER account.
    assert env["USER"] == "fixture" and env["HOME"] == "/Users/fixture"
    assert "ANTHROPIC_API_KEY" not in env and "SQLITE_DB_PATH" not in env


def test_cli_request_offers_only_supported_models_and_efforts_and_masks_opt_in_context():
    data = {"engine": "claude", "text": "010-1234-9876", "allow_external": True, "protected": False}
    req = cli.CliRequest.model_validate(data)
    assert req.effort == "medium" and not req.include_recent
    for invalid in [
        {"engine": "gemini"},
        {"effort": "unadvertised"},
        {"temperature": 1},
        {"model": "--untrusted"},
    ]:
        with pytest.raises(SchemaError):
            cli.CliRequest.model_validate(data | invalid)
    with DocumentVault() as vault:
        body = cli._chat_prompt(vault, req.text, [("지난 번호 010-1234-9876", "010-1234-9876")])
        assert "010-1234-9876" not in body
        messages = json.loads(body.split("\n", 1)[1])
        assert (
            messages[1]["content"] == messages[2]["content"]
            and messages[1]["content"] in messages[0]["content"]
        )


@pytest.mark.anyio
@pytest.mark.parametrize("model", ["older-model", None])
async def test_claude_never_emits_text_for_another_or_unidentified_model(tmp_path, model):
    import sys

    binary = tmp_path / "claude"
    events = []
    if model is not None:
        events.append(
            {
                "type": "stream_event",
                "event": {"type": "message_start", "message": {"model": model}},
            }
        )
    events.append(
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "text_delta", "text": "unexpected"},
            },
        }
    )
    binary.write_text(
        "#!"
        + sys.executable
        + "\nimport sys\nsys.stdin.read()\nprint("
        + repr("\n".join(json.dumps(event) for event in events))
        + ")"
    )
    binary.chmod(0o700)
    with pytest.raises(ExternalServiceError):
        await anext(cli._claude(str(binary), str(tmp_path), "synthetic", "low"))


@pytest.mark.anyio
async def test_disconnected_cli_process_ends(tmp_path):
    import os
    import sys

    script = tmp_path / "wait.py"
    script.write_text("import time; time.sleep(60)")
    async with cli._child(sys.executable, [str(script)], str(tmp_path)) as proc:
        assert proc.returncode is None
    assert proc.returncode is not None
    if os.name == "posix":
        with pytest.raises(ProcessLookupError):
            os.kill(proc.pid, 0)


def test_restore_typed_ref_checks_scope_and_strict_number_and_bool():
    with DocumentVault() as vault:

        def restore(text: str, kind: str):
            return vault.restore_typed(
                {"kind": "token", "token": vault.mask(text, header="거래처"), "as_type": kind}
            )

        assert restore("0012", "string") == "0012"
        assert restore("12", "number") == 12
        assert restore("false", "boolean") is False
        for raw in ("0012", "NaN", "1e999"):
            with pytest.raises(ProtectionError):
                restore(raw, "number")
        with pytest.raises(ProtectionError):
            vault.restore_typed({"kind": "token", "token": "15", "as_type": "number"})
        token = vault.mask("23", header="단가")
        for altered in (token[:-1], token[1:], token.lower(), token.replace("#", " # ")):
            with pytest.raises(ProtectionError):
                vault.restore(altered)


def test_legacy_agent_turn_vault_never_writes_workspace(tmp_path, monkeypatch):
    from app.services.pii import build_guard

    monkeypatch.setattr(settings, "PII_MODE", "rules")
    guard = build_guard(tmp_path)
    assert guard is not None
    masked = guard.mask("연락 010-8877-2233")
    assert "8877" not in masked
    guard.vault.save()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_company_requires_configured_https_and_consent_and_cannot_redirect(
    monkeypatch, verified_ner
):
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "private-vllm")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_API_KEY", "synthetic-company")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://corp.example.test/v1")
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(307, headers={"Location": "https://unexpected.invalid"})

    actual = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: actual(transport=httpx.MockTransport(handle), **kw),
    )
    args = {
        "engine": "company",
        "instruction": engines.DOCUMENT_INSTRUCTION,
        "evidence": {"e": "010-2345-6789"},
        "targets": {"t": engines.DEFAULT_TARGET_TEXT},
        "proposal_schema": {},
    }
    with pytest.raises(ProtectionError):
        await run_protected_document(**args)
    with pytest.raises(ExternalServiceError):
        await run_protected_document(**args, allow_external=True)
    assert len(seen) == 1 and "010-2345-6789" not in seen[0].content.decode()
    assert seen[0].headers["authorization"] == "Bearer synthetic-company"
    for url in ("http://corp.example.test/v1", "https://corp.example.test/v1?key=bad"):
        monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", url)
        with pytest.raises(ProtectionError):
            await run_protected_document(**args, allow_external=True)
    assert len(seen) == 1


@pytest.mark.anyio
async def test_terminal_proxy_rejects_media_tools_origins_and_restores_only_to_client(monkeypatch):
    from app.services.protected_runtime import proxy

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "model")
    key = "synthetic" * 8
    captured = []

    async def infer(url, headers, body):
        data = json.loads(body)
        captured.append(data)
        return data["messages"][-1]["content"], {"prompt_tokens": 15, "completion_tokens": 4}

    monkeypatch.setattr(proxy, "completion", infer)
    app = proxy.create_proxy(engine="local", key=key)
    base = {"model": "pooka", "messages": [{"role": "user", "content": "담당 010-1234-5678"}]}
    auth = {"Authorization": "Bearer " + key}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        models = await client.get("/v1/models", headers=auth)
        assert [entry["id"] for entry in models.json()["data"]] == ["pooka"]
        assert (await client.post("/v1/chat/completions", json=base)).status_code == 403
        assert (
            await client.post(
                "/v1/chat/completions",
                json=base,
                headers={**auth, "Origin": "https://example.test"},
            )
        ).status_code == 403
        for body in (
            base | {"tools": []},
            base | {"temperature": 0.7},
            base
            | {
                "messages": [
                    {
                        "role": "user",
                        "content": [{"type": "image_url", "image_url": "https://invalid"}],
                    }
                ]
            },
            base | {"model": "unconfigured"},
        ):
            assert (
                await client.post("/v1/chat/completions", json=body, headers=auth)
            ).status_code == 422
        assert not captured
        data = (await client.post("/v1/chat/completions", json=base, headers=auth)).json()
        assert data["choices"][0]["message"]["content"] == "담당 010-1234-5678"
        data = (
            await client.post(
                "/v1/messages",
                json=base | {"model": "agent-kit", "system": "010-2222-3333", "max_tokens": 64},
                headers={"x-api-key": key},
            )
        ).json()
        assert (
            data["content"][0]["text"] == "담당 010-1234-5678"
            and data["usage"]["input_tokens"] == 15
        )
        stream = await client.post(
            "/v1/chat/completions", json=base | {"stream": True}, headers=auth
        )
        assert "data: [DONE]" in stream.text and "010-1234-5678" in stream.text
    assert (
        len(captured) == 3 and "010-1234" not in str(captured) and "010-2222" not in str(captured)
    )
    with pytest.raises(ProtectionError):
        proxy.create_proxy(engine="managed", key=key)


@pytest.mark.anyio
async def test_preview_one_use_payload_exact_and_scope_policy_bound(monkeypatch):
    from app.services.protected_runtime import (
        PreviewExpiredError,
        preview,
        preview_protected_document,
    )

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "synthetic")
    observed = []

    async def infer(url, headers, body):
        observed.append(body)
        return '{"changes":[]}', {}

    monkeypatch.setattr(engines, "completion", infer)
    args = {
        "engine": "local",
        "instruction": "근거",
        "evidence": {"e1": "홍길동 010-1111-3333"},
        "targets": {"t1": "셀"},
        "proposal_schema": {},
        "terms": {"홍길동": "PER"},
    }
    first = await preview_protected_document(scope="room/run", **args)
    second = await preview_protected_document(scope="room/run", **args)
    assert not observed
    for room, identifier in (
        ("room/run", first["preview_id"]),
        ("other/run", second["preview_id"]),
    ):
        with pytest.raises(PreviewExpiredError):
            await run_protected_document(scope=room, preview_id=identifier, **args)
    assert await run_protected_document(
        scope="room/run", preview_id=second["preview_id"], **args
    ) == {"changes": []}
    assert observed == [second["body"].encode()] and json.loads(observed[0]) == second["payload"]
    with pytest.raises(PreviewExpiredError):
        await run_protected_document(scope="room/run", preview_id=second["preview_id"], **args)
    for replacement in ({"terms": {"김영희": "PER"}}, {"instruction": "다른 범위"}):
        shown = await preview_protected_document(scope="room/run", **args)
        with pytest.raises(PreviewExpiredError):
            await run_protected_document(
                scope="room/run", preview_id=shown["preview_id"], **(args | replacement)
            )
    expiring = await preview_protected_document(scope="room/run", **args)
    preview._expire("room/run", expiring["preview_id"])
    with pytest.raises(PreviewExpiredError):
        await run_protected_document(scope="room/run", preview_id=expiring["preview_id"], **args)
    assert len(observed) == 1


@pytest.mark.anyio
async def test_user_local_model_select_requires_listed_model_and_isolates_users(
    tmp_path, monkeypatch
):
    from app.core.exceptions import ValidationError
    from app.services.protected_runtime import (
        LocalModelConfig,
        preferences,
        read_local_model,
        save_local_model,
    )

    monkeypatch.setattr(
        preferences, "read_json", AsyncMock(return_value={"data": [{"id": "실제모델"}]})
    )
    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "models.sqlite3"))
    )
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(dbengine, expire_on_commit=False)
        async with sessions.begin() as db:
            first, second = User(email="local@first.test"), User(email="local@second.test")
            db.add_all([first, second])
            await db.flush()
            saved = await save_local_model(
                db,
                first.id,
                LocalModelConfig(base_url="http://localhost:1234/v1", model="실제모델"),
            )
        assert saved.base_url == "http://127.0.0.1:1234/v1"
        async with sessions.begin() as db:
            assert await read_local_model(db, first.id) == saved
            assert (await read_local_model(db, second.id)).model != saved.model
            with pytest.raises(ValidationError):
                await save_local_model(
                    db, first.id, LocalModelConfig(base_url=saved.base_url, model="없는모델")
                )
            with pytest.raises(ProtectionError):
                await save_local_model(
                    db,
                    first.id,
                    LocalModelConfig(base_url="https://remote.example/v1", model="실제모델"),
                )
        assert engines.connection("local", False, saved)[:2] == (saved.base_url, saved.model)
    finally:
        await dbengine.dispose()


@pytest.mark.anyio
async def test_disconnect_cancels_inflight_vendor_and_usage_absence_explained(monkeypatch):
    import asyncio

    from fastapi import HTTPException, Request

    from app.services.protected_runtime import proxy, until_disconnect

    began, closed = asyncio.Event(), asyncio.Event()

    async def work():
        began.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    async def receive():
        await began.wait()
        return {"type": "http.disconnect"}

    with pytest.raises(asyncio.CancelledError):
        await until_disconnect(Request({"type": "http"}, receive), work())
    assert closed.is_set()
    with pytest.raises(HTTPException) as err:
        proxy._response("model", "합성", True, False, {})
    assert err.value.status_code == 502


def _model_answer(handle_log: list) -> object:
    def handle(request: httpx.Request) -> httpx.Response:
        handle_log.append(request)
        answer = json.dumps({"schema_version": 1, "changes": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    return handle


def _serve(monkeypatch, handle) -> None:
    actual = httpx.AsyncClient
    monkeypatch.setattr(
        engines.httpx,
        "AsyncClient",
        lambda **kw: actual(transport=httpx.MockTransport(handle), **kw),
    )


@pytest.mark.anyio
async def test_preview_shows_the_wire_bytes_and_their_endpoint(monkeypatch, verified_ner):
    from app.services.protected_runtime import PreviewExpiredError, preview_protected_document

    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "private-vllm")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_API_KEY", "")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://corp.example.test/v1")
    seen: list[httpx.Request] = []
    _serve(monkeypatch, _model_answer(seen))
    args = {
        "engine": "company",
        "instruction": "홍길동의 변경안",
        "evidence": {"e": "홍길동 010-2345-6789"},
        "targets": {"t": "셀"},
        "terms": {"홍길동": "PER"},
        "proposal_schema": {"type": "object"},
    }
    shown = await preview_protected_document(scope="room/bytes", **args)
    body = shown["body"].encode()
    assert shown["destination"] == "https://corp.example.test/v1/chat/completions"
    assert shown["body_bytes"] == len(body)
    assert shown["body_sha256"] == hashlib.sha256(body).hexdigest()
    assert json.loads(body) == shown["payload"]
    assert "홍길동" not in shown["body"] and "010-2345" not in shown["body"] and not seen
    await run_protected_document(
        scope="room/bytes",
        preview_id=shown["preview_id"],
        allow_external=True,
        review_confirmation=ReviewConfirmation(shown["body_sha256"], shown["destination"]),
        **args,
    )
    (sent,) = seen
    assert sent.content == body and str(sent.url) == shown["destination"]
    assert sent.headers["content-type"] == "application/json"

    moved = await preview_protected_document(scope="room/bytes", **args)
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://other.example.test/v1")
    with pytest.raises(PreviewExpiredError):
        await run_protected_document(
            scope="room/bytes", preview_id=moved["preview_id"], allow_external=True, **args
        )
    assert len(seen) == 1


@pytest.mark.anyio
async def test_consented_send_refuses_other_bytes_or_endpoint_before_any_request(monkeypatch):
    from app.services.protected_runtime.preview import PreviewExpiredError, consent_binding

    seen: list[httpx.Request] = []
    _serve(monkeypatch, _model_answer(seen))
    body = engines.encode_body({"model": "m", "messages": [{"role": "user", "content": "품목"}]})
    consent = consent_binding(engines.endpoint("https://a.example.test/v1"), body)
    equal_json = json.dumps(json.loads(body), ensure_ascii=False).encode()
    assert json.loads(equal_json) == json.loads(body) and equal_json != body
    for url, data in (
        ("https://b.example.test/v1", body),
        ("https://a.example.test/v1", equal_json),
        ("https://a.example.test/v1", body + b"\n"),
    ):
        with pytest.raises(PreviewExpiredError):
            await engines.send_approved(url, {}, data, consent)
    assert not seen
    await engines.send_approved("https://a.example.test/v1", {}, body, consent)
    assert [request.content for request in seen] == [body]


@pytest.mark.anyio
async def test_isolated_claude_relays_the_previewed_bytes(monkeypatch):
    from app.services.protected_runtime import preview_protected_document

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", "http://127.0.0.1:3333/v1")
    seen: list[httpx.Request] = []
    prompts = []
    _serve(monkeypatch, _model_answer(seen))

    async def isolated(*, prompt, infer):
        prompts.append(prompt)
        return await infer()

    monkeypatch.setattr(engines, "run_isolated", isolated)
    args = {
        "engine": "claude-local",
        "instruction": "검토",
        "evidence": {"e1": "합성 담당자 홍길동 · 010-2345-6789"},
        "targets": {"t1": "선택한 셀"},
        "terms": {"홍길동": "PER"},
        "proposal_schema": {"type": "object"},
    }
    shown = await preview_protected_document(scope="room/isolated", **args)
    await run_protected_document(scope="room/isolated", preview_id=shown["preview_id"], **args)
    assert [request.content for request in seen] == [shown["body"].encode()]
    assert prompts == [shown["payload"]["messages"][1]["content"]]


@pytest.mark.anyio
@pytest.mark.parametrize("engine", ["managed", "company", "claude-managed"])
async def test_rules_only_profile_sends_no_free_text_to_external_engines(
    engine, monkeypatch, tmp_path
):
    from app.services.protected_runtime import preview_protected_document

    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
    monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "unit-test-key")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_MODEL", "private-vllm")
    monkeypatch.setattr(settings, "DOCUMENT_COMPANY_BASE_URL", "https://corp.example.test/v1")
    seen: list[httpx.Request] = []
    _serve(monkeypatch, _model_answer(seen))

    async def isolated(*, prompt, infer):
        return await infer()

    monkeypatch.setattr(engines, "run_isolated", isolated)
    base = {
        "engine": engine,
        "proposal_schema": {},
        "targets": {"t": "4"},
        "terms": {"가람기업": "ORG"},
    }
    for fields in (
        {"instruction": "1", "evidence": {"e": "김가람 010-2345-6789"}},
        {"instruction": "1", "evidence": {"e": "Kim Garam 010-2345-6789"}},
        {"instruction": "정리", "evidence": {"e": "010-2345-6789"}},
        {"instruction": "1", "evidence": {"e": "가람기업"}, "targets": {"t": "B4"}},
    ):
        args = base | fields
        with pytest.raises(ProtectionError, match="NER 프로필"):
            await preview_protected_document(scope="room/rules", **args)
        with pytest.raises(ProtectionError, match="NER 프로필"):
            await run_protected_document(allow_external=True, **args)
    assert not seen
    # Only this run's tokens, digits and punctuation remain, so the request may leave.
    plain = base | {"instruction": "1", "evidence": {"e": "가람기업 010-2345-6789 · 15,000"}}
    shown = await preview_protected_document(scope="room/rules", **plain)
    assert "가람기업" not in shown["body"] and "2345" not in shown["body"]
    result = await run_protected_document(
        scope="room/rules", preview_id=shown["preview_id"], allow_external=True, **plain
    )
    assert result["changes"] == [] and len(seen) == 1


@pytest.mark.anyio
async def test_rules_only_check_skips_only_exact_app_authored_text(monkeypatch, tmp_path):
    from app.services.protected_runtime import (
        DEFAULT_TARGET_TEXT,
        DOCUMENT_INSTRUCTION,
        preview_protected_document,
    )

    monkeypatch.setattr(settings, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST", None)
    monkeypatch.setattr(settings, "DOCUMENT_NER_MANIFEST_SHA256", "")
    monkeypatch.delenv("POOKA_BUNDLED_NER_MANIFEST", raising=False)
    monkeypatch.setattr(settings, "DOCUMENT_EXTERNAL_MODEL", "gpt-6.2-astra")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "unit-test-key")
    seen: list[httpx.Request] = []
    _serve(monkeypatch, _model_answer(seen))
    app_text = {
        "engine": "managed",
        "proposal_schema": {},
        "instruction": DOCUMENT_INSTRUCTION,
        "targets": {"t": DEFAULT_TARGET_TEXT},
        "evidence": {"e": "15,000"},
    }
    shown = await preview_protected_document(scope="room/app-text", **app_text)
    await run_protected_document(
        scope="room/app-text", preview_id=shown["preview_id"], allow_external=True, **app_text
    )
    assert len(seen) == 1 and DOCUMENT_INSTRUCTION in shown["body"]
    for fields in (
        {"instruction": DOCUMENT_INSTRUCTION + " 김가람"},
        {"targets": {"t": DEFAULT_TARGET_TEXT + " 김가람"}},
        {"targets": {"t": "견적액"}},
        {"evidence": {"e": "김가람 15,000"}},
    ):
        with pytest.raises(ProtectionError, match="NER 프로필"):
            await preview_protected_document(scope="room/app-text", **(app_text | fields))
        with pytest.raises(ProtectionError, match="NER 프로필"):
            await run_protected_document(allow_external=True, **(app_text | fields))
    assert len(seen) == 1


def test_token_length_follows_the_value_and_kind_codes_are_bijective(monkeypatch):
    import typing

    from app.schemas.documents import ColumnKind
    from app.schemas.runtime import AliasChoice
    from app.services.protected_runtime import ner_bundle, privacy

    # Kinds minted by headers, column rules, room aliases, the pinned NER profile and the rules.
    produced = {
        *privacy.HEADERS.values(),
        *typing.get_args(ColumnKind),
        *typing.get_args(AliasChoice.model_fields["kind"].annotation),
        *ner_bundle._TYPES.values(),
        *("EMAIL", "RRN", "BIZNO", "CARD", "TEL", "ACCOUNT", "PASSPORT", "IP", "PER"),
    }
    codes = {kind: privacy.kind_code(kind) for kind in produced}
    assert all(len(code) == 1 for code in codes.values())
    assert len(set(privacy.KIND_CODES.values())) == len(privacy.KIND_CODES)
    assert privacy.kind_code("LOC") == "XLOC" and privacy.kind_code("P") == "XP"
    monkeypatch.setattr(privacy.secrets, "token_hex", lambda size: "a7f3c2e1b0d9")
    long_name = "주식회사 가상물류센터 서울 중앙지점 물류운영팀"
    with DocumentVault(
        {"김가람": "PER", "이도윤": "PER", long_name: "ORG", "가상구": "LOC"}
    ) as vault:
        assert vault.mask("김가람") == "[P1#a7]"
        assert vault.mask("010-0000-0001") == "[T1#a7f3c2e1]"
        assert len("[T1#a7f3c2e1]") == len("010-0000-0001")
        assert vault.mask(long_name) == "[O1#a7f3c2e1b0d9]"
        assert vault.mask("이도윤") == "[P2#a7]" and vault.mask("김가람") == "[P1#a7]"
        assert vault.mask("가상구") == "[XLOC1#a7]"
        assert privacy.token_parts("[XLOC1#a7]") == ("LOC", 1, "a7")
        assert privacy.token_parts("[T1#a7f3c2e1]") == ("TEL", 1, "a7f3c2e1")
        assert privacy.token_parts("[X1#a7]") is None and privacy.token_parts("[PP1#a7]") is None
        restored = vault.restore("[P1#a7] [P2#a7] [XLOC1#a7]")
        assert restored == "김가람 이도윤 가상구"


def test_a_token_of_another_run_is_rejected_even_with_the_same_kind_and_index(monkeypatch):
    from app.services.protected_runtime import privacy

    scopes = iter(["aa0000000000", "bb0000000000"])
    monkeypatch.setattr(privacy.secrets, "token_hex", lambda size: next(scopes))
    with DocumentVault() as first, DocumentVault() as second:
        mine, foreign = first.mask("15000", header="단가"), second.mask("15000", header="단가")
        assert (mine, foreign) == ("[M1#aa]", "[M1#bb]")
        with pytest.raises(ProtectionError, match="등록되지 않은"):
            first.restore(f"{foreign}원")
        with pytest.raises(ProtectionError, match="등록되지 않은"):
            first.restore_typed({"kind": "token", "token": foreign, "as_type": "number"})
        assert first.restore_typed({"kind": "token", "token": mine, "as_type": "number"}) == 15000


def test_stream_holds_short_and_long_token_prefixes_at_every_pair_of_splits():
    value = "김가람 대리에게 010-1900-2200 전달 [참고] 끝"
    with DocumentVault({"김가람": "PER"}) as vault:
        masked = vault.mask(value)
        assert len(TOKEN.findall(masked)) == 2 and "[참고]" in masked
        for i in range(len(masked) + 1):
            for j in range(i, len(masked) + 1):
                stream = RestoredStream(vault)
                parts = [stream.feed(masked[:i]), stream.feed(masked[i:j]), stream.feed(masked[j:])]
                assert "".join(parts) + stream.finish() == value
        cut = RestoredStream(vault)
        cut.feed(masked[: masked.index("[T1#") + 6])
        with pytest.raises(ProtectionError):
            cut.finish()


def test_stream_matches_one_restore_for_random_text_and_splits():
    """Chunked restore equals a single restore of the whole answer: no drops, duplicates or stalls,
    and an answer the single restore rejects never completes (fixed seed)."""
    import random

    rng = random.Random(20261126)
    terms = {
        "김가람": "PER",
        "이도윤": "PER",
        "주식회사 가상물류센터 서울 중앙지점 물류운영팀": "ORG",
    }
    fillers = ["[", "]", "[참고]", " ", "은", "[A", "[AB12", "#", "abc", "[Z9#", "\n", "[["]
    fillers += ["A1#ff", "P1#82]", "#82]", "[P1", "[P1#", "Z", "［", "］"]
    with DocumentVault(terms) as vault:
        tokens = [vault.mask(term) for term in terms]
        tokens += [vault.mask("010-1900-2200"), vault.mask("a@b.co")]
        tokens += [vault.mask(f"이름{i:02d}", header="성명") for i in range(2, 12)]
        rejected = 0
        for _ in range(3000):
            pieces = [
                rng.choice(tokens) if rng.random() < 0.5 else rng.choice(fillers)
                for _ in range(rng.randint(1, 6))
            ]
            text = "".join(pieces)
            try:
                whole = vault.restore(text)
            except ProtectionError:
                whole = None
                rejected += 1
            cuts = sorted(rng.sample(range(len(text) + 1), min(len(text) + 1, rng.randint(1, 5))))
            stream = RestoredStream(vault)
            try:
                chunks = [stream.feed(text[a:b]) for a, b in zip([0, *cuts], [*cuts, len(text)])]
                streamed = "".join(chunks) + stream.finish()
            except ProtectionError:
                streamed = None
            assert streamed == whole, (text, cuts)
        assert 0 < rejected < 3000


def test_stream_rejects_a_token_altered_across_a_chunk_boundary_in_finish():
    with DocumentVault({"김가람": "PER"}) as vault:
        token = vault.mask("김가람")
        for altered in (token.replace("#", " #"), token[1:], token[:2] + "​" + token[2:]):
            cut = altered.index("#")
            stream = RestoredStream(vault)
            shown = ""
            # A held-back prefix may fail on the next chunk instead of in finish(); either way
            # the altered token is never shown restored.
            with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
                shown += stream.feed("답: " + altered[:cut])
                shown += stream.feed(altered[cut:] + "입니다.")
                stream.finish()
            assert "김가람" not in shown


@pytest.mark.anyio
async def test_cli_turn_with_an_altered_token_ends_in_error_and_saves_nothing(
    tmp_path, monkeypatch
):
    import re
    from uuid import uuid4

    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "altered.sqlite3"))
    )
    sessions = async_sessionmaker(dbengine, expire_on_commit=False)

    async def reply(binary, cwd, text, effort, **_kwargs):
        altered = re.search(r"\[P1#[0-9a-f]+\]", text)[0].replace("#", " #")
        cut = altered.index("#")
        yield "담당자는 " + altered[:cut]
        yield altered[cut:] + "입니다."

    monkeypatch.setattr(cli, "_claude", reply)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    request = cli.CliRequest(
        engine="claude", text="담당자 김가람 확인", allow_external=True, protected=False
    )
    room = uuid4()
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Conversation(id=room, title="합성 방"))
        events = [
            json.loads(line)
            async for line in cli.stream_cli(room, request, "fake", {"김가람": "PER"}, {}, [])
        ]
        assert [event["type"] for event in events] == ["start", "text", "text", "error"]
        assert "토큰" in events[-1]["text"]
        async with sessions() as db:
            assert await cli.recent_cli_turns(db, room) == []
    finally:
        await dbengine.dispose()


@pytest.mark.anyio
async def test_cli_turns_of_one_room_share_one_empty_workdir_removed_with_the_room(
    tmp_path, monkeypatch
):
    from pathlib import Path
    from uuid import uuid4

    from app.services.documents.cleanup import _reclaim

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "workdir.sqlite3"))
    )
    sessions = async_sessionmaker(dbengine, expire_on_commit=False)
    seen: list[str] = []

    async def reply(binary, cwd, text, effort, **_kwargs):
        seen.append(cwd)
        assert list(Path(cwd).iterdir()) == []
        Path(cwd, "left-by-cli.txt").write_text("x")
        yield "답변"

    monkeypatch.setattr(cli, "_claude", reply)
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    request = cli.CliRequest(engine="claude", text="질문", allow_external=True, protected=False)
    rooms = [uuid4(), uuid4()]
    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add_all([Conversation(id=room, title="합성 방") for room in rooms])
        for room in [rooms[0], rooms[0], rooms[1]]:
            events = [
                json.loads(line) async for line in cli.stream_cli(room, request, "fake", {}, {}, [])
            ]
            assert events[-1]["type"] == "done"
        # A CLI keys its local project by working directory: one directory per room.
        assert seen[0] == seen[1] != seen[2]
        assert all(Path(cwd).is_dir() and not any(Path(cwd).iterdir()) for cwd in seen)
        # Outside any repository: the temporary directory, never the app or source folder.
        assert Path(seen[0]).parent == tmp_path.resolve() / "pooka-cli-rooms"
        # Claude Code leaves an empty project per working directory; a non-empty one stays.
        projects = [cli._cli_project_dirs(Path(cwd))[0] for cwd in (seen[0], seen[2])]
        for project in projects:
            (project / "memory").mkdir(parents=True)
        (projects[1] / "memory" / "kept.md").write_text("x")

        session = SimpleNamespace(
            info={"deleted_document_rooms": {None: [(rooms[0], [])]}},
            get_nested_transaction=lambda: None,
            get_transaction=lambda: None,
        )
        monkeypatch.setattr(
            "app.services.documents.cleanup.get_office_service",
            lambda: SimpleNamespace(delete_workspace=lambda room: None),
        )
        _reclaim(session)
        assert not Path(seen[0]).exists() and Path(seen[2]).is_dir()
        assert not projects[0].exists()
        cli.forget_room_workdir(rooms[1])
        assert not Path(seen[2]).exists() and (projects[1] / "memory" / "kept.md").exists()
    finally:
        await dbengine.dispose()


def test_room_workdir_is_emptied_only_when_no_run_of_the_room_is_active():
    from pathlib import Path
    from uuid import uuid4

    room = uuid4()
    with cli.room_workdir(room) as first:
        Path(first, "left-by-first.txt").write_text("x")
        with cli.room_workdir(room) as second:
            # Another agent joins the same room without wiping the running one.
            assert second == first and Path(first, "left-by-first.txt").exists()
        assert Path(first, "left-by-first.txt").exists()
    assert not any(Path(first).iterdir())


def test_room_workdir_respects_a_run_held_by_another_local_process(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    from uuid import uuid4

    room = uuid4()
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl, os, sys, time\n"
            "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)\n"
            "fcntl.flock(fd, fcntl.LOCK_SH)\n"
            "print('held', flush=True)\n"
            "time.sleep(30)",
            str(cli._lock_path(room)),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        path = cli._room_workdir_path(room)
        path.mkdir(parents=True, exist_ok=True)
        Path(path, "other-process.txt").write_text("x")
        with cli.room_workdir(room) as cwd:
            assert Path(cwd, "other-process.txt").exists()
        assert Path(cwd, "other-process.txt").exists()
    finally:
        holder.kill()
        holder.wait()
    with cli.room_workdir(room) as cwd:
        assert not any(Path(cwd).iterdir())


@pytest.mark.anyio
async def test_claude_and_codex_run_in_one_room_at_once_in_one_workdir(tmp_path, monkeypatch):
    import asyncio
    from pathlib import Path
    from uuid import uuid4

    dbengine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "agents.sqlite3"))
    )
    sessions = async_sessionmaker(dbengine, expire_on_commit=False)
    both_running = asyncio.Barrier(2)
    seen: dict[str, str] = {}

    def runner(name):
        async def reply(binary, cwd, text, effort, **_kwargs):
            seen[name] = cwd
            Path(cwd, name + ".txt").write_text("x")
            await both_running.wait()
            # The other agent's file survives while both runs are active.
            assert {p.name for p in Path(cwd).iterdir()} == {"claude.txt", "codex.txt"}
            yield name + " 답변"

        return reply

    monkeypatch.setattr(cli, "_claude", runner("claude"))
    monkeypatch.setattr(cli, "_codex", runner("codex"))
    monkeypatch.setattr(cli, "get_db_context", sessions.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    room = uuid4()

    async def turn(engine):
        request = cli.CliRequest(engine=engine, text="질문", allow_external=True, protected=False)
        return [
            json.loads(line) async for line in cli.stream_cli(room, request, "fake", {}, {}, [])
        ]

    try:
        async with dbengine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Conversation(id=room, title="합성 방"))
        results = await asyncio.wait_for(asyncio.gather(turn("claude"), turn("codex")), 10)
        assert [events[-1]["type"] for events in results] == ["done", "done"]
        assert seen["claude"] == seen["codex"]
        assert not any(Path(seen["claude"]).iterdir())
        async with sessions() as db:
            history = await cli.cli_history(db, room)
        assert sorted(m["content"] for m in history["messages"] if m["role"] == "assistant") == [
            "claude 답변",
            "codex 답변",
        ]
    finally:
        await dbengine.dispose()


def test_free_text_counts_letter_like_symbols_after_nfkc():
    with DocumentVault() as vault:
        # Circled, parenthesized, squared, fullwidth and mathematical letters, Hangul in circles,
        # a letter number, Braille, private-use and unassigned code points.
        letter_like = ["ⓚⓘⓜ", "⒦⒤⒨", "🄺🄸🄼", "ｋｉｍ", "𝐊𝐢𝐦", "㉮㉯", "Ⅻ", "⠅⠊⠍"]
        for text in [*letter_like, "\ue000", "\U000e0fff"]:
            assert vault.free_text(text), text
        assert not vault.free_text("15,000 · 010-2345-6789 (1/2) ① 3 % ※")
        token = vault.mask("김가람", header="성명")
        assert not vault.free_text(f"{token} 15,000") and vault.free_text("[P9#ab] 15,000")


def test_whole_restore_rejects_token_heads_tails_and_fullwidth_shapes():
    with DocumentVault({"김가람": "PER"}) as vault:
        token = vault.mask("김가람")
        index_tail, salt_tail = token[2:], "#" + token.split("#")[1]
        for shape in (
            token[1:],
            index_tail,
            token[:-1],
            token[:4],
            "［" + token[1:-1] + "］",
            token.replace("[", "［"),
            token[:3] + "​" + token[3:],
            token.lower(),
        ):
            with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
                vault.restore(f"담당 {shape}")
        # Shapes that ordinary text also takes stay literal (spec: "복원 거절 범위").
        for literal in (token[:3], token[:2], token.replace("#", ""), salt_tail, "[Issue #12]"):
            assert vault.restore(f"담당 {literal}") == f"담당 {literal}"


def test_prompts_describe_tokens_without_a_shape_that_restore_rejects(monkeypatch):
    from app.services.monitoring import summary
    from app.services.protected_runtime import proxy

    texts = [engines._SYSTEM]
    for module in (proxy, summary):
        source = __import__("inspect").getsource(module)
        texts += [line for line in source.splitlines() if "placeholder token" in line]
    assert len(texts) == 3
    with DocumentVault() as vault:
        for text in texts:
            assert vault.restore(text) == text


@pytest.mark.anyio
@pytest.mark.parametrize("preview", [True, False])
async def test_unencodable_request_closes_the_vault_without_sending(preview, monkeypatch):
    from app.services.protected_runtime import preview_protected_document, privacy

    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_BASE_URL", "http://127.0.0.1:9/v1")
    made: list[DocumentVault] = []
    real = privacy.DocumentVault.__init__

    def track(self, *args, **kwargs):
        real(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(privacy.DocumentVault, "__init__", track)
    seen: list[httpx.Request] = []
    _serve(monkeypatch, _model_answer(seen))
    args = {
        "engine": "local",
        "targets": {"t": "셀"},
        "evidence": {"e": "a\ud800b 김가람"},
        "instruction": "정리",
        "proposal_schema": {},
        "terms": {"김가람": "PER"},
    }
    error, message = (
        (ExternalServiceError, "요청 본문")
        if ner.active_profile()[0] is None
        else (ProtectionError, "필수 NER 검사")
    )
    with pytest.raises(error, match=message):
        if preview:
            await preview_protected_document(scope="room/surrogate", **args)
        else:
            await run_protected_document(**args)
    assert len(made) == 1 and made[0]._closed and not made[0]._values and not seen


def _scoped_vault(monkeypatch, scope: str, terms: dict[str, str]) -> DocumentVault:
    from types import SimpleNamespace

    from app.services.protected_runtime import privacy

    monkeypatch.setattr(privacy, "secrets", SimpleNamespace(token_hex=lambda size: scope))
    return DocumentVault(terms)


@pytest.mark.parametrize(
    "shape",
    [
        "{inner}",
        "({inner})",
        "{{{inner}}}",
        "<{inner}>",
        "**{inner}**",
        "`{inner}`",
        "[**{inner}**]",
        "[*{inner}*]",
        "\\[{inner}\\]",
        "[ {inner} ]",
    ],
)
def test_restore_accepts_markdown_forms_of_an_issued_token(shape, monkeypatch):
    with _scoped_vault(monkeypatch, "d5a7f3c2e1b0", {"김가람": "PER"}) as vault:
        token = vault.mask("김가람")
        text = shape.format(inner=token[1:-1])
        answer = f"담당자는 {text} 입니다."
        restored = vault.restore(answer)
        assert "김가람" in restored and token[1:-1] not in restored
        for cut in range(len("담당자는 "), len(answer)):
            stream = RestoredStream(vault)
            assert (
                stream.feed(answer[:cut]) + stream.feed(answer[cut:]) + stream.finish() == restored
            )


@pytest.mark.parametrize(
    "shape",
    [
        "{code} # {salt}",
        "{code}​#{salt}",
        "ＰＬＡＣＥ",
        "［{inner}］",
    ],
)
def test_restore_rejects_a_registered_token_left_without_its_brackets(shape, monkeypatch):
    with _scoped_vault(monkeypatch, "d5a7f3c2e1b0", {"김가람": "PER"}) as vault:
        token = vault.mask("김가람")
        inner = token[1:-1]
        code, salt = inner.split("#")
        fullwidth = "".join(chr(ord(c) + 0xFEE0) for c in inner)
        text = shape.replace("ＰＬＡＣＥ", fullwidth).format(inner=inner, code=code, salt=salt)
        answer = f"담당자는 {text} 입니다."
        with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
            vault.restore(answer)
        stream = RestoredStream(vault)
        middle = len("담당자는 ") + len(text) // 2
        with pytest.raises(ProtectionError, match="수정되거나 불완전한"):
            stream.feed(answer[:middle])
            stream.feed(answer[middle:])
            stream.finish()


def test_bracketless_check_keeps_ordinary_text(monkeypatch):
    # Salt `ab` is chosen so that a lowercase URL fragment shares it with the registered token.
    with _scoped_vault(monkeypatch, "ab12cd34ef56", {"김가람": "PER"}) as vault:
        token = vault.mask("김가람")
        phone = vault.mask("010-1234-5678")
        assert (token, phone) == ("[P1#ab]", "[T1#ab12cd34]")
        answer = (
            f"## 요약\n- 담당: {token}님 ({phone})\n- 금액: ₩15,000 (▲1,200), 이슈 #12, [이슈 #12]\n"
            "```css\n.btn[data-x] { color: #ffaa00; }\n```\n"
            "[링크](https://x.test/p1#ab) C# 1#2 A1#12 B4 #ab P2#ab T9#ab12 ㈜가상 １２３\n"
        )
        restored = vault.restore(answer)
        assert "김가람님 (010-1234-5678)" in restored and "/p1#ab" in restored
        assert "P2#ab T9#ab12" in restored
        stream = RestoredStream(vault)
        chunks = [stream.feed(answer[i : i + 3]) for i in range(0, len(answer), 3)]
        assert "".join(chunks) + stream.finish() == restored


def test_documents_use_the_same_vault_free_token_check():
    from app.services.documents import facade
    from app.services.protected_runtime import privacy

    assert facade.token_shaped is privacy.token_shaped
    for value in ("[P1#d5]", "[p1#d5]", "［P1#d5］", "[ P1 # d5 ]", "[PII:PER_x]", "[P1#", "1#d5]"):
        assert privacy.token_shaped(f"값 {value}"), value
    # Without a vault a bare inner part is indistinguishable from an ordinary code.
    for value in ("15000", "#12", "[이슈 #12]", "C# 1#2", "A1#12", "P1#d5", "[P1", "[P1d5]"):
        assert not privacy.token_shaped(f"값 {value}"), value


@pytest.mark.anyio
async def test_cli_doctor_reports_the_signed_in_account(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "resolve_cli", lambda command: "/tmp/" + command)
    monkeypatch.setattr(doctor, "discover_cli_models", AsyncMock(return_value=[]))
    flags = (
        "--effort --model --tools --strict-mcp-config --no-session-persistence --setting-sources"
        " --append-system-prompt"
    )
    status = json.dumps(
        {
            "loggedIn": True,
            "authMethod": "claude.ai",
            "apiProvider": "firstParty",
            "email": "fixture@example.com",
            "subscriptionType": "max",
        }
    )
    monkeypatch.setattr(
        doctor, "_probe", AsyncMock(side_effect=[(0, "2.1.280"), (0, flags), (0, status)])
    )
    claude = await doctor._cli("claude", probe_catalog=False)
    assert claude.account == doctor.RuntimeAccount(
        email="fixture@example.com", plan="max", method="claude.ai"
    )

    def token(claims: dict) -> str:
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return f"header.{body}.signature"

    home = tmp_path / ".codex"
    home.mkdir()
    (home / "auth.json").write_text(
        json.dumps(
            {
                "auth_mode": "chatgpt",
                "tokens": {
                    "id_token": token(
                        {
                            "email": "fixture@example.com",
                            "https://api.openai.com/auth": {"chatgpt_plan_type": "pro"},
                        }
                    ),
                    "access_token": "secret-access",
                    "refresh_token": "secret-refresh",
                },
            }
        )
    )
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setattr(
        doctor,
        "_probe",
        AsyncMock(side_effect=[(0, "0.172.0"), (0, "stdio://"), (0, "Logged in using ChatGPT")]),
    )
    codex = await doctor._cli("codex", probe_catalog=False)
    assert codex.account == doctor.RuntimeAccount(
        email="fixture@example.com", plan="pro", method="chatgpt"
    )
    assert "secret" not in codex.model_dump_json()

    (home / "auth.json").write_text("{not json")
    assert doctor.codex_account(home) is None
    assert doctor.codex_account(tmp_path / "missing") is None
    (home / "auth.json").write_text(json.dumps({"auth_mode": "apikey", "OPENAI_API_KEY": "sk-x"}))
    assert doctor.codex_account(home) == doctor.RuntimeAccount(method="apikey")


def test_codex_home_matches_how_the_cli_resolves_it(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", "relative/codex")
    assert doctor.codex_home() is None
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert doctor.codex_home() == tmp_path
    monkeypatch.delenv("CODEX_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(doctor.os, "name", "posix")
    assert doctor.codex_home() == tmp_path / ".codex"


_CLAUDE_REPLY = [
    {
        "type": "stream_event",
        "event": {"type": "message_start", "message": {"model": "claude-opus-5-5"}},
    },
    {
        "type": "stream_event",
        "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "early"}},
    },
    {"type": "result", "subtype": "success", "result": "early"},
]


def _init(**fields):
    return {"type": "system", "subtype": "init", "model": "claude-opus-5-5", **fields}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "frames",
    [
        # Each case is a complete, otherwise valid run, so only the tool check can stop it.
        [_init(tools=["Bash"]), *_CLAUDE_REPLY],
        [_init(), *_CLAUDE_REPLY],
        [_init(tools=[{"name": "x"}]), *_CLAUDE_REPLY],
        _CLAUDE_REPLY,
        [{"type": "assistant", "message": {"model": "claude-opus-5-5"}}, _CLAUDE_REPLY[-1]],
    ],
    ids=["extra-tool", "no-tools", "tool-object", "text-before-init", "result-before-init"],
)
async def test_claude_stops_on_tools_it_did_not_offer_or_text_before_init(tmp_path, frames):
    import sys

    binary = tmp_path / "claude"
    binary.write_text(
        "#!"
        + sys.executable
        + "\nimport sys\nsys.stdin.read()\nprint("
        + repr("\n".join(json.dumps(frame) for frame in frames))
        + ")"
    )
    binary.chmod(0o700)
    with pytest.raises(runtime_cli.LocalCliError):
        async for part in runtime_cli.stream_local_cli(
            "claude",
            str(binary),
            str(tmp_path),
            approved_text="x",
            model="claude-opus-5-5",
            effort="high",
        ):
            assert part != "early"
