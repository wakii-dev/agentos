"""Which ticket started this run? — walk ``runs.parent_run_id`` up to the spawn ledger.

A run the ticket trigger started has a ``run_spawns`` row (``origin='ticket'``) whose
``run_id`` is that run; every run the chain hands work to (``handoff``) is a CHILD of it
through ``runs.parent_run_id``. So "this approval / this failed run belongs to ticket X"
is one walk upward until a run with such a spawn row (spec approvals-rejected-block-failed-runs
D-1 / D-3: the ONE lookup shared by the scan block and the failed-run rows).

Bounded by ``handoff.MAX_CHAIN_DEPTH`` (+1 for the run itself) per event segment — the
budget starts again at a run stamped ``_handoff.event_root`` (#3044, a mail reply) — and
cycle-safe through the set of runs already seen. A run with no
ticket at its root (started by a person, a schedule, a chat) has no root ⇒ ``None``.

DB reads only, on the connection the caller passes (so the answer is the caller's
transaction's view). Called from ``Store._apply_decision`` and ``run_waits`` — keep it free of
any import of ``store`` at module level.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .migrations.trigger_cursor import TABLE_SPAWNS

#: ``run_spawns.origin`` of a run the ticket trigger started (``triggers.ticket_poll.ORIGIN``).
TICKET_ORIGIN = "ticket"


@dataclass(frozen=True)
class TicketRoot:
    """The ticket-started run at the top of a chain, and the ticket it was started for."""

    tenant_id: str
    item_key: str          # the ticket key (``run_spawns.item_key``)
    source_ref: str        # the trigger key (``<workflow>#ticket<i>``)
    root_run_id: str


def _chain(store: Any, conn: Any, run_id: str | None, tenant_id: str | None = None):
    """The ONE upward walk: yields the ``runs`` row of ``run_id``, then of its parent, … while
    the chain is readable. Stops (without yielding the row) at an unknown run, a run of another
    tenant (``tenant_id`` given; an empty tenant never matches), a cycle, or the per-segment
    bound (module doc). The caller tells "reached the root"
    (the last row has no parent) from "cut short" (it has one)."""
    # the ONE chain-depth bound (lazy: imports temporalio). #3044: the bound is per event
    # segment — a run stamped ``_handoff.event_root`` (a mail reply) starts a fresh budget, so
    # the reply's chain still reaches the ticket run at the top.
    from .activities.handoff import EVENT_ROOT_KEY, MAX_CHAIN_DEPTH, _stamped

    seen: set[str] = set()
    cursor, budget = run_id, MAX_CHAIN_DEPTH + 1
    while cursor and cursor not in seen and budget > 0:
        seen.add(cursor)
        budget -= 1
        if tenant_id is None:
            run = store._fetchone(
                conn, "SELECT run_id, parent_run_id, initiator, tenant_id, inputs_json FROM runs "
                      "WHERE run_id = %s", (cursor,))
        else:
            run = store._fetchone(
                conn, "SELECT run_id, parent_run_id, initiator, tenant_id, inputs_json FROM runs "
                      "WHERE run_id = %s AND COALESCE(tenant_id, '') = %s", (cursor, tenant_id))
        if not run:
            return
        row = dict(run)
        if _stamped(row, EVENT_ROOT_KEY):
            budget = MAX_CHAIN_DEPTH + 1
        yield {k: v for k, v in row.items() if k != "inputs_json"}
        cursor = row["parent_run_id"]


def root_run(store: Any, conn: Any, run_id: str | None, tenant_id: str) -> dict[str, Any] | None:
    """The ``runs`` row (``run_id``, ``parent_run_id``, ``initiator``, ``tenant_id``) at the top
    of ``run_id``'s chain, or ``None`` when it cannot be established with certainty: an unknown
    run, an ancestor of another tenant or with an empty tenant, a cycle, a chain deeper than
    the bound, or an empty ``tenant_id``. ``None`` is "unknown" and never evidence."""
    if not run_id or not tenant_id:
        return None
    last = None
    for last in _chain(store, conn, run_id, tenant_id):
        pass
    return last if last is not None and not last.get("parent_run_id") else None


def ticket_root(store: Any, conn: Any, run_id: str | None) -> TicketRoot | None:
    """The :class:`TicketRoot` of ``run_id``'s chain, or ``None`` when no run of the chain
    was started by a ticket trigger (or ``run_id`` is unknown)."""
    for run in _chain(store, conn, run_id):
        spawn = store._fetchone(
            conn, f"SELECT tenant_id, item_key, source_ref FROM {TABLE_SPAWNS} "
                  "WHERE run_id = %s AND origin = %s", (run["run_id"], TICKET_ORIGIN))
        if spawn:
            return TicketRoot(tenant_id=spawn["tenant_id"], item_key=spawn["item_key"],
                              source_ref=spawn["source_ref"], root_run_id=run["run_id"])
    return None


__all__ = ["TICKET_ORIGIN", "TicketRoot", "root_run", "ticket_root"]
