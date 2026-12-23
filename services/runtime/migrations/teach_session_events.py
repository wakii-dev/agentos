"""``teach_session_events`` — the event log behind the teach-session SSE stream (spec
teach-recorded-workflow-e2e D-13 / D-14, R-1 / R-16).

Every write to a teach session still goes through its existing REST route; after
the write, the route appends ONE row here (``seq`` monotonic per session) and
publishes it. ``GET /teach/{id}/events`` only reads: Portal and Cowork both follow
the same session and resume with ``Last-Event-ID = seq``. The primary key
``(teach_session_id, seq)`` makes a duplicate ``seq`` impossible, so two writers
racing on one session fail loud instead of interleaving silently.

* ``kind`` — e.g. ``chat_turn`` · ``draft_patch`` · ``test_replay.*``. An open set
  (like ``human_tasks.task_type``), so it carries no CHECK; the producer names it.
* ``payload`` — already REDACTED by the producer (no PII, no secret).

* ``door`` — ``portal`` · ``cowork`` · ``server`` (Tím / background) or NULL when
  the writer did not say; added by Stage 1 (T-6) with ``ADD COLUMN IF NOT EXISTS``.

Stage 1 (T-6) also adds two counters to ``team_sessions`` (the session row is the
lock both counters are serialised on — see ``services/runtime/teach_events.py``):

* ``draft_version`` — bumped by every write to the draft blob (optimistic
  concurrency for ``PATCH /teach/{id}``: a stale version ⇒ ``409``).
* ``last_event_seq`` — the highest ``seq`` handed out for the session (the next
  event takes ``last_event_seq + 1`` under the row lock; never reused, even after
  the 30-day purge).

Retention is 30 days (a cleanup job deletes by ``created_at`` — this is a
transport log, not a record of business state; the session itself lives in
``team_sessions``). Idempotent (``IF NOT EXISTS``).
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS teach_session_events (
        tenant_id         TEXT NOT NULL,
        teach_session_id  TEXT NOT NULL,                      -- team_sessions.id
        seq               BIGINT NOT NULL CONSTRAINT chk_teach_session_events_seq CHECK (seq > 0),
        kind              TEXT NOT NULL,
        payload           JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (teach_session_id, seq)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_teach_session_events_created "
    "ON teach_session_events (created_at)",
    "ALTER TABLE teach_session_events ADD COLUMN IF NOT EXISTS door TEXT NULL",
    *tenant_rls_statements("teach_session_events"),
    "ALTER TABLE team_sessions ADD COLUMN IF NOT EXISTS draft_version BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE team_sessions ADD COLUMN IF NOT EXISTS last_event_seq BIGINT NOT NULL DEFAULT 0",
)


def apply_postgres(conn) -> None:
    """Apply the table, its index and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
