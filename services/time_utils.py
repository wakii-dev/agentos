"""Dependency-neutral timestamp helpers shared by API and runtime code."""
from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso(timespec: str = "auto") -> str:
    """Return the current instant as a timezone-aware UTC ISO-8601 string.

    ``timespec`` is passed to :meth:`datetime.isoformat` (e.g. ``"seconds"`` for a
    human-facing evidence stamp) so no caller needs its own copy of the expression."""
    return datetime.now(timezone.utc).isoformat(timespec=timespec)


__all__ = ["utc_now_iso"]
