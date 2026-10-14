"""Migration: domain_pack_review table (honest-gaps closeout R-D1).

Backs the domain-pack review queue (orphan ``routes_domain_pack_review.py`` + the
``agentops-pack submit-for-review`` CLI) with a real Postgres table so a submitted
pack survives a pod restart and is hard tenant-isolated. Mirrors the
``agent_type_proposals`` migration: one idempotent DDL list applied via
``apply_postgres(conn)`` and wired into ``migrations/__init__.apply`` the same way.

Storage shape (columnar, per spec §4.5): the columns the route filters / indexes
on (``tenant_id``, ``status``) are first-class; the full pack manifest lives in a
JSONB ``pack_manifest`` blob. ``tenant_id`` is a real column + mandatory filter —
a non-reviewer never reads or acts on another tenant's row.

Idempotent: safe to re-run.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS domain_pack_review (
        id            TEXT PRIMARY KEY,
        pack_name     TEXT NOT NULL,
        pack_manifest JSONB NOT NULL DEFAULT '{}',
        submitted_by  TEXT NOT NULL DEFAULT '',
        tenant_id     TEXT NOT NULL,
        status        TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'approved', 'rejected')),
        reviewed_by   TEXT NOT NULL DEFAULT '',
        reason        TEXT NOT NULL DEFAULT '',
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        reviewed_at   TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_dpr_tenant_status ON domain_pack_review(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_dpr_created ON domain_pack_review(created_at)",
]


def apply_postgres(conn) -> None:
    """Apply domain_pack_review DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
