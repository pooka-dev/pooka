"""In-memory connector credentials hydrated by the desktop OS keychain (Phase 3, PD-06).

Credentials are NEVER persisted plaintext in SQLite and NEVER passed to CLI child envs.
"""

from uuid import UUID

# Keyed by (user_id, connector_slug) -> {ENV_KEY: secret_value}
_SECRETS: dict[tuple[UUID | None, str], dict[str, str]] = {}


def set_connector_secrets(
    connector_slug: str, secrets_map: dict[str, str], *, user_id: UUID | None = None
) -> None:
    clean = {
        str(k).strip(): str(v)
        for k, v in secrets_map.items()
        if isinstance(k, str) and k.strip() and isinstance(v, str)
    }
    _SECRETS[(user_id, connector_slug)] = clean


def get_connector_secrets(connector_slug: str, *, user_id: UUID | None = None) -> dict[str, str]:
    found = _SECRETS.get((user_id, connector_slug))
    if found is not None:
        return dict(found)
    fallback = _SECRETS.get((None, connector_slug))
    return dict(fallback) if fallback is not None else {}


def delete_connector_secrets(connector_slug: str, *, user_id: UUID | None = None) -> None:
    _SECRETS.pop((user_id, connector_slug), None)
    if user_id is None:
        _SECRETS.pop((None, connector_slug), None)


def has_connector_secrets(
    connector_slug: str, required_keys: list[str], *, user_id: UUID | None = None
) -> bool:
    if not required_keys:
        return True
    stored = get_connector_secrets(connector_slug, user_id=user_id)
    return all(bool(stored.get(k)) for k in required_keys)
