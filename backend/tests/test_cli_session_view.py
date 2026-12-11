"""Session view: display-only feed of one app-started CLI chat attempt."""

import asyncio
import json
import tempfile
from contextlib import aclosing
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_conversation_service, get_current_user
from app.core.exceptions import NotFoundError
from app.db.base import Base
from app.db.models.conversation import Conversation
from app.db.session import create_sqlite_engine
from app.main import app
from app.services.protected_runtime import cli, session_view
from app.services.protected_runtime.session_view import (
    CREDENTIAL_TEXT,
    PII_TEXT,
    SENT_TEXT,
    TERM_TEXT,
    DisplayFilter,
    open_feed,
    run_feed,
)

# Synthetic PEM markers, split so secret scanners do not flag the fixtures.
_PEM_BEGIN = "-----BEGIN " + "PRIVATE KEY-----"
_PEM_END = "-----END " + "PRIVATE KEY-----"


@pytest.fixture(autouse=True)
def _fresh_feeds(monkeypatch, tmp_path):
    monkeypatch.setattr(session_view, "_FEEDS", type(session_view._FEEDS)())
    # CLI turns create a per-room working directory under the temporary directory.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def _feed_lines(chunks: list[str], **kwargs) -> list[str]:
    display = DisplayFilter(**kwargs)
    lines = [line for chunk in chunks for line in display.feed(chunk)]
    return lines + display.finish()


@pytest.mark.anyio
async def test_memory_pressure_discards_closed_output_before_touching_active_runs(monkeypatch):
    monkeypatch.setattr(session_view, "_MAX_FEEDS", 2)
    monkeypatch.setattr(session_view, "_evicted_feeds", 0)
    monkeypatch.setattr(session_view, "_trimmed_events", 0)
    config = {"memory_limit_bytes": 4000, "warning_percent": 80}
    monkeypatch.setattr(session_view, "policy", lambda: config)
    owner = uuid4()
    finished = open_feed(uuid4(), owner, "claude")
    finished.output("finished-" * 110 + "\n")
    finished.close("saved", "saved")
    active = open_feed(uuid4(), owner, "codex")
    active.output("running-" * 160 + "\n")
    new = open_feed(uuid4(), owner, "claude")
    assert not active.closed and not new.closed
    with pytest.raises(NotFoundError):
        run_feed(finished.room, finished.id, owner)
    third_active = open_feed(uuid4(), owner, "codex")
    new.output("new-" * 500 + "\n")
    third_active.output("third-" * 300 + "\n")
    stats = session_view.configure_memory(config)
    assert stats["memory_used_bytes"] <= config["memory_limit_bytes"]
    assert stats["memory_evicted_feeds"] == 1 and stats["memory_trimmed_events"] > 0
    for feed in (active, new, third_active):
        assert run_feed(feed.room, feed.id, owner) is feed and not feed.closed


def test_display_filter_removes_terminal_controls_and_spoofing_characters():
    lines = _feed_lines(["\x1b[31m빨간\x1b[0m 글자\r\n", "\x07벨‮뒤집기\x1b]0;title\x07\n"])
    assert lines == ["빨간 글자", "벨뒤집기"]


def test_display_filter_checks_a_credential_split_across_chunks_as_one_value():
    key = "sk-" + "a1B2c3D4e5F6g7H8i9J0"
    lines = _feed_lines(["토큰은 " + key[:9], key[9:] + " 입니다\n"])
    assert lines == [f"토큰은 {CREDENTIAL_TEXT} 입니다"]
    assert not any(key[:9] in line or key[9:] in line for line in lines)


def test_display_filter_hides_a_response_that_repeats_the_sent_text():
    sent = "공지 발췌에서 납품 일정과 확인이 필요한 항목을 정리해 줘."
    lines = _feed_lines([f"질문: {sent}\n", "납품일은 12월 3일입니다.\n"], sent=[sent])
    assert lines == [f"질문: {SENT_TEXT}", "납품일은 12월 3일입니다."]


