"""One-use outbound envelopes. All secrets, originals and mappings stay in process RAM."""

import copy
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any

from app.services.protected_runtime.privacy import DocumentVault, ProtectionError


class PreviewExpiredError(ProtectionError):
    code = "PREVIEW_EXPIRED"
    message = "발신 미리보기가 만료되었거나 선택 범위가 바뀌었습니다."


_TTL = 90
_LOCK = threading.Lock()


@dataclass
class _Held:
    identifier: str
    binding: bytes
    vault: DocumentVault
    payload: dict[str, Any]
    deadline: float
    timer: threading.Timer


_held: dict[str, _Held] = {}


def revoke_previews(scope_prefix: str) -> None:
    with _LOCK:
        for scope in [scope for scope in _held if scope.startswith(scope_prefix)]:
            entry = _held.pop(scope)
            entry.timer.cancel()
            entry.vault.close()


def _expire(scope: str, identifier: str) -> None:
    with _LOCK:
        entry = _held.get(scope)
        if entry and entry.identifier == identifier:
            _held.pop(scope)
            entry.vault.close()


def remember(
    scope: str, binding: bytes, vault: DocumentVault, payload: dict[str, Any]
) -> dict[str, Any]:
    identifier = secrets.token_urlsafe(32)
    with _LOCK:
        if not scope or (scope not in _held and len(_held) >= 32):
            vault.close()
            raise ProtectionError(
                message="대기 중인 미리보기가 너무 많습니다. 잠시 후 다시 요청하세요."
            )
        old = _held.pop(scope, None)
        if old:
            old.timer.cancel()
            old.vault.close()
        timer = threading.Timer(_TTL, _expire, args=(scope, identifier))
        timer.daemon = True
        _held[scope] = _Held(identifier, binding, vault, payload, time.monotonic() + _TTL, timer)
        timer.start()
    return {"preview_id": identifier, "expires_in_seconds": _TTL, "payload": copy.deepcopy(payload)}


def consume(scope: str, identifier: str, binding: bytes) -> tuple[DocumentVault, dict[str, Any]]:
    with _LOCK:
        entry = _held.get(scope)
        if entry and secrets.compare_digest(entry.identifier.encode(), identifier.encode()):
            _held.pop(scope)
            entry.timer.cancel()
            if entry.deadline > time.monotonic() and secrets.compare_digest(entry.binding, binding):
                return entry.vault, entry.payload
            entry.vault.close()
    raise PreviewExpiredError()
