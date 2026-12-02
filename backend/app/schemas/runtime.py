from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CliEngine = Literal["codex", "claude", "agy"]
CliEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
CliModelId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]


class CliPreferencesRead(BaseModel):
    engine: CliEngine
    effort: CliEffort
    model: CliModelId | None = Field(default=None, exclude_if=lambda value: value is None)


class CliPreferencesUpdate(CliPreferencesRead):
    model_config = ConfigDict(extra="forbid", strict=True)


class CliTranscriptRead(BaseModel):
    messages: list[dict[str, str]]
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


class CliAccountStatus(BaseModel):
    engine: CliEngine
    state: Literal["idle", "waiting", "connected", "failed"]
    url: str | None = None
    detail: str | None = None


class CliLoginCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=512)
