"""Flow bottleneck-diagnosis + goals schema (T-05, T-07).

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.3/§4.4.

Idempotent. Follows the ``value_metrics.py`` pattern (an ``apply_postgres(conn)``
entrypoint registered from ``migrations.apply``).

Three additive tables (no mutation of existing run/step/approval tables — the
diagnosis is computed on read; these are caches / new objective records):

  * ``bottleneck_snapshots`` — optional materialized ranked diagnosis cache for
    dashboard speed; never authoritative (source stays runs/run_steps/…).
  * ``objectives`` — quantified leader objectives (baseline → target → horizon),
    tenant-scoped via ``workspace`` (chain from identity at create time).
  * ``objective_points`` — append-only realized-vs-expected series per objective.
"""
from __future__ import annotations

POSTGRES_FLOW_DIAGNOSIS_GOALS = [
    # ── Diagnosis snapshot cache (§4.3) ──────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS bottleneck_snapshots (
        id BIGSERIAL PRIMARY KEY,
        workspace TEXT NOT NULL,
        domain TEXT NOT NULL DEFAULT '',
        window_days INT NOT NULL,
        computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        ranked_json JSONB NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_bn_snap_scope "
    "ON bottleneck_snapshots(workspace, domain, window_days, computed_at DESC)",
    # ── Goals (§4.4) ─────────────────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS objectives (
        objective_id TEXT PRIMARY KEY,
        workspace TEXT NOT NULL,
        domain TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        metric_key TEXT NOT NULL,
        direction TEXT NOT NULL,
        baseline_value DOUBLE PRECISION NOT NULL,
        baseline_at TIMESTAMPTZ NOT NULL,
        target_value DOUBLE PRECISION NOT NULL,
        horizon_date DATE NOT NULL,
        bottleneck_ref JSONB,
        created_by TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        status TEXT NOT NULL DEFAULT 'on_track',
        CONSTRAINT chk_objectives_direction CHECK (direction IN ('increase','decrease')),
        CONSTRAINT chk_objectives_status CHECK (status IN ('on_track','at_risk','off_track'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS objective_points (
        id BIGSERIAL PRIMARY KEY,
        objective_id TEXT NOT NULL REFERENCES objectives(objective_id),
        observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        realized_value DOUBLE PRECISION NOT NULL,
        expected_value DOUBLE PRECISION NOT NULL,
        status_at_point TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_obj_scope ON objectives(workspace, domain)",
    "CREATE INDEX IF NOT EXISTS idx_obj_points ON objective_points(objective_id, observed_at)",
]


def apply_postgres(conn) -> None:
    """Apply flow-diagnosis + goals schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_FLOW_DIAGNOSIS_GOALS:
            cur.execute(ddl)
    conn.commit()
