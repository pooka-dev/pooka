"""Local masking, run-scoped tokens and restoration for protected execution."""

from pipeline.privacy.document import (
    HEADERS,
    KIND_CODES,
    TOKEN,
    DocumentVault,
    ProtectionError,
    RestoredStream,
    alias_candidates,
    canonical_key,
    kind_code,
    token_parts,
    token_shaped,
)
from pipeline.privacy.rules import Match, detect

__all__ = [
    "HEADERS",
    "KIND_CODES",
    "TOKEN",
    "DocumentVault",
    "Match",
    "ProtectionError",
    "RestoredStream",
    "alias_candidates",
    "canonical_key",
    "detect",
    "kind_code",
    "token_parts",
    "token_shaped",
]
