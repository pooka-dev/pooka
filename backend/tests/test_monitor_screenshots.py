"""Tests for 7-day local visited-page screenshot retention (ADR 0006 Decision 3)."""

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_current_user, get_db_session
from app.core.config import settings
from app.db.models import ChatFile, Conversation, MonitorRule, MonitorRun, User
from app.db.session import create_sqlite_engine
from app.main import app
from app.schemas.monitor import MonitorInput
from app.services.conversation import ConversationService
from app.services.file_storage import get_file_storage
from app.services.monitoring import screenshot as screenshot_mod
from app.services.monitoring import service
from app.services.monitoring.browser import Capture
from app.services.monitoring.screenshot import SCREENSHOT_TTL, redact_visit_screenshot
from app.services.protected_runtime.privacy import ProtectionError
from app.services.storage_budget import set_limit, usage


def _sample_png(
    width: int = 200, height: int = 100, color: tuple[int, int, int] = (240, 240, 240)
) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color)
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
async def screenshot_env(
    tmp_path: Path, sqlite_db_path: Path, run_alembic, monkeypatch: pytest.MonkeyPatch
):
    media = tmp_path / "media"
    media.mkdir(exist_ok=True)
    monkeypatch.setattr(settings, "MEDIA_DIR", media)
    run_alembic("upgrade", "head")
    engine = create_sqlite_engine(URL.create("sqlite+aiosqlite", database=str(sqlite_db_path)))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory.begin() as db:
        owner = User(email="owner@example.test", full_name="Owner")
        other = User(email="other@example.test", full_name="Other")
        db.add_all([owner, other])
        await db.flush()
        room = Conversation(user_id=owner.id, title="Portal")
        db.add(room)
        await db.flush()
        rule = await service.create(
            db,
            room.id,
            MonitorInput(name="거래처 공지", url="https://vendor.example/notices"),
        )

    async def override_db():
        async with factory.begin() as session:
            yield session

    current = {"user": owner}
    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield factory, client, room, rule, owner, other, current
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_redact_visit_screenshot_masks_cross_node_pii_and_opaque_media(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screenshot_mod, "active_profile", lambda: (object(), "verified"))
    raw = _sample_png(200, 100)
    # Cross-node phone number split across adjacent inline spans with gap="" + an embedded image.
    meta = {
        "width": 200,
        "height": 100,
        "clipped": False,
        "visibleText": "납품일 010-1234-5678 확인",
        "segments": [
            {"text": "납품일", "gap": "", "rects": [[10, 10, 40, 16]]},
            {"text": "010-", "gap": " ", "rects": [[55, 10, 30, 16]]},
            {"text": "1234-5678", "gap": "", "rects": [[85, 10, 60, 16]]},
            {"text": "확인", "gap": " ", "rects": [[150, 10, 30, 16]]},
        ],
        "opaqueRects": [[10, 50, 80, 40]],
    }
    redacted = redact_visit_screenshot(raw, "납품일 010-1234-5678 확인", meta, terms={}, aliases={})
    with Image.open(io.BytesIO(redacted)) as out:
        assert out.format == "PNG"
        # Public text region stays light gray.
        assert out.getpixel((20, 18)) == (240, 240, 240)
        assert out.getpixel((160, 18)) == (240, 240, 240)
        # Both segments of the cross-node phone number are masked dark.
        assert out.getpixel((65, 18)) == (17, 17, 17)
        assert out.getpixel((110, 18)) == (17, 17, 17)
        # Opaque embedded media box is masked dark.
        assert out.getpixel((40, 70)) == (17, 17, 17)


