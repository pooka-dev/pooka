# ruff: noqa: RUF001 - fullwidth characters exercise Unicode normalization
import base64
import hashlib
import json
import os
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
from app.services.protected_runtime.privacy import RestoredStream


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
        assert masked.count("[PII:") == 2
        assert vault.restore(masked) == raw
        assert vault.restore(vault.mask("검토자: 가람", header=" 담당자 ")) == "검토자: 가람"


def test_alias_review_only_and_vault_scope_collision_ttl_cleanup():
    a, b = "한빛테크", "㈜한빛 테크"
    assert alias_candidates(a, [b], "ORG") == [(b, 100)]
    with DocumentVault({a: "ORG", b: "ORG"}) as separate:
        assert separate.mask(a) != separate.mask(b)
    with DocumentVault({a: "ORG"}, {a: b}) as vault:
        token = vault.mask(a)
        assert token == vault.mask(b)
        assert vault.restore(token) == b
        for literal in (token, "[PII:PER_01]", "［ＰＩＩ：既存］"):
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
            vault.restore(masked.replace("TEL_", "tel_"))


@pytest.mark.anyio
async def test_real_serialized_http_request_contains_only_masked_fields(monkeypatch):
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
    result = await run_protected_document(**args)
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


def test_pinned_cpu_ner_real_inference_and_reload(tmp_path, monkeypatch):
    pytest.importorskip("onnxruntime")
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
    monkeypatch.setattr(
        settings, "DOCUMENT_NER_MANIFEST_SHA256", hashlib.sha256(profile.read_bytes()).hexdigest()
    )
    for _ in range(2):
        assert ner.ner_spans("계약 청명 검토") == [(3, 5, "ORG")]
        ner._expire(ner._GENERATION)
        assert ner._STATE is None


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
            assert await room_dictionary(db, room.id) == ({"가람": "ORG"}, {"가람": "가람기업"})
            assert await room_dictionary(db, other.id) == ({}, {})
            assert (await read_priorities(db, a.id))["document"] == ["claude", "local"]
            assert (await read_priorities(db, b.id))["document"][0] == "local"
            assert (await read_priorities(db, b.id))["chat"] == ["claude", "codex"]
            assert (await read_priorities(db, a.id))["chat"] == ["codex", "claude"]
            assert await cli.recent_cli_turns(db, room.id) == [
                (str(i), str(i)) for i in range(1, 4)
            ]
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

    async def reply(binary, cwd, text, effort):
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
        doctor, "_probe", AsyncMock(side_effect=[(0, "stdio://"), (1, "Not logged in")])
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
    )
    for method, ready in [("api_key", False), ("claude.ai", True)]:
        status = json.dumps({"loggedIn": True, "authMethod": method, "apiProvider": "firstParty"})
        monkeypatch.setattr(
            doctor, "_probe", AsyncMock(side_effect=[(0, "2.1.280"), (0, flags), (0, status)])
        )
        assert (await doctor._cli("claude")).available is ready
    monkeypatch.setattr(
        doctor,
        "_probe",
        AsyncMock(side_effect=[(0, "stdio://"), (0, "Logged in using an API key")]),
    )
    assert not (await doctor._cli("codex")).available


def test_cli_request_offers_only_supported_models_and_efforts_and_masks_opt_in_context():
    data = {"engine": "claude", "text": "010-1234-9876", "allow_external": True, "protected": False}
    req = cli.CliRequest.model_validate(data)
    assert req.effort == "medium" and not req.include_recent
    for invalid in [
        {"engine": "gemini"},
        {"effort": "max"},
        {"temperature": 1},
        {"model": "gpt-4o"},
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
        with pytest.raises(ProtectionError):
            vault.restore(token.split(":")[1][:-1])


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
async def test_company_requires_configured_https_and_consent_and_cannot_redirect(monkeypatch):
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
        "instruction": "근거",
        "evidence": {"e": "010-2345-6789"},
        "targets": {"t": "셀"},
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
        captured.append(body)
        return body["messages"][-1]["content"], {"prompt_tokens": 15, "completion_tokens": 4}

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

    async def infer(url, headers, data):
        observed.append(data)
        return '{"changes":[]}'

    monkeypatch.setattr(engines, "complete_request", infer)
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
    assert observed == [second["payload"]]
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
