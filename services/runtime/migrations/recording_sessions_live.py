"""Migration: ``recording_sessions_live`` — live browser record/replay session registry.

Backs multi-user concurrent record/replay (spec
``browser-record-multiuser-isolation``, Design A = browser-server pool, R-6/R-8).
Today a live recording's state lives only in one API pod's RAM (``_active_recordings``),
so the live WS must hit that exact pod and the global cap is 1. This table
externalizes the live-session registry so:

* the live ``/stream`` + ``/sessions/{id}/browser`` WS can be routed to whichever
  browser-server-pool process holds the session (``pool_endpoint`` / ``context_ref``),
  even with API replicas > 1 (R-6);
* concurrency is counted PER-TENANT / PER-OWNER (not a process-global dict),
  lifting the global cap to the pool's real capacity (R-1/R-2);
* a background GC can find idle/orphaned sessions (``last_seen_at``) and tear the
  browser context down so nothing leaks (R-8).

Rows are EPHEMERAL — created on record/test-run start, deleted on stop/discard/GC.
This is operational state, NOT an audit trail (the durable recording lands in
``skill_recordings`` on stop, unchanged). Tenant-scoped on every read.

Idempotent (``CREATE TABLE/INDEX IF NOT EXISTS``); wired into
``migrations/__init__._apply_all`` like the other per-feature migrations (the
advisory lock at ``apply()`` serializes DDL across concurrently booting pods).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS recording_sessions_live (
        recording_id  TEXT PRIMARY KEY,
        session_id    TEXT NOT NULL,
        skill_id      TEXT NOT NULL,
        tenant_id     TEXT NOT NULL,
        owner         TEXT NOT NULL,
        kind          TEXT NOT NULL DEFAULT 'record'
                          CHECK (kind IN ('record', 'test_run')),
        pool_endpoint TEXT,
        context_ref   TEXT,
        status        TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'closing', 'closed')),
        started_at    TIMESTAMPTZ DEFAULT now(),
        last_seen_at  TIMESTAMPTZ DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_rec_live_tenant ON recording_sessions_live(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_rec_live_owner ON recording_sessions_live(owner, status)",
    "CREATE INDEX IF NOT EXISTS idx_rec_live_last_seen ON recording_sessions_live(last_seen_at) WHERE status = 'active'",
]


def apply_postgres(conn) -> None:
    """Apply the recording_sessions_live DDL to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
