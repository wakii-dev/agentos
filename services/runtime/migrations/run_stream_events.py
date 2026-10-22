"""``run_stream_events`` — the durable log behind ``GET /runs/{run_id}/events`` (spec
teach-recorded-workflow-e2e R-16 / D-13; review UI-1).

The run stream used to number its frames with a per-pod, in-memory counter (the
``sse_bus`` id), so a reconnect to another API replica — or to the same pod after a
restart — resumed from an id that meant nothing there and the Portal dropped every
later ``map_item`` / ``awaiting_login`` / ``run_result`` frame. Every envelope
published on a run topic is now ALSO a row here, numbered by ``seq`` (monotonic and
gapless per run, Postgres-assigned), and the stream replays rows with
``seq > Last-Event-ID`` — the same model as ``teach_session_events``.

* ``run_stream_seq`` — one counter row per run (``last_seq``). The next event bumps it
  with ``INSERT … ON CONFLICT DO UPDATE … RETURNING`` inside the writer's transaction;
  the row lock serialises two writers of one run until commit, so ``seq`` order is
  commit order (a reader never sees seq N+1 before N). A counter is never reset, so a
  purged ``seq`` is never handed out again.
* ``run_stream_events.envelope`` — the ADR-0005 envelope exactly as delivered
  (``event``, ``data``, ``ts``, ``run_id``, ``trace_id``, ``tenant``).
* No FK to ``runs``: publishers may name a run before its row commits (and the log
  outlives a deleted run until the retention sweep).

Retention: 30 days by ``created_at`` (``services/api/devices_gc.py`` sweep, the same
one that purges ``teach_session_events``). Idempotent (``IF NOT EXISTS``).
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS run_stream_seq (
        run_id    TEXT PRIMARY KEY,
        last_seq  BIGINT NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_stream_events (
        run_id      TEXT NOT NULL,
        seq         BIGINT NOT NULL CONSTRAINT chk_run_stream_events_seq CHECK (seq > 0),
        tenant_id   TEXT NOT NULL DEFAULT '',
        event       TEXT NOT NULL,
        envelope    JSONB NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (run_id, seq)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_run_stream_events_created "
    "ON run_stream_events (created_at)",
    *tenant_rls_statements("run_stream_events"),
)


def apply_postgres(conn) -> None:
    """Apply both tables, the retention index and the tenant policy. Idempotent."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
