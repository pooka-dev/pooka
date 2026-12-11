"""Pages a Claude Code or Codex run asks to open, act on and read, after the user approves each one.

Only pseudonymized page text goes back to the runner. Browser sessions, cookies and the original
text stay on this device, and the text is not added to the room's saved prompt.
"""

import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import ValidationError
from app.db.session import get_db_context
from app.schemas.monitor import MonitorBrowser
from app.services.protected_runtime.privacy import ProtectionError
from pipeline.runtime import PageAction, invisible

PAGE_TEXT_LIMIT = 12_000
PAGE_APPROVAL_SECONDS = 60
# While the user signs in, the runner's tool call stays open; then the page is read again.
PAGE_LOGIN_SECONDS = 180
PAGE_LOGIN_ATTEMPTS = 2
# A run may wait on the user; the vault stays usable for at most this long after the run starts.
RUN_VAULT_LIMIT = 600.0
# Pseudonym tokens such as `[P1#4f2a]`. Restoring them into an address could send a real value
# to a site chosen by page content, so such addresses are refused instead.
_TOKEN = re.compile(r"\[[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-f]{2,12}\]")
_BARE_INNER = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-fA-F]{2,12}\b")
_LONE_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _text_variants(value: str) -> list[str]:
    import unicodedata

    variants = [value]
    cur = value
    for _ in range(5):
        nxt = unquote(cur)
        if nxt == cur:
            break
        variants.append(nxt)
        cur = nxt
    for item in list(variants):
        norm = unicodedata.normalize("NFKC", item)
        if norm not in variants:
            variants.append(norm)
    return variants


def _contains_token_or_bare(value: str, issued: Callable[[str], bool]) -> bool:
    return any(_TOKEN.search(candidate) or issued(candidate) for candidate in _text_variants(value))


@dataclass
class PageOutcome:
    """What the runner receives, and the display event for this device's chat."""

    text: str
    error: bool
    event: dict[str, Any] = field(default_factory=dict)
    # The page needs a sign-in or security check in the user's browser.
    login: bool = False
    # The tab handed to the user; the read after the sign-in reuses it.
    resume: tuple[UUID, int] | None = None
    # Approved actions the browser reported as done before it stopped for the sign-in; None if
    # it did not say, so a retry must not assume nothing happened.
    actions_done: int | None = None


def address_problem(url: str, issued: Callable[[str], bool] = lambda _: False) -> str | None:
    """Why an address is refused before the user is asked, or None.

    `issued` tells whether text holds a token of the run's vault, bracketed or not.
    """
    # Imported here: web reading depends on the monitoring service, which imports the models
    # that import this runtime package.
    from app.services.web_reading import checked_url

    if _contains_token_or_bare(url, issued):
        return "주소에 가명처리된 값이 있어 읽을 수 없습니다. 사용자에게 실제 주소를 확인하세요."
    try:
        checked_url(url)
    except ValidationError as exc:
        return exc.message
    return None


def real_actions(
    actions: tuple[PageAction, ...], restore: Callable[[str], str], issued: Callable[[str], bool]
) -> list[PageAction] | str:
    """The steps with this run's tokens restored to real values, or why they are refused.

    The approval card shows these values, and only an approved call types or clicks them.
    Selectors are never restored: a token there would reach the page as markup, not as typed text.
    """
    steps: list[PageAction] = []
    for step in actions:
        selector = step.get("selector")
        if isinstance(selector, str) and _contains_token_or_bare(selector, issued):
            return "브라우저 동작의 선택자에 가명처리된 값이 있어 실행할 수 없습니다."
        text = step.get("text")
        if isinstance(text, str):
            try:
                step = {**step, "text": restore(text)}
            except ProtectionError:
                return (
                    "브라우저 동작에 이 실행에서 확인할 수 없는 가명 값이 있어 실행할 수 없습니다."
                )
            real = str(step["text"])
            if len(real) > 2_000:
                return "브라우저 동작의 글자가 너무 깁니다."
            # The card must show exactly what is typed, and click text stays one quoted match.
            if invisible(real) or (step["type"] == "click" and any(char in real for char in '"\\')):
                return "브라우저 동작의 실제 값에 보이지 않거나 쓸 수 없는 문자가 있습니다."
        steps.append(step)
    return steps


_ACTION_REASON = {
    "moved": "the page left the requested site",
    "timeout": "time ran out",
}


def _action_note(actions: list[PageAction], outcome: dict[str, Any] | None) -> str:
    """What the runner learns about the steps; never the real values typed."""
    if not actions:
        return ""
    if outcome is None:
        return f" after {len(actions)} requested actions (the browser did not report them)"
    note = f" after {outcome.get('done', 0)} of {len(actions)} requested actions"
    failed = outcome.get("failed")
    if isinstance(failed, int) and 0 <= failed < len(actions):
        reason = _ACTION_REASON.get(str(outcome.get("reason")), "it could not be done")
        note += (
            f"; action {failed + 1} ({actions[failed]['type']}) stopped because {reason}, "
            "so the later ones were skipped"
        )
    return note


