"""Plan local recurrence and missed runs without a worker or a database."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

_DUE_GRACE = timedelta(seconds=20)


@dataclass(frozen=True, slots=True)
class OccurrencePlan:
    next_due: datetime
    missed_count: int
    occurrence: str | None


def at_date(day: date, clock: str, zone: ZoneInfo, *, first_valid: bool = False) -> datetime:
    # Use the first occurrence on fall-back; the UTC roundtrip shifts a spring gap forward.
    wall = datetime.combine(day, time.fromisoformat(clock), tzinfo=zone)
    due = wall.astimezone(UTC)
    if first_valid:
        while due.astimezone(zone).replace(tzinfo=None) != wall.replace(tzinfo=None):
            wall += timedelta(minutes=1)
            due = wall.astimezone(UTC)
    return due


def next_due(
    after: datetime,
    minutes: int,
    timezone: str,
    clock: str | None,
    weekday: int | None,
    *,
    first_valid: bool = False,
) -> datetime:
    if clock is None:
        return after + timedelta(minutes=minutes)
    zone = ZoneInfo(timezone)
    day = after.astimezone(zone).date()
    if weekday is not None:
        day += timedelta(days=(weekday - day.weekday()) % 7)
    due = at_date(day, clock, zone, first_valid=first_valid)
    if due <= after:
        due = at_date(
            day + timedelta(days=7 if weekday is not None else 1),
            clock,
            zone,
            first_valid=first_valid,
        )
    return due


def elapsed(
    due: datetime,
    now: datetime,
    minutes: int,
    timezone: str,
    clock: str | None,
    weekday: int | None,
    *,
    first_valid: bool = False,
) -> tuple[int, datetime]:
    if clock is None:
        step = timedelta(minutes=minutes)
        count = (now - due) // step + 1
        return count, due + step * count
    following = next_due(now, minutes, timezone, clock, weekday, first_valid=first_valid)
    zone = ZoneInfo(timezone)
    days = (following.astimezone(zone).date() - due.astimezone(zone).date()).days
    return max(1, days // (7 if weekday is not None else 1)), following


def plan_occurrence(
    due: datetime,
    now: datetime,
    minutes: int,
    timezone: str,
    clock: str | None,
    weekday: int | None,
    *,
    first_valid: bool = False,
    recovered_at: datetime | None = None,
    awaiting_confirmation: bool = False,
    active: bool = False,
) -> OccurrencePlan | None:
    """Return the next deadline and either a new occurrence key or a missed count."""
    if now < due:
        return None
    count, following = elapsed(due, now, minutes, timezone, clock, weekday, first_valid=first_valid)
    missed = (
        (recovered_at is not None and due <= recovered_at)
        or now - due > _DUE_GRACE
        or awaiting_confirmation
        or active
    )
    if missed:
        return OccurrencePlan(following, count, None)
    return OccurrencePlan(following, 0, due.isoformat())
