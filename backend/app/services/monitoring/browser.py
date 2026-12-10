"""Bounded, read-only scheduled browser adapters. Keep authenticated sessions inside the browser."""

import asyncio
import base64
import binascii
import json
import logging
import logging.handlers
import os
import re
import shutil
import signal
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from app.core.config import settings
from app.core.logging import PiiRedactionFilter
from app.services.monitoring import chrome

logger = logging.getLogger(__name__)
_LOG_BYTES = 256 * 1024


@dataclass(frozen=True)
class Capture:
    status: str
    text: str = ""
    space: int | None = None
    image: bytes | None = None
    truncated: bool = False
    final_url: str | None = None
    # Why a capture failed, as a short code for logs and messages. Never page content.
    # Diagnostic only, so two captures with the same outcome still compare equal.
    reason: str | None = field(default=None, compare=False)
    # Ephemeral scoped screenshot + DOM coordinates kept in RAM only until locally redacted.
    screenshot: bytes | None = field(default=None, compare=False)
    screenshot_meta: dict | None = field(default=None, compare=False)
    screenshot_error: bool = field(default=False, compare=False)
    # Set only by trusted in-process redaction (read_canvas), never from browser child JSON.
    pre_redacted: bool = field(default=False, compare=False)
    # How far a chat read's approved actions got before the read: `done`, `failed`, `reason`.
    actions: dict[str, int | str] | None = field(default=None, compare=False)


# Seconds the adapter waits for the browser child before killing it. Part of the run lease.
CAPTURE_TIMEOUT = 50
# The child gets its own deadline a little earlier, so it can report a timeout itself.
_CHILD_MARGIN = 3
_REASON = re.compile(r"[a-z][a-z0-9_]{0,31}")
_ACTION_REASONS = frozenset({"not_done", "moved", "timeout"})
_DIAGNOSTIC_TAIL = 2048
# Addresses in error output keep their path; queries and fragments can hold account data.
_QUERY = re.compile(r"(https?://[^\s?#\"']+)[?#][^\s\"']*")
_CHILD_ENV = frozenset(
    {
        "HOME",
        "USER",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "SYSTEMROOT",
        "SystemRoot",
        "WINDIR",
        "PATH",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
    }
)


def child_environment() -> dict[str, str]:
    """The only environment the browser child receives: no provider keys or app secrets."""
    return {key: value for key, value in os.environ.items() if key in _CHILD_ENV}


async def capture_page(
    run_id: UUID,
    url: str,
    selector: str,
    space: int | None,
    response_scope: dict | None = None,
    *,
    skip_captcha: bool = False,
    chrome_owner: UUID | None = None,
    chat: bool = False,
    ego_profile: str | None = None,
    capture_screenshot: bool = False,
    actions: list[dict[str, str | int]] | None = None,
    site: dict[str, str | bool] | None = None,
) -> Capture:
    request = {
        "run": str(run_id),
        "url": url,
        "selector": selector,
        "space": space,
        "skipCaptcha": skip_captcha,
        "responseScope": response_scope,
        "deadline": int((time.time() + CAPTURE_TIMEOUT - _CHILD_MARGIN) * 1000),
        **({"mode": "chat"} if chat else {}),
        **({"profile": ego_profile} if ego_profile else {}),
        **({"captureScreenshot": True} if capture_screenshot and not chat else {}),
        **({"actions": actions, "site": site} if chat and actions and site else {}),
    }
    if chrome_owner is not None:
        return await _chrome_request(chrome_owner, request, response_scope, skip_captcha)
    binary = shutil.which("ego-browser")
    if not binary:
        return Capture("BROWSER_MISSING")
    shared = Path(__file__).with_name("inspect-page.mjs").read_text(encoding="utf8")
    # ego-browser executes an inline script; the Chrome driver imports the same ES module.
    shared = (
        shared.rstrip().removesuffix("export { inspectPage, QUIET_PERMISSIONS, runActions };")
        + "\n"
    )
    script = Path(__file__).with_name("read-page.mjs").read_text(encoding="utf8")
    body = "const input = " + json.dumps(request) + ";\n" + shared + script
    return await _child((binary, "nodejs"), body, response_scope, skip_captcha)


async def open_chrome_profile(owner: UUID) -> Capture:
    deadline = int((time.time() + CAPTURE_TIMEOUT - _CHILD_MARGIN) * 1000)
    return await _chrome_request(owner, {"operation": "open", "deadline": deadline}, None, False)


async def _chrome_request(
    owner: UUID, request: dict, response_scope: dict | None, skip_captcha: bool
) -> Capture:
    executable = chrome.executable()
    if not executable:
        return Capture("CHROME_MISSING")
    node = shutil.which(settings.NODE_BIN)
    if not node:
        return Capture("BROWSER_ERROR", reason="node_missing")
    script = Path(__file__).with_name("chrome-client.mjs")
    body = json.dumps({**request, "profile": str(chrome.profile(owner)), "executable": executable})
    return await _child((node, str(script)), body, response_scope, skip_captcha)


def _action_outcome(value: object) -> dict[str, int | str] | None:
    if not isinstance(value, dict) or type(value.get("done")) is not int:
        return None
    outcome: dict[str, int | str] = {"done": max(0, min(value["done"], 64))}
    failed, reason = value.get("failed"), value.get("reason")
    if type(failed) is int and 0 <= failed < 64 and reason in _ACTION_REASONS:
        outcome |= {"failed": failed, "reason": reason}
    return outcome


