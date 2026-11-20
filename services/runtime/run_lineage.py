"""Which ticket started this run? — walk ``runs.parent_run_id`` up to the spawn ledger.

A run the ticket trigger started has a ``run_spawns`` row (``origin='ticket'``) whose
``run_id`` is that run; every run the chain hands work to (``handoff``) is a CHILD of it
through ``runs.parent_run_id``. So "this approval / this failed run belongs to ticket X"
is one walk upward until a run with such a spawn row (spec approvals-rejected-block-failed-runs
D-1 / D-3: the ONE lookup shared by the scan block and the failed-run rows).

Same walk as ``activities.handoff.ancestor_workflows`` — bounded by ``handoff.MAX_DEPTH``
(+1 for the run itself) and cycle-safe through the set of runs already seen. A run with no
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


def ticket_root(store: Any, conn: Any, run_id: str | None) -> TicketRoot | None:
    """The :class:`TicketRoot` of ``run_id``'s chain, or ``None`` when no run of the chain
    was started by a ticket trigger (or ``run_id`` is unknown)."""
    from .activities.handoff import MAX_DEPTH  # the ONE chain-depth bound (lazy: imports temporalio)

    seen: set[str] = set()
    cursor = run_id
    while cursor and cursor not in seen and len(seen) <= MAX_DEPTH + 1:
        seen.add(cursor)
        spawn = store._fetchone(
            conn, f"SELECT tenant_id, item_key, source_ref FROM {TABLE_SPAWNS} "
                  "WHERE run_id = %s AND origin = %s", (cursor, TICKET_ORIGIN))
        if spawn:
            return TicketRoot(tenant_id=spawn["tenant_id"], item_key=spawn["item_key"],
                              source_ref=spawn["source_ref"], root_run_id=cursor)
        run = store._fetchone(conn, "SELECT parent_run_id FROM runs WHERE run_id = %s", (cursor,))
        cursor = run["parent_run_id"] if run else None
    return None


__all__ = ["TICKET_ORIGIN", "TicketRoot", "ticket_root"]
