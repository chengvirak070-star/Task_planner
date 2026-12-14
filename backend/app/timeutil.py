"""Time helpers. All datetimes are stored in UTC; "today" is in the user's timezone."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Aware -> converted to UTC. Naive (SQLite returns these) -> assumed UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def user_zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(get_settings().default_tz)


def local_day_bounds(tz_name: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Start and end of the user's current local day, both in UTC."""
    zone = user_zone(tz_name)
    local_now = as_utc(now or utcnow()).astimezone(zone)
    start = datetime(local_now.year, local_now.month, local_now.day, tzinfo=zone)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)
