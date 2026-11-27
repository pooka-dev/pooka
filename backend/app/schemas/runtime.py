from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CliEngine = Literal["codex", "claude"]
CliEffort = Literal["low", "medium", "high"]


class CliPreferencesRead(BaseModel):
    engine: CliEngine
    effort: CliEffort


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
