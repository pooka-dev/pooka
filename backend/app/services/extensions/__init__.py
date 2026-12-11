"""Extensions discovery and keychain-backed secret helpers (Phase 3-4)."""

from app.services.extensions.discovery import DiscoveredItem, discover_cli_extensions
from app.services.extensions.naming import (
    connector_names,
    record_connector_probe,
    record_connector_server_name,
    unique_connector_name,
)
from app.services.extensions.secrets import (
    delete_connector_secrets,
    get_connector_secrets,
    has_connector_secrets,
    set_connector_secrets,
)

__all__ = [
    "DiscoveredItem",
    "connector_names",
    "delete_connector_secrets",
    "discover_cli_extensions",
    "get_connector_secrets",
    "has_connector_secrets",
    "record_connector_probe",
    "record_connector_server_name",
    "set_connector_secrets",
    "unique_connector_name",
]
