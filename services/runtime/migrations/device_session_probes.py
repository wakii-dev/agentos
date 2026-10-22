"""``device_session_probes`` — "is the login still alive on that machine?" (spec
teach-recorded-workflow-e2e D-11 / D-14, R-13).

Before a scheduled firing of a workflow that has machine steps, the core sends one
``edge_jobs`` row of kind ``session_probe`` per (machine, origin, browser profile)
— read-only, L0: open the origin in that profile, run login detection, close. The
outcome lands in ``result``; ``login_required`` notifies the owner once, and
``open_login`` (also an ``edge_jobs`` kind, linked by ``edge_jobs.probe_id``) opens
the sign-in page on request.

De-dup is a schema fact, not a code habit: at most ONE probe per (tenant, workflow,
firing, origin, profile_key) — the partial unique index below — so a re-sent
schedule tick or a retried activity cannot notify twice (same idea as the vault
session-alert de-dup). Manual probes (no ``firing_at``) are not de-duplicated.

* ``profile_mode`` — ``default`` (the person's normal Chrome) | ``isolated`` (a
  Cowork-managed profile for one map row). ``profile_key`` is a hash
  (sha256(tenant, workflow, step, row_key)) — never an account name; ``''`` for
  the default profile so the de-dup key has no NULL in it.

Vocabularies from ``_status_vocab`` (named CHECKs). Idempotent (``IF NOT EXISTS``);
requires ``edge_devices`` / ``edge_jobs`` / ``workflows`` (core DDL).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS device_session_probes (
        probe_id      TEXT PRIMARY KEY,                       -- 'dsp_' + 16 hex
        tenant_id     TEXT NOT NULL,
        device_id     TEXT NOT NULL REFERENCES edge_devices(device_id),
        origin        TEXT NOT NULL,                          -- scheme://host[:port]
        profile_key   TEXT NOT NULL DEFAULT '',
        profile_mode  TEXT NOT NULL DEFAULT 'default'
                      {_chk('device_session_probes', 'profile_mode')},
        workflow_id   TEXT REFERENCES workflows(id),          -- NULL for a manual probe
        firing_at     TIMESTAMPTZ,                            -- the scheduled firing it guards
        result        TEXT NOT NULL DEFAULT 'pending'
                      {_chk('device_session_probes', 'result')},
        job_id        TEXT REFERENCES edge_jobs(job_id),
        notified_at   TIMESTAMPTZ,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # Stage 1 (T-4): which machine step / map row the probe guards (the notice and the
    # sign-in window name the row), and when the machine answered.
    "ALTER TABLE device_session_probes ADD COLUMN IF NOT EXISTS step_id TEXT",
    "ALTER TABLE device_session_probes ADD COLUMN IF NOT EXISTS row_label TEXT",
    "ALTER TABLE device_session_probes ADD COLUMN IF NOT EXISTS url TEXT",
    "ALTER TABLE device_session_probes ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_device_session_probes_firing "
    "ON device_session_probes (tenant_id, workflow_id, firing_at, origin, profile_key) "
    "WHERE workflow_id IS NOT NULL AND firing_at IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_device_session_probes_device "
    "ON device_session_probes (device_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_device_session_probes_job "
    "ON device_session_probes (job_id) WHERE job_id IS NOT NULL",
    *tenant_rls_statements("device_session_probes"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its indexes and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
