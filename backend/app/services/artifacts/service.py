"""Artifact version storage, diffing, user edits, and downloads/ export (Phase 2, F2)."""

import asyncio
import difflib
import hashlib
import html
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.artifacts import Artifact, ArtifactVersion

ArtifactKind = Literal[
    "html", "markdown", "mermaid", "svg", "react", "docx", "xlsx", "pptx", "text"
]

_KIND_EXT: dict[str, str] = {
    "html": ".html",
    "markdown": ".md",
    "mermaid": ".mmd",
    "svg": ".svg",
    "react": ".jsx",
    "docx": ".docx",
    "xlsx": ".xlsx",
    "pptx": ".pptx",
    "text": ".txt",
}
_TEXT_KINDS = frozenset({"html", "markdown", "mermaid", "svg", "react", "text"})
# A React artifact exported as HTML is built by the app with its bundled runtime (PD-65).
_RENDERED_MAX_BYTES = 16 * 1024 * 1024
_PREVIEW_MAX_BYTES = 2 * 1024 * 1024
_SAFE_STEM = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _safe_export_stem(title: str) -> str:
    stem = _SAFE_STEM.sub("_", title.strip()).strip(" .")[:120]
    return stem or "artifact"


async def list_room_artifacts(db: AsyncSession, *, room: UUID) -> list[Artifact]:
    stmt = (
        select(Artifact)
        .options(selectinload(Artifact.versions))
        .where(Artifact.conversation_id == room)
        .order_by(Artifact.updated_at.desc())
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def get_room_artifact(db: AsyncSession, *, room: UUID, artifact_id: UUID) -> Artifact:
    stmt = (
        select(Artifact)
        .options(selectinload(Artifact.versions))
        .where(Artifact.id == artifact_id, Artifact.conversation_id == room)
    )
    res = await db.execute(stmt)
    art = res.scalar_one_or_none()
    if art is None:
        raise NotFoundError(message="결과물을 찾을 수 없습니다.")
    return art


async def save_artifact_version(
    db: AsyncSession,
    *,
    room: UUID,
    workspace: Path,
    title: str,
    kind: str,
    data: bytes,
    artifact_id: UUID | None = None,
    origin: Literal["assistant", "user_edit"] = "assistant",
) -> tuple[Artifact, ArtifactVersion]:
    """Create a new artifact (v1) or append an immutable next version (v+1)."""
    if kind not in _KIND_EXT:
        raise BadRequestError(message=f"지원하지 않는 결과물 형식입니다: {kind}")

    art: Artifact | None = None
    if artifact_id is not None:
        art = await get_room_artifact(db, room=room, artifact_id=artifact_id)
        if art.kind != kind:
            # A version in another kind belongs to that kind's artifact; the old one is kept.
            art = None
    if art is None:
        stmt = (
            select(Artifact)
            .options(selectinload(Artifact.versions))
            .where(Artifact.conversation_id == room, Artifact.title == title, Artifact.kind == kind)
        )
        res = await db.execute(stmt)
        art = res.scalar_one_or_none()

    now = datetime.now(UTC)
    if art is None:
        art = Artifact(
            conversation_id=room,
            title=title[:255],
            kind=kind,
            current_version=1,
            updated_at=now,
        )
        db.add(art)
        await db.flush()
        next_ver = 1
    else:
        next_ver = art.current_version + 1
        art.current_version = next_ver
        art.updated_at = now

    ext = _KIND_EXT[kind]
    rel = Path("files") / "artifacts" / str(art.id) / f"v{next_ver}{ext}"
    dest = workspace / rel

    from app.services.chat_workspace import record_chat_owned_file

    owned_rel = str(Path("artifacts") / str(art.id) / f"v{next_ver}{ext}")

    def _write_version() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        record_chat_owned_file(workspace, room, owned_rel)

    await asyncio.to_thread(_write_version)

    ver = ArtifactVersion(
        artifact_id=art.id,
        version=next_ver,
        origin=origin,
        rel_path=str(rel),
        content_sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        evicted=False,
        created_at=now,
    )
    db.add(ver)
    await db.flush()
    await db.refresh(art, attribute_names=["versions"])
    return art, ver


def read_artifact_version_content(
    workspace: Path, artifact: Artifact, version_num: int
) -> tuple[ArtifactVersion, str | None, bool, bool]:
    """Return ``(version, text_or_none, evicted, too_large)``."""
    ver = next((v for v in artifact.versions if v.version == version_num), None)
    if ver is None:
        raise NotFoundError(message="결과물 버전을 찾을 수 없습니다.")
    target = workspace / ver.rel_path
    if ver.evicted or not target.is_file():
        return ver, None, True, False
    size = target.stat().st_size
    if size > _PREVIEW_MAX_BYTES:
        return ver, None, False, True
    if artifact.kind in _TEXT_KINDS:
        return ver, target.read_text(encoding="utf-8", errors="replace"), False, False
    return ver, None, False, False


def diff_artifact_versions(
    workspace: Path, artifact: Artifact, from_ver: int, to_ver: int
) -> list[str]:
    """Compute unified diff lines between two versions; rejects evicted versions."""
    _, text_a, evicted_a, large_a = read_artifact_version_content(workspace, artifact, from_ver)
    _, text_b, evicted_b, large_b = read_artifact_version_content(workspace, artifact, to_ver)
    if evicted_a or evicted_b:
        raise BadRequestError(message="공간 확보로 삭제되어 비교하거나 되돌릴 수 없습니다")
    if large_a or large_b:
        raise BadRequestError(message="미리보기 크기 한도를 넘었습니다")
    if text_a is None or text_b is None:
        raise BadRequestError(message="이 형식은 텍스트 비교를 지원하지 않습니다.")
    return list(
        difflib.unified_diff(
            text_a.splitlines(),
            text_b.splitlines(),
            fromfile=f"v{from_ver}",
            tofile=f"v{to_ver}",
            lineterm="",
        )
    )


def export_formats_for_kind(kind: str) -> list[str]:
    if kind == "markdown":
        return ["md", "html"]
    if kind == "mermaid":
        return ["mmd", "svg"]
    if kind == "react":
        return ["html", "jsx"]
    return [_KIND_EXT.get(kind, ".txt").lstrip(".")]


async def export_artifact_to_downloads(
    db: AsyncSession,
    *,
    workspace: Path,
    artifact: Artifact,
    version_num: int,
    fmt: str | None = None,
    rendered: bytes | None = None,
) -> tuple[Path, str]:
    """Export an artifact version into ``{workspace}/downloads/`` (F2).

    Overwrites previous export of the same artifact & format; appends `` (2)`` on unrelated collision.
    """
    ver = next((v for v in artifact.versions if v.version == version_num), None)
    if ver is None:
        raise NotFoundError(message="결과물 버전을 찾을 수 없습니다.")
    src = workspace / ver.rel_path
    if ver.evicted or not src.is_file():
        raise BadRequestError(message="공간 확보로 삭제되어 내보낼 수 없습니다.")

    allowed = export_formats_for_kind(artifact.kind)
    chosen = (fmt or allowed[0]).lower().lstrip(".")
    if chosen not in allowed:
        raise BadRequestError(message=f"지원하지 않는 내보내기 형식입니다: {chosen}")

    raw_bytes = src.read_bytes()
    if artifact.kind == "react" and chosen == "html":
        if rendered is None:
            raise BadRequestError(message="결과물 실행 도구를 불러오지 못했습니다")
        if len(rendered) > _RENDERED_MAX_BYTES or not rendered.lstrip().lower().startswith(
            b"<!doctype html"
        ):
            raise BadRequestError(message="내보낼 HTML이 올바르지 않습니다.")
        out_bytes = rendered
    elif artifact.kind == "markdown" and chosen == "html":
        escaped = html.escape(raw_bytes.decode("utf-8", errors="replace"))
        out_bytes = (
            "<!doctype html><meta charset='utf-8'><title>"
            + html.escape(artifact.title)
            + "</title><pre style='font-family:sans-serif;white-space:pre-wrap'>"
            + escaped
            + "</pre>"
        ).encode("utf-8")
    elif artifact.kind == "mermaid" and chosen == "svg":
        escaped = html.escape(raw_bytes.decode("utf-8", errors="replace"))
        out_bytes = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400">'
            f'<foreignObject width="100%" height="100%"><pre xmlns="http://www.w3.org/1999/xhtml">{escaped}</pre></foreignObject>'
            "</svg>"
        ).encode()
    else:
        out_bytes = raw_bytes

    dl_dir = workspace / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)

    stem = _safe_export_stem(artifact.title)
    desired = f"{stem}.{chosen}"
    if artifact.exported_filename and artifact.exported_filename.endswith(f".{chosen}"):
        target = dl_dir / artifact.exported_filename
    else:
        candidate = desired
        idx = 2
        while (dl_dir / candidate).exists():
            candidate = f"{stem} ({idx}).{chosen}"
            idx += 1
        target = dl_dir / candidate

    target.write_bytes(out_bytes)
    artifact.exported_filename = target.name
    await db.flush()
    return target, target.name
