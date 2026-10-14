"""Dependency-neutral timestamp helpers shared by API and runtime code."""
from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Return the current instant as a timezone-aware UTC ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


__all__ = ["utc_now_iso"]
