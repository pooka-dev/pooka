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


async def capture_page(
    run_id: UUID, url: str, selector: str, space: int | None, response_scope: dict | None = None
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
            env={
                key: value
                for key, value in os.environ.items()
                if key
                in {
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
            },
        )
    except OSError:
        return Capture("BROWSER_ERROR")
    try:
        assert proc.stdin is not None and proc.stdout is not None
        async with asyncio.timeout(50):
            proc.stdin.write(("const input = " + request + ";\n" + script).encode())
            await proc.stdin.drain()
            proc.stdin.close()
            output = bytearray()
            while chunk := await proc.stdout.read(16_384):
                output.extend(chunk)
                if len(output) > 1_500_000:
                    return Capture("BROWSER_ERROR")
            await proc.wait()
        for line in reversed(output.splitlines()):
            line = line.strip()
            if line.startswith(b"POOKA_RESULT "):
                result = json.loads(line.removeprefix(b"POOKA_RESULT "))
                if result.get("status") == "CANVAS_READY" and response_scope is None:
                    value = result.get("png")
                    if isinstance(value, str) and value.startswith("data:image/png;base64,"):
                        raw = base64.b64decode(
                            value.removeprefix("data:image/png;base64,"), validate=True
                        )
                        if len(raw) <= 1_050_000 and raw.startswith(b"\x89PNG\r\n\x1a\n"):
                            return Capture("CANVAS_READY", image=raw)
                if result.get("status") == "WAITING_AUTH" and type(result.get("space")) is int:
                    return Capture("WAITING_AUTH", space=result["space"])
                if (
                    result.get("status") == "COLLECTED"
                    and isinstance(result.get("text"), str)
                    and 0 < len(result["text"]) <= 32000
                ):
                    return Capture("COLLECTED", result["text"])
                if result.get("status") == "INCOMPLETE":
                    return Capture("INCOMPLETE")
    except (OSError, TimeoutError, ValueError, TypeError, binascii.Error):
        return Capture("BROWSER_ERROR")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return Capture("BROWSER_ERROR")
