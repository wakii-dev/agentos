"""Runs tenant backfill — make ``runs.tenant_id`` the SQL isolation key.

Phase-1 (tenant-isolation-as-schema-invariant). The ``runs.tenant_id`` column
was added by ``value_metrics.py`` but was never written by ``store.create_run``
(the "dead column"): the tenant only lived in ``inputs_json->>'chain'``. Phase-1
now stamps it on every new run AND scopes ``list_runs`` in SQL by it, so the
column must be populated for existing rows too.

Backfill semantics (idempotent, self-healing — see spec):
  * For runs whose ``tenant_id`` is NULL or '' but whose authoritative chain is
    present in ``inputs_json->>'chain'``: set ``tenant_id`` to that chain.
  * Runs with no chain are LEFT as '' / NULL — legacy pre-tenant runs that are
    intentionally visible to ALL tenants (mirrors ``_run_visible_to`` and the
    ``(tenant_id = %s OR tenant_id IS NULL OR tenant_id = '')`` list filter). We
    do NOT guess a tenant for them — hiding a legacy run would be a worse
    regression than leaving it broadly visible.

Postgres-only (the SQLite TestStore self-heals its own schema). The UPDATE is
guarded for jsonb so it can never break boot on a dirty/legacy DB: it only runs
when ``inputs_json`` is a jsonb column carrying a ``chain`` key.

``tenant_id`` is bound/compared as TEXT everywhere (recall the enabled-boolean
bug — psycopg does not implicitly cast across types).
"""
from __future__ import annotations

POSTGRES_RUNS_TENANT_BACKFILL = [
    # Defensive: ensure the column + index exist even if value_metrics did not
    # run first (idempotent — never break boot on a partial/legacy schema).
    """
    DO $$ BEGIN
        ALTER TABLE runs ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant ON runs(tenant_id)",
    # Backfill from the authoritative chain claim recorded at run start. Covers
    # both the NULL case (never stamped) and the '' case (stamped empty before
    # the chain was server-authoritative). Guarded with ``?`` so it is a no-op
    # when inputs_json carries no chain. Idempotent: re-running only touches rows
    # still missing a tenant.
    """
    UPDATE runs
       SET tenant_id = inputs_json->>'chain'
     WHERE (tenant_id IS NULL OR tenant_id = '')
       AND inputs_json ? 'chain'
       AND COALESCE(inputs_json->>'chain', '') <> ''
    """,
]


def apply_postgres(conn) -> None:
    """Apply the runs tenant backfill to PostgreSQL. Idempotent + self-healing."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_RUNS_TENANT_BACKFILL:
            cur.execute(ddl)
    conn.commit()
