"""Bounded, read-only ego-lite adapter. Keep authenticated sessions inside the browser."""

import asyncio
import base64
import binascii
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID


@dataclass(frozen=True)
class Capture:
    status: str
    text: str = ""
    space: int | None = None
    image: bytes | None = None


# Seconds the adapter waits for the browser child before killing it. Part of the run lease.
CAPTURE_TIMEOUT = 50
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
) -> Capture:
    binary = shutil.which("ego-browser")
    if not binary:
        return Capture("BROWSER_MISSING")
    script = Path(__file__).with_name("read-page.mjs").read_text(encoding="utf8")
    request = json.dumps(
        {
            "run": str(run_id),
            "url": url,
            "selector": selector,
            "space": space,
            "skipCaptcha": skip_captcha,
            "responseScope": response_scope,
        },
        ensure_ascii=True,
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            binary,
            "nodejs",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=child_environment(),
        )
    except OSError:
        return Capture("BROWSER_ERROR")
    try:
        assert proc.stdin is not None and proc.stdout is not None
        async with asyncio.timeout(CAPTURE_TIMEOUT):
            proc.stdin.write(("const input = " + request + ";\n" + script).encode())
            await proc.stdin.drain()
            proc.stdin.close()
            output = bytearray()
            while chunk := await proc.stdout.read(16_384):
                output.extend(chunk)
                if len(output) > 1_500_000:
                    return Capture("BROWSER_ERROR")
            await proc.wait()
        if proc.returncode != 0:
            return Capture("BROWSER_ERROR")
        records = []
        for line in output.splitlines():
            fields = line.split(maxsplit=1)
            if fields and fields[0] == b"POOKA_RESULT":
                records.append(fields[1] if len(fields) == 2 else b"")
        if len(records) != 1:
            return Capture("BROWSER_ERROR")
        result = json.loads(records[0])
        if not isinstance(result, dict):
            return Capture("BROWSER_ERROR")

        status = result.get("status")
        if status == "CANVAS_READY" and response_scope is None:
            value = result.get("png")
            if isinstance(value, str) and value.startswith("data:image/png;base64,"):
                raw = base64.b64decode(value.removeprefix("data:image/png;base64,"), validate=True)
                if len(raw) <= 1_050_000 and raw.startswith(b"\x89PNG\r\n\x1a\n"):
                    return Capture("CANVAS_READY", image=raw)
        if status in {"WAITING_AUTH", "WAITING_CAPTCHA"} and type(result.get("space")) is int:
            return Capture(status, space=result["space"])
        if (
            status == "COLLECTED"
            and isinstance(result.get("text"), str)
            and 0 < len(result["text"]) <= 32000
        ):
            return Capture("COLLECTED", result["text"])
        if status == "SKIPPED_CAPTCHA" and skip_captcha:
            return Capture(status)
        if status in {"INCOMPLETE", "SCOPE_MISMATCH"}:
            return Capture(status)
    except (OSError, TimeoutError, ValueError, TypeError, binascii.Error):
        return Capture("BROWSER_ERROR")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return Capture("BROWSER_ERROR")
