"""Tests for db_insert activity — persist output to domain tables."""
from __future__ import annotations

import os
import pytest
import psycopg


@pytest.fixture(scope="module")
def pg_store():
    """Create a Store pointing to real Postgres (AGENTOPS_DB_URL)."""
    from services.runtime.store import Store
    db_url = os.environ.get("AGENTOPS_DB_URL", "postgresql://localhost/agentops_test")
    store = Store(db_url=db_url)
    # Verify connection works
    with store._conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT 1")
    return store


@pytest.fixture(scope="module")
def domain_test_table(pg_store):
    """Create domain schema + test table, tear down after test."""
    with pg_store._conn() as c:
        with c.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS domain")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS domain.test_recon (
                    id SERIAL PRIMARY KEY,
                    tenant_id TEXT,
                    run_id TEXT,
                    invoice_id TEXT NOT NULL,
                    amount NUMERIC,
                    status TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    UNIQUE (tenant_id, invoice_id)
                )
            """)
            # Grant domain_writer role access (for testing db_insert with role-scoped writes)
            cur.execute("GRANT INSERT, SELECT, UPDATE ON domain.test_recon TO domain_writer")
            cur.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA domain TO domain_writer")
        c.commit()
    yield
    # Teardown — clear data between test runs
    with pg_store._conn() as c:
        try:
            with c.cursor() as cur:
                cur.execute("TRUNCATE TABLE domain.test_recon")
            c.commit()
        except psycopg.errors.InternalError:
            c.rollback()  # Ignore concurrent errors


@pytest.mark.asyncio
async def test_db_insert_happy_path(pg_store, domain_test_table):
    """Happy path: insert one row, returns {table}."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }
    result = await db_insert(
        ctx,
        _step_config={"table": "test_recon"},
        invoice_id="INV-001",
        amount=100.50,
        status="matched",
    )
    assert result["table"] == "test_recon"

    # Verify row was inserted
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c,
            "SELECT * FROM domain.test_recon WHERE invoice_id = %s",
            ("INV-001",),
        )
    assert len(rows) == 1
    assert rows[0]["amount"] == 100.50
    assert rows[0]["run_id"] == "run_abc123"
    assert rows[0]["tenant_id"] == "frt"


@pytest.mark.asyncio
async def test_db_insert_fails_on_duplicate(pg_store, domain_test_table):
    """Duplicate row raises UniqueViolation (enforces one-shot inserts)."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }

    # First insert succeeds
    await db_insert(
        ctx,
        _step_config={"table": "test_recon"},
        invoice_id="INV-004",
        amount=300.00,
        status="matched",
    )

    # Second insert with same tenant + invoice fails
    with pytest.raises(psycopg.errors.UniqueViolation):
        await db_insert(
            ctx,
            _step_config={"table": "test_recon"},
            invoice_id="INV-004",
            amount=500.00,
            status="different",
        )


@pytest.mark.asyncio
async def test_db_insert_rejects_invalid_table_identifier(pg_store, domain_test_table):
    """Invalid table identifier (e.g., "my-table") rejected before SQL."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }

    with pytest.raises(ValueError, match="Invalid SQL identifier"):
        await db_insert(
            ctx,
            _step_config={"table": "my-table"},
            invoice_id="INV-005",
        )


@pytest.mark.asyncio
async def test_db_insert_rejects_platform_table(pg_store, domain_test_table):
    """Platform table (e.g., "runs") not in domain schema — rejected."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }

    with pytest.raises(ValueError, match="not found|must live in the.*domain.*schema"):
        await db_insert(
            ctx,
            _step_config={"table": "runs"},  # platform table in public schema
            workflow_id="wf_123",  # non-reserved column for validation
        )


@pytest.mark.asyncio
async def test_db_insert_rejects_unknown_column(pg_store, domain_test_table):
    """Unknown column name rejected before SQL."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }

    with pytest.raises(ValueError, match="not in domain.test_recon"):
        await db_insert(
            ctx,
            _step_config={"table": "test_recon"},
            invoice_id="INV-006",
            nonexistent_column="value",
        )


@pytest.mark.asyncio
async def test_db_insert_detects_unresolved_ref(pg_store, domain_test_table):
    """Unresolved ${ref} in value detected before SQL."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {"chain": "frt"},
    }

    with pytest.raises(ValueError, match="unresolved reference"):
        await db_insert(
            ctx,
            _step_config={"table": "test_recon"},
            invoice_id="${missing.invoice_id}",  # unresolved ref
            amount=100.00,
        )


@pytest.mark.asyncio
async def test_db_insert_warns_missing_tenant_id(pg_store, domain_test_table, caplog):
    """Missing chain (tenant_id) in vars logs warning but proceeds."""
    from services.runtime.activities.db_insert import db_insert

    ctx = {
        "store": pg_store,
        "run_id": "run_abc123",
        "vars": {},  # no "chain" key — simulates non-API caller
    }

    result = await db_insert(
        ctx,
        _step_config={"table": "test_recon"},
        invoice_id="INV-009",
        amount=100.00,
        status="matched",
    )
    assert result["table"] == "test_recon"

    # Check warning was logged. Live message (db_insert.py): warns when a
    # tenant_id column exists but no 'chain' is in vars, falling back to 'default'.
    assert "no 'chain' in vars" in caplog.text
    assert "tenant_id='default'" in caplog.text
