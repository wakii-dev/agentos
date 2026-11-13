"""``teach_step_recordings`` — which recording a teach-session step replays (spec
``tax-reconciliation-onboarding`` R-4 / G-3).

Why a table, not a column on ``skill_recordings``
-------------------------------------------------
A recording row is filed under ONE owner, but the binding this spec needs is
many-to-one: three "tải file thuế — MST …" steps of one teach session replay the
SAME portal recording with different params. So the (session, step) → recording
link is its own row; the recording itself stays where taught steps live.

``teach_session_id`` is the Dạy việc session id (``team_sessions.id`` — the id
``/teach/{session_id}/activate`` takes). ``step_key`` is the step's key inside
that session's draft (the proposal card's ``config_draft.step_key``, else its
``id``). One row per step: re-recording or re-attaching a step replaces it.

Idempotent (``IF NOT EXISTS``), so the two-pass migration run is a no-op on the
second pass. Deleting a recording removes its bindings (``ON DELETE CASCADE``)
so a step never points at a row that is gone — the run then fails the step with
``recording_missing`` instead.
"""
from __future__ import annotations

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS teach_step_recordings (
        tenant_id        TEXT NOT NULL,
        teach_session_id TEXT NOT NULL,
        step_key         TEXT NOT NULL,
        recording_id     TEXT NOT NULL REFERENCES skill_recordings(id) ON DELETE CASCADE,
        recorded_here    BOOLEAN NOT NULL DEFAULT FALSE,
        bound_by         TEXT NOT NULL DEFAULT '',
        bound_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, teach_session_id, step_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_teach_step_recordings_recording "
    "ON teach_step_recordings (tenant_id, recording_id)",
)


def apply_postgres(conn) -> None:
    """Apply the table. Safe to call repeatedly; requires ``skill_recordings``
    (core DDL) — its absence means the order is wrong and must fail loudly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
