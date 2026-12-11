"""Protected runtime facade with lazy attribute re-exports to keep startup RSS lean."""

# ruff: noqa: F401 - TYPE_CHECKING re-exports resolved lazily via __getattr__
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.protected_runtime import runner_accounts as runner_accounts
    from app.services.protected_runtime.api_runners import connect as connect_api_key
    from app.services.protected_runtime.api_runners import disconnect as disconnect_api_key
    from app.services.protected_runtime.cli import (
        CliRequest,
        cli_history,
        recent_cli_turns,
        stream_cli,
    )
    from app.services.protected_runtime.cli_account import (
        CliAccountService,
        open_installer,
        stop_cli_logins,
    )
    from app.services.protected_runtime.connection import LocalModelConfig, until_disconnect
    from app.services.protected_runtime.doctor import DoctorReport, check_cli, discover
    from app.services.protected_runtime.engines import (
        DEFAULT_TARGET_TEXT,
        DOCUMENT_INSTRUCTION,
        TargetField,
        preview_protected_document,
        run_protected_document,
    )
    from app.services.protected_runtime.masking_preview import preview_masking
    from app.services.protected_runtime.outbound_guard import KnownValueError
    from app.services.protected_runtime.persistence import token_usage_totals
    from app.services.protected_runtime.preferences import (
        AliasChoice,
        PriorityUpdate,
        forget_alias,
        probe_models,
        read_aliases,
        read_cli_preferences,
        read_default_models,
        read_extension_settings,
        read_local_model,
        read_priorities,
        room_dictionary,
        save_alias,
        save_cli_preferences,
        save_default_model,
        save_local_model,
        update_extension_settings,
        update_priority,
    )
    from app.services.protected_runtime.preview import (
        PreviewExpiredError,
        ReviewConfirmation,
        ReviewConfirmationError,
    )
    from app.services.protected_runtime.privacy import (
        DocumentVault,
        ProtectionError,
        alias_candidates,
    )
    from app.services.protected_runtime.room_vault import (
        list_room_pseudonym_entries,
        load_room_chat_vault,
        save_room_chat_vault,
    )
    from app.services.protected_runtime.session_view import forget_room, run_feed

_EXPORTS: dict[str, tuple[str, str]] = {
    "connect_api_key": ("api_runners", "connect"),
    "disconnect_api_key": ("api_runners", "disconnect"),
    "CliRequest": ("cli", "CliRequest"),
    "cli_history": ("cli", "cli_history"),
    "recent_cli_turns": ("cli", "recent_cli_turns"),
    "stream_cli": ("cli", "stream_cli"),
    "CliAccountService": ("cli_account", "CliAccountService"),
    "open_installer": ("cli_account", "open_installer"),
    "stop_cli_logins": ("cli_account", "stop_cli_logins"),
    "LocalModelConfig": ("connection", "LocalModelConfig"),
    "until_disconnect": ("connection", "until_disconnect"),
    "DoctorReport": ("doctor", "DoctorReport"),
    "check_cli": ("doctor", "check_cli"),
    "discover": ("doctor", "discover"),
    "DEFAULT_TARGET_TEXT": ("engines", "DEFAULT_TARGET_TEXT"),
    "DOCUMENT_INSTRUCTION": ("engines", "DOCUMENT_INSTRUCTION"),
    "TargetField": ("engines", "TargetField"),
    "preview_protected_document": ("engines", "preview_protected_document"),
    "run_protected_document": ("engines", "run_protected_document"),
    "preview_masking": ("masking_preview", "preview_masking"),
    "KnownValueError": ("outbound_guard", "KnownValueError"),
    "token_usage_totals": ("persistence", "token_usage_totals"),
    "AliasChoice": ("preferences", "AliasChoice"),
    "PriorityUpdate": ("preferences", "PriorityUpdate"),
    "forget_alias": ("preferences", "forget_alias"),
    "probe_models": ("preferences", "probe_models"),
    "read_aliases": ("preferences", "read_aliases"),
    "read_cli_preferences": ("preferences", "read_cli_preferences"),
    "read_default_models": ("preferences", "read_default_models"),
    "read_extension_settings": ("preferences", "read_extension_settings"),
    "read_local_model": ("preferences", "read_local_model"),
    "read_priorities": ("preferences", "read_priorities"),
    "room_dictionary": ("preferences", "room_dictionary"),
    "save_alias": ("preferences", "save_alias"),
    "save_cli_preferences": ("preferences", "save_cli_preferences"),
    "save_default_model": ("preferences", "save_default_model"),
    "save_local_model": ("preferences", "save_local_model"),
    "update_extension_settings": ("preferences", "update_extension_settings"),
    "update_priority": ("preferences", "update_priority"),
    "list_room_pseudonym_entries": ("room_vault", "list_room_pseudonym_entries"),
    "load_room_chat_vault": ("room_vault", "load_room_chat_vault"),
    "save_room_chat_vault": ("room_vault", "save_room_chat_vault"),
    "PreviewExpiredError": ("preview", "PreviewExpiredError"),
    "ReviewConfirmation": ("preview", "ReviewConfirmation"),
    "ReviewConfirmationError": ("preview", "ReviewConfirmationError"),
    "DocumentVault": ("privacy", "DocumentVault"),
    "ProtectionError": ("privacy", "ProtectionError"),
    "alias_candidates": ("privacy", "alias_candidates"),
    "forget_room": ("session_view", "forget_room"),
    "run_feed": ("session_view", "run_feed"),
}

_SUBMODULES = frozenset({"runner_accounts"})

__all__ = sorted([*_EXPORTS, *_SUBMODULES])


def __getattr__(name: str) -> Any:
    if name in _SUBMODULES:
        module = import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    target = _EXPORTS.get(name)
    if target is not None:
        module_name, attr_name = target
        module = import_module(f"{__name__}.{module_name}")
        value = getattr(module, attr_name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
