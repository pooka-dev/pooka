"""Extensions discovery and keychain-backed secret helpers (Phase 3-4)."""

from app.services.extensions.discovery import DiscoveredItem, discover_cli_extensions
from app.services.extensions.secrets import (
    delete_connector_secrets,
    get_connector_secrets,
    has_connector_secrets,
    set_connector_secrets,
)

__all__ = [
    "DiscoveredItem",
    "delete_connector_secrets",
    "discover_cli_extensions",
    "get_connector_secrets",
    "has_connector_secrets",
    "set_connector_secrets",
]
