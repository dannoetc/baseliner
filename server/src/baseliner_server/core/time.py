from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return a timezone-naive UTC datetime for consistent comparisons."""

    return datetime.now(timezone.utc).replace(tzinfo=None)

