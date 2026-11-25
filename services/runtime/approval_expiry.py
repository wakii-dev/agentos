"""A pending approval waits at most a TTL, then its run ends (spec approvals-pagination-expiry).

Harness component: **Governance** — a human-in-the-loop gate must not hold a run forever
(``workflow._await_terminal`` waits without a timeout and the stale-run reaper skips parked
runs on purpose). Two pieces:

* :func:`expires_at_for` — the deadline ``Store.create_approval`` stamps: ``created_at`` +
  the step's ``approval_step_policies.ttl_hours`` when set, else the platform TTL
  (``AGENTOS_APPROVAL_TTL_HOURS``, 7 days).
* :func:`expire_overdue` — the sweep (the API's reconciler loop, beside the reaper): each run
  holding a pending approval past its deadline is CANCELLED through the ONE run-status
  writer ``Store.set_run_status``, which closes that run's pending approvals in the same
  transaction (``run_waits.close_open_approvals``, #2111) — here with the decider
  :data:`EXPIRED_DECIDER` so the card says "Hết hạn duyệt". The caller then cancels the
  durable workflow. Idempotent: a second sweep finds no pending row past its deadline.

Expiry lives on the approval (data), never in the workflow code: changing the workflow's
wait would break the replay of every run already waiting (AD-2).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)

#: ``decided_by`` of an approval closed because nobody decided it in time.
EXPIRED_DECIDER = "system:expired"
#: ``runs.error`` of a run ended by an expired approval (shown on the run; re-run to retry).
EXPIRED_RUN_ERROR = "Approval expired — nobody decided it in time. Re-run to retry."
#: Rows handled per sweep (the next sweep takes the rest).
SWEEP_BATCH = 200


def ttl_hours_for(store: Any, run_id: str, step_id: str) -> int:
    """The step's own ``ttl_hours`` (approval_step_policies, live row) else the platform TTL."""
    from services.api.config_run_limits import get_approval_ttl_hours

    default = get_approval_ttl_hours()
    run = store.get_run(run_id) or {}
    tenant_id, workflow_id = str(run.get("tenant_id") or ""), str(run.get("workflow_id") or "")
    if not tenant_id or not workflow_id:
        return default
    from .approval_step_policy import current_policy, flow_key_of
    from .tools.mcp_external_call import run_definition

    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only
        definition, _ = run_definition(conn, run_id)
        policy = current_policy(conn, tenant_id=tenant_id,
                                flow_key=flow_key_of(workflow_id, definition), step_id=step_id)
        hours = _step_ttl_hours(conn, policy["id"]) if policy else None
    return int(hours) if hours else default


def _step_ttl_hours(conn: Any, policy_id: int) -> int | None:
    """``approval_step_policies.ttl_hours`` of one policy row (``None`` = platform TTL)."""
    with conn.cursor() as cur:
        cur.execute("SELECT ttl_hours FROM approval_step_policies WHERE id = %s", (policy_id,))
        row = cur.fetchone()
    return dict(row).get("ttl_hours") if row else None


def expires_at_for(store: Any, run_id: str, step_id: str, created_at: datetime) -> datetime:
    """When a pending approval of ``step_id`` created at ``created_at`` expires. A failed
    step-policy read degrades to the platform TTL (logged) — it never blocks the approval."""
    try:
        hours = ttl_hours_for(store, run_id, step_id)
    except Exception as exc:  # noqa: BLE001 — the card must still be created
        from services.api.config_run_limits import get_approval_ttl_hours

        logger.warning("approval TTL of %s/%s: step policy unreadable (%s); platform TTL",
                       run_id, step_id, exc)
        hours = get_approval_ttl_hours()
    return created_at + timedelta(hours=hours)


def overdue_runs(store: Any, *, limit: int = SWEEP_BATCH) -> list[str]:
    """Runs holding a pending approval whose deadline has passed (oldest deadline first)."""
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only
        rows = store._fetchall(  # noqa: SLF001
            conn,
            "SELECT run_id, MIN(expires_at) AS due FROM approvals "
            "WHERE status = 'pending' AND expires_at IS NOT NULL AND expires_at < %s "
            "AND run_id IS NOT NULL GROUP BY run_id ORDER BY due LIMIT %s",
            (store._now(), int(limit)))  # noqa: SLF001
    return [str(r["run_id"]) for r in rows or []]


def _claim_expired(store: Any, run_id: str) -> list[dict]:
    """Close, in ONE statement, the run's approvals that are STILL pending AND past their
    deadline → ``[{approval_id, step_id}]``. A decision committed first (``decide_approval``
    locks the row ``FOR UPDATE``) makes the row non-pending, so it is not claimed and the run
    is left alone — the sweep never cancels a run whose approval was just decided."""
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        rows = store._fetchall(  # noqa: SLF001
            conn,
            "UPDATE approvals SET status='cancelled', decided_by=%s, decided_at=%s "
            "WHERE run_id=%s AND status='pending' AND expires_at < %s "
            "RETURNING approval_id, step_id",
            (EXPIRED_DECIDER, store._now(), run_id, store._now()))  # noqa: SLF001
    return [{"approval_id": r["approval_id"], "step_id": r["step_id"]} for r in rows or []]


def expire_overdue(store: Any, *, limit: int = SWEEP_BATCH) -> list[str]:
    """Close every approval past its deadline, then end its run; → the run ids ended.
    The approval is claimed first (atomic, :func:`_claim_expired`); the run is then cancelled
    through the one run-status writer (its other pending approvals close as expired too). A run
    that had already ended only gets its stale card closed. One run failing is logged and
    skipped; the next sweep retries it."""
    ended: list[str] = []
    for run_id in overdue_runs(store, limit=limit):
        try:
            claimed = _claim_expired(store, run_id)
            if not claimed:
                continue  # decided meanwhile: nothing expired, the run is not touched
            for row in claimed:
                store.audit(run_id=run_id, event_type="approval.cancelled",
                            payload={**row, "reason": "expired"})
            if store.set_run_status(run_id, "cancelled", error=EXPIRED_RUN_ERROR,
                                    approvals_decider=EXPIRED_DECIDER):
                ended.append(run_id)
        except Exception as exc:  # noqa: BLE001 — one bad run must not stop the sweep
            logger.warning("expiring the approval of run %s failed: %s", run_id, exc)
    if ended:
        logger.info("approval expiry: ended %d run(s) past their approval deadline", len(ended))
    return ended


__all__ = ["EXPIRED_DECIDER", "EXPIRED_RUN_ERROR", "SWEEP_BATCH", "expire_overdue",
           "expires_at_for", "overdue_runs", "ttl_hours_for"]
