"""``edge_write_confirmations`` + ``edge_standing_approvals`` (spec mcp-enablement R-13).

A recorded form submit runs on the person's machine at L3, above the policy pack's
L2 ceiling. The machine fills the form, pauses and asks; the core answers with a
signed reference (``devices/write_approvals.py``). These two tables are the core's
half of that exchange, owned by the devices domain like every other ``edge_*``
table (the gateway has no database):

* ``edge_write_confirmations`` — ONE row per submit, manual or automatic, holding
  the form summary the person saw (or that a standing approval answered for), so
  "what did that machine send?" is always answerable. Lifecycle by ``status``,
  never deleted. At most one ``pending`` row per job (partial unique index), which
  is what makes a re-sent ``approval_request`` idempotent.
* ``edge_standing_approvals`` — "Tự duyệt các lần sau" for one (workflow, step,
  user, machine), bound to the workflow fingerprint it was given under. Revoked or
  invalidated rows stay (soft-delete by ``status``); at most one ``active`` row per
  key (partial unique index).

Two additive columns ride along (B 2026-10-21, TD-0674 / TD-0676), each an
``ADD COLUMN IF NOT EXISTS`` for databases created before them:

* ``skill_recordings.effect`` — ``read`` | ``write`` | NULL (unclassified ⇒ write);
  the same named CHECK the core DDL carries for new databases.
* ``edge_standing_approvals.created_by_roles`` — the creator's roles when the
  standing approval was given; it stops being honoured once those roles no longer
  pass ``devices.link`` (NULL ⇒ a person is asked).

Vocabularies come from ``_status_vocab`` (named CHECKs). Idempotent: every
statement is ``IF NOT EXISTS``, so the two-pass migration run is a no-op on the
second pass. Requires ``edge_jobs`` / ``edge_devices`` (core DDL) — their absence
means the order is wrong and must fail loudly.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS edge_write_confirmations (
        confirmation_id      TEXT PRIMARY KEY,                  -- 'dwc_' + 16 hex
        tenant_id            TEXT NOT NULL,
        job_id               TEXT NOT NULL REFERENCES edge_jobs(job_id),
        run_id               TEXT NOT NULL,
        step_id              TEXT NOT NULL,
        device_id            TEXT NOT NULL REFERENCES edge_devices(device_id),
        user_sub             TEXT NOT NULL,                     -- the machine's owner
        workflow_id          TEXT,
        workflow_fingerprint TEXT NOT NULL DEFAULT '',
        level                SMALLINT NOT NULL CHECK (level BETWEEN 0 AND 5),
        summary              JSONB NOT NULL,                    -- EdgeJobFormSummary
        summary_hash         TEXT NOT NULL,
        mode                 TEXT NOT NULL DEFAULT 'manual'
                             {_chk('edge_write_confirmations', 'mode')},
        standing_id          TEXT,
        status               TEXT NOT NULL
                             {_chk('edge_write_confirmations', 'status')},
        decided_by           TEXT,
        decided_at           TIMESTAMPTZ,
        reason               TEXT,
        approval_ref         JSONB,                             -- EdgeWriteApprovalRef, signed
        expires_at           TIMESTAMPTZ NOT NULL,
        result_delivered_at  TIMESTAMPTZ,
        created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_edge_write_conf_pending_job "
    "ON edge_write_confirmations (job_id) WHERE status = 'pending'",
    "CREATE INDEX IF NOT EXISTS idx_edge_write_conf_device_status "
    "ON edge_write_confirmations (device_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_edge_write_conf_tenant_user "
    "ON edge_write_confirmations (tenant_id, user_sub, created_at DESC)",
    f"""
    CREATE TABLE IF NOT EXISTS edge_standing_approvals (
        standing_id          TEXT PRIMARY KEY,                  -- 'dsa_' + 16 hex
        tenant_id            TEXT NOT NULL,
        workflow_id          TEXT NOT NULL,
        step_id              TEXT NOT NULL,
        user_sub             TEXT NOT NULL,
        device_id            TEXT NOT NULL REFERENCES edge_devices(device_id),
        workflow_fingerprint TEXT NOT NULL,
        status               TEXT NOT NULL DEFAULT 'active'
                             {_chk('edge_standing_approvals', 'status')},
        created_from         TEXT,                              -- the dwc_ it was given on
        created_by           TEXT NOT NULL,
        created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        ended_by             TEXT,
        ended_at             TIMESTAMPTZ,
        end_reason           TEXT,
        last_used_at         TIMESTAMPTZ
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_edge_standing_active_key "
    "ON edge_standing_approvals (tenant_id, workflow_id, step_id, user_sub, device_id) "
    "WHERE status = 'active'",
    "CREATE INDEX IF NOT EXISTS idx_edge_standing_tenant_user "
    "ON edge_standing_approvals (tenant_id, user_sub, created_at DESC)",
    "ALTER TABLE edge_standing_approvals ADD COLUMN IF NOT EXISTS created_by_roles JSONB",
    "ALTER TABLE skill_recordings ADD COLUMN IF NOT EXISTS effect TEXT "
    + _chk("skill_recordings", "effect"),
)


def apply_postgres(conn) -> None:
    """Apply both tables and their indexes. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
