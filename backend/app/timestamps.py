"""API timestamp serialization: ISO-8601 UTC everywhere (api.md §1).

All application timestamps are written in UTC (database.md §1). PostgreSQL
``TIMESTAMPTZ`` returns timezone-aware values, but SQLite returns naive ones, so
the same row used to serialize with ``+00:00`` right after creation and without
it when read back. A naive value is therefore marked UTC before formatting.
"""

from __future__ import annotations

from datetime import UTC, datetime


def iso_utc(value: datetime) -> str:
    """``value`` as ISO-8601 with an explicit UTC offset."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def iso_utc_or_none(value: datetime | None) -> str | None:
    return iso_utc(value) if value is not None else None