def test_display_filter_masks_phone_terms_and_private_key_blocks():
    lines = _feed_lines(
        [
            "담당 김가람 연락처 010-1234-",
            f"5678\n{_PEM_BEGIN}\nMIIBVQIBADANBg\n{_PEM_END}\n끝",
        ],
        terms=["김가람"],
    )
    assert lines == [f"담당 {TERM_TEXT} 연락처 {PII_TEXT}", CREDENTIAL_TEXT, "끝"]


def test_display_filter_soft_cut_never_splits_a_masked_value():
    display = DisplayFilter()
    long = "가나다 " * 120 + "연락처 010 1234 5678 " + "라마바 " * 40
    shown = display.feed(long) + display.finish()
    joined = " ".join(shown)
    assert "1234" not in joined and PII_TEXT in joined
    assert all(len(line) <= 2000 for line in shown)


def _chunked(text: str, size: int, **kwargs) -> list[str]:
    return _feed_lines([text[i : i + size] for i in range(0, len(text), size)], **kwargs)


def test_inline_private_key_never_shows_its_body_across_soft_cuts():
    body = "MIIE" + "Qk9EWQ" * 300
    text = (
        f'{{"type": "service_account", "private_key": "{_PEM_BEGIN}\\n'
        + body
        + f'\\n{_PEM_END}\\n", "client": "합성"}}\n다음 줄'
    )
    for size in (3, 5, 64):
        shown = "\n".join(_chunked(text, size))
        assert "Qk9EWQQk9E" not in shown and "MIIE" not in shown, size
        assert CREDENTIAL_TEXT in shown and shown.endswith("다음 줄")


def test_hard_cuts_keep_tokens_and_short_secrets_whole():
    token = "ghp_" + "Ab1" * 12
    for pad in range(1880, 1960, 7):
        text = "x" * pad + "," + token + "," + "y" * 600 + " password=hunter22secret end\n"
        shown = "".join(_chunked(text, 5))
        assert token[-12:] not in shown and token[:12] not in shown, pad
        assert "hunter22" not in shown and "secret end" not in shown.replace(CREDENTIAL_TEXT, "")


def test_a_cut_keeps_an_account_number_next_to_its_keyword():
    for prefix in range(0, 70):
        text = (
            "가" * 340
            + " "
            + "나" * prefix
            + " 입금 계좌 110-123-456789 로 보내 주세요 "
            + "다 " * 40
        )
        shown = "".join(_chunked(text + "\n", 4))
        assert "456789" not in shown, prefix


def test_environment_style_secrets_are_masked():
    lines = _feed_lines(
        [
            "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY\n",
            "GITHUB_TOKEN=abcdef1234567890\n",
            "token: zyxwvu98765\n",
        ]
    )
    assert lines == [CREDENTIAL_TEXT] * 3


def test_long_unbroken_output_does_not_stall_the_chat():
    import time

    text = "QUJD" * 12500  # 50k base64 characters without spaces or newlines
    display = DisplayFilter(sent=["합성 질문 " * 40])
    started = time.perf_counter()
    shown = [line for i in range(0, len(text), 5) for line in display.feed(text[i : i + 5])]
    shown += display.finish()
    assert time.perf_counter() - started < 1.5
    assert sum(len(line) for line in shown) == len(text)


@pytest.mark.anyio
async def test_feed_numbers_events_and_reports_a_gap_to_a_late_viewer(monkeypatch):
    monkeypatch.setattr(session_view, "_MAX_EVENTS", 5)
    feed = open_feed(uuid4(), None, "codex")
    feed.signal("ready")
    for index in range(10):
        feed.output(f"줄 {index}\n")
    feed.completed()
    feed.close("saved", "채팅 답변 저장 완료")
    seen = [item async for item in feed.follow(0)]
    assert seen[0]["type"] == "hello" and seen[0]["first"] > 1
    assert seen[1] == {"type": "gap", "from": 1, "to": seen[0]["first"] - 1}
    seqs = [item["seq"] for item in seen if item["type"] == "event"]
    assert seqs == sorted(seqs) and len(seqs) == 5 and seqs[-1] == feed.last
    assert seen[-1] == {"type": "end", "phase": "saved"}


