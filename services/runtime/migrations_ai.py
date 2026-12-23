"""Migration: ``ai_invocations`` — the LLM audit trail (D0.3).

PostgreSQL only. Deliberately separate from ``worker_invocations``: the
AI-specific columns (tokens, latency, redaction, model tier, cost) do not belong
in the skill-execution table, and the two have different retention profiles.

The table NAME is unchanged in v3 (``tables_unchanged`` in the naming map — not to
be confused with v2's ``agent_invocations``, which became ``worker_invocations``).
Two column changes:

* ``agent_id`` → ``skill_id``. Verified at the writer: ``ai/audit.py`` takes the id
  from the currently-running node's ``meta`` and stores it next to ``step_id``, so
  it has always identified the DAG node — i.e. the SKILL.
* ``worker_id`` is NEW (map ``columns_add_in_t33``). ADR-0058 §7d wants cost and
  audit attributable to the worker+skill PAIR; with only the node id, LLM spend
  could not be rolled up per digital worker.

The status CHECK is declared here, named and rendered from ``_status_vocab``
(B-P0-2), rather than bolted on later as a NOT VALID constraint. The v2 trail of
``ALTER TABLE … ADD COLUMN IF NOT EXISTS`` for columns that are now in the CREATE
is gone — on a v3 database there is no earlier shape to catch up with.
Idempotent.
"""
from __future__ import annotations

from .migrations._status_vocab import check_clause as _chk

POSTGRES_AI_SCHEMA = [
    f"""
    CREATE TABLE IF NOT EXISTS ai_invocations (
        invocation_id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL DEFAULT 'synthetic',
        domain TEXT,
        actor TEXT,
        feature TEXT NOT NULL,
        model TEXT NOT NULL,
        model_tier TEXT,
        input_tokens INTEGER,
        output_tokens INTEGER,
        cache_read_tokens INTEGER,
        cache_creation_tokens INTEGER,
        latency_ms INTEGER,
        status TEXT NOT NULL {_chk('ai_invocations', 'status')},
        error_code TEXT,
        fallback BOOLEAN DEFAULT FALSE,
        redaction_policy_key TEXT,
        redaction_applied BOOLEAN DEFAULT FALSE,
        idempotency_key TEXT,
        run_id TEXT,
        template_id TEXT,
        request_hash TEXT,
        response_hash TEXT,
        provider TEXT,
        cost_usd NUMERIC(18,8),
        step_id TEXT,
        skill_id TEXT,
        worker_id TEXT,
        preflight_input_tokens INTEGER,
        max_input_tokens INTEGER,
        usage_unavailable BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ai_inv_tenant_feature_ts "
    "ON ai_invocations(tenant_id, feature, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_ai_inv_run ON ai_invocations(run_id)",
    # Per-worker LLM spend rollup (ADR-0058 §7d).
    "CREATE INDEX IF NOT EXISTS idx_ai_inv_worker "
    "ON ai_invocations(worker_id) WHERE worker_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_inv_idempotency "
    "ON ai_invocations(idempotency_key) WHERE idempotency_key IS NOT NULL",
]


def apply_postgres(conn) -> None:
    """Apply the ``ai_invocations`` DDL to a psycopg connection. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AI_SCHEMA:
            cur.execute(ddl)
    conn.commit()
