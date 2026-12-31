"""Timestamp helpers. All timestamps are UTC ISO 8601 strings."""
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


def parse_time(value):
    """Parse an ISO 8601 timestamp; naive values are treated as UTC."""
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt
