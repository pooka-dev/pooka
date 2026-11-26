"""Entity resolution for document rows: verified identifiers link, labels only suggest.

The resolver is pure and local. It never calls a model or another service, and it never links a
mention by its label alone: two vendors may share a name (`가상거래처` V-001 and V-099).
"""

import unicodedata
from dataclasses import dataclass
from typing import Literal

from app.services.protected_runtime.privacy import canonical_key


def label_key(text: str | None) -> str | None:
    """Compare labels independent of width, case and spacing. An empty label is no label."""
    if text is None:
        return None
    return canonical_key(text, "") or None


def identifier_key(text: str | None) -> str | None:
    """Identifiers ignore width and spaces but keep their case. An empty identifier is missing."""
    if text is None:
        return None
    return "".join(unicodedata.normalize("NFKC", text).split()) or None


@dataclass(frozen=True)
class RegistryRow:
    identifier: str
    label: str


@dataclass(frozen=True)
class Resolution:
    """`OK` links `entity_id`; `REVIEW_REQUIRED` lists label candidates; `DISTINCT` has neither."""

    outcome: Literal["OK", "REVIEW_REQUIRED", "DISTINCT"]
    original: str
    entity_id: str | None
    candidates: tuple[str, ...]

    @property
    def automatic_links(self) -> int:
        return int(self.outcome == "OK")


def resolve_entity(
    original: str, verified_identifier: str | None, registry: list[RegistryRow]
) -> Resolution:
    """Resolve one mention against the registry rows of its scope (one room).

    A verified identifier that names exactly one registry row links automatically. Otherwise rows
    whose label matches the mention become candidates, sorted by identifier, for the user to pick.
    """
    wanted = identifier_key(verified_identifier)
    if wanted is not None:
        linked = {row.identifier for row in registry if identifier_key(row.identifier) == wanted}
        if len(linked) == 1:
            return Resolution("OK", original, linked.pop(), ())
    label = label_key(original)
    candidates = tuple(
        sorted({row.identifier for row in registry if label and label_key(row.label) == label})
    )
    if candidates:
        return Resolution("REVIEW_REQUIRED", original, None, candidates)
    return Resolution("DISTINCT", original, None, ())
