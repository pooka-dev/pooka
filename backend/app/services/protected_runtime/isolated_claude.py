"""One-shot, account-free Claude Code adapter for a pinned native macOS runtime.

Seatbelt grants the installed executable access to its disposable home and one
loopback port. The relay authenticates that process and forwards only the
application's pre-reviewed request to the user-selected inference engine.
"""

import asyncio
import hashlib
import json
import platform
import secrets
import shutil
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import h11

from app.core.exceptions import ExternalServiceError
from app.services.protected_runtime.privacy import ProtectionError
from pipeline.runtime import open_cli_process

# Native arm64 2.1.71. Updates require a clean-profile wire + sandbox regression.
_TESTED_SHA256 = "f3d8129ec7ddaf158c10e193df546421499d69b7f44ec2f0b67c3fe54f601cb9"
_SANDBOX = Path("/usr/bin/sandbox-exec")
_LIMIT = 1_048_576
_PROFILE = """
(version 1)
(deny default)
(import "dyld-support.sb")
(allow sysctl-read)
(allow signal (target self))
(allow process-exec (literal (param "BINARY")))
(allow file-read-metadata (path-ancestors (param "BINARY")) (path-ancestors (param "WORK")) (subpath "/System/Library") (subpath "/usr/lib"))
(allow file-read* file-map-executable (subpath "/System/Library") (subpath "/usr/lib") (literal (param "BINARY")))
(allow file-read* file-write* (subpath (param "WORK")))
(allow file-read* (literal "/dev/random") (literal "/dev/urandom"))
(allow file-read* file-write-data (literal "/dev/null"))
(allow network-outbound (remote ip "localhost:PORT"))
(allow file-read* (subpath "/usr/share") (subpath "/private/var/db/timezone"))
(allow process-fork)
(allow process-exec file-read* file-map-executable (literal "/usr/bin/plutil"))
"""


@lru_cache(maxsize=4)
def _pinned(path: Path, inode: int, modified_ns: int, changed_ns: int, size: int) -> bool:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest() == _TESTED_SHA256


def supported_binary() -> Path | None:
    if (
        platform.system() != "Darwin"
        or platform.machine() != "arm64"
        or platform.mac_ver()[0].split(".")[0] != "26"
        or not _SANDBOX.is_file()
    ):
        return None
    executable = shutil.which("claude")
    if executable:
        try:
            path = Path(executable).resolve(strict=True)
            info = path.stat()
            if _pinned(path, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size):
                return path
        except OSError:
            pass
    return None


def sandbox_argv(binary: Path, work: Path, port: int) -> list[str]:
    return [
        str(_SANDBOX),
        "-D",
        f"BINARY={binary}",
        "-D",
        f"WORK={work}",
        "-p",
        _PROFILE.replace("PORT", str(port)),
        str(binary),
    ]


def _sse(answer: str) -> bytes:
    def frame(kind: str, **fields: Any) -> str:
        return (
            "event: "
            + kind
            + "\ndata: "
            + json.dumps({"type": kind, **fields}, ensure_ascii=False)
            + "\n\n"
        )

    message = {
        "id": "msg_local",
        "model": "claude-sonnet-4-6",
        "type": "message",
        "role": "assistant",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }
    return (
        frame("message_start", message=message)
        + frame("content_block_start", index=0, content_block={"type": "text", "text": ""})
        + frame("content_block_delta", index=0, delta={"type": "text_delta", "text": answer})
        + frame("content_block_stop", index=0)
        + frame(
            "message_delta",
            delta={"stop_reason": "end_turn", "stop_sequence": None},
            usage={"output_tokens": 0},
        )
        + frame("message_stop")
    ).encode()


def _approved(envelope: dict[str, Any], prompt: str) -> bool:
    messages = envelope.get("messages")
    if (
        envelope.get("tools")
        or not isinstance(messages, list)
        or len(messages) != 1
        or messages[0].get("role") != "user"
    ):
        return False
    parts = messages[0].get("content")
    return (
        isinstance(parts, list)
        and bool(parts)
        and parts[-1].get("type") == "text"
        and parts[-1].get("text") == prompt
    )


class NotSent(Exception):
    """Raised by ``infer`` when its caller declined before any upstream byte was sent.

    The relay reports ``outcome`` (an app-authored error) as is; every other failure of the
    upstream call stays generic.
    """

    def __init__(self, outcome: Exception) -> None:
        super().__init__(str(outcome))
        self.outcome = outcome


