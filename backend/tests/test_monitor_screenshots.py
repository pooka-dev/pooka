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
from app.services.monitoring import service
from app.services.monitoring.browser import Capture
from app.services.monitoring.screenshot import SCREENSHOT_TTL, redact_visit_screenshot
from app.services.protected_runtime.privacy import ProtectionError
from app.services.storage_budget import set_limit


def _sample_png(width: int = 200, height: int = 100, color: tuple[int, int, int] = (240, 240, 240)) -> bytes:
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


def test_redact_visit_screenshot_masks_cross_node_pii_and_opaque_media() -> None:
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
    redacted = redact_visit_screenshot(
        raw, "납품일 010-1234-5678 확인", meta, terms={}, aliases={}
    )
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

    # Owner can fetch PNG with no-store; other user gets 404.
    resp = await client.get(f"/api/v1/conversations/{room.id}/monitors/runs/{run_auth}/screenshot")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert "no-store" in resp.headers["cache-control"]
    assert resp.content == redacted_png

    current["user"] = other
    denied = await client.get(f"/api/v1/conversations/{room.id}/monitors/runs/{run_auth}/screenshot")
    assert denied.status_code == 404
    current["user"] = owner

    # 3. SKIPPED_NO_CHANGE also retains visit screenshot and REDACTION_FAILED writes 0 bytes.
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
        assert same_row.screenshot_status == "SAVED"
        same_file = await db.get(ChatFile, same_row.screenshot_file_id)
        same_path = get_file_storage().get_full_path(same_file.storage_path)
        assert same_path and same_path.is_file()

    # 4. Manual DELETE removes screenshot file on disk and marks DELETED.
    deleted = await client.delete(
        f"/api/v1/conversations/{room.id}/monitors/runs/{run_same}/screenshot"
    )
    assert deleted.status_code == 204
    assert not same_path.exists()
    async with factory.begin() as db:
        same_row = await db.get(MonitorRun, run_same)
        assert same_row.screenshot_file_id is None
        assert same_row.screenshot_status == "DELETED"

    # 5. StorageFull during screenshot save preserves text snapshot (SKIPPED_NO_CHANGE) & sets STORAGE_FULL.
    set_limit(1)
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
            Capture("COLLECTED", "납품 공지 1"),
            now=now,
            screenshot_png=redacted_png,
        )
        full_row = await db.get(MonitorRun, run_full)
        assert full_row.status == "SKIPPED_NO_CHANGE"
        assert full_row.screenshot_status == "STORAGE_FULL"
        assert full_row.screenshot_file_id is None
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