def test_redact_visit_screenshot_fails_closed_on_missing_ner_scale_mismatch_and_bad_rects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _sample_png(200, 100)
    valid_meta = {
        "width": 200,
        "height": 100,
        "visibleText": "담당자 김철수 공지",
        "segments": [
            {"text": "담당자", "gap": "", "rects": [[10, 10, 40, 16]]},
            {"text": "김철수", "gap": " ", "rects": [[55, 10, 40, 16]]},
            {"text": "공지", "gap": " ", "rects": [[100, 10, 40, 16]]},
        ],
        "opaqueRects": [],
    }
    # H12: Free text without a verified NER profile fails closed instead of claiming redaction.
    monkeypatch.setattr(screenshot_mod, "active_profile", lambda: (None, ""))
    with pytest.raises(ProtectionError):
        redact_visit_screenshot(raw, "담당자 김철수 공지", valid_meta, terms={}, aliases={})

    monkeypatch.setattr(screenshot_mod, "active_profile", lambda: (object(), "verified"))
    # C4: Non-uniform / viewport-clamped scaling fails closed instead of shifting redaction boxes.
    skewed_meta = {**valid_meta, "height": 300}
    with pytest.raises(ProtectionError):
        redact_visit_screenshot(raw, "담당자 김철수 공지", skewed_meta, terms={}, aliases={})

    # M3: Empty rects or non-finite coordinates fail closed.
    empty_rects_meta = {
        **valid_meta,
        "segments": [
            {"text": "담당자", "gap": "", "rects": []},
            {"text": "김철수", "gap": " ", "rects": [[55, 10, 40, 16]]},
            {"text": "공지", "gap": " ", "rects": [[100, 10, 40, 16]]},
        ],
    }
    with pytest.raises(ProtectionError):
        redact_visit_screenshot(raw, "담당자 김철수 공지", empty_rects_meta, terms={}, aliases={})

    nan_rects_meta = {
        **valid_meta,
        "segments": [
            {"text": "담당자", "gap": "", "rects": [[float("nan"), 10, 40, 16]]},
            {"text": "김철수", "gap": " ", "rects": [[55, 10, 40, 16]]},
            {"text": "공지", "gap": " ", "rects": [[100, 10, 40, 16]]},
        ],
    }
    with pytest.raises(ProtectionError):
        redact_visit_screenshot(raw, "담당자 김철수 공지", nan_rects_meta, terms={}, aliases={})


def test_redact_visit_screenshot_handles_zero_width_and_offscreen_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(screenshot_mod, "active_profile", lambda: (object(), "verified"))
    raw = _sample_png(200, 100)
    meta = {
        "width": 200,
        "height": 100,
        "clipped": False,
        "visibleText": "공지\ufeff사항\n\u200b\n본문 BlindText",
        "segments": [
            {"text": "공지\ufeff사항", "gap": "", "rects": [[10, 10, 60, 16]]},
            {"text": "본문", "gap": "\n", "rects": [[10, 30, 30, 16]]},
            {"text": "BlindText", "gap": " ", "rects": [], "offscreen": True},
        ],
        "opaqueRects": [],
    }
    redacted = redact_visit_screenshot(raw, meta["visibleText"], meta, terms={}, aliases={})
    with Image.open(io.BytesIO(redacted)) as out:
        assert out.format == "PNG"


def test_redact_visit_screenshot_fails_closed_on_missing_visible_text() -> None:
    raw = _sample_png(200, 100)
    # Simulates CSS ::before or closed shadow DOM text omitted from TreeWalker segments.
    meta = {
        "width": 200,
        "height": 100,
        "visibleText": "숨겨진 010-9999-8888 공지",
        "segments": [{"text": "공지", "gap": "", "rects": [[10, 10, 40, 16]]}],
        "opaqueRects": [],
    }
    with pytest.raises(ProtectionError):
        redact_visit_screenshot(raw, "숨겨진 010-9999-8888 공지", meta, terms={}, aliases={})


