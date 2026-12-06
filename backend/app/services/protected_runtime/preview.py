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
from typing import TYPE_CHECKING, Any

from app.services.protected_runtime.privacy import DocumentVault, ProtectionError

if TYPE_CHECKING:
    from app.services.protected_runtime.text_review_experiment import TextReviewDraft


class PreviewExpiredError(ProtectionError):
    code = "PREVIEW_EXPIRED"
    message = "발신 미리보기가 만료되었거나 선택 범위가 바뀌었습니다."


class ReviewConfirmationError(PreviewExpiredError):
    code = "REVIEW_CONFIRMATION_REQUIRED"
    message = (
        "남은 문장 검토 확인과 전송 동의를 같은 미리보기에서 함께 받아야 합니다. "
        "전송 내용을 다시 확인하세요."
    )


@dataclass(frozen=True)
class ReviewConfirmation:
    """The reviewed preview's exact body digest and destination, echoed by the user's client."""

    body_sha256: str
    destination: str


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
    review_required: bool = False

    @property
    def expired(self) -> bool:
        return self.deadline is not None and time.monotonic() >= self.deadline

    def verify_review(self, destination: str, confirmation: ReviewConfirmation | None) -> None:
        """Require the review confirmation for residual free text, bound to these bytes."""
        if confirmation is None:
            if self.review_required:
                raise ReviewConfirmationError()
            return
        digest = hashlib.sha256(self.body).hexdigest().encode()
        if not (
            secrets.compare_digest(digest, confirmation.body_sha256.encode())
            and secrets.compare_digest(destination.encode(), confirmation.destination.encode())
        ):
            raise ReviewConfirmationError()


@dataclass
class _Held:
    identifier: str
    binding: bytes
    item: "Approved | TextReviewDraft | None"
    deadline: float
    timer: threading.Timer

    def close(self) -> None:
        self.timer.cancel()
        if self.item is not None:
            self.item.vault.close()


_held: dict[str, _Held] = {}


def revoke_previews(scope_prefix: str) -> None:
    with _LOCK:
        for scope in [scope for scope in _held if scope.startswith(scope_prefix)]:
            _held.pop(scope).close()


def _expire(scope: str, identifier: str) -> None:
    with _LOCK:
        entry = _held.get(scope)
        if entry and entry.identifier == identifier:
            _held.pop(scope).close()


def _hold(
    scope: str,
    identifier: str,
    binding: bytes,
    item: "Approved | TextReviewDraft",
    deadline: float,
    *,
    claimed_review: str | None = None,
) -> None:
    with _LOCK:
        old = _held.get(scope)
        if claimed_review is not None and (
            old is None
            or old.identifier != claimed_review
            or old.item is not None
            or time.monotonic() >= old.deadline
        ):
            item.vault.close()
            raise PreviewExpiredError()
        if not scope or (old is None and len(_held) >= 32):
            item.vault.close()
            raise ProtectionError(
                message="대기 중인 미리보기가 너무 많습니다. 잠시 후 다시 요청하세요."
            )
        if old is not None:
            old.close()
        timer = threading.Timer(
            max(0, deadline - time.monotonic()), _expire, args=(scope, identifier)
        )
        timer.daemon = True
        _held[scope] = _Held(identifier, binding, item, deadline, timer)
        timer.start()


def remember(
    scope: str,
    binding: bytes,
    vault: DocumentVault,
    body: bytes,
    destination: str,
    *,
    checked_document_digest: bytes | None = None,
    claimed_review: str | None = None,
    review_required: bool = False,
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
    deadline = time.monotonic() + _TTL
    approved = Approved(
        vault,
        payload,
        body,
        consent_binding(destination, body),
        deadline,
        checked_document_digest,
        review_required,
    )
    _hold(scope, identifier, binding, approved, deadline, claimed_review=claimed_review)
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
        if (
            entry
            and isinstance(entry.item, Approved)
            and secrets.compare_digest(entry.identifier.encode(), identifier.encode())
        ):
            _held.pop(scope)
            entry.timer.cancel()
            if not entry.item.expired and secrets.compare_digest(entry.binding, binding):
                return entry.item
            entry.item.vault.close()
    raise PreviewExpiredError()


def remember_review(scope: str, binding: bytes, draft: "TextReviewDraft") -> dict[str, Any]:
    identifier = secrets.token_urlsafe(32)
    _hold(scope, identifier, binding, draft, time.monotonic() + _TTL)
    return {
        "kind": "text-review",
        "review_id": identifier,
        "expires_in_seconds": _TTL,
        "segments": draft.readers,
    }


def claim_review(scope: str, identifier: str, binding: bytes) -> "TextReviewDraft":
    with _LOCK:
        entry = _held.get(scope)
        if (
            entry
            and entry.item is not None
            and not isinstance(entry.item, Approved)
            and secrets.compare_digest(entry.identifier.encode(), identifier.encode())
        ):
            if time.monotonic() >= entry.deadline or not secrets.compare_digest(
                entry.binding, binding
            ):
                _held.pop(scope).close()
                raise PreviewExpiredError()
            draft, entry.item = entry.item, None
            return draft
    raise PreviewExpiredError()


def discard_review_claim(scope: str, identifier: str) -> None:
    with _LOCK:
        entry = _held.get(scope)
        if entry and entry.identifier == identifier and entry.item is None:
            _held.pop(scope).close()