def _ensure_diagnostic_file() -> None:
    """The packaged app discards backend stderr, so failures also go to a small file in app data."""
    if any(getattr(handler, "_pooka_browser", False) for handler in logger.handlers):
        return
    try:
        folder = settings.sqlite_db_path.parent / "logs"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            folder / "browser.log", maxBytes=_LOG_BYTES, backupCount=1, encoding="utf8"
        )
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.addFilter(PiiRedactionFilter())
    handler._pooka_browser = True  # type: ignore[attr-defined]
    logger.addHandler(handler)


def _failed(reason: str, output: bytes | bytearray = b"", detail: str | None = None) -> Capture:
    lines = [line for line in bytes(output).splitlines() if not line.startswith(b"POOKA_RESULT")]
    tail = b"\n".join(lines)[-_DIAGNOSTIC_TAIL:].decode(errors="replace")
    tail = _QUERY.sub(r"\1?…", tail)
    # Stays on the device: the log is local, and nothing here reaches the model or the UI.
    _ensure_diagnostic_file()
    logger.warning("Browser capture failed (%s)%s", reason, f": {tail}" if tail else "")
    return Capture("BROWSER_ERROR", reason=detail or reason)


def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with suppress(ProcessLookupError):
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
                return
            except PermissionError:
                pass
        proc.kill()


async def _child(
    command: tuple[str, str], body: str, response_scope: dict | None, skip_captcha: bool
) -> Capture:
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=child_environment(),
            # The Chrome host detaches into its own group, so this only ends this capture's helpers.
            start_new_session=os.name == "posix",
        )
    except OSError:
        return _failed("spawn")
    output = bytearray()
    try:
        assert proc.stdin is not None and proc.stdout is not None
        async with asyncio.timeout(CAPTURE_TIMEOUT):
            proc.stdin.write(body.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            while chunk := await proc.stdout.read(16_384):
                output.extend(chunk)
                if len(output) > 3_500_000:
                    return _failed("output_limit")
            await proc.wait()
        if proc.returncode != 0:
            return _failed(f"exit_{proc.returncode}", output, "exit")
        records = []
        for line in output.splitlines():
            fields = line.split(maxsplit=1)
            if fields and fields[0] == b"POOKA_RESULT":
                records.append(fields[1] if len(fields) == 2 else b"")
        if len(records) != 1:
            # ego lite stops the script and hands the task to the user when a site asks for a permission.
            prompt = b"permission prompt" in bytes(output).lower()
            return _failed("browser_prompt" if prompt else "no_result", output)
        result = json.loads(records[0])
        if not isinstance(result, dict):
            return _failed("bad_result", output)

        status = result.get("status")
        if status == "CANVAS_READY" and response_scope is None:
            value = result.get("png")
            if isinstance(value, str) and value.startswith("data:image/png;base64,"):
                raw = base64.b64decode(value.removeprefix("data:image/png;base64,"), validate=True)
                if len(raw) <= 1_050_000 and raw.startswith(b"\x89PNG\r\n\x1a\n"):
                    return Capture("CANVAS_READY", image=raw)
        if status in {"WAITING_AUTH", "WAITING_CAPTCHA"} and type(result.get("space")) is int:
            return Capture(
                status, space=result["space"], actions=_action_outcome(result.get("actions"))
            )
        if (
            status == "COLLECTED"
            and isinstance(result.get("text"), str)
            and 0 < len(result["text"]) <= 32000
        ):
            final_url = result.get("finalUrl")
            screenshot_bytes: bytes | None = None
            screenshot_meta: dict | None = None
            screenshot_error = result.get("screenshotError") is True
            raw_shot = result.get("screenshot")
            raw_meta = result.get("screenshotMeta")
            if isinstance(raw_shot, str) and isinstance(raw_meta, dict):
                try:
                    decoded = base64.b64decode(raw_shot, validate=True)
                    if len(decoded) <= 2_100_000 and decoded.startswith(b"\x89PNG\r\n\x1a\n"):
                        screenshot_bytes = decoded
                        screenshot_meta = raw_meta
                    else:
                        screenshot_error = True
                except (ValueError, binascii.Error):
                    screenshot_error = True
            return Capture(
                "COLLECTED",
                result["text"],
                actions=_action_outcome(result.get("actions")),
                truncated=result.get("truncated") is True,
                final_url=final_url if isinstance(final_url, str) else None,
                screenshot=screenshot_bytes,
                screenshot_meta=screenshot_meta,
                screenshot_error=screenshot_error,
            )
        if status == "SKIPPED_CAPTCHA" and skip_captcha:
            return Capture(status)
        if status in {"INCOMPLETE", "SCOPE_MISMATCH", "CHROME_TAB_CLOSED", "CHROME_OPEN"}:
            return Capture(status)
        reason = result.get("reason")
        if status == "BROWSER_ERROR" and isinstance(reason, str) and _REASON.fullmatch(reason):
            return _failed(f"script_{reason}", output, reason)
        return _failed("unexpected_status", output)
    except TimeoutError:
        return _failed("timeout", output)
    except (OSError, ValueError, TypeError, binascii.Error):
        return _failed("unreadable_result", output)
    finally:
        _stop(proc)
        with suppress(ProcessLookupError):
            await proc.wait()