@pytest.mark.anyio
async def test_visit_screenshot_lifecycle_quota_expiry_and_deletion(screenshot_env) -> None:
    factory, client, room, rule, owner, other, current = screenshot_env
    redacted_png = _sample_png(120, 80, (200, 220, 240))
    now = datetime.now(UTC)

    # 1. WAITING_AUTH never stores a screenshot.
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        run_auth = cur.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db, run_auth, Capture("WAITING_AUTH", space=7), now=now, screenshot_png=redacted_png
        )
        saved_auth = await db.get(MonitorRun, run_auth)
        assert saved_auth.screenshot_file_id is None
        assert saved_auth.screenshot_status is None

    # 2. Resume -> BASELINE_SAVED stores screenshot with 7-day TTL and serves with no-store.
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "resume", expected_run=run_auth)
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db, run_auth, Capture("COLLECTED", "납품 공지 1"), now=now, screenshot_png=redacted_png
        )
        run1 = await db.get(MonitorRun, run_auth)
        assert run1.status == "BASELINE_SAVED"
        assert run1.screenshot_status == "SAVED"
        assert run1.screenshot_file_id is not None
        assert run1.screenshot_expires_at == now + SCREENSHOT_TTL
        file1 = await db.get(ChatFile, run1.screenshot_file_id)
        path1 = get_file_storage().get_full_path(file1.storage_path)
        assert path1 and path1.is_file()

    # Owner can fetch PNG via monitor route with no-store; /files/{id} blocks monitor_screenshot (M1).
    resp = await client.get(f"/api/v1/conversations/{room.id}/monitors/runs/{run_auth}/screenshot")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert "no-store" in resp.headers["cache-control"]
    assert resp.content == redacted_png
    assert (await client.get(f"/api/v1/files/{file1.id}")).status_code == 404
    assert (await client.get(f"/api/v1/files/{file1.id}/info")).status_code == 404

    current["user"] = other
    denied = await client.get(
        f"/api/v1/conversations/{room.id}/monitors/runs/{run_auth}/screenshot"
    )
    assert denied.status_code == 404
    current["user"] = owner

    # 3. SKIPPED_NO_CHANGE does NOT store duplicate screenshots (H11 quota protection).
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        run_same = cur.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db,
            run_same,
            Capture("COLLECTED", "납품 공지 1"),
            now=now,
            screenshot_png=redacted_png,
        )
        same_row = await db.get(MonitorRun, run_same)
        assert same_row.status == "SKIPPED_NO_CHANGE"
        assert same_row.screenshot_file_id is None
        assert same_row.screenshot_status is None

    # 4. CHANGED saves a new visit screenshot, and manual DELETE removes it and marks DELETED.
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        run_changed = cur.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db,
            run_changed,
            Capture("COLLECTED", "납품 공지 1-수정"),
            now=now,
            screenshot_png=redacted_png,
        )
        changed_row = await db.get(MonitorRun, run_changed)
        assert changed_row.status == "CHANGED"
        assert changed_row.screenshot_status == "SAVED"
        changed_file = await db.get(ChatFile, changed_row.screenshot_file_id)
        changed_path = get_file_storage().get_full_path(changed_file.storage_path)
        assert changed_path and changed_path.is_file()

    deleted = await client.delete(
        f"/api/v1/conversations/{room.id}/monitors/runs/{run_changed}/screenshot"
    )
    assert deleted.status_code == 204
    assert not changed_path.exists()
    async with factory.begin() as db:
        changed_row = await db.get(MonitorRun, run_changed)
        assert changed_row.screenshot_file_id is None
        assert changed_row.screenshot_status == "DELETED"

    # 5. Dedicated screenshot ceiling (25% of budget) stops image save while CHANGED text snapshot succeeds (H11).
    current_used = usage()["used_bytes"]
    # Allow plenty of total room for the tiny text snapshot, while the 25% screenshot cap stays below 16 KiB.
    set_limit(current_used + 20_000)
    oversized_png = _sample_png(400, 300, (180, 190, 200))
    # Pad PNG bytes past the 25% cap via large uncompressed-like pixel noise? Even simpler: patch _MAX_SCREENSHOT_TOTAL_BYTES.
    from app.services.monitoring import publication as pub_mod

    orig_cap = pub_mod._MAX_SCREENSHOT_TOTAL_BYTES
    pub_mod._MAX_SCREENSHOT_TOTAL_BYTES = 10
    try:
        async with factory.begin() as db:
            cur = await service.get_rule(db, room.id, rule.id)
            await service.act(db, cur, "run")
            run_full = cur.active_id
        async with factory.begin() as db:
            await service.claim_job(db, now)
        async with factory.begin() as db:
            await service.publish(
                db,
                run_full,
                Capture("COLLECTED", "납품 공지 1-한도테스트"),
                now=now,
                screenshot_png=oversized_png,
            )
            full_row = await db.get(MonitorRun, run_full)
            assert full_row.status == "CHANGED"
            assert full_row.source_file_id is not None
            assert full_row.screenshot_status == "STORAGE_FULL"
            assert full_row.screenshot_file_id is None
    finally:
        pub_mod._MAX_SCREENSHOT_TOTAL_BYTES = orig_cap
        set_limit(5 * 1024**3)

    # 6. 7-day expiry purge removes expired file from disk & DB and sets EXPIRED.
    async with factory.begin() as db:
        purged = await service.purge_expired_screenshots(db, now + timedelta(days=7, seconds=1))
        assert purged == 1
    assert not path1.exists()
    async with factory.begin() as db:
        run1_after = await db.get(MonitorRun, run_auth)
        assert run1_after.screenshot_file_id is None
        assert run1_after.screenshot_status == "EXPIRED"
        assert await db.get(ChatFile, file1.id) is None

    # 7. Deleting the rule reclaims any remaining visit screenshots on commit.
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        run_del = cur.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db,
            run_del,
            Capture("COLLECTED", "납품 공지 2"),
            now=now,
            screenshot_png=redacted_png,
        )
        del_row = await db.get(MonitorRun, run_del)
        del_file = await db.get(ChatFile, del_row.screenshot_file_id)
        del_path = get_file_storage().get_full_path(del_file.storage_path)
        assert del_path and del_path.is_file()

    del_resp = await client.delete(f"/api/v1/conversations/{room.id}/monitors/{rule.id}")
    assert del_resp.status_code == 204
    assert not del_path.exists()

    # 8. Deleting a room also reclaims visit screenshots.
    async with factory.begin() as db:
        room2 = Conversation(user_id=owner.id, title="Delete Room")
        db.add(room2)
        await db.flush()
        rule2 = await service.create(
            db, room2.id, MonitorInput(name="공지2", url="https://vendor.example/n2")
        )
        await service.act(db, rule2, "run")
        run_room_del = rule2.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db,
            run_room_del,
            Capture("COLLECTED", "공지2 본문"),
            now=now,
            screenshot_png=redacted_png,
        )
        row2 = await db.get(MonitorRun, run_room_del)
        file2 = await db.get(ChatFile, row2.screenshot_file_id)
        path2 = get_file_storage().get_full_path(file2.storage_path)
        assert path2 and path2.is_file()

    async with factory.begin() as db:
        await ConversationService(db).delete_conversation(room2.id, user_id=owner.id)
    assert not path2.exists()
    async with factory.begin() as db:
        assert await db.scalar(select(MonitorRule).where(MonitorRule.id == rule2.id)) is None


