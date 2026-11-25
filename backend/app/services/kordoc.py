"""Extract Markdown from uploaded Hancom documents using the local kordoc runner."""

import asyncio
import os
import shutil
import signal
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import settings
from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.file_storage import HANCOM_MIME_TYPES

_LOCAL_DIR = Path(__file__).resolve().parents[2] / ".bin/kordoc"
_MAX_MARKDOWN_BYTES = 256 * 1024
_PARSERS = asyncio.Semaphore(2)


def _resolve_parser() -> tuple[Path, Path]:
    node = shutil.which(os.path.expanduser(settings.NODE_BIN))
    directory = Path(settings.KORDOC_DIR).expanduser() if settings.KORDOC_DIR else _LOCAL_DIR
    entry = directory / "extract.mjs"
    package = directory / "node_modules/kordoc/package.json"
    if node is None or not entry.is_file() or not package.is_file():
        raise ExternalServiceError(message="Hancom document parsing requires kordoc on the server.")
    return Path(node).absolute(), entry.resolve()


async def _read_output(proc: asyncio.subprocess.Process, limit: int) -> bytes:
    assert proc.stdout is not None
    try:
        await proc.stdout.readexactly(limit + 1)
    except asyncio.IncompleteReadError as e:
        returncode = await proc.wait()
        if returncode != 0:
            raise BadRequestError(message="Could not read the Hancom document.") from None
        return e.partial
    raise BadRequestError(message="The extracted Hancom document text is too large.")


async def _stop_parser(proc: asyncio.subprocess.Process) -> None:
    if os.name == "posix":
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with suppress(ProcessLookupError):
        proc.kill()
    # Drain stdout after killing the child so a paused pipe cannot block reaping it.
    await proc.communicate()


async def _convert(data: bytes, file_type: str, *, to_hwpx: bool = False) -> bytes:
    """Run a bounded, offline conversion with no user-controlled CLI arguments."""
    if file_type not in HANCOM_MIME_TYPES:
        raise BadRequestError(message="Unsupported Hancom document format.")
    if not settings.KORDOC_ENABLED:
        raise ExternalServiceError(message="Hancom document parsing is disabled on this server.")
    node, entry = _resolve_parser()

    async with _PARSERS:
        with TemporaryDirectory(prefix="kordoc-") as tmp:
            filename = f"upload.{file_type}"
            (Path(tmp) / filename).write_bytes(data)
            env = {
                key: os.environ[key]
                for key in ("PATH", "LANG", "LC_ALL", "TZ", "SystemRoot", "WINDIR")
                if key in os.environ
            }
            env.update(
                HOME=tmp,
                TMPDIR=tmp,
                TMP=tmp,
                TEMP=tmp,
                KORDOC_OFFLINE="1",
                KORDOC_NO_HANCOM="1",
                NODE_OPTIONS="--max-old-space-size=256",
            )
            try:
                proc = await asyncio.create_subprocess_exec(
                    str(node),
                    str(entry),
                    filename,
                    file_type,
                    *(["hwpx"] if to_hwpx else []),
                    cwd=tmp,
                    env=env,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                    start_new_session=os.name == "posix",
                )
            except OSError as e:
                raise ExternalServiceError(message="Could not start the kordoc parser.") from e

            try:
                output = await asyncio.wait_for(
                    _read_output(proc, 10 * 1024**2 if to_hwpx else _MAX_MARKDOWN_BYTES),
                    settings.KORDOC_TIMEOUT_SECONDS,
                )
            except TimeoutError as e:
                await _stop_parser(proc)
                raise BadRequestError(message="Reading the Hancom document timed out.") from e
            except BadRequestError:
                if proc.returncode is None:
                    await _stop_parser(proc)
                raise
            except asyncio.CancelledError:
                await asyncio.shield(_stop_parser(proc))
                raise

    return output


async def extract_hancom_text(data: bytes, file_type: str) -> str | None:
    output = await _convert(data, file_type)
    return output.decode("utf-8", errors="replace").strip() or None


async def hwp_table_source(data: bytes) -> bytes | None:
    """Only the HWP 5 structure-preserving conversion has traceable table coordinates."""
    output = await _convert(data, "hwp", to_hwpx=True)
    if output.startswith(b"PPK"):
        return output[1:]
    return None
