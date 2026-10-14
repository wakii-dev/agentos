"""FX reconciliation results table — domain-owned schema.

Creates ``domain.fx_reconciliation_results`` for FX reconciliation workflows
to persist per-pair rate comparison outcomes via ``db_bulk_insert`` activity.

Row semantics:
  - One canonical result per (tenant_id, run_id, pair) — the PRIMARY KEY.
  - ``tenant_id`` is auto-injected by ``db_bulk_insert`` from the execution context.
  - ``run_id`` is auto-injected from the execution context; links rows to workflow run.
  - ``pair`` identifies the FX pair (e.g., "EUR/VND", "USD/VND").
  - ``rate_left``, ``rate_right`` are the rates from the two data sources being reconciled.
  - ``delta_bps`` is the percentage difference in basis points.
  - ``status`` carries the reconciliation verdict: 'OK', 'WITHIN', 'BREACH'.
  - Partial indexes on (tenant_id, status) for drill-down queries.

Idempotent: safe to re-run on any existing database.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # ── Main FX reconciliation results table ────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS domain.fx_reconciliation_results (
        tenant_id       TEXT        NOT NULL,
        run_id          TEXT        NOT NULL,
        pair            TEXT        NOT NULL,
        rate_left       NUMERIC,
        rate_right      NUMERIC,
        abs_delta       NUMERIC,
        delta_bps       NUMERIC,
        weighted_impact NUMERIC,
        status          TEXT        CHECK (status IN ('OK', 'WITHIN', 'BREACH')),
        summary         TEXT,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, run_id, pair)
    )
    """,
    # ── Indexes ──────────────────────────────────────────────────────────────
    """
    CREATE INDEX IF NOT EXISTS idx_fx_recon_tenant_status
    ON domain.fx_reconciliation_results (tenant_id, status)
    WHERE status IN ('WITHIN', 'BREACH')
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_fx_recon_run_id
    ON domain.fx_reconciliation_results (run_id)
    WHERE run_id IS NOT NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_fx_recon_tenant_created
    ON domain.fx_reconciliation_results (tenant_id, created_at DESC)
    """,
]

def apply_postgres(conn) -> None:
    """Create domain.fx_reconciliation_results and indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