def _failure(identifier: str, url: str, status: str, message: str) -> PageOutcome:
    return PageOutcome(
        text=message,
        error=True,
        event={"id": identifier, "url": url, "status": status, "message": message},
    )


def installed_page_browsers() -> list[MonitorBrowser]:
    """Return locally installed browsers usable by page reads without hitting the database."""
    from app.services.monitoring import chrome

    installed: list[MonitorBrowser] = []
    if shutil.which("ego-browser"):
        installed.append("ego-lite")
    if chrome.executable():
        installed.append("chrome")
    return installed


async def page_browsers(room: UUID) -> tuple[MonitorBrowser, list[MonitorBrowser]]:
    """The room owner's chosen browser and the installed ones a read can use instead."""
    from app.services.monitoring.service import default_browser

    installed = installed_page_browsers()
    try:
        async with get_db_context() as db:
            chosen = await default_browser(db, room)
    except SQLAlchemyError:
        chosen = "ego-lite"
    return chosen, installed


async def read_for_agent(
    identifier: str,
    owner: UUID,
    room: UUID,
    url: str,
    mask: Any,
    browser: MonitorBrowser | None = None,
    resume: tuple[UUID, int] | None = None,
    actions: list[PageAction] | None = None,
    not_repeated: tuple[int | None, int] | None = None,
) -> PageOutcome:
    """Open the page once in the user's browser, do the approved steps, then read it and
    pseudonymize the text with the run's vault.

    Every runner reads through the same per-user browser profile, so one sign-in serves all.
    `not_repeated` is (done, total) for approved actions that already ran before a sign-in and
    are not done again in this read.
    """
    from app.services.web_reading import WebReadingService

    try:
        async with get_db_context() as db:
            result = await WebReadingService(db).read(
                room,
                owner,
                url,
                stay_on_host=True,
                browser=browser,
                resume=resume,
                actions=actions or None,
            )
    except ValidationError as exc:
        return _failure(identifier, url, "error", exc.message)
    except (SQLAlchemyError, OSError):
        return _failure(
            identifier, url, "error", "브라우저 설정을 읽지 못해 페이지를 읽지 않았습니다."
        )
    browser = "Chrome" if result.browser == "chrome" else "ego lite"
    if result.status in {"WAITING_AUTH", "WAITING_CAPTCHA"}:
        need = "로그인" if result.status == "WAITING_AUTH" else "보안 확인"
        outcome = _failure(
            identifier,
            url,
            "login",
            f"이 페이지는 {need}이 필요한데 사용자가 시간 안에 마치지 않았습니다. 사용자에게 "
            f"{browser} 창에서 {need}을 마친 뒤 다시 요청해 달라고 안내하세요.",
        )
        outcome.login = True
        outcome.resume = result.resume
        done = result.actions.get("done") if result.actions else None
        outcome.actions_done = done if isinstance(done, int) else None
        outcome.event["browser"] = result.browser
        outcome.event["need"] = "captcha" if result.status == "WAITING_CAPTCHA" else "login"
        return outcome
    if result.status != "COLLECTED" or not result.text:
        reason = {
            "moved": "다른 사이트로 이동해 본문을 쓰지 않았습니다.",
            "timeout": "페이지가 제한 시간 안에 열리지 않았습니다.",
            "browser_prompt": f"사이트가 {browser}에 권한 요청 창을 띄워 읽지 못했습니다. "
            f"사용자에게 {browser} 창에서 요청을 처리한 뒤 다시 요청해 달라고 안내하세요.",
        }.get(result.reason or "", f"페이지를 읽지 못했습니다. {browser} 상태를 확인하세요.")
        return _failure(identifier, url, "error", reason)
    # Sites that cut strings by UTF-16 length can leave half an emoji, which cannot be sent.
    text = _LONE_SURROGATE.sub("\ufffd", result.text[:PAGE_TEXT_LIMIT])
    cut = result.truncated or len(result.text) > PAGE_TEXT_LIMIT
    try:
        masked = await mask(text)
    except (ProtectionError, ValueError):
        return _failure(
            identifier,
            url,
            "error",
            "페이지의 개인정보 검사를 마치지 못해 내용을 보내지 않았습니다.",
        )
    note = ", first 12,000 characters" if cut else ""
    steps = _action_note(actions or [], result.actions)
    if not_repeated is not None:
        before, total = not_repeated
        ran = f"{before} of {total}" if before is not None else f"some of the {total}"
        steps = (
            f" ({ran} requested actions were done before the sign-in and were not repeated, "
            "so this is the page as it is now)"
        )
    done = result.actions.get("done") if result.actions else 0
    return PageOutcome(
        text=(
            f"Text of {url}{steps}, read in the user's browser on their device "
            f"(personal data is pseudonymized{note}):\n\n{masked}"
        ),
        error=False,
        event={
            "id": identifier,
            "url": url,
            "status": "read",
            "chars": len(masked),
            "truncated": cut,
            "preview": masked,
            **({"actions": {"done": done, "total": len(actions)}} if actions else {}),
        },
    )
