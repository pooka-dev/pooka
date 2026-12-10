"""Import declarative monitor definitions without evaluating YAML tags or aliases."""

from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from yaml.events import AliasEvent

from app.core.exceptions import BadRequestError
from app.schemas.monitor import (
    Account,
    MonitorBrowser,
    MonitorInput,
    ResponseScope,
    ScheduleDetection,
    ScheduleIntentInput,
    ScheduleIntentRead,
)
from pipeline.schedule_intent import is_one_time_reminder, looks_like_schedule, recognize


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    url: str
    selector: str
    browser: MonitorBrowser = "ego-lite"
    skip_captcha: StrictBool = False
    keep_screenshots: StrictBool = True
    response_scope: ResponseScope | None = None
    # Opaque label of the signed-in account, written by the agent; only compared for equality.
    account: Account | None = None
    skill: Literal["ego-browser"]


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal["ego-browser"]


class Trigger(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str
    at_time: str | None = None
    weekday: int | None = None
    interval_minutes: int
    timezone: str


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Task = Field(alias="Task")
    skill: Skill = Field(alias="Skill")
    trigger: Trigger = Field(alias="Trigger")


class YamlInput(BaseModel):
    content: str = Field(min_length=1, max_length=8192)


def preview_intent(body: ScheduleIntentInput) -> ScheduleIntentRead | None:
    intent = recognize(body.text)
    if intent is None:
        return None
    return ScheduleIntentRead(
        interval_minutes=intent.interval_minutes,
        timezone=body.timezone,
        at_time=intent.at_time,
        weekday=intent.weekday,
    )


def detect_intent(body: ScheduleIntentInput) -> ScheduleDetection:
    timing = preview_intent(body)
    if timing is not None:
        return ScheduleDetection(status="proposal", recurrence=timing)
    if is_one_time_reminder(body.text):
        return ScheduleDetection(status="unsupported_once")
    return ScheduleDetection(status="needs_time" if looks_like_schedule(body.text) else "ordinary")


def preview(value: str, *, default_browser: MonitorBrowser = "ego-lite") -> MonitorInput:
    try:
        # Bound nesting and reject YAML graph expansion before constructing any object.
        depth = 0
        for event in yaml.parse(value, Loader=yaml.SafeLoader):
            if isinstance(event, AliasEvent) or getattr(event, "anchor", None):
                raise ValueError
            if isinstance(event, (yaml.events.MappingStartEvent, yaml.events.SequenceStartEvent)):
                depth += 1
            if isinstance(event, (yaml.events.MappingEndEvent, yaml.events.SequenceEndEvent)):
                depth -= 1
            if depth > 4:
                raise ValueError
        definition = Definition.model_validate(yaml.safe_load(value))
        if definition.task.name != definition.trigger.task:
            raise ValueError
        return MonitorInput(
            name=definition.task.name,
            url=definition.task.url,
            selector=definition.task.selector,
            browser=definition.task.browser
            if "browser" in definition.task.model_fields_set
            else default_browser,
            skip_captcha=definition.task.skip_captcha,
            keep_screenshots=definition.task.keep_screenshots,
            response_scope=definition.task.response_scope,
            account=definition.task.account,
            interval_minutes=definition.trigger.interval_minutes,
            timezone=definition.trigger.timezone,
            at_time=definition.trigger.at_time,
            weekday=definition.trigger.weekday,
        )
    except (ValueError, ValidationError, yaml.YAMLError) as exc:
        raise BadRequestError(
            "Task·Skill·Trigger 이름, 읽기 범위와 실행 주기를 확인하세요."
        ) from exc
