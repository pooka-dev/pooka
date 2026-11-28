"""A web-change summary uses a same-local-date grant for the selected destination."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.exceptions import AppException, BadRequestError
from app.db.models.monitor import MonitorRule
from app.services.protected_runtime.engines import connection, endpoint

EXTERNAL_ENGINES = frozenset({"managed", "company"})


def destination(engine: str) -> str | None:
    underlying = engine.removeprefix("claude-")
    if underlying not in EXTERNAL_ENGINES:
        return None
    try:
        url, _, _ = connection(underlying, True)
    except AppException:
        return None
    return endpoint(url)


def grant(rule: MonitorRule, expected: str | None = None) -> None:
    target = destination(rule.summary_engine)
    if expected is not None and expected != target:
        raise BadRequestError("외부 요약 전송 주소가 바뀌었습니다. 다시 확인하세요.")
    rule.external_consent_destination = target
    rule.external_consent_at = datetime.now(UTC) if rule.external_consent_destination else None


def current(rule: MonitorRule, now: datetime) -> bool:
    if not rule.allow_external or rule.external_consent_at is None:
        return False
    zone = ZoneInfo(rule.timezone)
    return (
        rule.external_consent_at.astimezone(zone).date() == now.astimezone(zone).date()
        and rule.external_consent_destination == destination(rule.summary_engine)
        and rule.external_consent_destination is not None
    )
