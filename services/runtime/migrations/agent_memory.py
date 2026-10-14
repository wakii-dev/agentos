"""Agent memory schema: agent_memory (KV) + 3 typed-memory tables.

WS 2.5 — short-term / long-term KV memory with TTL, access control, poisoning.
Wave B2 (R-05/R-07) — adds the three net-new agent memory *types* as dedicated
tables (episodic / semantic / procedural), and widens the ``agent_memory.kind``
CHECK so the KV store can also tag the new kinds. Every statement is idempotent
so the boot migration runner can re-apply it safely.

Design notes:
  * Episodic memory lives in its own table (NOT the audit ledger) so its
    retention policy can expire independently of compliance audit history.
  * Semantic memory stores the embedding as JSON text (portable across
    Postgres + the SQLite test double); recall is brute-force cosine over the
    per-agent capped row set, reusing the R-01 embedding provider.
  * Procedural memory is curated/human-approved only in the MVP (``approved``
    flag); agents read approved procedures but do not auto-write them.
"""
from __future__ import annotations

POSTGRES_AGENT_MEMORY = [
    """
    CREATE TABLE IF NOT EXISTS agent_memory (
        id BIGSERIAL PRIMARY KEY,
        agent_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('short_term', 'long_term')),
        key TEXT NOT NULL,
        value JSONB NOT NULL DEFAULT '{}',
        ttl_seconds INTEGER,
        expires_at TIMESTAMPTZ,
        access_role TEXT,
        poison_score REAL NOT NULL DEFAULT 0.0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_agent_memory_tenant ON agent_memory(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_memory_agent ON agent_memory(agent_id, tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_memory_key ON agent_memory(tenant_id, key)",
    "CREATE INDEX IF NOT EXISTS idx_agent_memory_expires ON agent_memory(expires_at) WHERE expires_at IS NOT NULL",
    # Widen the kind CHECK to admit the B2 typed kinds (drop-then-add = idempotent).
    "ALTER TABLE agent_memory DROP CONSTRAINT IF EXISTS agent_memory_kind_check",
    """
    ALTER TABLE agent_memory ADD CONSTRAINT agent_memory_kind_check
        CHECK (kind IN ('short_term', 'long_term', 'episodic', 'semantic', 'procedural'))
    """,
    # ── Episodic memory (run-episode events) ────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS agent_episodic (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        run_id TEXT NOT NULL DEFAULT '',
        event_type TEXT NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}',
        poison_score REAL NOT NULL DEFAULT 0.0,
        expires_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_agent_episodic_scope ON agent_episodic(tenant_id, agent_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_episodic_run ON agent_episodic(tenant_id, run_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_episodic_expires ON agent_episodic(expires_at) WHERE expires_at IS NOT NULL",
    # ── Semantic memory (embedding-backed recall) ───────────────────────────
    """
    CREATE TABLE IF NOT EXISTS agent_semantic (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        source_ref TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL,
        embedding TEXT NOT NULL,
        model_id TEXT NOT NULL DEFAULT '',
        dim INTEGER NOT NULL DEFAULT 0,
        metadata JSONB NOT NULL DEFAULT '{}',
        poison_score REAL NOT NULL DEFAULT 0.0,
        expires_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_agent_semantic_scope ON agent_semantic(tenant_id, agent_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_semantic_expires ON agent_semantic(expires_at) WHERE expires_at IS NOT NULL",
    # ── Procedural memory (curated reusable skills) ─────────────────────────
    """
    CREATE TABLE IF NOT EXISTS agent_procedural (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        skill_key TEXT NOT NULL,
        steps JSONB NOT NULL DEFAULT '[]',
        description TEXT NOT NULL DEFAULT '',
        success_count INTEGER NOT NULL DEFAULT 0,
        failure_count INTEGER NOT NULL DEFAULT 0,
        approved BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (tenant_id, agent_id, skill_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_agent_procedural_scope ON agent_procedural(tenant_id, agent_id)",
]


def apply_postgres(conn) -> None:
    """Apply agent memory tables (KV + episodic/semantic/procedural) to
    PostgreSQL. Idempotent — safe to re-run from the boot migration runner."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AGENT_MEMORY:
            cur.execute(ddl)
    conn.commit()
