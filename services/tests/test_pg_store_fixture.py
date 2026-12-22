"""Smoke test for the ``pg_store`` fixture (Stage 1 keystone of the PG-only harness).

Proves the fixture yields a REAL ``PgStore`` on an isolated PostgreSQL database with
the complete production schema (template-cloned), and that core store operations work
against real PG. Gated on ``AGENTOPS_TEST_PG_URL`` — skipped in the default suite.
"""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("AGENTOPS_TEST_PG_URL", "").startswith(("postgresql://", "postgres://")),
    reason="AGENTOPS_TEST_PG_URL (postgresql:// DSN) not set — PG fidelity lane only",
)


def test_pg_store_is_real_pg_with_full_schema(pg_store):
    """pg_store is a real PgStore; the cloned DB carries the full migrated schema."""
    from services.runtime.store import PgStore

    assert isinstance(pg_store, PgStore)
    with pg_store._conn() as c:
        for tbl in ("workflows", "tasks", "runs", "workers", "contributions"):
            got = c.execute("SELECT to_regclass(%s)", (f"public.{tbl}",)).fetchone()
            val = list(got.values())[0] if hasattr(got, "values") else got[0]
            assert val is not None, f"{tbl} missing in template-cloned DB"
        # tenant_id columns (the D1 P0 columns) are present
        for tbl in ("workflows", "tasks"):
            n = c.execute(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name=%s AND column_name='tenant_id'",
                (tbl,),
            ).fetchone()
            assert (list(n.values())[0] if hasattr(n, "values") else n[0])


def test_pg_store_isolated_per_test(pg_store):
    """Each pg_store test gets a fresh cloned DB — no run rows leak in."""
    with pg_store._conn() as c:
        row = c.execute("SELECT count(*) FROM runs").fetchone()
    n = list(row.values())[0] if hasattr(row, "values") else row[0]
    assert n == 0, "cloned template DB must start with zero runs (isolation)"
