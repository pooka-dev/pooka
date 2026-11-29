"""One-use outbound envelopes. All secrets, originals and mappings stay in process RAM.

A preview stores the request bytes serialized once by the caller. Consent covers exactly those
bytes for one endpoint: :func:`consent_binding` is checked again with the endpoint resolved at
send time, and the same bytes go on the wire.
"""

import hashlib
import json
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


def consent_binding(destination: str, body: bytes) -> bytes:
    """Bind consent to these exact request bytes for this endpoint URL."""
    return hashlib.sha256(destination.encode() + b"\0" + body).digest()


def verify_consent(destination: str, body: bytes, consent: bytes) -> None:
    """Reject a changed endpoint or changed bytes before any network call."""
    if not secrets.compare_digest(consent_binding(destination, body), consent):
        raise PreviewExpiredError()


@dataclass(frozen=True)
class Approved:
    """A consumed preview: its run vault, the shown payload and the exact bytes it binds."""

    vault: DocumentVault
    payload: dict[str, Any]
    body: bytes
    consent: bytes
    deadline: float | None = None
    checked_document_digest: bytes | None = None

    @property
    def expired(self) -> bool:
        return self.deadline is not None and time.monotonic() >= self.deadline


@dataclass
class _Held:
    identifier: str
    binding: bytes
    approved: Approved
    timer: threading.Timer


_held: dict[str, _Held] = {}


def revoke_previews(scope_prefix: str) -> None:
    with _LOCK:
        for scope in [scope for scope in _held if scope.startswith(scope_prefix)]:
            entry = _held.pop(scope)
            entry.timer.cancel()
            entry.approved.vault.close()


def _expire(scope: str, identifier: str) -> None:
    with _LOCK:
        entry = _held.get(scope)
        if entry and entry.identifier == identifier:
            _held.pop(scope)
            entry.approved.vault.close()


def remember(
    scope: str,
    binding: bytes,
    vault: DocumentVault,
    body: bytes,
    destination: str,
    *,
    checked_document_digest: bytes | None = None,
) -> dict[str, Any]:
    """Hold one preview per scope. The response shows the bytes that a consent will send."""
    try:
        text = body.decode("utf-8")
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        vault.close()
        raise ProtectionError(message="발신 본문을 확인할 수 없습니다.") from None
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
            old.approved.vault.close()
        timer = threading.Timer(_TTL, _expire, args=(scope, identifier))
        timer.daemon = True
        approved = Approved(
            vault,
            payload,
            body,
            consent_binding(destination, body),
            time.monotonic() + _TTL,
            checked_document_digest,
        )
        _held[scope] = _Held(identifier, binding, approved, timer)
        timer.start()
    return {
        "preview_id": identifier,
        "expires_in_seconds": _TTL,
        "payload": json.loads(text),
        "destination": destination,
        "body": text,
        "body_sha256": hashlib.sha256(body).hexdigest(),
        "body_bytes": len(body),
    }


def consume(scope: str, identifier: str, binding: bytes) -> Approved:
    with _LOCK:
        entry = _held.get(scope)
        if entry and secrets.compare_digest(entry.identifier.encode(), identifier.encode()):
            _held.pop(scope)
            entry.timer.cancel()
            if not entry.approved.expired and secrets.compare_digest(entry.binding, binding):
                return entry.approved
            entry.approved.vault.close()
    raise PreviewExpiredError()
