"""Extract Markdown from uploaded Hancom documents using the local kordoc runner."""

import asyncio
import json
import os
import re
import shutil
import signal
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import lxml.etree as etree

from app.core.config import settings
from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.file_storage import HANCOM_MIME_TYPES

_LOCAL_DIR = Path(__file__).resolve().parents[2] / ".bin/kordoc"
_MAX_MARKDOWN_BYTES = 256 * 1024
_PARSERS = asyncio.Semaphore(2)


def _locate_parser() -> tuple[Path, Path, Path] | None:
    node = shutil.which(os.path.expanduser(settings.NODE_BIN))
    directory = Path(settings.KORDOC_DIR).expanduser() if settings.KORDOC_DIR else _LOCAL_DIR
    entry = directory / "extract.mjs"
    package = directory / "node_modules/kordoc/package.json"
    if node is None or not entry.is_file() or not package.is_file():
        return None
    return Path(node).absolute(), entry.resolve(), package


def _resolve_parser() -> tuple[Path, Path]:
    located = _locate_parser()
    if located is None:
        raise ExternalServiceError(message="Hancom document parsing requires kordoc on the server.")
    return located[0], located[1]


def kordoc_status() -> tuple[bool, str | None]:
    """Whether the parser and Node are found, and the installed kordoc version."""
    located = _locate_parser()
    if located is None:
        return False, None
    try:
        version = json.loads(located[2].read_text("utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        version = None
    return True, version[:40] if isinstance(version, str) and version else None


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


async def _convert(
    data: bytes, file_type: str, *, to_hwpx: bool = False, page: int | None = None
) -> bytes:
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
                    *(["svg", str(page)] if page is not None else ["hwpx"] if to_hwpx else []),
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
                    _read_output(
                        proc,
                        10 * 1024**2
                        if to_hwpx
                        else 3 * 1024**2
                        if page is not None
                        else _MAX_MARKDOWN_BYTES,
                    ),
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


_SVG = "{http://www.w3.org/2000/svg}"
_SVG_TAGS = {
    "svg",
    "defs",
    "clipPath",
    "mask",
    "g",
    "rect",
    "line",
    "path",
    "text",
    "tspan",
    "circle",
    "ellipse",
    "polygon",
    "polyline",
    "image",
    "linearGradient",
    "radialGradient",
    "stop",
}


async def render_hancom_page(data: bytes, file_type: str, page: int) -> bytes:
    svg = await _convert(data, file_type, page=page)
    try:
        root = etree.fromstring(svg, etree.XMLParser(resolve_entities=False, no_network=True))
        if root.tag != _SVG + "svg" or root.getroottree().docinfo.doctype:
            raise ValueError
        for item in root.iter():
            if not isinstance(item.tag, str) or not item.tag.startswith(_SVG):
                raise ValueError
            if item.tag[len(_SVG) :] not in _SVG_TAGS:
                raise ValueError
            for attr, raw in item.attrib.items():
                local = attr.rsplit("}", 1)[-1].lower()
                if local.startswith("on") or local in {"base", "style", "src"}:
                    raise ValueError
                if local == "href" and not (
                    item.tag == _SVG + "image"
                    and re.fullmatch(
                        r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+", raw
                    )
                ):
                    raise ValueError
                if "url(" in re.sub(r"\s+", "", raw).lower() and not re.fullmatch(
                    r"url\(#[A-Za-z0-9_.:-]+\)", raw
                ):
                    raise ValueError
        return etree.tostring(root, encoding="utf-8")
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise BadRequestError(message="The Hancom page cannot be displayed safely.") from exc
