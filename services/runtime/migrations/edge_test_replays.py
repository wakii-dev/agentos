"""``edge_test_replays`` — evidence of a trial replay of a taught step (spec
teach-recorded-workflow-e2e D-6 / D-14, R-6 / R-10).

"Chạy thử" a machine step while teaching: the core sends an ``edge_jobs`` row of
kind ``replay_test`` (linked back here by ``edge_jobs.test_replay_id``; no ``runs``
row is created), the machine replays the recording with ``params`` and stops before
any submit, and the deterministic diff of expected ↔ actual lands in ``verdict`` /
``diff``. A PASS is what the trial of that node is pinned to (``recording_id`` +
``recording_version``); a later recording edit makes it stale.

Evidence is never deleted: no ``DELETE`` path, no ``ON DELETE CASCADE``.
``recording_id`` deliberately has no FK either — a recording removed later must
not take its test history with it (the id stays a readable fact).

* ``verdict`` — ``pending`` until the job ends, then ``pass`` | ``fail`` (the diff
  disagreed; ``fail_reason`` names why) | ``error`` (the replay itself broke).
* ``reason_code`` — WHY the browser stopped (e.g. ``step_2_element_not_found``),
  next to ``fail_reason`` (the verdict family) and ``failed_step_seq`` (where).
* ``object_key`` — the downloaded file on object storage (MinIO), never local FS.
* ``param_schema_hash`` — sha256 of the recording's parameter schema at test time;
  ``stale`` (computed on read) = version or hash moved since.

Vocabulary from ``_status_vocab`` (named CHECK). Idempotent (``IF NOT EXISTS``);
requires ``edge_jobs`` / ``edge_devices`` (core DDL).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS edge_test_replays (
        test_replay_id    TEXT PRIMARY KEY,                   -- 'etr_' + 16 hex
        tenant_id         TEXT NOT NULL,
        teach_session_id  TEXT NOT NULL,                      -- team_sessions.id
        step_key          TEXT NOT NULL,                      -- the step inside the draft
        recording_id      TEXT NOT NULL,                      -- skill_recordings.id (no FK: evidence outlives it)
        recording_version INTEGER NOT NULL,
        params            JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        verdict           TEXT NOT NULL DEFAULT 'pending'
                          {_chk('edge_test_replays', 'verdict')},
        fail_reason       TEXT,
        step_results      JSONB NOT NULL DEFAULT '[]'::jsonb,
        object_key        TEXT,
        diff              JSONB,
        job_id            TEXT REFERENCES edge_jobs(job_id),
        device_id         TEXT REFERENCES edge_devices(device_id),
        created_by        TEXT NOT NULL,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        finished_at       TIMESTAMPTZ
    )
    """,
    # Stage 1 (T-4): what the evidence is pinned to besides the recording version
    # (R-10 — a schema edit makes it stale; '' = unknown ⇒ always stale), the failing
    # step, the downloaded file's facts and the 5-row preview shown on the card.
    "ALTER TABLE edge_test_replays ADD COLUMN IF NOT EXISTS "
    "param_schema_hash TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE edge_test_replays ADD COLUMN IF NOT EXISTS failed_step_seq INTEGER",
    "ALTER TABLE edge_test_replays ADD COLUMN IF NOT EXISTS file_meta JSONB",
    "ALTER TABLE edge_test_replays ADD COLUMN IF NOT EXISTS preview JSONB",
    # TD-1157: the extension's failure code as the host filtered it (``[a-z0-9_:.-]``,
    # ≤ 128, a known family, else ``reason_unparseable``) — never free text. NULL when
    # the replay did not fail in the browser (pass, login, timeout, an old host).
    "ALTER TABLE edge_test_replays ADD COLUMN IF NOT EXISTS reason_code TEXT",
    "CREATE INDEX IF NOT EXISTS idx_edge_test_replays_step "
    "ON edge_test_replays (tenant_id, teach_session_id, step_key, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_edge_test_replays_job "
    "ON edge_test_replays (job_id) WHERE job_id IS NOT NULL",
    *tenant_rls_statements("edge_test_replays"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its indexes and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
