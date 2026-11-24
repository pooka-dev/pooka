"""Personal-data pseudonymisation for the agent (see docs/integration.md).

Tiers (``PII_MODE``): ``off`` · ``rules`` (regex + checksums, no model) ·
``local`` (rules + a local OpenAI-compatible model for names/addresses/orgs).
"""

from app.services.pii.guard import PiiGuard, PiiUnavailableError, StreamUnmasker, build_guard
from app.services.pii.rules import Match, detect
from app.services.pii.vault import TOKEN_RE, PiiVault

__all__ = [
    "TOKEN_RE",
    "Match",
    "PiiGuard",
    "PiiUnavailableError",
    "PiiVault",
    "StreamUnmasker",
    "build_guard",
    "detect",
]
