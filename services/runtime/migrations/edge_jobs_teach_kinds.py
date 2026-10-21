"""``edge_jobs`` learns three run-less kinds + a browser profile (spec
teach-recorded-workflow-e2e D-6 / D-7 / D-11 / D-14).

Until now every machine job belonged to a shift: ``run_id NOT NULL REFERENCES runs``
and ``UNIQUE (run_id, step_id)``. Three new kinds do not:

* ``replay_test``   — a trial replay while teaching. Linked to
  ``edge_test_replays`` by ``test_replay_id``; it never creates a ``runs`` row.
* ``session_probe`` — "is the login alive?" before a firing. Linked to
  ``device_session_probes`` by ``probe_id``.
* ``open_login``    — open the sign-in page for the machine's owner, either from a
  probe (``probe_id``) or for a parked run (``run_id``, BYOT ``awaiting_login``).

So ``run_id`` becomes NULLABLE, and WHICH link a row must carry is a named CHECK
(``chk_edge_jobs_linkage``) keyed on ``kind`` — a job with no owner, or a run-bound
kind without its run, is refused by the database instead of being an orphan the
reconciler cannot place. ``UNIQUE (run_id, step_id)`` stays: NULL ``run_id`` rows
are not constrained by it, and every run-bound kind still is.

``profile`` (JSONB, nullable) is the browser profile the host must use —
``{"mode": "default"|"isolated", "key": "<sha256 hex>"}`` per
``contracts/schemas/edge-job.schema.json``; the host refuses a job whose profile it
cannot honour (``profile_unavailable``), never falling back to the default one.

``edge_jobs.kind`` is widened in ``_status_vocab`` (a FRESH database renders the
wider CHECK inline from the core DDL); the DROP/ADD below converges a database
created before — the ``run_awaiting_login`` pattern, rendered from the vocabulary
so the two can never disagree. The re-ADD only GROWS the set, so it cannot fail on
existing rows. Every other statement is ``IF NOT EXISTS`` / naturally repeatable.

Order: runs AFTER ``edge_test_replays`` and ``device_session_probes`` (FK targets).
"""
from __future__ import annotations

from ._status_vocab import check_clause, constraint_name

LINKAGE_CONSTRAINT = "chk_edge_jobs_linkage"

_LINKAGE_CHECK = (
    f"ALTER TABLE edge_jobs ADD CONSTRAINT {LINKAGE_CONSTRAINT} CHECK (CASE kind "
    "WHEN 'replay_test' THEN test_replay_id IS NOT NULL AND run_id IS NULL "
    "AND probe_id IS NULL "
    "WHEN 'session_probe' THEN probe_id IS NOT NULL AND run_id IS NULL "
    "AND test_replay_id IS NULL "
    "WHEN 'open_login' THEN (probe_id IS NOT NULL) <> (run_id IS NOT NULL) "
    "AND test_replay_id IS NULL "
    "ELSE run_id IS NOT NULL AND test_replay_id IS NULL AND probe_id IS NULL END)"
)

STATEMENTS: tuple[str, ...] = (
    # ── kind ⊕ replay_test, session_probe, open_login (rendered from the vocab) ──
    f"ALTER TABLE edge_jobs DROP CONSTRAINT IF EXISTS {constraint_name('edge_jobs', 'kind')}",
    f"ALTER TABLE edge_jobs ADD {check_clause('edge_jobs', 'kind')}",
    # ── run-less jobs: the run link becomes optional, the owner link explicit ──
    "ALTER TABLE edge_jobs ALTER COLUMN run_id DROP NOT NULL",
    "ALTER TABLE edge_jobs ADD COLUMN IF NOT EXISTS profile JSONB",
    "ALTER TABLE edge_jobs ADD COLUMN IF NOT EXISTS test_replay_id TEXT "
    "REFERENCES edge_test_replays(test_replay_id)",
    "ALTER TABLE edge_jobs ADD COLUMN IF NOT EXISTS probe_id TEXT "
    "REFERENCES device_session_probes(probe_id)",
    f"ALTER TABLE edge_jobs DROP CONSTRAINT IF EXISTS {LINKAGE_CONSTRAINT}",
    _LINKAGE_CHECK,
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_test_replay "
    "ON edge_jobs (test_replay_id) WHERE test_replay_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_probe "
    "ON edge_jobs (probe_id) WHERE probe_id IS NOT NULL",
)


def apply_postgres(conn) -> None:
    """Widen ``edge_jobs`` for the run-less kinds. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["LINKAGE_CONSTRAINT", "STATEMENTS", "apply_postgres"]