@pytest.mark.anyio
async def test_untrusted_browser_json_pre_redacted_cannot_bypass_redaction(screenshot_env) -> None:
    factory, _, room, rule, _, _, _ = screenshot_env
    raw = _sample_png(120, 80, (240, 240, 240))
    now = datetime.now(UTC)

    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        job = await service.claim_job(db, now)
        assert job is not None
        run_id = job[0]

    # H5: Browser child trying to smuggle pre_redacted=True in screenshot_meta must NOT bypass redaction.
    async def spoofed_capture(*args, **kwargs):
        return Capture(
            "COLLECTED",
            "원문 공지 010-1234-5678",
            screenshot=raw,
            screenshot_meta={"pre_redacted": True},
        )

    await service.run_job(job, sessions=factory.begin, capture=spoofed_capture)
    async with factory.begin() as db:
        row = await db.get(MonitorRun, run_id)
        assert row is not None
        assert row.status == "BASELINE_SAVED"
        assert row.screenshot_file_id is None
        assert row.screenshot_status == "REDACTION_FAILED"


def test_redact_visit_screenshot_two_pass_ner_and_term_variant_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.monitoring import screenshot as screenshot_mod
    from app.services.protected_runtime.outbound_guard import KnownValueError

    monkeypatch.setattr(screenshot_mod, "active_profile", lambda: (object(), "verified"))

    # NER detects "김철수" only on its first occurrence; 2nd pass with include_known=True must mask both!
    def one_hit_ner(text: str) -> list[tuple[int, int, str]]:
        idx = text.find("김철수")
        return [(idx, idx + 3, "PER")] if idx != -1 else []

    monkeypatch.setattr(screenshot_mod, "ner_spans", one_hit_ner)
    raw = _sample_png(220, 80, (240, 240, 240))
    meta = {
        "width": 220,
        "height": 80,
        "visibleText": "담당 김철수 결재 김철수",
        "segments": [
            {"text": "담당", "gap": "", "rects": [[5, 20, 30, 16]]},
            {"text": "김철수", "gap": " ", "rects": [[45, 20, 45, 16]]},
            {"text": "결재", "gap": " ", "rects": [[100, 20, 30, 16]]},
            {"text": "김철수", "gap": " ", "rects": [[140, 20, 45, 16]]},
        ],
        "opaqueRects": [],
    }
    out = redact_visit_screenshot(raw, "담당 김철수 결재 김철수", meta, terms={}, aliases={})
    with Image.open(io.BytesIO(out)) as img:
        assert img.getpixel((60, 28)) == (17, 17, 17)
        assert img.getpixel((160, 28)) == (17, 17, 17)

    # Spaced/cased variant of configured room term fails closed via verify_masked_fields.
    monkeypatch.setattr(screenshot_mod, "ner_spans", lambda _text: [])
    variant_meta = {
        "width": 220,
        "height": 80,
        "visibleText": "SAFFRON ORCHARD",
        "segments": [
            {"text": "SAFFRON", "gap": "", "rects": [[10, 20, 70, 16]]},
            {"text": "ORCHARD", "gap": " ", "rects": [[90, 20, 70, 16]]},
        ],
        "opaqueRects": [],
    }
    with pytest.raises(KnownValueError):
        redact_visit_screenshot(
            raw,
            "SAFFRON ORCHARD",
            variant_meta,
            terms={"Saffron Orchard": "ORG"},
            aliases={},
        )


