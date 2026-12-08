from app.services.protected_runtime.api_runners import connect as connect_api_key
from app.services.protected_runtime.api_runners import disconnect as disconnect_api_key
from app.services.protected_runtime.cli import CliRequest, cli_history, recent_cli_turns, stream_cli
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
    read_local_model,
    read_priorities,
    room_dictionary,
    save_alias,
    save_cli_preferences,
    save_default_model,
    save_local_model,
    update_priority,
)
from app.services.protected_runtime.preview import (
    PreviewExpiredError,
    ReviewConfirmation,
    ReviewConfirmationError,
)
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, alias_candidates
from app.services.protected_runtime.session_view import forget_room, run_feed

__all__ = [
    "DEFAULT_TARGET_TEXT",
    "DOCUMENT_INSTRUCTION",
    "AliasChoice",
    "CliAccountService",
    "CliRequest",
    "DoctorReport",
    "DocumentVault",
    "KnownValueError",
    "LocalModelConfig",
    "PreviewExpiredError",
    "PriorityUpdate",
    "ProtectionError",
    "ReviewConfirmation",
    "ReviewConfirmationError",
    "TargetField",
    "alias_candidates",
    "check_cli",
    "cli_history",
    "connect_api_key",
    "disconnect_api_key",
    "discover",
    "forget_alias",
    "forget_room",
    "open_installer",
    "preview_protected_document",
    "probe_models",
    "read_aliases",
    "read_cli_preferences",
    "read_default_models",
    "read_local_model",
    "read_priorities",
    "recent_cli_turns",
    "room_dictionary",
    "run_feed",
    "run_protected_document",
    "save_alias",
    "save_cli_preferences",
    "save_default_model",
    "save_local_model",
    "stop_cli_logins",
    "stream_cli",
    "token_usage_totals",
    "until_disconnect",
    "update_priority",
]
