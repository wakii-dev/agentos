"""Aggregates over the SAME run rows ``GET /runs`` lists (spec portal-topbar-dashboard-overview R-5).

Harness component: **Observability** read side. The tenant + owner scope is the ONE fragment of
``Store.list_runs`` (:func:`_runs_list_filter.scope_clauses`) and the window/status filter is its
``filter_clauses`` — so a number here can never describe rows the list would not show. Only the
GROUP BY shapes live here (per-day and per-process counts); a plain total is
``Store.list_runs(...)[1]``, never a second count.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from ._runs_list_filter import filter_clauses, scope_clauses

_FROM = "FROM runs r LEFT JOIN workflows w ON r.workflow_id = w.id"


def _where(tenant_id: str | None, initiator: str | None, since: datetime,
           statuses: Sequence[str]) -> tuple[str, list[Any]]:
    scope, sp = scope_clauses(tenant_id, initiator)
    flt, fp = filter_clauses(since=since, statuses=statuses)
    return " WHERE " + " AND ".join([*scope, *flt]), [*sp, *fp]


def daily_counts(store: Any, *, tenant_id: str | None, initiator: str | None, since: datetime,
                 statuses: Sequence[str], tz: str) -> dict[tuple[str, str], int]:
    """``{(YYYY-MM-DD in tz, status): runs}`` of the rows ``list_runs`` would count."""
    where, params = _where(tenant_id, initiator, since, statuses)
    sql = ("SELECT to_char(r.started_at AT TIME ZONE ?, 'YYYY-MM-DD') AS day, "
           f"r.status AS status, COUNT(*) AS n {_FROM}{where} GROUP BY 1, 2")
    with store._conn() as conn:
        rows = store._fetchall(conn, sql, tuple([tz, *params]))
    return {(str(r["day"]), str(r["status"])): int(r["n"]) for r in rows or []}


def top_workflows(store: Any, *, tenant_id: str | None, initiator: str | None, since: datetime,
                  statuses: Sequence[str], limit: int) -> list[dict[str, Any]]:
    """The ``limit`` processes with most runs in ``statuses`` (most first, then name/id)."""
    where, params = _where(tenant_id, initiator, since, statuses)
    sql = ("SELECT r.workflow_id AS workflow_id, MAX(w.name) AS name, COUNT(*) AS n "
           f"{_FROM}{where} AND COALESCE(r.workflow_id, '') <> '' "
           "GROUP BY r.workflow_id ORDER BY n DESC, r.workflow_id LIMIT ?")
    with store._conn() as conn:
        rows = store._fetchall(conn, sql, tuple([*params, int(limit)]))
    return [{"workflow_id": r["workflow_id"], "name": r["name"], "failed": int(r["n"])}
            for r in rows or []]