@pytest.mark.anyio
async def test_reconnect_after_the_last_seen_sequence_has_no_duplicates():
    feed = open_feed(uuid4(), None, "claude")
    feed.output("첫 줄\n두 번째 줄\n")
    first = [item async for item in _take(feed.follow(0), 4)]
    last_seen = max(item["seq"] for item in first if item["type"] == "event")
    feed.output("세 번째 줄\n")
    feed.completed()
    feed.close("saved", "채팅 답변 저장 완료")
    again = [item async for item in feed.follow(last_seen)]
    texts = [item["text"] for item in again if item["type"] == "event"]
    assert texts[:2] == ["두 번째 줄", "세 번째 줄"]
    assert not any(item["type"] == "gap" for item in again)


async def _take(stream, count):
    async with aclosing(stream) as items:
        async for item in items:
            yield item
            count -= 1
            if count == 0:
                return


@pytest.mark.anyio
async def test_slow_viewer_never_blocks_publishing_and_closed_feed_ignores_late_output():
    feed = open_feed(uuid4(), None, "codex")
    viewer = feed.follow(0)
    assert (await anext(viewer))["type"] == "hello"
    for index in range(1000):  # a viewer that never reads further
        feed.output(f"{index}\n")
    feed.stopping()
    feed.settle()
    before = feed.last
    feed.output("늦은 출력\n")
    feed.signal("ready")
    feed.completed()
    assert feed.last == before and feed.phase == "stopped"
    rest = [item async for item in viewer]
    assert any(item["type"] == "gap" for item in rest)
    assert rest[-1] == {"type": "end", "phase": "stopped"}
    await viewer.aclose()


def test_feed_lookup_requires_the_issued_room_and_owner():
    owner, room = uuid4(), uuid4()
    feed = open_feed(room, owner, "claude")
    assert run_feed(room, feed.id, owner) is feed
    for args in ((uuid4(), feed.id, owner), (room, feed.id, uuid4()), (room, uuid4(), owner)):
        with pytest.raises(NotFoundError):
            run_feed(*args)


@pytest.mark.anyio
async def test_deleted_room_revokes_its_feed_without_further_frames():
    room = uuid4()
    feed = open_feed(room, uuid4(), "claude")
    feed.output("남은 출력\n")
    viewer = feed.follow(0)
    assert (await anext(viewer))["type"] == "hello"
    session_view.forget_room(room)
    rest = [item async for item in viewer]
    assert rest == [{"type": "end", "phase": "running", "reason": "revoked"}]
    with pytest.raises(NotFoundError):
        run_feed(room, feed.id, feed.owner)


@pytest.fixture
async def sessions(tmp_path, monkeypatch):
    engine = create_sqlite_engine(
        URL.create("sqlite+aiosqlite", database=str(tmp_path / "view.sqlite3"))
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "get_db_context", maker.begin)
    monkeypatch.setattr(cli, "ner_spans", lambda _: [])
    yield maker
    await engine.dispose()


@pytest.mark.anyio
@pytest.mark.parametrize("display_limited", [False, True])
async def test_chat_stream_issues_a_run_and_the_feed_shows_pre_restore_text(
    sessions, monkeypatch, display_limited
):
    seen_prompt = {}

    async def reply(binary, cwd, text, effort, **_kwargs):
        session_view.run_signal("sent")
        session_view.run_signal("ready")
        seen_prompt["text"] = text
        token = text.split("담당자 ")[1].split(" ")[0]
        yield f"담당자는 {token} 입니다.\n"
        yield "확인이 필요합니다."

    monkeypatch.setattr(cli, "_claude", reply)
    if display_limited:
        monkeypatch.setattr(cli, "_MAX_INPUT_DISPLAY_BYTES", 1)
    room = uuid4()
    async with sessions.begin() as db:
        db.add(Conversation(id=room, title="합성 방"))
    request = cli.CliRequest(
        engine="claude",
        text="담당자 김가람 확인",
        include_recent=True,
        allow_external=True,
        protected=False,
    )
    owner = uuid4()
    events = [
        json.loads(line)
        async for line in cli.stream_cli(
            room,
            request,
            "fake",
            {"김가람": "PER"},
            {},
            [("김가람의 부서 일정", "기존 답변")],
            owner=owner,
        )
    ]
    assert [item["type"] for item in events] == ["start", "text", "text", "saving", "done"]
    assert events[0]["engine"] == "claude"
    assert "김가람" not in seen_prompt["text"]
    assert "기존 답변" in seen_prompt["text"]
    if display_limited:
        assert events[0]["input_display_limited"] is True
        assert "prepared_input" not in events[0]
    else:
        assert events[0]["prepared_input"] == seen_prompt["text"]
    feed = run_feed(room, UUID(events[0]["run"]), owner)
    shown = [item async for item in feed.follow(0)]
    rows = [(item["source"], item["text"]) for item in shown if item["type"] == "event"]
    assert rows[:2] == [("pooka", "실행기 연결 확인"), ("pooka", "CLI 응답 수신 시작")]
    cli_rows = [text for source, text in rows if source == "cli"]
    assert cli_rows[-1] == "확인이 필요합니다."
    assert all("김가람" not in text for _, text in rows)
    assert "김가람" in "".join(item["text"] for item in events if item["type"] == "text")
    assert rows[-1] == ("pooka", "채팅 답변 저장 완료") and feed.phase == "saved"
    assert feed.sent


