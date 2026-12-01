"""Product browser capture through the Playwright-Chromium shim.

제거 가능 테스트 — 필요 시 분리

The product adapter (``browser.capture_page``) starts the shim in place of ego-browser and runs the
unmodified ``read-page.mjs``. The shim is not ego-lite: real same-Space login resume and the
user's browser sessions are verified separately where ego-lite is installed. These tests skip when
Node, playwright-core or Chromium is missing (see ``evals/browser_shim``).
"""

import asyncio
import base64
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.monitoring import browser
from app.services.monitoring.browser import Capture
from evals import browser_shim, stages
from evals.corpus_io import CORPUS, compare, read_json

pytestmark = pytest.mark.browser
URL = "https://vendor.example/notices"
CAPTURE_CASES = [
    case
    for case in read_json(CORPUS / "web/cases.json")
    if case["stage"] == "web/capture" and "html" in case["input"]
]


@pytest.fixture(autouse=True)
def shim() -> None:
    # POOKA_REQUIRE_BROWSER=1 (CI) turns a missing shim into an error instead of a skip.
    if reason := browser_shim.skip_reason():
        pytest.skip(reason)


async def capture(
    tmp_path: Path,
    html: str,
    *,
    space: int | None = None,
    selector: str = "main",
    page_url: str = URL,
    skip_captcha: bool = False,
) -> Capture:
    incoming = {"url": URL, "page_url": page_url, "html": {"inline": html}, "space_id": 77}
    fixture = browser_shim.fixture(incoming, lambda reference: reference["inline"].encode())
    with browser_shim.ego_browser(fixture, tmp_path):
        return await browser.capture_page(uuid4(), URL, selector, space, skip_captcha=skip_captcha)


@pytest.mark.anyio
@pytest.mark.parametrize("case", CAPTURE_CASES, ids=lambda case: case["case_id"])
async def test_capture_case_matches_oracle(case, tmp_path: Path) -> None:
    observation = await stages.run(case)
    observed = {"case_id": case["case_id"], "output": observation.output}
    assert compare(case, observed | {"effects": observation.effects}, tmp_path) is None
    assert observation.effects["model_calls"] == 0


@pytest.mark.anyio
async def test_real_accessibility_tree_is_used_when_it_matches_visible_text(tmp_path: Path):
    # innerText keeps the paragraph gap; the AX StaticText names do not.
    html = "<main><p>공통   제목</p><p>12000</p></main>"
    assert await capture(tmp_path, html) == Capture("COLLECTED", "공통 제목\n12000")


@pytest.mark.anyio
async def test_requests_outside_the_served_origin_never_load(tmp_path: Path) -> None:
    html = (
        "<main><span id=s>pending</span></main>"
        "<img src='https://other.example/pixel.png'"
        " onload=\"s.textContent='reached'\" onerror=\"s.textContent='blocked'\">"
    )
    assert await capture(tmp_path, html) == Capture("COLLECTED", "blocked")


@pytest.mark.anyio
async def test_visit_ending_on_another_address_waits_for_the_user(tmp_path: Path) -> None:
    login = "https://vendor.example/login"
    result = await capture(tmp_path, "<main>공통 제목</main>", page_url=login)
    assert result == Capture("WAITING_AUTH", space=77)


