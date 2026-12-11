"""Database models."""

# ruff: noqa: I001, RUF022 - Imports structured for Jinja2 template conditionals
from app.db.models.user import User
from app.db.models.conversation import Conversation, Message, ToolCall
from app.db.models.chat_file import ChatFile
from app.db.models.message_rating import MessageRating
from app.db.models.conversation_share import ConversationShare
from app.db.models.user_slash_command import UserSlashCommand

from app.db.models.document import DocumentRun, WorkbookHead
from app.db.models.monitor import MonitorRule, MonitorRun
from app.db.models.file_pseudonym import FilePseudonymVault
from app.db.models.artifacts import Artifact, ArtifactVersion
from app.db.models.extensions import RoomChatPseudonymVault, UserExtensionSettings
from app.db.models.installed_extensions import InstalledExtension
from app.db.models.protected_runtime import (
    ApiTurnUsage,
    CliTurn,
    RoomAlias,
    RoomCliPreferences,
    RuntimeDefaultModel,
    RuntimeLocalModel,
    RuntimePriority,
)

__all__ = [
    "User",
    "Conversation",
    "Message",
    "ToolCall",
    "ChatFile",
    "MessageRating",
    "ConversationShare",
    "UserSlashCommand",
    "DocumentRun",
    "WorkbookHead",
    "MonitorRule",
    "MonitorRun",
    "FilePseudonymVault",
    "Artifact",
    "ArtifactVersion",
    "RoomChatPseudonymVault",
    "UserExtensionSettings",
    "InstalledExtension",
    "ApiTurnUsage",
    "CliTurn",
    "RoomAlias",
    "RoomCliPreferences",
    "RuntimeDefaultModel",
    "RuntimeLocalModel",
    "RuntimePriority",
]
