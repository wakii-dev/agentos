"""Reject-blocks-ticket: a rejected approval stops the ticket trigger re-scanning that ticket.

Harness component (rules.md G0): **Governance** — the person's "no" (``approvals.status =
'rejected'``) gets an effect at the door (``ticket_poll``) instead of dying with the run.

* :func:`block_on_rejection` — called by ``Store._apply_decision`` in the transaction that
  writes the rejection. The approval's run is traced up ``runs.parent_run_id`` to the run the
  ticket trigger started (:func:`..run_lineage.ticket_root`); that gives the ticket, so the
  block is per (tenant, ticket) and holds for EVERY ticket trigger of the tenant (R-1). A
  run nobody's trigger started (a person, a schedule, a chat) blocks nothing. A ``cancelled``
  approval (its run ended) never comes here — it does not go through ``_apply_decision``.
  A failure here never undoes the decision (R-7): it runs in its own SAVEPOINT, is logged
  and counted, the decision stands. Its metric (+ the ``kept`` audit) is emitted by
  :func:`emit_scan_block` only after the decision committed.
* :func:`blocked_keys` — the poll's one batched read per tick. NO error handling on
  purpose: an unreadable block table must fail the poll (its activity retry policy), never
  read as "not blocked" and mint a run (R-7).
* :func:`release` — "Cho quét lại": only opens the block (the ticket runs again when it next
  updates on the ticket system, OQ-5); the row stays as history.

Metric ``agentos_ticket_scan_blocks_total{event}`` (``factory_metrics``).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from ..factory_metrics import record_scan_block
from ..migrations.approvals_ticket_guard import TABLE_BLOCKS
from ..run_lineage import ticket_root

logger = logging.getLogger("agentos.runtime.triggers.ticket_scan_block")

#: Audit ``event_type`` of a rejection that found the ticket already blocked / of a release.
EVENT_KEPT = "trigger.ticket.block_kept"
EVENT_UNBLOCKED = "trigger.ticket.unblocked"


@dataclass(frozen=True)
class BlockEvent:
    """What :func:`block_on_rejection` did, to count / audit once the decision committed."""

    event: str                  # blocked | kept | error (``record_scan_block`` labels)
    approval_id: Any
    run_id: Any
    decided_by: str
    tenant_id: str | None = None
    item_key: str | None = None


def block_on_rejection(store: Any, conn: Any, current: dict[str, Any], outcome: dict[str, Any],
                       decided_by: str, comment: str | None = None) -> BlockEvent | None:
    """Block the ticket behind ``current`` (the approval row, locked ``FOR UPDATE``) when
    ``outcome`` (``store.compute_decision``) is its first terminal ``rejected``.

    Returns the :class:`BlockEvent` to emit AFTER the decision commits (:func:`emit_scan_block`):
    ``blocked`` (new active row), ``kept`` (the ticket was already blocked — no second row) or
    ``error`` (the block failed and was rolled back alone); ``None`` = not a rejection / not a
    ticket-started chain. Nothing leaves this transaction from here: no metric, no audit on
    another connection, so a decision that rolls back counts and audits nothing (review P2-6).
    Never raises: the rejection is already written on ``conn``."""
    if not (outcome.get("terminal") and outcome.get("status") == "rejected"):
        return None
    try:
        with conn.transaction():  # SAVEPOINT: a failure rolls back this block alone
            root = ticket_root(store, conn, current.get("run_id"))
            if root is None:
                return None
            row = store._fetchone(
                conn,
                f"INSERT INTO {TABLE_BLOCKS} (tenant_id, item_key, source_ref, approval_id, "
                "run_id, root_run_id, decided_by, reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id, item_key) WHERE status = 'active' DO NOTHING "
                "RETURNING id",
                (root.tenant_id, root.item_key, root.source_ref, current["approval_id"],
                 current.get("run_id"), root.root_run_id, decided_by, comment))
    except Exception as exc:  # noqa: BLE001 - R-7: never undo the decision; logged + counted
        logger.warning("scan block for approval %s failed: %s", current.get("approval_id"), exc)
        return BlockEvent("error", current.get("approval_id"), current.get("run_id"), decided_by)
    return BlockEvent("blocked" if row is not None else "kept", current["approval_id"],
                      current.get("run_id"), decided_by, root.tenant_id, root.item_key)


def emit_scan_block(store: Any, event: BlockEvent | None) -> None:
    """Count the block event and audit a ``kept`` one — called by ``Store`` AFTER the decision's
    transaction committed. Never raises (the decision stands)."""
    if event is None:
        return
    record_scan_block(event.event)
    if event.event != "kept":
        return
    try:  # the audit is a side record: its failure must not undo the decision either
        store.audit(event_type=EVENT_KEPT, actor=event.decided_by, run_id=event.run_id,
                    tenant_id=event.tenant_id,
                    payload={"item_key": event.item_key, "approval_id": event.approval_id})
    except Exception as exc:  # noqa: BLE001
        logger.warning("audit %s for approval %s failed: %s", EVENT_KEPT, event.approval_id, exc)


def blocked_keys(store: Any, tenant_id: str, keys: Iterable[str]) -> set[str]:
    """The subset of ``keys`` (ticket keys) with an ACTIVE block in ``tenant_id``."""
    wanted = sorted({str(k) for k in keys if k})
    if not wanted:
        return set()
    with store._conn() as conn:
        rows = store._fetchall(
            conn, f"SELECT item_key FROM {TABLE_BLOCKS} "
                  "WHERE tenant_id = %s AND status = 'active' AND item_key = ANY(%s)",
            (tenant_id, wanted))
    return {r["item_key"] for r in rows or []}


@dataclass(frozen=True)
class ReleaseResult:
    """Outcome of :func:`release`. ``changed`` is True only for the call that opened the block;
    ``row`` is that block, else the newest block row of the ticket (a no-op), else ``None``."""

    changed: bool
    row: dict[str, Any] | None


def release(store: Any, *, tenant_id: str, item_key: str, released_by: str,
            note: str | None = None) -> ReleaseResult:
    """Open the active block of ``(tenant_id, item_key)``. A second call changes nothing and
    audits nothing (``changed=False``); a ticket that was never blocked gives ``row=None``."""
    with store._conn() as conn:
        row = store._fetchone(
            conn,
            f"UPDATE {TABLE_BLOCKS} SET status = 'released', released_by = %s, "
            "released_at = NOW(), release_note = %s "
            "WHERE tenant_id = %s AND item_key = %s AND status = 'active' RETURNING *",
            (released_by, note, tenant_id, item_key))
        if row is None:
            last = store._fetchone(
                conn, f"SELECT * FROM {TABLE_BLOCKS} WHERE tenant_id = %s AND item_key = %s "
                      "ORDER BY id DESC LIMIT 1", (tenant_id, item_key))
            return ReleaseResult(False, dict(last) if last else None)
    record_scan_block("released")
    store.audit(event_type=EVENT_UNBLOCKED, actor=released_by, run_id=row["run_id"],
                tenant_id=tenant_id,
                payload={"item_key": item_key, "approval_id": row["approval_id"], "note": note})
    return ReleaseResult(True, dict(row))


__all__ = ["EVENT_KEPT", "EVENT_UNBLOCKED", "BlockEvent", "ReleaseResult", "block_on_rejection",
           "blocked_keys", "emit_scan_block", "release"]
