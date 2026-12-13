"""Timezone-aware timestamp parsing used by audits and temporal validation."""

from __future__ import annotations

from datetime import datetime


class TimestampError(ValueError):
    """Raised when a timestamp is missing, malformed or lacks timezone information."""


def parse_aware_datetime(value: str, *, field_name: str = "timestamp") -> datetime:
    """Parse an ISO-8601 timestamp and require an explicit UTC offset."""
    if not isinstance(value, str) or not value.strip():
        raise TimestampError(f"{field_name} is empty")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise TimestampError(f"{field_name} is not valid ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TimestampError(f"{field_name} must include a timezone offset: {value!r}")
    return parsed
