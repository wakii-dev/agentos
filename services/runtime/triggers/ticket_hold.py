"""A ticket behind a chain a PERSON started waits — it is not lost (#2947).

Harness component: **Orchestration**. The ticket trigger starts one chain per ticket version;
a person may have started a chain for the same ticket first (the chat, the Portal). Two chains
make two cards for one decision (the chat's Monitor card, then the scan's W1-02 card), so a
ticket with an OPEN person-started chain is *held*: no run is minted for it now.

The watermark is NOT held: a stalled watermark starves the page (``top_k``) and a chain can
hang for days. A held ticket is a ledger row without a run — the ``run_spawns`` row it would
have minted (``run_id`` NULL) with the ticket as read (``held_item``). Each poll:

* :func:`open_chain_keys` — which of the page's / held tickets still have an open chain
  (ONE statement for the batch, like ``ticket_scan_block.blocked_keys``);
* :func:`held_rows` — the held tickets of this source; those whose chain ended are read AGAIN
  (key-restricted query of the trigger, :func:`..ticket_query.build_key_arguments`) and go
  through the normal rules with their CURRENT version — a ticket that no longer matches the
  trigger's query (concluded, cancelled) is dropped, never minted from the old snapshot;
* :func:`settle` — after a ticket was minted, its older held rows are removed.

A chain is open while any run of it is not terminal AND (it started within the hold horizon,
``config_run_limits.get_ticket_hold_horizon_hours``, or its root holds a pending card whose real
``expires_at`` has not passed): a chain that hangs for good (``awaiting_login``, a card with no
deadline) stops holding after the horizon and the ticket takes the normal scan path.
Only the ROOT run's pending card can extend a chain past the horizon (a child's card does not).
A held ticket that cannot be read again (Jira refuses its key) keeps its row until the horizon,
counted from the hold, then :func:`drop_unreadable` removes it.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Iterable

from ..migrations.trigger_cursor import TABLE_SPAWNS
from ..run_lineage import TICKET_ORIGIN
from ..run_owner import NON_PERSON_INITIATORS

logger = logging.getLogger("agentos.runtime.triggers.ticket_hold")

_OPEN_SQL = """
WITH RECURSIVE roots(run_id, tkey) AS (
  SELECT r.run_id, upper(r.inputs_json->'ticket'->>'key') FROM runs r
   WHERE r.tenant_id = %(tenant)s AND r.workflow_id = %(workflow)s AND r.parent_run_id IS NULL
     AND r.started_at >= %(cutoff)s AND upper(r.inputs_json->'ticket'->>'key') = ANY(%(keys)s)
     AND btrim(coalesce(r.initiator, '')) <> ALL(%(non_person)s)
  UNION
  SELECT r.run_id, upper(r.inputs_json->'ticket'->>'key') FROM approvals a
   JOIN runs r ON r.run_id = a.run_id
   WHERE a.status = 'pending' AND a.expires_at > %(now)s
     AND r.tenant_id = %(tenant)s AND r.workflow_id = %(workflow)s AND r.parent_run_id IS NULL
     AND upper(r.inputs_json->'ticket'->>'key') = ANY(%(keys)s)
     AND btrim(coalesce(r.initiator, '')) <> ALL(%(non_person)s)
), chain(tkey, run_id, status, depth) AS (
  SELECT ro.tkey, r.run_id, r.status, 0 FROM roots ro JOIN runs r ON r.run_id = ro.run_id
  UNION ALL
  SELECT c.tkey, r.run_id, r.status, c.depth + 1 FROM runs r
    JOIN chain c ON r.parent_run_id = c.run_id
   WHERE c.depth < %(depth)s AND r.tenant_id = %(tenant)s)
