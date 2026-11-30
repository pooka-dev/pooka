"""Translate local vault failures to the application's protected runtime errors."""

import secrets

from app.core.exceptions import ValidationError
from pipeline.privacy import (
    HEADERS,
    KIND_CODES,
    TOKEN,
    RestoredStream,
    alias_candidates,
    canonical_key,
    kind_code,
    token_parts,
    token_shaped,
)
from pipeline.privacy import (
    DocumentVault as LocalDocumentVault,
)
from pipeline.privacy import (
    ProtectionError as LocalProtectionError,
)

__all__ = [
    "HEADERS",
    "KIND_CODES",
    "TOKEN",
    "DocumentVault",
    "ProtectionError",
    "RestoredStream",
    "alias_candidates",
    "canonical_key",
    "kind_code",
    "token_parts",
    "token_shaped",
]


class ProtectionError(ValidationError):
    message = LocalProtectionError.message
    code = LocalProtectionError.code


class EmptyProtectionTermError(ProtectionError):
    pass


class DocumentVault(LocalDocumentVault):
    _protection_error = ProtectionError
    _empty_term_error = EmptyProtectionTermError

    def protection_snapshot(self) -> tuple[set[str], dict[str, str]]:
        self._check()
        return set(self._terms), self._values.copy()

    def issue_review_token(self, kind: str, original: str) -> str:
        self._check()
        return self._issue_token(kind, original)

    @staticmethod
    def _new_scope() -> str:
        return secrets.token_hex(6)
