"""Datetime helpers for consistent timezone handling."""

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc_aware(dt: datetime) -> datetime:
    """SQLite may return naive datetimes; treat them as UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def seconds_between(later: datetime, earlier: datetime) -> float:
    return (ensure_utc_aware(later) - ensure_utc_aware(earlier)).total_seconds()