SELECT DISTINCT tkey FROM chain WHERE NOT (status = ANY(%(terminal)s))
"""


def open_chain_keys(store: Any, *, tenant_id: str, workflow_id: str,
                    keys: Iterable[str]) -> set[str]:
    """The subset of ``keys`` (upper-cased ticket keys) with an open chain a person started
    for ``workflow_id``. NO error handling on purpose: an unreadable answer fails the poll
    (activity retry), it never reads as "no chain" and mints a second one."""
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    from ..activities.handoff import MAX_CHAIN_DEPTH
    from ..store import _RUN_TERMINAL_STATUSES

    wanted = sorted({str(k).upper() for k in keys if k})
    if not wanted:
        return set()
    now = store._now()
    with store._conn() as conn:
        rows = store._fetchall(conn, _OPEN_SQL, {
            "tenant": tenant_id, "workflow": workflow_id, "keys": wanted, "now": now,
            "cutoff": now - timedelta(hours=get_ticket_hold_horizon_hours()),
            "non_person": sorted(NON_PERSON_INITIATORS), "depth": MAX_CHAIN_DEPTH,
            "terminal": list(_RUN_TERMINAL_STATUSES)})
    return {str(r["tkey"]) for r in rows or []}


def hold(store: Any, *, key: str, tenant_id: str, source_ref: str, item_key: str,
         item_version: str, workflow_id: str) -> None:
    """Hold the ticket: the ledger row of its spawn key, no run. ``held_item`` only marks the row
    held (key + version; the ticket itself is read again, never minted from here). A newer
    version replaces the older held row (one held row per ticket)."""
    with store._conn() as conn:
        store._exec(
            conn,
            f"INSERT INTO {TABLE_SPAWNS} (spawn_key, tenant_id, origin, source_ref, item_key, "
            "item_version, workflow_id, held_item) VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb) "
            "ON CONFLICT (spawn_key) DO UPDATE SET held_item = EXCLUDED.held_item "
            f"WHERE {TABLE_SPAWNS}.run_id IS NULL",
            (key, tenant_id, TICKET_ORIGIN, source_ref, item_key, item_version or "", workflow_id,
             json.dumps({"key": item_key, "version": item_version or ""})))
        store._exec(
            conn,
            f"DELETE FROM {TABLE_SPAWNS} WHERE tenant_id = %s AND origin = %s "
            "AND source_ref = %s AND item_key = %s AND spawn_key <> %s AND run_id IS NULL "
            "AND held_item IS NOT NULL", (tenant_id, TICKET_ORIGIN, source_ref, item_key, key))


def held_rows(store: Any, *, tenant_id: str, source_ref: str) -> list[dict[str, Any]]:
    """The held tickets of this source (oldest first): ``spawn_key``, ``item_key``,
    ``item_version``, ``claimed_at``, ``held_item``."""
    with store._conn() as conn:
        rows = store._fetchall(
            conn, f"SELECT spawn_key, item_key, item_version, claimed_at, held_item FROM {TABLE_SPAWNS} "
                  "WHERE tenant_id = %s AND origin = %s AND source_ref = %s "
                  "AND run_id IS NULL AND held_item IS NOT NULL ORDER BY claimed_at, spawn_key",
            (tenant_id, TICKET_ORIGIN, source_ref))
    return [dict(r) for r in rows or []]


def settle(store: Any, *, tenant_id: str, source_ref: str, item_key: str,
           minted_key: str | None = None) -> int:
    """The ticket was minted (or no longer matches): remove its held rows other than the one
    just minted, and the snapshot of that one. Returns rows removed."""
    with store._conn() as conn:
        cur = store._exec(
            conn, f"DELETE FROM {TABLE_SPAWNS} WHERE tenant_id = %s AND origin = %s "
                  "AND source_ref = %s AND item_key = %s AND run_id IS NULL "
                  "AND held_item IS NOT NULL AND spawn_key IS DISTINCT FROM %s",
            (tenant_id, TICKET_ORIGIN, source_ref, item_key, minted_key))
        removed = int(getattr(cur, "rowcount", 0) or 0)
        if minted_key:
            store._exec(conn, f"UPDATE {TABLE_SPAWNS} SET held_item = NULL "
                              "WHERE spawn_key = %s AND held_item IS NOT NULL", (minted_key,))
    return removed


def drop_unreadable(store: Any, holds: list[dict[str, Any]], failed: list[str], *,
                    tenant_id: str, source_ref: str) -> list[str]:
    """Held tickets that could not be read again: the FIRST failure is stamped on the row
    (``held_item.failed_since``); a ticket still unreadable a hold horizon after that stamp is
    removed — a key Jira refuses for good must not be retried for ever, and a passing outage
    right after a long hold must not drop it. Returns the ticket keys dropped."""
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    now = store._now()
    limit = now - timedelta(hours=get_ticket_hold_horizon_hours())
    dropped: set[str] = set()
    for h in holds:
        if h["item_key"] not in failed:
            continue
        info = h.get("held_item")
        info = json.loads(info) if isinstance(info, str) else dict(info or {})
        since = info.get("failed_since")
        if since is None:
            info["failed_since"] = now.isoformat()
            with store._conn() as conn:
                store._exec(conn, f"UPDATE {TABLE_SPAWNS} SET held_item = %s::jsonb "
                                  "WHERE spawn_key = %s AND run_id IS NULL",
                            (json.dumps(info), h["spawn_key"]))
        elif datetime.fromisoformat(since) < limit:
            dropped.add(h["item_key"])
    for k in sorted(dropped):
        settle(store, tenant_id=tenant_id, source_ref=source_ref, item_key=k)
    return sorted(dropped)


__all__ = ["drop_unreadable", "held_rows", "hold", "open_chain_keys", "settle"]
