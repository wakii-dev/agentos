"""A run that ended waits for nobody: close its open human waits (#1616, #2111).

Called by the ONE run-status writer (``Store.set_run_status``) whenever a run reaches a
terminal status, so every way a run ends — the cancel route, a failed step, the stale-run
reaper, a timeout — closes what it was waiting on:

* **approvals** — a still-``pending`` approval of the run moves to ``cancelled`` IN THE
  SAME TRANSACTION as the run status (:func:`close_open_approvals`), so the card leaves
  the approver's inbox and can no longer be decided. Decided rows (``approved`` /
  ``rejected``) are history and never touched.
* **login waits** — the run's "Cần đăng nhập …" notices (``session_resume``), after the
  status write committed (:func:`after_run_finished`).

Neither may undo the status write: a failure is logged and the ``/decide`` gate
(``_approval_run_ended.refuse_if_run_ended``) still refuses a pending row of an ended run.
"""
from __future__ import annotations

import logging
from typing import Any

import psycopg

logger = logging.getLogger(__name__)

#: ``decided_by`` of an approval closed because its run ended before anyone decided it.
#: (``comment`` stays empty — it is the approver's note on screen; the reason, e.g.
#: ``run_cancelled``, is in the ``approval.cancelled`` audit row.)
RUN_ENDED_DECIDER = "system:run_ended"


def run_has_ended(run: dict | None) -> bool:
    """Whether nothing can wait on ``run`` any more: it is terminal, and NOT a run the
    stale-run reaper failed. Before #2111 the reaper also failed PARKED runs whose
    workflow still waits for a decision, so such a row stays decidable (the migration
    ``approvals_run_ended`` uses the same rule in SQL)."""
    from .store import _RUN_TERMINAL_STATUSES, REAPED_ERROR_PREFIX

    run = run or {}
    return (str(run.get("status") or "") in _RUN_TERMINAL_STATUSES
            and not str(run.get("error") or "").startswith(REAPED_ERROR_PREFIX))


def close_open_approvals(store: Any, conn: Any, run_id: str, run_status: str, *,
                         decider: str | None = None) -> list[dict]:
    """Move ``run_id``'s pending approvals to ``cancelled`` on ``conn`` (the run-status
    transaction). Returns ``[{approval_id, step_id}]`` of the rows closed. Runs in a
    SAVEPOINT: a failure here is logged and rolled back alone, never the status write.
    ``decider`` (default :data:`RUN_ENDED_DECIDER`) names why: ``system:expired`` when the
    run ended because the approval passed its deadline (``approval_expiry``)."""
    try:
        with conn.transaction():
            rows = store._fetchall(  # noqa: SLF001 - store-internal helper, same transaction
                conn,
                "UPDATE approvals SET status='cancelled', decided_by=%s, decided_at=%s "
                "WHERE run_id=%s AND status='pending' RETURNING approval_id, step_id",
                (decider or RUN_ENDED_DECIDER, store._now(), run_id),
            )
    except psycopg.Error as exc:
        logger.warning("closing approvals of run %s (%s) failed: %s", run_id, run_status, exc)
        return []
    return [{"approval_id": r["approval_id"], "step_id": r["step_id"]} for r in rows or []]


def after_run_finished(store: Any, run_id: str, run_status: str,
                       closed_approvals: list[dict], *, decider: str | None = None) -> None:
    """After the terminal status committed: audit each closed approval, close the run's
    login waits and update its failed-run row. Never raises — the status write landed."""
    for row in closed_approvals:
        store.audit(run_id=run_id, event_type="approval.cancelled",
                    payload={**row, "reason": _reason(run_status, decider)})
    try:  # a lingering notice is resolvable (pending_login_waits skips finished runs)
        from .session_resume import close_login_waits
        close_login_waits(store, run_id, run_status)
    except Exception as exc:  # noqa: BLE001 — never undo the status write
        logger.warning("closing login waits of run %s failed: %s", run_id, exc)
    try:  # the "Chạy lỗi" row of a ticket-started run (spec approvals-rejected-block-failed-runs)
        from .auto_run_failure import on_run_finished
        on_run_finished(store, run_id, run_status)
    except Exception as exc:  # noqa: BLE001 — never undo the status write
        logger.warning("failed-run row of run %s not updated: %s", run_id, exc)


def _reason(run_status: str, decider: str | None) -> str:
    """The audit reason: ``expired`` for a deadline, else ``run_<status>`` (#2111)."""
    from .approval_expiry import EXPIRED_DECIDER

    return "expired" if decider == EXPIRED_DECIDER else f"run_{run_status}"

__all__ = ["RUN_ENDED_DECIDER", "after_run_finished", "close_open_approvals",
           "run_has_ended"]
