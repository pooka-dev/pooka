"""One-time chat page reads through the user's browser profile."""

import asyncio
import socket
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import ValidationError
from app.services import web_reading
from app.services.monitoring.browser import Capture
from app.services.web_reading import WebReadingService, checked_url


def resolve_to(monkeypatch, address: str) -> None:
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]

    monkeypatch.setattr(web_reading.socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://localhost:3000/chat",
        "http://localhost./",
        "http://" + "".join(chr(0xFEE0 + ord(c)) for c in "localhost") + "/",  # fullwidth form
        "http://127.0.0.1:8000/api/v1/health",
        "http://127.1/",
        "http://2130706433/",
        "http://0x7f000001/",
        "http://0/",
        "http://[::1]/",
        "http://192.168.0.10/admin",
        "http://printer.local/",
        "http://user@127.0.0.1/",
        "http://[::1/",
        "https://",
    ],
)
def test_checked_url_rejects_local_and_non_web_addresses(url: str) -> None:
    with pytest.raises(ValidationError):
        checked_url(url)


def test_checked_url_keeps_a_public_page_with_its_route() -> None:
    url = "https://mail.google.com/mail/u/0/?tab=rm&ogbl#inbox"
    assert checked_url(f"  {url} ") == (url, "mail.google.com")


@pytest.mark.anyio
async def test_read_refuses_a_name_that_resolves_to_a_local_address(monkeypatch) -> None:
    resolve_to(monkeypatch, "10.0.0.5")
    capture = AsyncMock()
    monkeypatch.setattr(web_reading, "capture_page", capture)
    with pytest.raises(ValidationError):
        await WebReadingService(AsyncMock()).read(uuid4(), uuid4(), "https://wiki.corp/")
    capture.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("browser", ["ego-lite", "chrome"])
async def test_read_uses_the_chosen_browser_in_chat_mode(monkeypatch, browser: str) -> None:
    resolve_to(monkeypatch, "142.250.196.101")
    owner, room = uuid4(), uuid4()
    capture = AsyncMock(
        return_value=Capture(
            "COLLECTED",
            "받은편지함 · 행사 참가 확정",
            truncated=True,
            final_url="https://mail.google.com/mail/u/0/#inbox",
        )
    )
    monkeypatch.setattr(web_reading, "capture_page", capture)
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value=browser))

    result = await WebReadingService(AsyncMock()).read(
        room, owner, "https://mail.google.com/mail/u/0/"
    )

    assert result.status == "COLLECTED"
    assert result.text == "받은편지함 · 행사 참가 확정"
    assert result.truncated is True
    assert result.browser == browser
    args, kwargs = capture.await_args
    assert args[1:] == ("https://mail.google.com/mail/u/0/", "body", None)
    assert kwargs["chat"] is True
    assert kwargs["chrome_owner"] == (owner if browser == "chrome" else None)


@pytest.mark.anyio
async def test_read_drops_text_when_the_page_moved_to_a_local_address(monkeypatch) -> None:
    resolve_to(monkeypatch, "93.184.215.14")
    capture = AsyncMock(
        return_value=Capture("COLLECTED", "local admin", final_url="http://127.0.0.1:8000/")
    )
    monkeypatch.setattr(web_reading, "capture_page", capture)
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))

    result = await WebReadingService(AsyncMock()).read(uuid4(), uuid4(), "https://example.com/")

    assert (result.status, result.text) == ("BROWSER_ERROR", None)


@pytest.mark.anyio
async def test_sign_in_is_handed_to_the_user_and_a_new_read_starts_fresh(monkeypatch) -> None:
    resolve_to(monkeypatch, "142.250.196.101")
    capture = AsyncMock(return_value=Capture("WAITING_AUTH", space=7))
    monkeypatch.setattr(web_reading, "capture_page", capture)
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))
    service = WebReadingService(AsyncMock())

    waiting = await service.read(uuid4(), uuid4(), "https://mail.google.com/")
    assert (waiting.status, waiting.text) == ("WAITING_AUTH", None)
    assert "space" not in waiting.model_dump()

    capture.return_value = Capture("SCOPE_MISMATCH")
    unexpected = await service.read(uuid4(), uuid4(), "https://mail.google.com/")
    assert unexpected.status == "BROWSER_ERROR"
    assert [call.args[3] for call in capture.await_args_list] == [None, None]


@pytest.mark.anyio
async def test_one_user_reads_one_page_at_a_time(monkeypatch) -> None:
    resolve_to(monkeypatch, "93.184.215.14")
    release = asyncio.Event()

    async def slow_capture(*args, **kwargs):
        await release.wait()
        return Capture("COLLECTED", "page", final_url="https://example.com/")

    monkeypatch.setattr(web_reading, "capture_page", slow_capture)
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))
    owner = uuid4()
    service = WebReadingService(AsyncMock())
    first = asyncio.create_task(service.read(uuid4(), owner, "https://example.com/"))
    await asyncio.sleep(0)
    with pytest.raises(ValidationError):
        await service.read(uuid4(), owner, "https://example.com/")
    release.set()
    assert (await first).status == "COLLECTED"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("approved", "final", "kept"),
    [
        ("https://www.gov.kr/portal/main", "https://plus.gov.kr/", True),
        ("https://example.com/", "https://www.example.com/events", True),
        ("https://a.co.kr/", "https://b.co.kr/", False),
        ("https://example.com/", "https://example.com.evil.net/", False),
        ("https://plus.gov.kr/", "https://gov.kr/", False),
        ("https://github.io/", "https://someone.github.io/", False),
    ],
)
async def test_an_agent_read_keeps_a_page_that_moved_only_within_the_approved_site(
    monkeypatch, approved: str, final: str, kept: bool
) -> None:
    resolve_to(monkeypatch, "93.184.215.14")
    monkeypatch.setattr(
        web_reading,
        "capture_page",
        AsyncMock(return_value=Capture("COLLECTED", "본문", final_url=final)),
    )
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))

    result = await WebReadingService(AsyncMock()).read(
        uuid4(), uuid4(), approved, stay_on_host=True
    )

    assert (result.text == "본문") is kept
    assert result.reason == (None if kept else "moved")


@pytest.mark.anyio
async def test_a_read_uses_the_browser_picked_for_it_over_the_setting(monkeypatch) -> None:
    resolve_to(monkeypatch, "93.184.215.14")
    capture = AsyncMock(return_value=Capture("COLLECTED", "본문", final_url="https://example.com/"))
    monkeypatch.setattr(web_reading, "capture_page", capture)
    monkeypatch.setattr(web_reading, "default_browser", AsyncMock(return_value="ego-lite"))
    owner = uuid4()

    result = await WebReadingService(AsyncMock()).read(
        uuid4(), owner, "https://example.com/", browser="chrome"
    )

    assert result.browser == "chrome" and capture.await_args.kwargs["chrome_owner"] == owner
