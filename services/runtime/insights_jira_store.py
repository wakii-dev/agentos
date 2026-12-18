"""The Jira status of the tickets of the dashboard, stored (spec insights-ticket-dashboard
§Design 10, #3387).

Harness component: **Observability** (what the screen and the Excel say about a ticket's Jira
status) over **Tool** (the read of ``insights_tickets_jira``, which only this module's refresh
calls). Opening the screen reads the table ``insights_jira_status`` and never calls Jira; a
background Temporal Schedule on the worker (``activities.insights_jira_refresh``, every ten
minutes) keeps it current.
The price is a lag of at most one refresh, which B accepted (2026-12-18); every row carries the
time it was read, and the screen shows the oldest.

* :func:`load` — ``{(tenant, key): JiraStatus}`` of the tickets that have a row; a ticket with no
  row has no answer (the screen calls it "unread").
* :func:`save` — upsert the results of a read. A failed read keeps the status and the read time
  of the last good one and records only the new ``error``; a good read clears the error.
* :func:`refresh_once` — one pass over every department whose pack declares an intake: the
  tickets the dashboard itself lists (the last :data:`MAX_AGE_DAYS` days), minus those whose
  stored status is one of the pack's ``jira_status.final_statuses``, read by
  ``insights_tickets_jira.read_statuses`` and saved.

Nothing here names a department, a process or a Jira status: all of them come from the pack.
Titles are never read or logged.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from . import insights_tickets_jira as jira
from . import insights_tickets_read as rd
from .insights_tickets_period import TZ, Period
from .migrations.insights_jira_status import TABLE

logger = logging.getLogger("agentos.runtime.insights_jira_store")

Ticket = tuple[str, str]

#: Tickets older than this (by Jira creation time, else by first sighting) are no longer refreshed.
MAX_AGE_DAYS = 365
#: Tickets per statement, so one pass never sends one huge array.
CHUNK = 2000
#: Tickets read from Jira and saved together (#3390): a pass saves as it goes, so a slow Jira or an
#: activity timeout never loses the part already read, and the next pass carries on from there.
PASS = 200

LOAD_SQL = f"""
SELECT j.tenant_id, j.item_key, j.status, j.error, j.read_at
FROM {TABLE} j
JOIN unnest(%(tenant_ids)s::text[], %(keys)s::text[]) AS w(tenant_id, item_key)
  ON w.tenant_id = j.tenant_id AND w.item_key = j.item_key
"""

#: A failed read (``error`` set) keeps the stored status and read time and records the error only.
UPSERT_SQL = f"""
INSERT INTO {TABLE} (tenant_id, item_key, status, error, read_at)
SELECT * FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[], %s::timestamptz[])
ON CONFLICT (tenant_id, item_key) DO UPDATE SET
    status  = CASE WHEN EXCLUDED.error IS NULL THEN EXCLUDED.status ELSE {TABLE}.status END,
    read_at = CASE WHEN EXCLUDED.error IS NULL THEN EXCLUDED.read_at ELSE {TABLE}.read_at END,
    error   = EXCLUDED.error
