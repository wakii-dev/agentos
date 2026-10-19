"""Worker memory: ``worker_memory`` (KV) + the three typed-memory tables.

v3 names (``contracts/naming-map.json`` → ``tables`` / ``columns``):
``agent_memory`` → ``worker_memory``, ``agent_episodic`` → ``worker_episodic``,
``agent_semantic`` → ``worker_semantic``, ``agent_procedural`` → ``worker_procedural``,
and ``agent_id`` → ``worker_id`` throughout (memory belongs to the digital WORKER —
the persona that accumulates experience — not to a skill, which is a reusable step).

Design notes kept from the original model:
  * Episodic memory lives in its own table (NOT the audit ledger) so its retention
    can expire independently of compliance history.
  * Semantic memory stores the embedding as JSON text; recall is a brute-force
    cosine over the per-worker capped row set.
  * Procedural memory is curated/human-approved only (``approved``): a worker reads
    approved procedures and never auto-writes them.

The v2 "widen the kind CHECK" step (``DROP CONSTRAINT IF EXISTS
agent_memory_kind_check`` then re-ADD) is gone: a v3 database is created with the
full value set inline, under an explicit name, rendered from ``_status_vocab`` —
there is no narrower historical state to repair. Idempotent.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

POSTGRES_WORKER_MEMORY = [
    f"""
    CREATE TABLE IF NOT EXISTS worker_memory (
        id BIGSERIAL PRIMARY KEY,
        worker_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        kind TEXT NOT NULL {_chk('worker_memory', 'kind')},
        key TEXT NOT NULL,
        value JSONB NOT NULL DEFAULT '{{}}',
        ttl_seconds INTEGER,
        expires_at TIMESTAMPTZ,
        access_role TEXT,
        poison_score REAL NOT NULL DEFAULT 0.0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_worker_memory_tenant ON worker_memory(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_memory_worker ON worker_memory(worker_id, tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_memory_key ON worker_memory(tenant_id, key)",
    "CREATE INDEX IF NOT EXISTS idx_worker_memory_expires "
    "ON worker_memory(expires_at) WHERE expires_at IS NOT NULL",
    # ── Episodic memory (run-episode events) ────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS worker_episodic (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        worker_id TEXT NOT NULL,
        run_id TEXT NOT NULL DEFAULT '',
        event_type TEXT NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}',
        poison_score REAL NOT NULL DEFAULT 0.0,
        expires_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_worker_episodic_scope ON worker_episodic(tenant_id, worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_episodic_run ON worker_episodic(tenant_id, run_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_episodic_expires "
    "ON worker_episodic(expires_at) WHERE expires_at IS NOT NULL",
    # ── Semantic memory (embedding-backed recall) ───────────────────────────
    """
    CREATE TABLE IF NOT EXISTS worker_semantic (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        worker_id TEXT NOT NULL,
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
    "CREATE INDEX IF NOT EXISTS idx_worker_semantic_scope ON worker_semantic(tenant_id, worker_id)",
    "CREATE INDEX IF NOT EXISTS idx_worker_semantic_expires "
    "ON worker_semantic(expires_at) WHERE expires_at IS NOT NULL",
    # ── Procedural memory (curated, reusable procedures) ────────────────────
    """
    CREATE TABLE IF NOT EXISTS worker_procedural (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        worker_id TEXT NOT NULL,
        skill_key TEXT NOT NULL,
        steps JSONB NOT NULL DEFAULT '[]',
        description TEXT NOT NULL DEFAULT '',
        success_count INTEGER NOT NULL DEFAULT 0,
        failure_count INTEGER NOT NULL DEFAULT 0,
        approved BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_worker_procedural_skill UNIQUE (tenant_id, worker_id, skill_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_worker_procedural_scope "
    "ON worker_procedural(tenant_id, worker_id)",
]


def apply_postgres(conn) -> None:
    """Apply the worker memory tables (KV + episodic/semantic/procedural).
    Idempotent — safe to re-run from the boot migration runner."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_WORKER_MEMORY:
            cur.execute(ddl)
    conn.commit()
