from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CliEngine = Literal["codex", "claude", "agy"]
# Chat runners that call a provider with the user's own API key (ADR 0028).
ApiEngine = Literal["anthropic", "openai", "google"]
API_ENGINES: tuple[ApiEngine, ...] = get_args(ApiEngine)
ChatEngine = Literal["codex", "claude", "agy", "anthropic", "openai", "google"]
CliEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
CliModelId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]


class CliPreferencesRead(BaseModel):
    engine: ChatEngine
    effort: CliEffort
    model: CliModelId | None = Field(default=None, exclude_if=lambda value: value is None)
    permission_level: int | None = Field(
        default=None, ge=1, le=5, exclude_if=lambda value: value is None
    )


class CliPreferencesUpdate(CliPreferencesRead):
    model_config = ConfigDict(extra="forbid", strict=True)


ALLOWED_FILES_LIMIT_BYTES: tuple[int, ...] = (
    2_000_000_000,
    5_000_000_000,
    10_000_000_000,
    20_000_000_000,
    50_000_000_000,
)


class WorkspaceNoticeRead(BaseModel):
    cleaned: int = 0
    failed: int = 0


class ExtensionSettingsRead(BaseModel):
    default_permission_level: int = Field(default=3, ge=1, le=5)
    pseudonym_preview_enabled: bool = True
    trusted_connectors: list[str] = Field(default_factory=list)
    disabled_extensions: list[str] = Field(default_factory=list)
    dismissed_discoveries: list[str] = Field(default_factory=list)
    default_workspace_path: str | None = None
    files_limit_bytes: int = 10_000_000_000
    discovery_failures: dict[str, str] = Field(default_factory=dict)
    workspace_notice: WorkspaceNoticeRead | None = None


class ExtensionSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_permission_level: int | None = Field(default=None, ge=1, le=5)
    pseudonym_preview_enabled: bool | None = None
    trusted_connectors: list[str] | None = None
    disabled_extensions: list[str] | None = None
    dismissed_discoveries: list[str] | None = None
    default_workspace_path: str | None = Field(default=None, max_length=1024)
    reset_default_workspace_path: bool = False
    files_limit_bytes: int | None = None
    ack_workspace_notice: bool = False


class PseudonymEntryRead(BaseModel):
    token: str
    original: str
    kind: str


class RoomPseudonymMapRead(BaseModel):
    enabled: bool
    entries: list[PseudonymEntryRead] = Field(default_factory=list)


class DefaultModelChoice(BaseModel):
    """A runner's default model; None goes back to the automatic choice."""

    model_config = ConfigDict(extra="forbid")
    model: CliModelId | None = None


class TokenUsageRead(BaseModel):
    """Tokens one API runner turn used, as the provider reported them.

    `input_tokens` includes cached input on every provider and `output_tokens` includes
    reasoning, so `total_tokens` is their sum.
    """

    engine: ApiEngine
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class TokenUsageTotal(BaseModel):
    engine: ApiEngine
    turns: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int


class TokenUsageList(BaseModel):
    items: list[TokenUsageTotal]
    total: int


class CliMessageRead(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    started_at: str | None = Field(default=None, exclude_if=lambda value: value is None)
    usage: TokenUsageRead | None = Field(default=None, exclude_if=lambda value: value is None)


class CliTranscriptRead(BaseModel):
    messages: list[CliMessageRead]
    preferences: CliPreferencesRead | None


class AliasChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alias: str = Field(min_length=1, max_length=256)
    canonical: str = Field(min_length=1, max_length=256)
    kind: Literal["ORG", "PER", "ADDR", "TERM"] = "ORG"


class WebSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=2048)


WebSourceStatus = Literal[
    "COLLECTED",
    "WAITING_AUTH",
    "WAITING_CAPTCHA",
    "BROWSER_MISSING",
    "CHROME_MISSING",
    "INCOMPLETE",
    "BROWSER_ERROR",
]


# Why a read stopped, when the browser said so. Codes only; details stay in the local log.
WebSourceReason = Literal[
    "timeout", "browser_unreachable", "no_profile", "browser_start", "browser_prompt", "moved"
]


class WebSourceRead(BaseModel):
    status: WebSourceStatus
    url: str
    browser: Literal["ego-lite", "chrome"]
    text: str | None = None
    truncated: bool = False
    reason: WebSourceReason | None = None
    # The browser tab handed to the user for a sign-in, so the next read reuses it.
    resume: tuple[UUID, int] | None = Field(default=None, exclude=True)
    # How far a runner's approved browser actions got: `done`, and `failed` with `reason`.
    actions: dict[str, int | str] | None = Field(default=None, exclude=True)


class CliAccountStatus(BaseModel):
    engine: CliEngine
    state: Literal["idle", "waiting", "connected", "failed"]
    # The added account this sign-in belongs to; None is the system default.
    account: str | None = None
    url: str | None = None
    detail: str | None = None


class ApiKeyStatus(BaseModel):
    engine: ApiEngine
    connected: bool
    # The provider refused the saved key when its models were listed.
    rejected: bool = False
    # The key's last four characters. The key itself is never returned.
    hint: str | None = None
    models: list[str] | None = None


class ApiKeyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Unconstrained here: a failed constraint would echo the key in the 422 body. The service checks it.
    key: str = Field(repr=False)
    verify: bool = True


class CliLoginCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Antigravity also takes the full address of the page the sign-in lands on.
    code: str = Field(min_length=1, max_length=2048)