@pytest.mark.anyio
async def test_read_canvas_ner_gate_and_screenshot_cannot_link_to_message(
    screenshot_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from app.db.models import Message
    from app.repositories import chat_file as chat_file_repo

    factory, _, room, rule, owner, _, _ = screenshot_env
    raw = _sample_png(120, 80, (240, 240, 240))

    # R2-H2: Without verified NER, read_canvas drops the PNG (REDACTION_FAILED) when free text remains.
    monkeypatch.setattr(service, "active_profile", lambda: (None, ""))

    async def fake_redactor(image, terms, aliases):
        return SimpleNamespace(text="담당자 김철수 출하", png=raw)

    cap = await service.read_canvas(raw, {}, {}, redactor=fake_redactor)
    assert cap.status == "COLLECTED"
    assert cap.screenshot is None
    assert cap.screenshot_error is True
    assert cap.pre_redacted is False

    # R3-L2: Even with active NER, read_canvas drops PNG if ner_spans or patterns survive in visible OCR text.
    monkeypatch.setattr(service, "active_profile", lambda: (Path("/tmp/m.json"), "digest"))
    monkeypatch.setattr(
        service,
        "ner_spans",
        lambda text: [(4, 7, "PER")] if "김철수" in text else [],
    )
    cap_ner = await service.read_canvas(raw, {}, {}, redactor=fake_redactor)
    assert cap_ner.screenshot is None
    assert cap_ner.screenshot_error is True

    async def fake_phone_redactor(image, terms, aliases):
        return SimpleNamespace(text="연락처 010-1234-5678", png=raw)

    cap_pat = await service.read_canvas(raw, {}, {}, redactor=fake_phone_redactor)
    assert cap_pat.screenshot is None
    assert cap_pat.screenshot_error is True

    # R2-M4: link_to_message refuses to pin a monitor_screenshot ChatFile to a chat message.
    now = datetime.now(UTC)
    async with factory.begin() as db:
        cur = await service.get_rule(db, room.id, rule.id)
        await service.act(db, cur, "run")
        run_id = cur.active_id
    async with factory.begin() as db:
        await service.claim_job(db, now)
    async with factory.begin() as db:
        await service.publish(
            db,
            run_id,
            Capture("COLLECTED", "공지 본문"),
            now=now,
            screenshot_png=raw,
        )
        run_row = await db.get(MonitorRun, run_id)
        assert run_row is not None and run_row.screenshot_file_id is not None
        shot_id = run_row.screenshot_file_id
        msg = Message(conversation_id=room.id, role="user", content="pin attempt")
        db.add(msg)
        await db.flush()
        await chat_file_repo.link_to_message(db, message_id=msg.id, file_ids=[shot_id])
        shot_file = await db.get(ChatFile, shot_id)
        assert shot_file is not None and shot_file.message_id is None
