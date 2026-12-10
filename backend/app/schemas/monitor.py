"""User-controlled read scope and recurrence for a single room."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
    model_validator,
)

from app.schemas.documents import CellAddress, Scalar
from app.schemas.runtime import CliEffort
from pipeline.schedule_intent import _JS_WS_CHARS

MonitorBrowser = Literal["ego-lite", "chrome"]
PromptEngine = Literal["claude", "codex", "agy", "local"]
PromptModelId = Annotated[str, Field(min_length=1, max_length=256)]
_CLI_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TaskKind = Literal["web", "reminder", "checklist", "review", "summary", "modify", "prompt"]


def _check_prompt_model(engine: PromptEngine | None, model: str | None) -> None:
    if model is None:
        return
    if any(ord(ch) < 32 for ch in model):
        raise ValueError("Invalid control character in model identifier")
    if engine in {"claude", "codex", "agy"} and not _CLI_MODEL_RE.fullmatch(model):
        raise ValueError("Invalid CLI model identifier")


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
    account_field: str | None = Field(
        default=None,
        pattern=r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+){0,4}$",
        max_length=120,
        exclude_if=lambda value: value is None,
    )

    @field_validator("path", "field", "account_field")
    @classmethod
    def check_scope(cls, value: str | None) -> str | None:
        if value is None:
            return None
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


def _timezone_name(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown IANA timezone") from exc
    return value


Timezone = Annotated[str, Field(max_length=255), AfterValidator(_timezone_name)]


class ScheduleIntentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=32000)]
    timezone: Timezone = "UTC"

    @field_validator("text", mode="before")
    @classmethod
    def strip_js_whitespace(cls, value: Any) -> Any:
        return value.strip(_JS_WS_CHARS) if isinstance(value, str) else value

    @field_validator("timezone", mode="before")
    @classmethod
    def strip_timezone(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class ScheduleIntentRead(BaseModel):
    interval_minutes: Minutes
    timezone: Timezone
    at_time: Clock | None = None
    weekday: DayOfWeek | None = None


class ScheduledCellChange(CellAddress):
    workbook_id: UUID
    value: Scalar


class NoticeTarget(CellAddress):
    item: Name


class NoticeScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    origin: Name
    vendor: Name
    workbook_id: UUID
    targets: list[NoticeTarget] = Field(min_length=1, max_length=32)
    source_ids: list[UUID] = Field(max_length=64)
    business_date_policy: Literal["occurrence_local_date"] = "occurrence_local_date"

    @model_validator(mode="after")
    def unique_scope(self) -> Self:
        if self.workbook_id in self.source_ids or len(set(self.source_ids)) != len(self.source_ids):
            raise ValueError("Select distinct notice files separately from the workbook")
        if len({(t.sheet, t.cell) for t in self.targets}) != len(self.targets):
            raise ValueError("Select each target cell once")
        return self


class NoticeRecheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    choices: dict[Name, UUID] = Field(default_factory=dict, max_length=32)


class NoticeRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ids: list[UUID] = Field(min_length=1, max_length=64)


class NoticeRegistryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
    register_ids: list[UUID] = Field(default_factory=list, max_length=64)
    remove_ids: list[UUID] = Field(default_factory=list, max_length=64)
    detach_ids: list[UUID] = Field(default_factory=list, max_length=64)


class NoticeRegistryEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime
    before: dict[str, str]
    after: dict[str, str]
    removed: list[UUID]
    dismissed: dict[str, str]
    detached: list[UUID]


class NoticeConversion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
    confirm_target_change: StrictBool = False
    notice_scope: NoticeScope


class ScheduledTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    notice_scope: NoticeScope | None = Field(default=None, exclude_if=lambda v: v is None)
    kind: TaskKind
    instruction: Annotated[str, Field(min_length=1, max_length=8000)]
    source_id: UUID | None = None
    operation: Literal["leading_lines"] | None = None
    change: ScheduledCellChange | None = None
    items: list[Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[^\r\n]+$")]] = Field(
        default_factory=list, max_length=20
    )
    source_file_ids: list[UUID] = Field(
        default_factory=list, max_length=5, exclude_if=lambda v: not v
    )
    monitor_rule_ids: list[UUID] = Field(
        default_factory=list, max_length=3, exclude_if=lambda v: not v
    )

    @model_validator(mode="after")
    def check_targets(self) -> Self:
        if self.kind == "prompt":
            if (
                self.notice_scope
                or self.source_id is not None
                or self.operation is not None
                or self.change is not None
                or self.items
            ):
                raise ValueError(
                    "Prompt schedules accept only the instruction and optional room sources"
                )
            if len(set(self.source_file_ids)) != len(self.source_file_ids):
                raise ValueError("Select each source file once")
            if len(set(self.monitor_rule_ids)) != len(self.monitor_rule_ids):
                raise ValueError("Select each web monitor source once")
            return self
        if len(self.instruction) > 2048:
            raise ValueError("Schedule instructions must be 2048 characters or fewer")
        if self.source_file_ids or self.monitor_rule_ids:
            raise ValueError("Attached room sources apply only to prompt schedules")
        if self.notice_scope:
            if (
                self.kind != "modify"
                or self.source_id
                or self.change
                or self.operation
                or self.items
            ):
                raise ValueError(
                    "Effective notice schedules require only the confirmed notice scope"
                )
            return self
        if (self.kind == "checklist") != bool(self.items):
            raise ValueError("Provide checklist items only for a checklist")
        if (self.kind in {"review", "summary", "modify"}) != (self.source_id is not None):
            raise ValueError("Select one source from this room")
        if (self.kind in {"review", "summary"}) != (self.operation == "leading_lines"):
            raise ValueError("Confirm the supported leading-lines operation for room materials")
        if (self.kind == "modify") != (self.change is not None):
            raise ValueError("Select an XLSX target and the proposed cell value")
        return self


class MonitorInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    url: Annotated[str, Field(max_length=2048)]
    summary_engine: SummaryEngine = "diff"
    prompt_engine: PromptEngine | None = None
    prompt_model: PromptModelId | None = None
    prompt_effort: CliEffort | None = None
    browser: MonitorBrowser = "ego-lite"
    skip_captcha: StrictBool = False
    keep_screenshots: StrictBool = True
    allow_external: StrictBool = False
    external_consent_destination: str | None = Field(default=None, max_length=2048)
    task: ScheduledTask | None = None

    @model_validator(mode="after")
    def check_summary_consent(self) -> Self:
        if self.weekday is not None and self.at_time is None:
            raise ValueError("Select a local time for the weekly schedule")
        if self.task is not None and self.task.kind == "prompt":
            if (
                self.browser != "ego-lite"
                or self.skip_captcha
                or self.url
                or self.summary_engine != "diff"
                or self.response_scope
                or self.account
            ):
                raise ValueError("Prompt schedules do not use browser or web summary fields")
            if self.prompt_engine is None:
                raise ValueError("Select a runner for the prompt schedule")
            if self.prompt_engine == "local" and self.prompt_effort is not None:
                raise ValueError("Local models do not accept an effort level")
            _check_prompt_model(self.prompt_engine, self.prompt_model)
            external = self.prompt_engine in {"claude", "codex", "agy"}
            if external != self.allow_external:
                raise ValueError("Confirm external transmission for the selected prompt runner")
            return self
        if (
            self.prompt_engine is not None
            or self.prompt_model is not None
            or self.prompt_effort is not None
        ):
            raise ValueError("Prompt runner settings apply only to prompt schedules")
        external = self.summary_engine in {"managed", "claude-managed", "company"}
        if external != self.allow_external:
            raise ValueError("Confirm the selected external summary engine separately")
        if self.task is None or self.task.kind == "web":
            self.web_url(self.url)
        elif (
            self.browser != "ego-lite"
            or self.skip_captcha
            or self.url
            or self.summary_engine != "diff"
            or self.response_scope
            or self.account
        ):
            raise ValueError("Room tasks use local processing and room files only")
        if self.response_scope and self.response_scope.account_field and not self.account:
            raise ValueError("Specify the expected account when verifying a response account field")
        return self

    selector: Selector = "main"
    account: Account | None = None
    at_time: Clock | None = None
    weekday: DayOfWeek | None = None
    response_scope: ResponseScope | None = None
    interval_minutes: Minutes = 1440
    timezone: Timezone = "UTC"

    @staticmethod
    def web_url(value: str) -> str:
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


class LegacyMonitorInput(MonitorInput):
    """Compatibility entry point for web rules created before schedule proposals."""

    @field_validator("task", mode="before", json_schema_input_type=type(None))
    @classmethod
    def reject_task(cls, value: object) -> None:
        if value is not None:
            raise ValueError("Use a confirmed schedule proposal for task-based rules")


class MonitorEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    url: str | None = None
    selector: Selector | None = None
    # Setting a different label is the confirmed account change: the next success is a new baseline.
    account: Account | None = None
    summary_engine: SummaryEngine | None = None
    prompt_engine: PromptEngine | None = None
    prompt_model: PromptModelId | None = None
    prompt_effort: CliEffort | None = None
    browser: MonitorBrowser | None = None
    skip_captcha: StrictBool | None = None
    keep_screenshots: StrictBool | None = None
    allow_external: StrictBool | None = None
    external_consent_destination: str | None = Field(default=None, max_length=2048)
    at_time: Clock | None = None
    weekday: DayOfWeek | None = None
    response_scope: ResponseScope | None = None
    interval_minutes: Minutes | None = None
    timezone: str | None = None
    enabled: bool | None = None
    task: ScheduledTask | None = None

    @field_validator("task")
    @classmethod
    def check_prompt_task_only(cls, value: ScheduledTask | None) -> ScheduledTask | None:
        if value is not None and value.kind != "prompt":
            raise ValueError("Use a confirmed schedule proposal to edit non-prompt tasks")
        return value


class MonitorView(MonitorInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    enabled: bool
    next_due: datetime
    missed_count: int
    last_status: str
    active_id: UUID | None = None


class ScheduleProposalRead(BaseModel):
    notice_pins: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    deadline: datetime
    next_due: datetime


class ScheduleDetection(BaseModel):
    status: Literal["ordinary", "needs_time", "unsupported_once", "proposal"]
    recurrence: ScheduleIntentRead | None = None


class ScheduleSource(BaseModel):
    id: UUID
    filename: str
    format: Literal["text", "workbook"]


class ScheduleDraftContextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=32000)] = ""
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=5)

    @field_validator("text", mode="before")
    @classmethod
    def strip_js_whitespace(cls, value: Any) -> Any:
        return value.strip(_JS_WS_CHARS) if isinstance(value, str) else value


class PromptSourceCandidate(BaseModel):
    id: UUID
    kind: Literal["file", "web_rule"]
    label: str
    detail: str | None = None
    preselected: bool = False
    has_baseline: bool | None = None


class PromptRunnerModel(BaseModel):
    id: str
    label: str
    efforts: list[CliEffort] = Field(default_factory=list)
    default_effort: CliEffort | None = None


class PromptRunnerOption(BaseModel):
    engine: PromptEngine
    label: str
    location: Literal["local", "external"]
    available: bool
    detail: str
    destination: str | None = None
    model: str | None = None
    models: list[PromptRunnerModel] = Field(default_factory=list)
    default_effort: CliEffort | None = None


class ScheduleDraftContextRead(BaseModel):
    suggested_prompt: str
    prompt_from_previous_turn: bool = False
    previous_turn_available: bool = False
    sources: list[PromptSourceCandidate] = Field(default_factory=list)
    runners: list[PromptRunnerOption] = Field(default_factory=list)
    default_engine: PromptEngine | None = None
    default_model: str | None = None
    default_effort: CliEffort | None = None
    runner_notice: Literal["API_RUNNER_SCHEDULE_UNSUPPORTED"] | None = None


class MissedScheduleSelection(BaseModel):
    rule_id: UUID
    missed_count: int = Field(ge=1)
    first_due: datetime | None
    definition_revision: str = Field(min_length=64, max_length=64)


class MissedSchedule(MissedScheduleSelection):
    room_id: UUID
    room_title: str | None
    rule_name: str
    can_run: bool
    timezone: str


class MissedScheduleBatch(BaseModel):
    schedules: list[MissedScheduleSelection] = Field(min_length=1)
    mode: Literal["sequential", "parallel"]


class MissedScheduleBatchResult(BaseModel):
    queued: int
    skipped: int


class SchedulePost(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    conversation_id: UUID
    role: Literal["assistant"]
    content: str
    created_at: datetime
    model_name: Literal["local-schedule", "local-monitor"]


class ChecklistItem(BaseModel):
    label: str
    checked: bool


class ChecklistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checked: StrictBool


class RunView(BaseModel):
    rule_id: UUID
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    created_at: datetime
    summary: str
    source_url: str
    source_file_id: UUID | None
    screenshot_file_id: UUID | None = None
    screenshot_expires_at: datetime | None = None
    screenshot_status: str | None = None
    checkpoint: str | None
    document_run_id: UUID | None
    business_date: date | None = None
    notice_review: dict | None = None
    checklist: list[ChecklistItem]
