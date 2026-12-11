"""Encrypted per-room chat pseudonym vault (PD-20, PD-29).

Stored in ``room_chat_pseudonym_vaults`` separately from ADR 0008 ``file_pseudonym_vaults``
using an isolated cryptographic domain separator so chat tokens stay consistent across
turns and runner switches while remaining strictly isolated per conversation.
"""

import base64
import hmac
import json
import os
import secrets
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.models.conversation import Conversation
from app.repositories import extensions as ext_repo
from app.services.protected_runtime.privacy import DocumentVault

if os.environ.get("POOKA_BUNDLED_VEILKIT") == "1":
    from veilkit._keyset_crypto import _KEY_SALT_BYTES, _KeysetCipher
else:
    from app.services.pii._veilkit_keyset_crypto import _KEY_SALT_BYTES, _KeysetCipher

_PREFIX = "enc:chat-vault-v1:"
_DOMAIN = b"pooka/chat-pseudonym-vault/v1"
_MAX_CIPHERTEXT = 4 * 1024 * 1024


def _cipher(secret: str, salt: bytes) -> _KeysetCipher:
    key = hmac.digest(secret.encode(), _DOMAIN, "sha256")
    return _KeysetCipher(key, salt, namespace=_DOMAIN)


def _keyset_id(room: UUID, revision: int) -> str:
    return f"chat:{room.hex}:{revision}"


def seal_room_vault_state(
    state: dict[str, Any], *, room: UUID, revision: int, secret: str | None = None
) -> str:
    key_secret = secret if secret is not None else settings.SECRET_KEY
    salt = secrets.token_bytes(_KEY_SALT_BYTES)
    payload_json = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    try:
        raw = _cipher(key_secret, salt).seal(_keyset_id(room, revision), ((1, payload_json),))
    except ValueError:
        raise BadRequestError(message="이 방의 가명 대응표를 저장할 수 없습니다.") from None
    ciphertext = _PREFIX + base64.b64encode(salt + raw).decode("ascii")
    if len(ciphertext) > _MAX_CIPHERTEXT:
        raise BadRequestError(message="이 방의 가명 대응표가 저장 한도를 넘습니다.")
    return ciphertext


def open_room_vault_state(
    ciphertext: str, *, room: UUID, revision: int, secret: str | None = None
) -> dict[str, Any]:
    key_secret = secret if secret is not None else settings.SECRET_KEY
    try:
        if not ciphertext.startswith(_PREFIX) or len(ciphertext) > _MAX_CIPHERTEXT:
            raise ValueError
        data = base64.b64decode(ciphertext.removeprefix(_PREFIX), validate=True)
        salt, payload = data[:_KEY_SALT_BYTES], data[_KEY_SALT_BYTES:]
        records = list(_cipher(key_secret, salt).open(_keyset_id(room, revision), payload))
        if len(records) != 1:
            raise ValueError
        parsed = json.loads(records[0][1])
        if (
            not isinstance(parsed, dict)
            or not isinstance(parsed.get("scope"), str)
            or not isinstance(parsed.get("entries"), list)
            or not isinstance(parsed.get("counts"), dict)
        ):
            raise ValueError
        return parsed
    except Exception:
        raise BadRequestError(
            message="이 방의 가명 대응표를 열 수 없습니다. 앱 저장소를 확인하세요."
        ) from None


async def load_room_chat_vault(db: AsyncSession, *, room: UUID, vault: DocumentVault) -> int:
    """Load persisted mappings for ``room`` into ``vault``. Returns current revision (0 if new)."""
    row = await ext_repo.get_room_vault(db, conversation_id=room)
    if row is None:
        return 0
    state = open_room_vault_state(row.ciphertext, room=room, revision=row.revision)
    vault.load_room_state(
        scope=state["scope"],
        entries=state["entries"],
        counts=state["counts"],
    )
    return row.revision


async def save_room_chat_vault(
    db: AsyncSession, *, room: UUID, vault: DocumentVault, current_revision: int
) -> int:
    """Persist ``vault`` mappings for ``room`` if any tokens exist, merging if a newer revision exists."""
    state = vault.export_room_state()
    if not state["entries"]:
        return current_revision
    if await db.get(Conversation, room) is None:
        return current_revision
    existing_row = await ext_repo.get_room_vault(db, conversation_id=room)
    base_revision = current_revision
    if existing_row is not None and (
        existing_row.revision > current_revision or current_revision == 0
    ):
        base_revision = max(existing_row.revision, current_revision)
        try:
            prior = open_room_vault_state(
                existing_row.ciphertext, room=room, revision=existing_row.revision
            )
            known_tokens = {str(e["token"]) for e in state["entries"]}
            merged_entries = list(prior.get("entries", []))
            prior_tokens = {str(e["token"]) for e in merged_entries}
            for entry in state["entries"]:
                if str(entry["token"]) not in prior_tokens:
                    merged_entries.append(entry)
            merged_counts = dict(prior.get("counts", {}))
            for k, v in state.get("counts", {}).items():
                merged_counts[k] = max(int(merged_counts.get(k, 0)), int(v))
            state = {
                "scope": prior.get("scope") or state["scope"],
                "entries": merged_entries,
                "counts": merged_counts,
            }
            if not known_tokens and not merged_entries:
                return base_revision
        except BadRequestError:
            pass
    next_revision = base_revision + 1
    ciphertext = seal_room_vault_state(state, room=room, revision=next_revision)
    await ext_repo.upsert_room_vault(
        db, conversation_id=room, revision=next_revision, ciphertext=ciphertext
    )
    return next_revision


async def list_room_pseudonym_entries(db: AsyncSession, *, room: UUID) -> list[dict[str, str]]:
    """Return ``[{token, original, kind}]`` for PD-20 pseudonym hover preview (empty for legacy rooms)."""
    row = await ext_repo.get_room_vault(db, conversation_id=room)
    if row is None:
        return []
    state = open_room_vault_state(row.ciphertext, room=room, revision=row.revision)
    return [
        {
            "token": str(entry["token"]),
            "original": str(entry["original"]),
            "kind": str(entry["kind"]),
        }
        for entry in state["entries"]
    ]


async def room_known_values(db: AsyncSession, *, room: UUID) -> list[str] | None:
    """Real values this chat already masks: vault originals and registered aliases.

    Used to keep them out of anything POOKA writes to disk, such as the folder name (PD-37).
    Returns None when the vault cannot be read, so callers write no name from text.
    """
    from app.services.protected_runtime.preferences import room_dictionary

    values: list[str] = []
    row = await ext_repo.get_room_vault(db, conversation_id=room)
    if row is not None:
        try:
            entries: Any = open_room_vault_state(
                row.ciphertext, room=room, revision=row.revision
            ).get("entries")
        except (BadRequestError, ValueError):
            return None
        values.extend(
            str(entry["original"])
            for entry in (entries if isinstance(entries, list) else [])
            if isinstance(entry, dict) and entry.get("original")
        )
    terms, aliases = await room_dictionary(db, room)
    values.extend(terms)
    values.extend(aliases.values())
    return values