class _Relay:
    def __init__(self, prompt: str, key: str, infer: Callable[[], Awaitable[str]]) -> None:
        self.prompt = prompt
        self.key = key
        self.infer = infer
        self.used = False
        self.declined: Exception | None = None
        self.answer: str | None = None
        self.upstream_failed = asyncio.Event()
        self.tasks: set[asyncio.Task] = set()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        if len(self.tasks) >= 4:
            writer.close()
            return
        self.tasks.add(task)
        protocol = h11.Connection(h11.SERVER, max_incomplete_event_size=16000)
        body = bytearray()
        authorized = False
        try:
            async with asyncio.timeout(95):
                while True:
                    event = protocol.next_event()
                    if event is h11.NEED_DATA:
                        data = await asyncio.wait_for(reader.read(65536), timeout=4)
                        if not data:
                            return
                        protocol.receive_data(data)
                    elif isinstance(event, h11.Request):
                        headers = dict(event.headers)
                        authorized = (
                            event.method == b"POST"
                            and urlsplit(event.target).path == b"/v1/messages"
                            and secrets.compare_digest(
                                headers.get(b"x-api-key", b""), self.key.encode()
                            )
                        )
                        if not authorized:
                            return
                    elif isinstance(event, h11.Data):
                        if not authorized or len(body) + len(event.data) > _LIMIT:
                            return
                        body.extend(event.data)
                    elif isinstance(event, h11.EndOfMessage):
                        if (
                            self.used
                            or not authorized
                            or not _approved(json.loads(body), self.prompt)
                        ):
                            return
                        self.used = True
                        # Ignore the CLI's system prompt, environment, headers and extra fields.
                        # The only upstream payload is the one assembled by run_protected_document.
                        try:
                            self.answer = await self.infer()
                        except NotSent as declined:
                            self.declined = declined.outcome
                            self.upstream_failed.set()
                            return
                        except Exception:
                            self.upstream_failed.set()
                            return
                        response = _sse(self.answer)
                        headers = [
                            ("Content-Type", "text/event-stream"),
                            ("Content-Length", str(len(response))),
                            ("Connection", "close"),
                        ]
                        for reply in (
                            h11.Response(status_code=200, headers=headers),
                            h11.Data(data=response),
                            h11.EndOfMessage(),
                        ):
                            writer.write(protocol.send(reply) or b"")
                        await writer.drain()
                        return
                    else:
                        return
        except Exception:
            # Never echo process data, headers, provider errors or raw model output.
            return
        finally:
            writer.close()
            self.tasks.discard(task)

    async def close(self) -> None:
        pending = list(self.tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def read_result(self, proc: asyncio.subprocess.Process) -> bytearray:
        async def read() -> bytearray:
            assert proc.stdout
            raw = bytearray()
            while chunk := await proc.stdout.read(65536):
                raw.extend(chunk)
                if len(raw) > _LIMIT:
                    raise ProtectionError()
            return raw

        result = asyncio.create_task(read())
        failure = asyncio.create_task(self.upstream_failed.wait())
        try:
            await asyncio.wait((result, failure), return_when=asyncio.FIRST_COMPLETED)
            if self.upstream_failed.is_set():
                if self.declined is not None:
                    raise self.declined
                raise ExternalServiceError(
                    message="선택한 모델이 추론에 실패했습니다. 모델 서버 상태를 확인하세요."
                )
            return result.result()
        finally:
            for task in (result, failure):
                task.cancel()
            await asyncio.gather(result, failure, return_exceptions=True)

    @asynccontextmanager
    async def listening(self) -> AsyncGenerator[int]:
        server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        try:
            yield server.sockets[0].getsockname()[1]
        finally:
            server.close()
            # wait_closed waits for connected clients. Release upstream inference first.
            await self.close()
            await server.wait_closed()


async def run_isolated(*, prompt: str, infer: Callable[[], Awaitable[str]]) -> str:
    binary = await asyncio.to_thread(supported_binary)
    if binary is None:
        raise ProtectionError(
            message="이 기기와 Claude 실행 파일에 대한 보호 실행 검증이 필요합니다."
        )
    key = secrets.token_hex(32)
    relay = _Relay(prompt, key, infer)
    try:
        async with asyncio.timeout(100):
            async with relay.listening() as port:
                with tempfile.TemporaryDirectory(prefix="pooka-protected-") as scratch:
                    work = Path(scratch).resolve()
                    env = {
                        "PATH": "/usr/bin:/bin",
                        "HOME": str(work),
                        "TMPDIR": str(work),
                        "LANG": "C.UTF-8",
                        "CLAUDE_CONFIG_DIR": str(work / ".claude"),
                        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}",
                        "ANTHROPIC_API_KEY": key,
                        "DISABLE_TELEMETRY": "1",
                        "DISABLE_ERROR_REPORTING": "1",
                        "DISABLE_NON_ESSENTIAL_MODEL_CALLS": "1",
                        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                        "CLAUDE_CODE_SIMPLE": "1",
                    }
                    args = [
                        *sandbox_argv(binary, work, port),
                        "-p",
                        "--output-format",
                        "json",
                        "--tools",
                        "",
                        "--model",
                        "claude-sonnet-4-6",
                        "--permission-mode",
                        "dontAsk",
                        "--strict-mcp-config",
                        "--mcp-config",
                        '{"mcpServers":{}}',
                        "--no-chrome",
                        "--disable-slash-commands",
                        "--setting-sources",
                        "",
                        "--no-session-persistence",
                        "--system-prompt",
                        "Return the requested JSON object.",
                    ]
                    async with open_cli_process(
                        args[0], args[1:], str(work), isolated_env=env
                    ) as proc:
                        assert proc.stdin and proc.stdout
                        proc.stdin.write(prompt.encode())
                        await proc.stdin.drain()
                        proc.stdin.close()
                        raw = await relay.read_result(proc)
                        if await proc.wait() or relay.answer is None:
                            raise ProtectionError(
                                message="격리 실행 또는 모델 릴레이 확인에 실패했습니다."
                            )
                        frame = json.loads(raw)
                        if frame.get("is_error") or frame.get("result") != relay.answer:
                            raise ProtectionError(
                                message="CLI 반환값이 승인된 모델 응답과 다릅니다."
                            )
                        return relay.answer
    except (OSError, TimeoutError, ValueError) as exc:
        raise ExternalServiceError(
            message="보호 CLI 연결에 실패했습니다. 실행기를 다시 확인하세요."
        ) from exc
