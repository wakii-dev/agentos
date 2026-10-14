"""qa_scores table — generic Conversation/Document QA scoring results.

Persists one row per scored conversation for ANY QA-scoring use case (pharmacist
chat, call-centre QA, contract review). The schema is the GENERIC score shape — no
use-case columns:

  - conversation_id : the source record id.
  - rubric_id       : which RubricConfig produced the score.
  - intent          : the (LLM-classified or given) conversation intent.
  - total/max_total : the deterministic final score and its ceiling.
  - per_step        : JSONB breakdown {step_id: {score, max, applicable, evidence}}.
  - critical_pct    : điểm-liệt percentage applied (0 = none).
  - owner/group_key : the grouping dimensions (supporter / team-lead, agent / queue).
  - model           : the LLM model id that judged (provenance for a bake-off).
  - run_id          : the scoring-run id (idempotency + drill-down).

Idempotent: one canonical row per (run_id, conversation_id) — a re-run UPSERTs, never
duplicates. Safe to re-run on any existing database (all IF NOT EXISTS).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS qa_scores (
        id              BIGSERIAL   PRIMARY KEY,
        run_id          TEXT        NOT NULL DEFAULT '',
        conversation_id TEXT        NOT NULL,
        rubric_id       TEXT        NOT NULL,
        intent          TEXT        NOT NULL DEFAULT '',
        total           NUMERIC     NOT NULL DEFAULT 0,
        max_total       NUMERIC     NOT NULL DEFAULT 0,
        per_step        JSONB       NOT NULL DEFAULT '{}'::jsonb,
        critical_pct    NUMERIC     NOT NULL DEFAULT 0,
        owner           TEXT        NOT NULL DEFAULT '',
        group_key       TEXT        NOT NULL DEFAULT '',
        model           TEXT        NOT NULL DEFAULT '',
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # Idempotency key: one canonical row per (run_id, conversation_id) — enables the
    # sink's INSERT … ON CONFLICT (run_id, conversation_id) DO UPDATE upsert.
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_qa_scores_run_conversation
    ON qa_scores (run_id, conversation_id)
    """,
    # Aggregate-by-owner / group / intent drill-down.
    "CREATE INDEX IF NOT EXISTS idx_qa_scores_owner ON qa_scores (owner)",
    "CREATE INDEX IF NOT EXISTS idx_qa_scores_group ON qa_scores (group_key)",
    "CREATE INDEX IF NOT EXISTS idx_qa_scores_run ON qa_scores (run_id)",
]


def apply_postgres(conn) -> None:
    """Create the ``qa_scores`` table + indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