CAPTCHA_FRAME = '<iframe src="https://www.google.com/recaptcha/api2/anchor"></iframe>'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("html", "skip", "expected"),
    [
        ("<main>Verify" + CAPTCHA_FRAME + "</main>", False, Capture("WAITING_CAPTCHA", space=77)),
        ("<main>Verify" + CAPTCHA_FRAME + "</main>", True, Capture("SKIPPED_CAPTCHA")),
        ("<input type=password>" + CAPTCHA_FRAME, True, Capture("WAITING_AUTH", space=77)),
        (
            "<main>Notice</main><footer>" + CAPTCHA_FRAME + "</footer>",
            True,
            Capture("COLLECTED", "Notice"),
        ),
        (
            "<main>Notice<footer>" + CAPTCHA_FRAME + "</footer></main>",
            True,
            Capture("COLLECTED", "Notice"),
        ),
        (
            "<main>Notice<div hidden>" + CAPTCHA_FRAME + "</div></main>",
            True,
            Capture("COLLECTED", "Notice"),
        ),
        (
            "<main>Notice</main><dialog open>" + CAPTCHA_FRAME + "</dialog>",
            False,
            Capture("WAITING_CAPTCHA", space=77),
        ),
    ],
)
async def test_challenge_policy_only_applies_to_visible_work_page_challenges(
    tmp_path: Path, html: str, skip: bool, expected: Capture
) -> None:
    assert await capture(tmp_path, html, skip_captcha=skip) == expected


@pytest.mark.anyio
async def test_selected_canvas_returns_a_png_for_local_ocr(tmp_path: Path) -> None:
    html = (
        "<canvas id=notice width=40 height=20></canvas><script>"
        "notice.getContext('2d').fillRect(0, 0, 20, 20)</script>"
    )
    result = await capture(tmp_path, html, selector="canvas#notice")
    assert result.status == "CANVAS_READY" and result.image is not None
    assert result.image.startswith(base64.b64decode("iVBORw0KGgo="))


@pytest.mark.anyio
@pytest.mark.parametrize(("space", "status"), [(77, "COLLECTED"), (78, "BROWSER_ERROR")])
async def test_resume_reads_only_the_handed_off_space(tmp_path: Path, space: int, status: str):
    result = await capture(tmp_path, "<main>공통 제목</main>", space=space)
    assert result.status == status


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("account", "expected"),
    [
        ("account-a", Capture("COLLECTED", "18000")),
        ("account-b", Capture("SCOPE_MISMATCH")),
        (None, Capture("SCOPE_MISMATCH")),
    ],
)
async def test_resume_checks_the_portal_account_before_releasing_notice_text(
    tmp_path: Path, account: str | None, expected: Capture
) -> None:
    case = next(case for case in CAPTURE_CASES if case["case_id"] == "web.json_field")["input"]
    body = {"notices": [{"amount": 18000}]}
    if account is not None:
        body["viewer"] = {"account": account}
    incoming = {
        **case,
        "html": {"inline": "<main>포털 공지</main>"},
        "space_id": 77,
        "response_bodies": {"xhr1": {"inline": json.dumps(body)}},
    }
    fixture = browser_shim.fixture(incoming, lambda reference: reference["inline"].encode())
    response_scope = {
        **case["response_scope"],
        "account_field": "viewer.account",
        "expected_account": "account-a",
    }
    with browser_shim.ego_browser(fixture, tmp_path):
        assert await browser.capture_page(uuid4(), URL, "main", 77, response_scope) == expected


class _Datagrams(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.received: list[bytes] = []

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        self.received.append(data)


@pytest.mark.anyio
async def test_webrtc_cannot_reach_an_ip_literal(tmp_path: Path) -> None:
    """STUN over UDP to an IP literal bypasses routing and name resolution unless disabled."""
    loop = asyncio.get_running_loop()
    transport, listener = await loop.create_datagram_endpoint(
        _Datagrams, local_addr=("127.0.0.1", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    stun = (
        "(async () => { const pc = new RTCPeerConnection({iceServers: [{urls: "
        f"'stun:127.0.0.1:{port}'"
        "}]}); pc.createDataChannel('x'); await pc.setLocalDescription(await pc.createOffer()); "
        "})(); const t = Date.now(); while (Date.now() - t < 1500) {}"
    )
    try:
        result = await capture(tmp_path, f"<main>공통 제목</main><script>{stun}</script>")
        await asyncio.sleep(1.0)
    finally:
        transport.close()
    assert result == Capture("COLLECTED", "공통 제목")
    assert listener.received == []