@pytest.mark.anyio
async def test_stopping_the_chat_stream_closes_the_feed_as_stopped(sessions, monkeypatch):
    released = asyncio.Event()

    async def reply(binary, cwd, text, effort, **_kwargs):
        try:
            yield "첫 줄\n"
            await asyncio.sleep(30)
            yield "보내지 않을 줄"
        finally:
            released.set()

    monkeypatch.setattr(cli, "_claude", reply)
    room = uuid4()
    request = cli.CliRequest(engine="claude", text="합성", allow_external=True, protected=False)
    async with aclosing(cli.stream_cli(room, request, "fake", {}, {}, [], owner=None)) as stream:
        start = json.loads(await anext(stream))
        assert json.loads(await anext(stream))["type"] == "text"
    assert released.is_set()
    feed = session_view._FEEDS[UUID(start["run"])]
    phases = [event.phase for event in feed._events]
    assert phases[-2:] == ["stopping", "stopped"] and feed.closed
    async with sessions() as db:
        assert await cli.recent_cli_turns(db, room) == []


@pytest.mark.anyio
async def test_save_failure_is_distinct_from_cli_completion(sessions, monkeypatch):
    async def reply(binary, cwd, text, effort, **_kwargs):
        yield "완료"

    monkeypatch.setattr(cli, "_claude", reply)
    request = cli.CliRequest(engine="claude", text="합성", allow_external=True, protected=False)
    events = [
        json.loads(line) async for line in cli.stream_cli(uuid4(), request, "fake", {}, {}, [])
    ]
    assert [item["type"] for item in events][-2:] == ["saving", "error"]
    feed = session_view._FEEDS[UUID(events[0]["run"])]
    texts = [event.text for event in feed._events]
    assert "CLI 응답 완료 · 답변 저장 중" in texts
    assert texts[-1] == "CLI 응답 완료 · 답변을 저장하지 못했습니다" and feed.phase == "save_failed"


@pytest.fixture
def owner_overrides():
    user = SimpleNamespace(id=uuid4())
    service = MagicMock()
    service.get_conversation = AsyncMock(
        side_effect=lambda room, user_id: SimpleNamespace(id=room, user_id=user_id)
    )
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_conversation_service] = lambda: service
    yield user
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_conversation_service, None)


@pytest.mark.anyio
async def test_events_route_streams_one_owned_attempt(client: AsyncClient, owner_overrides):
    room = uuid4()
    feed = open_feed(room, owner_overrides.id, "codex")
    feed.signal("ready")
    feed.output("공개 가능한 출력\n")
    feed.completed()
    feed.close("saved", "채팅 답변 저장 완료")
    url = f"/api/v1/runtime/rooms/{room}/cli-runs/{feed.id}/events"
    response = await client.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    items = [json.loads(line) for line in response.text.splitlines()]
    assert items[0]["type"] == "hello" and items[0]["engine"] == "codex"
    assert ("cli", "공개 가능한 출력") in [
        (item["source"], item["text"]) for item in items if item["type"] == "event"
    ]
    assert items[-1]["type"] == "end"
    resumed = await client.get(url, params={"after": items[-2]["seq"]})
    assert [json.loads(line)["type"] for line in resumed.text.splitlines()] == ["hello", "end"]
    assert (
        await client.get(f"/api/v1/runtime/rooms/{uuid4()}/cli-runs/{feed.id}/events")
    ).status_code == 404
    other = open_feed(room, uuid4(), "codex")
    assert (
        await client.get(f"/api/v1/runtime/rooms/{room}/cli-runs/{other.id}/events")
    ).status_code == 404


