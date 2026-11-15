"""approvals: a run that ended closes its open approvals (#2111).

``Store.set_run_status`` now moves a run's ``pending`` approvals to ``cancelled`` in
the same transaction that ends the run (``runtime.run_waits``). Two things an existing
database needs for that, both idempotent:

1. ``chk_approvals_status`` admits ``cancelled`` — re-rendered from the ONE vocabulary
   (``_status_vocab.VOCAB['approvals']['status']``), so DDL ≡ vocabulary. A v3 database
   created after this change already has it inline (``base_schema``); DROP + ADD of the
   named constraint is then a no-op rewrite.
2. Backfill: every approval still ``pending`` on a run that GENUINELY ended (a person
   cancelled it, or it really failed) moves to ``cancelled`` with the same
   ``decided_by`` the runtime writes, plus one ``approval.cancelled`` audit
   row each. A run the stale-run reaper failed (``runs.error`` starts with
   ``store.REAPED_ERROR_PREFIX``) is NOT closed: before #2111 the reaper also failed
   PARKED runs whose workflow still waits for the decision, so closing their approval
   could wedge a live workflow. On dev EKS (2026-11-15) that is 10 of the 82 orphaned
   rows (the 10 on user-cancelled runs; the 72 reaped ones are left as they are).
   A second run finds nothing to update.
"""
from __future__ import annotations

from ._status_vocab import check_clause, constraint_name


def statements() -> tuple[tuple[str, tuple], ...]:
    from ..run_waits import RUN_ENDED_DECIDER
    from ..store import _RUN_TERMINAL_STATUSES, REAPED_ERROR_PREFIX
    from ..workers.ho_access import HO_TENANT

    return (
        (f"ALTER TABLE approvals DROP CONSTRAINT IF EXISTS "
         f"{constraint_name('approvals', 'status')}", ()),
        (f"ALTER TABLE approvals ADD {check_clause('approvals', 'status')}", ()),
        ("WITH closed AS ("
         " UPDATE approvals a SET status='cancelled', decided_by=%s,"
         " decided_at=COALESCE(r.finished_at, NOW())"
         " FROM runs r WHERE r.run_id = a.run_id AND a.status = 'pending'"
         " AND r.status = ANY(%s) AND COALESCE(r.error, '') NOT LIKE %s"
         " RETURNING a.approval_id, a.step_id, a.run_id, r.status AS run_status, r.tenant_id)"
         " INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at,"
         " tenant_id) SELECT run_id, %s, 'approval.cancelled',"
         " jsonb_build_object('approval_id', approval_id, 'step_id', step_id,"
         " 'reason', 'run_' || run_status), NOW(), COALESCE(NULLIF(tenant_id, ''), %s)"
         " FROM closed",
         (RUN_ENDED_DECIDER, list(_RUN_TERMINAL_STATUSES), REAPED_ERROR_PREFIX + "%",
          RUN_ENDED_DECIDER, HO_TENANT)),
    )


def apply_postgres(conn) -> None:
    """Widen the CHECK and close orphaned pending approvals. Idempotent."""
    with conn.cursor() as cur:
        for sql, params in statements():
            cur.execute(sql, params)
    conn.commit()


__all__ = ["apply_postgres", "statements"]