"""


@dataclass(frozen=True)
class Refreshed:
    """What one :func:`refresh_once` did: ``read`` = tickets asked of Jira, ``errors`` = those
    that came back with an error, ``skipped`` = tickets already in a final status,
    ``failed_departments`` = departments whose pass raised (the others still ran)."""

    read: int = 0
    errors: int = 0
    skipped: int = 0
    failed_departments: tuple[str, ...] = ()


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _iso(at: datetime) -> str:
    """One spelling of a read time (UTC), so ``min`` over the texts is the oldest read."""
    return _aware(at).astimezone(timezone.utc).isoformat()


def _chunks(items: list[Any]) -> Iterable[list[Any]]:
    for i in range(0, len(items), CHUNK):
        yield items[i:i + CHUNK]


def load(store: Any, tickets: Iterable[Ticket]) -> dict[Ticket, jira.JiraStatus]:
    """The stored status of each ``(tenant_id, item_key)`` that has a row. Unlike a fresh read, a
    row can hold BOTH a status and an ``error``: the last read failed, the status is the last
    good one and ``read_at`` is when it was read."""
    asked = list(dict.fromkeys((str(t), str(k)) for t, k in tickets))
    out: dict[Ticket, jira.JiraStatus] = {}
    for part in _chunks(asked):
        params = {"tenant_ids": [t for t, _ in part], "keys": [k for _, k in part]}
        for r in rd.fetch(store, LOAD_SQL, params):
            out[(r["tenant_id"], r["item_key"])] = jira.JiraStatus(
                r["status"], _iso(r["read_at"]), r["error"])
    return out


def save(store: Any, results: Mapping[Ticket, jira.JiraStatus]) -> None:
    """Upsert ``results`` (the answer of ``read_statuses``): a good read replaces the row, a failed
    one only records its ``error`` (the status and the read time stay)."""
    items = sorted(results.items(), key=lambda kv: kv[0])
    for part in _chunks(items):
        columns = ([key[0] for key, _ in part], [key[1] for key, _ in part],
                   [st.status for _, st in part], [st.error for _, st in part],
                   [_aware(datetime.fromisoformat(st.read_at)) for _, st in part])
        with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
            store._exec(conn, UPSERT_SQL, columns)  # noqa: SLF001


def _tickets(store: Any, dept: Any, now: datetime) -> list[Ticket]:
    """The tickets the dashboard of ``dept`` lists over the last :data:`MAX_AGE_DAYS` days, every
    tenant — from the dashboard's own row builder, so the two can never disagree."""
    # lazy: that module imports the enrich module, which imports this one
    from . import insights_tickets as it

    today = now.astimezone(TZ).date()
    period = Period(today - timedelta(days=MAX_AGE_DAYS - 1), today, False)
    rows = it.ticket_rows(store, dept, it.Scope(dept.id, None), period, lambda _key: None)
    rows = sorted(rows, key=lambda r: str(r.get("at") or ""), reverse=True)  # newest first
    return list(dict.fromkeys((str(r["tenant_id"]), str(r["ticket_key"])) for r in rows))


def _refresh_department(store: Any, dept: Any, now: datetime) -> Refreshed:
    cfg = dept.config
    tickets = _tickets(store, dept, now)
    final = frozenset(cfg.jira_status.final_statuses) if cfg.jira_status else frozenset()
    stored = load(store, tickets)
    todo = [t for t in tickets if not (t in stored and stored[t].status in final)]
    todo.sort(key=lambda t: t in stored)  # never read first; stable, so newest first within
    errors = 0
    for i in range(0, len(todo), PASS):
        results = jira.read_statuses(store, intake_workflow=cfg.intake.workflow,
                                     tickets=todo[i:i + PASS], now=now)
        save(store, results)
        errors += sum(1 for st in results.values() if st.error)
    return Refreshed(read=len(todo), errors=errors, skipped=len(tickets) - len(todo))


def refresh_once(store: Any, now: datetime, *, departments: Mapping[str, Any] | None = None
                 ) -> Refreshed:
    """One refresh of every department that declares an intake (``departments`` = a seam for
    tests, default the loaded packs). A department that raises is logged and listed in
    ``failed_departments``; the others still run."""
    from . import insights_tickets as it

    now = _aware(now)
    known = it.departments() if departments is None else departments
    read = errors = skipped = 0
    failed: list[str] = []
    for dept in sorted(known.values(), key=lambda d: d.id):
        if dept.config is None or dept.config.intake is None:
            continue
        try:
            done = _refresh_department(store, dept, now)
        except Exception:  # noqa: BLE001 - one department must not stop the others (logged, listed)
            logger.exception("insights jira refresh failed (department %s)", dept.id)
            failed.append(dept.id)
            continue
        read, errors, skipped = read + done.read, errors + done.errors, skipped + done.skipped
    return Refreshed(read, errors, skipped, tuple(failed))


__all__ = ["CHUNK", "MAX_AGE_DAYS", "PASS", "Refreshed", "load", "refresh_once", "save"]
