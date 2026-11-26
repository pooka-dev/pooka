"""User-controlled read scope and recurrence for a single room."""

import re
from datetime import datetime
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

Name = Annotated[str, Field(min_length=1, max_length=120)]
Selector = Annotated[str, Field(min_length=1, max_length=200)]
# Opaque label for the signed-in account, chosen by the agent or user. The product only compares
# it for equality; it never parses page content or credentials to derive it.
Account = Annotated[str, Field(min_length=1, max_length=120)]
Minutes = Annotated[int, Field(ge=1, le=525600)]


class ResponseScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, Field(pattern=r"^/[a-zA-Z0-9_./-]{1,199}$")]
    field: Annotated[
        str, Field(pattern=r"^[a-zA-Z0-9_]+(\[\])?(\.[a-zA-Z0-9_]+(\[\])?){0,4}$", max_length=120)
    ]

    @field_validator("path", "field")
    @classmethod
    def check_scope(cls, value: str) -> str:
        if (
            "//" in value
            or ".." in value
            or re.search(
                r"password|token|cookie|credential|secret|authorization|session|login|oauth|__proto__|constructor|prototype",
                value,
                re.I,
            )
        ):
            raise ValueError("Select a non-authentication data field and response path")
        return value


SummaryEngine = Literal["diff", "local", "claude-local", "managed", "claude-managed", "company"]


Clock = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
DayOfWeek = Annotated[int, Field(ge=0, le=6)]


class MonitorInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    url: Annotated[str, Field(max_length=2048)]
    summary_engine: SummaryEngine = "diff"
    allow_external: StrictBool = False

    @model_validator(mode="after")
    def check_summary_consent(self) -> Self:
        if self.weekday is not None and self.at_time is None:
            raise ValueError("Select a local time for the weekly schedule")
        external = self.summary_engine in {"managed", "claude-managed", "company"}
        if external != self.allow_external:
            raise ValueError("Confirm the selected external summary engine separately")
        return self

    selector: Selector = "main"
    account: Account | None = None
    at_time: Clock | None = None
    weekday: DayOfWeek | None = None
    response_scope: ResponseScope | None = None
    interval_minutes: Minutes = 1440
    timezone: str = "UTC"

    @field_validator("url")
    @classmethod
    def web_url(cls, value: str) -> str:
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.fragment
            or "\\" in value
            or any(ord(ch) <= 32 for ch in value)
        ):
            raise ValueError("A web page URL without credentials or fragments is required")
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_name(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value


class MonitorEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    url: str | None = None
    selector: Selector | None = None
    # Setting a different label is the confirmed account change: the next success is a new baseline.
    account: Account | None = None
    summary_engine: SummaryEngine | None = None
    allow_external: StrictBool | None = None
    at_time: Clock | None = None
    weekday: DayOfWeek | None = None
    response_scope: ResponseScope | None = None
    interval_minutes: Minutes | None = None
    timezone: str | None = None
    enabled: bool | None = None


class MonitorView(MonitorInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    enabled: bool
    next_due: datetime
    missed_count: int
    last_status: str


class RunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    created_at: datetime
    summary: str
    source_url: str
    source_file_id: UUID | None
