"""Migration: ``worker_token_budget`` — token budget per worker / user / tenant.

v3 names: ``agent_token_budget`` → ``worker_token_budget`` (map ``tables``), and the
``level`` enum value ``'agent'`` → ``'worker'`` (map ``enum_values``:
``worker_token_budget.level``). A budget is held against the entity that spends —
the digital worker — so the level vocabulary names it that way.

Both CHECKs are explicitly named and rendered from ``_status_vocab`` (B-P0-2);
``entity_id`` is deliberately NOT a foreign key because the same column holds a
worker id, a Keycloak sub or a tenant id depending on ``level``.
Idempotent.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

POSTGRES_WORKER_TOKEN_BUDGET = [
    f"""
    CREATE TABLE IF NOT EXISTS worker_token_budget (
        id BIGSERIAL PRIMARY KEY,
        entity_id TEXT NOT NULL,
        level TEXT NOT NULL {_chk('worker_token_budget', 'level')},
        period TEXT NOT NULL {_chk('worker_token_budget', 'period')},
        soft_limit BIGINT NOT NULL DEFAULT 0,
        hard_limit BIGINT NOT NULL DEFAULT 0,
        tokens_used BIGINT NOT NULL DEFAULT 0,
        period_start TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_worker_token_budget UNIQUE (entity_id, level, period)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wtb_entity ON worker_token_budget(entity_id)",
    "CREATE INDEX IF NOT EXISTS idx_wtb_level ON worker_token_budget(level)",
    "CREATE INDEX IF NOT EXISTS idx_wtb_period_start ON worker_token_budget(period_start)",
]


def apply_postgres(conn) -> None:
    """Apply the ``worker_token_budget`` table. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_WORKER_TOKEN_BUDGET:
            cur.execute(ddl)
    conn.commit()
