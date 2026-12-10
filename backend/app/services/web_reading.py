"""One-time page reads for chat.

The page opens in the user's own browser profile, where their sign-ins already are. Only the
page text returns, to this device; the chat composer masks it with the message before sending.
"""

import asyncio
import ipaddress
import socket
import unicodedata
from typing import get_args
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.schemas.monitor import MonitorBrowser
from app.schemas.runtime import WebSourceRead, WebSourceReason, WebSourceStatus
from app.services.monitoring.browser import capture_page
from app.services.monitoring.service import default_browser, ego_profile

_STATUSES: frozenset[str] = frozenset(get_args(WebSourceStatus))
_REASONS: dict[str, WebSourceReason] = {
    "timeout": "timeout",
    "browser_unreachable": "browser_unreachable",
    "no_profile": "no_profile",
    "chrome_start": "browser_start",
    "node_missing": "browser_start",
    "browser_prompt": "browser_prompt",
}
_LOCAL_MESSAGE = "이 기기나 내부망 주소는 읽을 수 없습니다."
# One read per user at a time: each read holds a browser task in the shared monitoring profile.
_READING: set[UUID] = set()


def _local(url: str) -> ValidationError:
    return ValidationError(message=_LOCAL_MESSAGE, details={"url": url})


def _numeric_host(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a browser would use for an IP literal, including shorthand IPv4 forms."""
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    if all(part and all(c in "0123456789abcdefx" for c in part) for part in host.split(".")):
        try:
            return ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            return None
    return None


def checked_url(url: str) -> tuple[str, str]:
    """A public http(s) address and its normalized host; this device and local networks stay out."""
    try:
        parts = urlsplit(url.strip())
        _ = parts.port  # An out-of-range port raises here.
    except ValueError as exc:
        raise ValidationError(message="주소 형식을 확인하세요.", details={"url": url}) from exc
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValidationError(
            message="http 또는 https 주소만 읽을 수 있습니다.", details={"url": url}
        )
    host = unicodedata.normalize("NFKC", parts.hostname).lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValidationError(message="주소 형식을 확인하세요.", details={"url": url}) from exc
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise _local(url)
    address = _numeric_host(host)
    if address is not None and not address.is_global:
        raise _local(url)
    return parts.geturl(), host


def _site(host: str) -> str:
    """The host a page-read approval covers; `www.` is the same site."""
    return host.removeprefix("www.")


# Hosts whose subdomains belong to different owners; an approval of one covers only itself.
_SHARED_HOSTS = frozenset(
    {
        "github.io",
        "pages.dev",
        "workers.dev",
        "vercel.app",
        "netlify.app",
        "herokuapp.com",
        "web.app",
        "firebaseapp.com",
        "appspot.com",
        "blogspot.com",
        "azurewebsites.net",
        "cloudfront.net",
        "notion.site",
        "tistory.com",
    }
)


def _covered(final_host: str, approved_host: str) -> bool:
    """An approval covers its host and that host's subdomains (gov.kr → plus.gov.kr), no other site."""
    site = _site(approved_host)
    final = _site(final_host)
    if final == site:
        return True
    return site not in _SHARED_HOSTS and final.endswith("." + site)


async def resolves_publicly(host: str) -> bool:
    """Every address the name resolves to is public, so the browser cannot reach a local service."""
    address = _numeric_host(host)
    if address is not None:
        return address.is_global
    try:
        records = await asyncio.to_thread(socket.getaddrinfo, host, None)
    except OSError:
        return False
    return bool(records) and all(
        ipaddress.ip_address(str(record[4][0]).split("%")[0]).is_global for record in records
    )


async def _checked_public(url: str) -> str:
    target, host = checked_url(url)
    if not await resolves_publicly(host):
        raise _local(url)
    return target


class WebReadingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def read(
        self,
        room: UUID,
        owner: UUID,
        url: str,
        *,
        stay_on_host: bool = False,
        browser: MonitorBrowser | None = None,
        resume: tuple[UUID, int] | None = None,
        actions: list[dict[str, str | int]] | None = None,
    ) -> WebSourceRead:
        """Read one page in `browser`, or the user's chosen browser, after the approved `actions`.

        With `stay_on_host`, a page that moved to another host is not used. Actions stop once
        the page leaves the requested site.
        """
        target = await _checked_public(url)
        host = checked_url(target)[1]
        site = {
            "host": _site(host),
            "subdomains": _site(host) not in _SHARED_HOSTS,
            "secure": target.lower().startswith("https:"),
        }
        if owner in _READING:
            raise ValidationError(message="다른 페이지를 읽는 중입니다. 잠시 후 다시 시도하세요.")
        _READING.add(owner)
        try:
            browser = browser or await default_browser(self.db, room)
            run, space = resume or (uuid4(), None)
            capture = await capture_page(
                run,
                target,
                "body",
                space,
                chat=True,
                chrome_owner=owner if browser == "chrome" else None,
                ego_profile=await ego_profile(self.db, owner) if browser == "ego-lite" else None,
                actions=actions,
                site=site if actions else None,
            )
        finally:
            _READING.discard(owner)
        status = capture.status if capture.status in _STATUSES else "BROWSER_ERROR"
        reason = _REASONS.get(capture.reason or "") if status == "BROWSER_ERROR" else None
        # The page may have moved on its own; the text is used only if it ended on a public address.
        if status == "COLLECTED" and capture.final_url:
            try:
                await _checked_public(capture.final_url)
                if stay_on_host and not _covered(
                    checked_url(capture.final_url)[1], checked_url(target)[1]
                ):
                    status, reason = "BROWSER_ERROR", "moved"
            except ValidationError:
                status = "BROWSER_ERROR"
        return WebSourceRead(
            status=status,  # type: ignore[arg-type]
            url=target,
            browser=browser,
            text=capture.text if status == "COLLECTED" else None,
            truncated=capture.truncated,
            reason=reason if status == "BROWSER_ERROR" else None,
            resume=(run, capture.space) if capture.space is not None else None,
            actions=capture.actions,
        )
