"""Calendar schedules are evaluated in the rule's timezone, including across DST changes."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def at_date(day: date, clock: str, zone: ZoneInfo) -> datetime:
    # Use the first occurrence on fall-back; the UTC roundtrip shifts a spring gap forward.
    return datetime.combine(day, time.fromisoformat(clock), tzinfo=zone).astimezone(UTC)


def next_due(
    after: datetime, minutes: int, timezone: str, clock: str | None, weekday: int | None
) -> datetime:
    if clock is None:
        return after + timedelta(minutes=minutes)
    zone = ZoneInfo(timezone)
    day = after.astimezone(zone).date()
    if weekday is not None:
        day += timedelta(days=(weekday - day.weekday()) % 7)
    due = at_date(day, clock, zone)
    if due <= after:
        due = at_date(day + timedelta(days=7 if weekday is not None else 1), clock, zone)
    return due


def elapsed(
    due: datetime,
    now: datetime,
    minutes: int,
    timezone: str,
    clock: str | None,
    weekday: int | None,
) -> tuple[int, datetime]:
    if clock is None:
        step = timedelta(minutes=minutes)
        count = (now - due) // step + 1
        return count, due + step * count
    following = next_due(now, minutes, timezone, clock, weekday)
    zone = ZoneInfo(timezone)
    days = (following.astimezone(zone).date() - due.astimezone(zone).date()).days
    return max(1, days // (7 if weekday is not None else 1)), following