@pytest.mark.anyio
async def test_a_timeout_while_the_client_is_slow_is_a_failure_not_a_stop(sessions, monkeypatch):
    async def reply(binary, cwd, text, effort, **_kwargs):
        yield "첫 줄\n"
        await asyncio.sleep(5)
        yield "늦은 줄"

    monkeypatch.setattr(cli, "_claude", reply)
    monkeypatch.setattr(cli, "_RUN_SECONDS", 0.2)
    request = cli.CliRequest(engine="claude", text="합성", allow_external=True, protected=False)
    async with aclosing(cli.stream_cli(uuid4(), request, "fake", {}, {}, [])) as stream:
        start = json.loads(await anext(stream))
        assert json.loads(await anext(stream))["type"] == "text"
        await asyncio.sleep(0.4)  # the HTTP client takes its time; the deadline passes meanwhile
        rest = [json.loads(line) async for line in stream]
    assert [item["type"] for item in rest] == ["error"]
    feed = session_view._FEEDS[UUID(start["run"])]
    assert feed.phase == "failed" and "실행 실패" in feed._events[-1].text
    assert feed._events[-1].as_dict()["failure"] == {
        "reason": rest[0]["text"],
        "possibly_sent": False,
    }


@pytest.mark.anyio
async def test_stopping_after_the_cli_finished_but_before_saving_saves_nothing(
    sessions, monkeypatch
):
    async def reply(binary, cwd, text, effort, **_kwargs):
        yield "완료"

    monkeypatch.setattr(cli, "_claude", reply)
    room = uuid4()
    async with sessions.begin() as db:
        db.add(Conversation(id=room, title="합성 방"))
    request = cli.CliRequest(engine="claude", text="합성", allow_external=True, protected=False)
    async with aclosing(cli.stream_cli(room, request, "fake", {}, {}, [])) as stream:
        seen = []
        async for line in stream:
            seen.append(json.loads(line))
            if seen[-1]["type"] == "saving":
                break
    feed = session_view._FEEDS[UUID(seen[0]["run"])]
    assert feed.phase == "stopped" and "저장하지 않았습니다" in feed._events[-1].text
    async with sessions() as db:
        assert await cli.recent_cli_turns(db, room) == []


@pytest.mark.anyio
async def test_access_is_rechecked_while_output_keeps_flowing(monkeypatch):
    monkeypatch.setattr(session_view, "_HEARTBEAT_SECONDS", 0.05)
    feed = open_feed(uuid4(), uuid4(), "codex")
    allowed = {"yes": True}

    async def alive():
        return allowed["yes"]

    async def produce():
        for index in range(40):
            feed.output(f"{index}\n")
            await asyncio.sleep(0.01)
            if index == 10:
                allowed["yes"] = False

    producer = asyncio.create_task(produce())
    seen = [item async for item in feed.follow(0, alive)]
    await producer
    assert seen[-1] == {"type": "end", "phase": "running", "reason": "revoked"}
    assert len([item for item in seen if item["type"] == "event"]) < 40


@pytest.mark.anyio
async def test_a_long_viewer_expires_without_claiming_lost_access(monkeypatch):
    monkeypatch.setattr(session_view, "_HEARTBEAT_SECONDS", 0.02)
    monkeypatch.setattr(session_view, "_MAX_FOLLOW_SECONDS", 0.05)
    feed = open_feed(uuid4(), uuid4(), "codex")
    seen = [item async for item in feed.follow(0)]
    assert seen[-1] == {"type": "end", "phase": "connecting", "reason": "expired"}
