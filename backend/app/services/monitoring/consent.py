"""External schedule runs use a same-local-date grant for the selected destination."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.exceptions import AppException, BadRequestError
from app.db.models.monitor import MonitorRule
from app.services.protected_runtime.engines import connection, endpoint

EXTERNAL_ENGINES = frozenset({"managed", "company"})
CLI_EXTERNAL_DESTINATIONS: dict[str, str] = {
    "claude": "Claude Code (Anthropic)",
    "codex": "Codex (OpenAI)",
    "agy": "Antigravity CLI (Google)",
}


def rule_engine(rule: MonitorRule) -> str:
    """Return the active engine governing external consent for a web or prompt rule."""
    if rule.task and rule.task.get("kind") == "prompt" and rule.prompt_engine:
        return rule.prompt_engine
    return rule.summary_engine


def is_external_engine(engine: str) -> bool:
    underlying = engine.removeprefix("claude-")
    return underlying in EXTERNAL_ENGINES or engine in CLI_EXTERNAL_DESTINATIONS


def destination(engine: str) -> str | None:
    if engine in CLI_EXTERNAL_DESTINATIONS:
        return CLI_EXTERNAL_DESTINATIONS[engine]
    underlying = engine.removeprefix("claude-")
    if underlying not in EXTERNAL_ENGINES:
        return None
    try:
        url, _, _ = connection(underlying, True)
    except AppException:
        return None
    return endpoint(url)


def grant(rule: MonitorRule, expected: str | None = None) -> None:
    target = destination(rule_engine(rule))
    if expected is not None and expected != target:
        raise BadRequestError("외부 전송 대상 주소가 바뀌었습니다. 다시 확인하세요.")
    rule.external_consent_destination = target
    rule.external_consent_at = datetime.now(UTC) if rule.external_consent_destination else None


def current(rule: MonitorRule, now: datetime) -> bool:
    if not rule.allow_external or rule.external_consent_at is None:
        return False
    zone = ZoneInfo(rule.timezone)
    return (
        rule.external_consent_at.astimezone(zone).date() == now.astimezone(zone).date()
        and rule.external_consent_destination == destination(rule_engine(rule))
        and rule.external_consent_destination is not None
    )
