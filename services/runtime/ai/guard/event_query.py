"""Guard decision READ queries for the admin surface (spec ``llm-guardrails`` T-9, R-10).

The write side of ``guard_event`` lives in :mod:`.events` (the engine persists one
REDACTED row per non-allow decision). This module is the READ door the admin API
(``routes_guard``) calls to show "what the guard blocked" — a 7-day list with
filters + keyset pagination, and the by-category/action/direction rollup for the
stats cards.

Two invariants it owns, mirroring every other tenant-scoped read in the repo:

* **Tenant-scoped in SQL.** Every query carries ``WHERE tenant_id = %s`` with the
  tenant from the verified ``chain`` claim (``auth.tenant_of``) — never a body or
  query parameter. ``guard_event`` also has per-tenant RLS, but the explicit filter
  is the boundary (RLS is ENABLED-not-FORCED; the app connects as owner), same
  posture as the KB tables.
* **Parameterised, bounded.** No f-string interpolation of user input; ``limit`` is
  clamped and ``days`` is a bounded integer fed to ``make_interval`` — a query
  parameter can never ask for the whole table or inject SQL.

Keyset pagination uses the monotonic ``id`` (BIGSERIAL, insertion-ordered, so it
tracks ``created_at``): newest first (``ORDER BY id DESC``), and the opaque cursor
is simply the last row's id — the next page is ``id < cursor``. Keyset (not
OFFSET) keeps paging stable while new events are written.
"""
from __future__ import annotations

from typing import Any

#: User-facing columns of the admin list/detail (the redacted text, never raw).
_EVENT_COLS = (
    "id, surface, direction, category, action, source, text_redacted, model, "
    "latency_ms, turn_id, policy_version, created_at"
)

#: Default + hard ceiling for the admin ``?limit=`` (bounded admin pagination:
#: a query parameter must not be able to ask for the whole table).
DEFAULT_EVENT_LIMIT = 50
MAX_EVENT_LIMIT = 200
#: Clamp for the ``?days=`` lookback window (defence against an unbounded scan).
MAX_EVENT_DAYS = 365


def clamp_limit(limit: Any, *, default: int = DEFAULT_EVENT_LIMIT,
                maximum: int = MAX_EVENT_LIMIT) -> int:
    """``limit`` coerced into ``1..maximum`` (bad input → the default page size)."""
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


def clamp_days(days: Any, *, default: int = 7, maximum: int = MAX_EVENT_DAYS) -> int:
    """``days`` coerced into ``1..maximum`` (bad input → the default window)."""
    try:
        value = int(days)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


def _parse_cursor(cursor: str | None) -> int | None:
    """Decode the opaque keyset cursor (the last row id) → int, or ``None``.

    A malformed cursor degrades to "no cursor" (page 1) rather than erroring — a
    stale/garbage cursor must never 500 the admin screen."""
    if cursor in (None, ""):
        return None
    try:
        value = int(str(cursor))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _filters(tenant_id: str, *, direction: str | None, category: str | None,
             action: str | None, days: int, before_id: int | None,
             ) -> tuple[str, list[Any]]:
    """Build the shared ``WHERE`` clause + ordered params for the list + stats.

    Every value is a bound parameter; column names are fixed literals. ``days`` is
    an already-clamped int fed to ``make_interval`` (never string-concatenated)."""
    where = ["tenant_id = %s", "status = 'active'",
             "created_at >= NOW() - make_interval(days => %s)"]
    params: list[Any] = [tenant_id, int(days)]
    if direction:
        where.append("direction = %s")
        params.append(direction)
    if category:
        where.append("category = %s")
        params.append(category)
    if action:
        where.append("action = %s")
        params.append(action)
    if before_id is not None:
        where.append("id < %s")
        params.append(before_id)
    return " AND ".join(where), params


def list_guard_events(
    conn: Any,
    *,
    tenant_id: str,
    direction: str | None = None,
    category: str | None = None,
    action: str | None = None,
    days: int = 7,
    limit: int = DEFAULT_EVENT_LIMIT,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Tenant-scoped guard events (newest first) + the next keyset cursor.

    Returns ``{"events": [...], "next_cursor": "<id>" | None}``. ``next_cursor`` is
    the last row's id when a full page was returned (there may be more), else
    ``None`` (last page). Text is already redacted at write time (R-10)."""
    page = clamp_limit(limit)
    before_id = _parse_cursor(cursor)
    where, params = _filters(
        tenant_id, direction=direction, category=category, action=action,
        days=clamp_days(days), before_id=before_id)
    # +1 extra row is a cheap "is there a next page?" probe without a COUNT.
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_EVENT_COLS} FROM guard_event WHERE {where} "
            "ORDER BY id DESC LIMIT %s",
            (*params, page + 1),
        )
        rows = [dict(r) for r in cur.fetchall()]
    next_cursor = str(rows[page - 1]["id"]) if len(rows) > page else None
    return {"events": rows[:page], "next_cursor": next_cursor}


def guard_stats(
    conn: Any, *, tenant_id: str, days: int = 7,
) -> dict[str, Any]:
    """Rollup of guard decisions over the window: counts by ``direction × category
    × action`` + the grand total — the admin dashboard's stats cards (R-10)."""
    window = clamp_days(days)
    where, params = _filters(
        tenant_id, direction=None, category=None, action=None, days=window,
        before_id=None)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT direction, category, action, count(*)::bigint AS count "
            f"FROM guard_event WHERE {where} "
            "GROUP BY direction, category, action "
            "ORDER BY count DESC, direction, category, action",
            params,
        )
        by = [dict(r) for r in cur.fetchall()]
    total = sum(int(r["count"]) for r in by)
    return {"days": window, "total": total, "by": by}


__all__ = [
    "DEFAULT_EVENT_LIMIT", "MAX_EVENT_DAYS", "MAX_EVENT_LIMIT",
    "clamp_days", "clamp_limit", "guard_stats", "list_guard_events",
]
