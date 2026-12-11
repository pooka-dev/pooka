"""Shown names for connectors that report their own name (PD-35, PD-46, PD-47)."""

import json
import unicodedata
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import extensions as ext_repo

# Bundled tool names a connector must not imitate on an approval card.
RESERVED_NAMES = (
    "브라우저",
    "POOKA 브라우저",
    "Browser",
    "워크스페이스",
    "결과물",
    "AI가 만든 화면",
    "OfficeCLI",
    "kordoc",
    "푸카",
)


def unique_connector_name(candidate: str, taken: Iterable[str]) -> str:
    """``candidate`` with ` (n)` added when it matches a bundled or another connector's name,
    or contains "pooka" in any case."""

    def key(name: str) -> str:
        return unicodedata.normalize("NFKC", name).casefold().strip()

    used = {key(name) for name in (*RESERVED_NAMES, *taken) if name}
    clean = candidate.strip()
    if key(clean) not in used and "pooka" not in key(clean):
        return clean
    index = 2
    while key(f"{clean} ({index})") in used:
        index += 1
    return f"{clean} ({index})"


async def record_connector_server_name(
    db: AsyncSession, *, owner: UUID, extension_id: UUID, reported: str | None
) -> str | None:
    """After a connector's first successful call, show the name its server reported (PD-47).

    Returns the shown name, or None when nothing changed.
    """
    row = await ext_repo.get_installed_extension(db, extension_id=extension_id)
    if row is None or row.user_id != owner or row.name_from_server:
        return None
    candidate = reported or row.server_name
    if not candidate:
        return None
    others = await ext_repo.list_connector_names(db, user_id=owner, exclude_id=extension_id)
    row.server_name = candidate
    row.name = unique_connector_name(candidate, others)
    row.name_from_server = True
    await db.flush()
    return row.name


async def record_connector_probe(
    db: AsyncSession,
    *,
    owner: UUID,
    extension_id: UUID,
    tools_meta: list[dict[str, Any]],
    server_name: str | None,
    apply_server_name: bool = False,
) -> str | None:
    """Persist discovered tools and optional server name in a short transaction (PD-47)."""
    row = await ext_repo.get_installed_extension(db, extension_id=extension_id)
    if row is None or row.user_id != owner:
        return None
    if tools_meta:
        row.tools_json = json.dumps(tools_meta, ensure_ascii=False)
    row.auth_state = "ready"
    if server_name and not row.server_name:
        row.server_name = server_name
    shown: str | None = None
    if apply_server_name:
        shown = await record_connector_server_name(
            db, owner=owner, extension_id=extension_id, reported=server_name
        )
    else:
        await db.flush()
    return shown or row.name


async def connector_names(db: AsyncSession, *, user_id: UUID) -> list[str]:
    """Shown names of the user's connectors, including rows added earlier in this session."""
    await db.flush()
    return await ext_repo.list_connector_names(db, user_id=user_id)
