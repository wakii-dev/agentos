"""approvals partial-UNIQUE(run_id, step_id) WHERE status='pending' — the
data-layer idempotency key for the duplicate-PENDING-approval half of P1-8.

MR-F / P1-8 (P2 hardening). ``step_started`` is made idempotent at the schema
level by ``run_steps``'s own ``uq_run_steps`` UNIQUE(run_id, step_id) → UPSERT
(declared inline by ``agentos_core``). The
duplicate-pending-approval half, however, was enforced ONLY by the best-effort
``find_open_approval()`` pre-check inside the ``record_*_approval_step``
activities — a classic read-then-write TOCTOU: two CONCURRENT attempts of the
same approval-creation activity could both see "no existing pending row" and both
INSERT, re-creating the exact duplicate pending approval the fix targets. (In
practice Temporal serializes the attempts of a single activity execution, so the
window is narrow — hence P2 — but the step row stays single while two approvals
could attach to it.)

This closes the window at the data layer with a PARTIAL UNIQUE index on
``approvals(run_id, step_id) WHERE status='pending'``: a second concurrent
PENDING insert for the same step is rejected by the index, so ``create_approval``
can use ``ON CONFLICT … DO NOTHING`` and fall back to the existing pending row.

Why PARTIAL (``WHERE status='pending'``) and not a full UNIQUE(run_id, step_id):
the auto-skip / auto-approve paths create an approval and immediately decide it
TERMINAL in the same activity, and a step may legitimately be re-approved across
distinct runs of the lifecycle — so MULTIPLE terminal (approved/rejected)
approvals for one (run_id, step_id) are valid and must NOT be constrained. Only
at most ONE *pending* approval per step is the invariant.

Dedup-safe + idempotent (the §4.1 dirty-DB rule): a legacy table may already
carry duplicate PENDING approvals from before this index. Creating a UNIQUE index
on a table that violates it would FAIL and break boot. So this migration first
COLLAPSES any existing duplicate pending groups — keeping the OLDEST pending row
per (run_id, step_id) (the canonical first-attempt row, by ``created_at`` then
``approval_id``) and DELETING the later pending phantoms — then creates the
partial UNIQUE index. A phantom pending approval was never acted upon (no
signature, never signalled the run), so deleting it is safe and mirrors the
``run_steps`` dedup precedent; it also avoids touching ``approvals.status``
with an out-of-vocabulary value that the later ``chk_approvals_status`` CHECK
(``pending``/``approved``/``rejected``) would reject. Both steps are guarded so a
re-run is a no-op and a hiccup never breaks boot.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # 1. Collapse pre-existing duplicate PENDING approvals (keep the oldest per
    #    step, delete the later phantoms). A phantom pending approval was never
    #    signed/signalled, so deleting it is safe and
    #    avoids an out-of-vocabulary status the chk_approvals_status CHECK rejects.
    #    Guarded → self-heals a dirty DB without breaking boot.
    """
    DO $$ BEGIN
        DELETE FROM approvals a
        WHERE a.status = 'pending'
          AND a.approval_id NOT IN (
              SELECT keep.approval_id FROM (
                  SELECT DISTINCT ON (run_id, step_id) approval_id
                  FROM approvals
                  WHERE status = 'pending'
                  ORDER BY run_id, step_id, created_at ASC, approval_id ASC
              ) keep
          );
    EXCEPTION WHEN undefined_table OR undefined_column THEN NULL;
    END $$
    """,
    # 2. The partial UNIQUE index that makes (run_id, step_id) the idempotency key
    #    for PENDING approvals. Enables ON CONFLICT (run_id, step_id) WHERE
    #    status='pending' DO NOTHING inference. Idempotent via IF NOT EXISTS.
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_pending_run_step "
    "ON approvals(run_id, step_id) WHERE status = 'pending'",
]


def apply_postgres(conn) -> None:
    """Add the partial UNIQUE(run_id, step_id) WHERE status='pending' idempotency
    key to ``approvals`` so a concurrent duplicate pending insert is rejected at
    the data layer. Dedup-safe (collapses any pre-existing duplicate pending
    groups, keeping the oldest) + idempotent. Never breaks boot on a dirty DB."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
