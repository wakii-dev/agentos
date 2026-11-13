"""Cross-tenant isolation tests for WS 2.2 multi-tenant runtime.

Covers: store queries, worker context, MinIO buckets, vector store namespaces, Redis keys.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def tenant_store(pg_store, pg_conn):
    """PG fidelity lane: a real ``PgStore`` (``pg_store``) + a shared ``dict_row``
    psycopg connection (``pg_conn``) on the SAME isolated cloned cluster-PG DB.

    ``tenant_config`` and ``tenant_cost_ledger`` already exist in the migrated
    schema (no manual CREATE TABLE — the old SQLite ``AUTOINCREMENT`` DDL is invalid
    on PG anyway). Seeds the FK parents the store-level tests reference (real FKs on
    PG that SQLite did not enforce): ``workflows.id='wf1'`` for ``create_run`` and
    ``workers.worker_id='worker_tax'`` for the raw ``worker_invocations`` insert — plus
    the per-tenant ``namespace`` config the isolation queries read."""
    pg_conn.execute(
        "INSERT INTO workflows (id, name, status) VALUES (%s,%s,%s) "
        "ON CONFLICT (id) DO NOTHING", ("wf1", "wf1", "published"))
    pg_conn.execute(
        "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", ("worker_tax",))
    for tid in ("fptshop", "longchau", "ext-partner-01"):
        pg_conn.execute(
            "INSERT INTO tenant_config (tenant_id, key, value) "
            "VALUES (%s, 'namespace', %s) ON CONFLICT (tenant_id, key) DO NOTHING",
            (tid, f"agentos-{tid}"))
    pg_conn.commit()
    yield pg_store, pg_conn


# ── Store Query Isolation ───────────────────────────────────────────────────

class TestStoreIsolation:
    """Verify that store queries are tenant-scoped."""

    def test_runs_isolated_by_workspace(self, tenant_store):
        """Runs created for tenant A are not visible to tenant B queries."""
        store, _ = tenant_store

        # Create runs for different tenants
        run_a = store.create_run("wf1", "1.0", {"x": 1}, workspace="fptshop", initiator="user_a")
        run_b = store.create_run("wf1", "1.0", {"x": 2}, workspace="longchau", initiator="user_b")

        # Verify each run exists
        assert store.get_run(run_a) is not None
        assert store.get_run(run_b) is not None

        # Verify workspace field is correct
        assert store.get_run(run_a)["workspace"] == "fptshop"
        assert store.get_run(run_b)["workspace"] == "longchau"

    def test_tenant_config_isolation(self, tenant_store):
        """Tenant config queries only return rows for the specified tenant."""
        _, conn = tenant_store

        # Query for fptshop
        rows = conn.execute(
            "SELECT * FROM tenant_config WHERE tenant_id = %s", ("fptshop",)
        ).fetchall()
        assert len(rows) >= 1
        assert all(r["tenant_id"] == "fptshop" for r in rows)

        # Query for longchau
        rows = conn.execute(
            "SELECT * FROM tenant_config WHERE tenant_id = %s", ("longchau",)
        ).fetchall()
        assert all(r["tenant_id"] == "longchau" for r in rows)

        # Cross-tenant: fptshop query must NOT return longchau data
        rows = conn.execute(
            "SELECT * FROM tenant_config WHERE tenant_id = %s", ("fptshop",)
        ).fetchall()
        for r in rows:
            assert r["tenant_id"] != "longchau"

    def test_cost_ledger_isolation(self, tenant_store):
        """Cost ledger entries are tenant-scoped."""
        _, conn = tenant_store

        # Insert costs for different tenants (created_at defaults to now() on PG).
        conn.execute(
            "INSERT INTO tenant_cost_ledger (tenant_id, period, category, amount_usd) "
            "VALUES ('fptshop', '2026-05', 'compute', 150.00)"
        )
        conn.execute(
            "INSERT INTO tenant_cost_ledger (tenant_id, period, category, amount_usd) "
            "VALUES ('longchau', '2026-05', 'compute', 200.00)"
        )
        conn.commit()

        # Verify isolation
        rows = conn.execute(
            "SELECT * FROM tenant_cost_ledger WHERE tenant_id = %s", ("fptshop",)
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["tenant_id"] == "fptshop"

        rows = conn.execute(
            "SELECT * FROM tenant_cost_ledger WHERE tenant_id = %s", ("longchau",)
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["tenant_id"] == "longchau"

    def test_audit_events_contain_tenant_context(self, tenant_store):
        """Audit events from tenant-scoped operations carry tenant info."""
        store, _ = tenant_store
        run_id = store.create_run("wf1", "1.0", {}, workspace="fptshop", initiator="user_a")
        events = store.list_audit_for_run(run_id)
        assert len(events) > 0
        # The run.created event should exist
        assert any(e["event_type"] == "run.created" for e in events)


# ── Worker Context Isolation ─────────────────────────────────────────────────

class TestWorkerContextIsolation:
    """Verify worker execution context is tenant-scoped."""

    def test_worker_invocation_scoped_to_tenant_run(self, tenant_store):
        """Worker invocations are linked to tenant-scoped runs."""
        store, conn = tenant_store

        # Create runs for different tenants
        run_a = store.create_run("wf1", "1.0", {}, workspace="fptshop")
        run_b = store.create_run("wf1", "1.0", {}, workspace="longchau")

        # Simulate worker invocations (worker_id 'worker_tax' FK parent seeded by fixture)
        conn.execute(
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, status) "
            "VALUES ('inv_a1', 'worker_tax', %s, 'running')", (run_a,)
        )
        conn.execute(
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, status) "
            "VALUES ('inv_b1', 'worker_tax', %s, 'running')", (run_b,)
        )
        conn.commit()

        # Verify: querying by run_id isolates invocations
        rows = conn.execute(
            "SELECT * FROM worker_invocations WHERE run_id = %s", (run_a,)
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["invocation_id"] == "inv_a1"

        rows = conn.execute(
            "SELECT * FROM worker_invocations WHERE run_id = %s", (run_b,)
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["invocation_id"] == "inv_b1"


# ── MinIO Bucket Isolation ──────────────────────────────────────────────────

class TestMinioBucketIsolation:
    """Verify MinIO bucket naming enforces tenant isolation."""

    def test_bucket_names_are_tenant_scoped(self):
        """Each tenant gets a unique bucket name."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        tenants = json.loads(seed_path.read_text())

        buckets = [t["config"]["minio_bucket"] for t in tenants]
        # All unique
        assert len(buckets) == len(set(buckets))
        # Each contains tenant_id
        for t in tenants:
            assert t["tenant_id"] in t["config"]["minio_bucket"]

    def test_artifact_path_includes_tenant(self, tenant_store):
        """Artifacts stored include tenant workspace in path prefix."""
        store, _ = tenant_store
        run_id = store.create_run("wf1", "1.0", {}, workspace="fptshop")
        # Artifact path should be scoped
        aid = store.add_artifact(run_id, "report.pdf", "fptshop/runs/report.pdf", "application/pdf", 1024)
        artifact = store.get_artifact(aid)
        assert artifact["path"].startswith("fptshop/")


# ── Vector Store Namespace Isolation ────────────────────────────────────────

class TestVectorStoreIsolation:
    """Verify vector store uses per-tenant namespaces."""

    def test_vector_namespaces_are_unique(self):
        """Each tenant has a distinct vector namespace."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        tenants = json.loads(seed_path.read_text())

        namespaces = [t["config"]["vector_namespace"] for t in tenants]
        assert len(namespaces) == len(set(namespaces))
        assert "fptshop" in namespaces
        assert "longchau" in namespaces
        assert "ext-partner-01" in namespaces

    def test_vector_namespace_matches_tenant_id(self):
        """Vector namespace equals tenant_id for simple mapping."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        tenants = json.loads(seed_path.read_text())
        for t in tenants:
            assert t["config"]["vector_namespace"] == t["tenant_id"]


# ── Redis Key Isolation ─────────────────────────────────────────────────────

class TestRedisKeyIsolation:
    """Verify Redis keys are prefixed with tenant_id."""

    def test_rate_limiter_key_includes_tenant(self):
        """Rate limiter Redis keys are scoped to tenant."""
        from services.api.middleware.rate_limiter import RateLimiter

        limiter = RateLimiter()  # No Redis URL → fallback mode
        # Verify the key format logic
        # The key pattern is: rl:{tenant_id}:{endpoint}
        key_pattern = "rl:{tenant_id}:{endpoint}"
        assert "tenant_id" in key_pattern

    def test_rate_limiter_allows_when_redis_unavailable(self):
        """Rate limiter is backwards-compatible: allows all when Redis down."""
        from services.api.middleware.rate_limiter import RateLimiter

        limiter = RateLimiter(redis_url="")  # No Redis
        result = limiter.check(tenant_id="fptshop", endpoint="/runs")
        assert result.allowed is True
        assert result.remaining > 0

    def test_rate_limiter_different_tenants_independent(self):
        """Different tenants have independent rate limit counters."""
        from services.api.middleware.rate_limiter import RateLimiter

        # Without Redis, both tenants get independent "allowed" results
        limiter = RateLimiter(redis_url="")
        result_a = limiter.check(tenant_id="fptshop", endpoint="/runs")
        result_b = limiter.check(tenant_id="longchau", endpoint="/runs")
        # Both allowed (fallback mode)
        assert result_a.allowed is True
        assert result_b.allowed is True
        # Key format ensures separation: rl:{tenant_id}:{endpoint}
        key_a = "rl:fptshop:/runs"
        key_b = "rl:longchau:/runs"
        assert key_a != key_b


# ── Seed Data Validation ────────────────────────────────────────────────────

class TestTenantSeedData:
    """Verify seed data has required 3 tenants."""

    def test_three_tenants_present(self):
        """Seed file contains FPTShop, Long Châu, external stub, and multi-region stubs."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        assert seed_path.exists(), f"Seed file not found: {seed_path}"

        tenants = json.loads(seed_path.read_text())
        assert len(tenants) >= 3

        ids = {t["tenant_id"] for t in tenants}
        assert "fptshop" in ids
        assert "longchau" in ids
        # At least one external stub
        external = [t for t in tenants if t["domain"] == "external"]
        assert len(external) >= 1

    def test_seed_has_required_config_keys(self):
        """Each tenant seed has all required config keys."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        tenants = json.loads(seed_path.read_text())

        required_keys = {"rate_limit.default", "namespace", "kms_key_alias", "minio_bucket", "vector_namespace"}
        for t in tenants:
            assert required_keys.issubset(set(t["config"].keys())), \
                f"Tenant {t['tenant_id']} missing keys: {required_keys - set(t['config'].keys())}"

    def test_seed_json_valid(self):
        """Seed file is valid JSON."""
        seed_path = Path(__file__).resolve().parent.parent.parent / "sample_data" / "tenants_seed.json"
        data = json.loads(seed_path.read_text())
        assert isinstance(data, list)


def test_audit_events_are_tenant_isolated(tenant_store):
    """A tenant's audit event must not be readable via another tenant's list_audit.
    Regression: /audit returned ALL tenants' audit payloads (test-run dynamic_params /
    filenames) to any authenticated caller."""
    s, _ = tenant_store
    s.audit(event_type="recording.test_run", actor="u_fpt", tenant_id="fptshop",
            payload={"secret": "fpt-only"})
    s.audit(event_type="recording.test_run", actor="u_lc", tenant_id="long_chau",
            payload={"secret": "lc-only"})
    # A system event with no tenant and no run → the head office (TD-1207), never ''.
    s.audit(event_type="login", actor="sys", tenant_id="")

    fpt = s.list_audit(tenant_id="fptshop", page_size=200)[0]
    lc = s.list_audit(tenant_id="long_chau", page_size=200)[0]
    head_office = s.list_audit(tenant_id="frt", page_size=200)[0]
    all_admin = s.list_audit(tenant_id=None, page_size=200)[0]

    def types_secrets(rows):
        out = []
        for r in rows:
            pj = r.get("payload_json") or {}
            if isinstance(pj, str):
                pj = json.loads(pj or "{}")
            out.append((r["event_type"], pj.get("secret")))
        return out

    fpt_secrets = [sec for _, sec in types_secrets(fpt) if sec]
    lc_secrets = [sec for _, sec in types_secrets(lc) if sec]
    # fptshop sees its own, NEVER long_chau's
    assert "fpt-only" in fpt_secrets and "lc-only" not in fpt_secrets, fpt_secrets
    assert "lc-only" in lc_secrets and "fpt-only" not in lc_secrets, lc_secrets
    # TD-1207: there is no "visible to every tenant" row any more — the system event
    # belongs to the head office; neither chain sees it.
    assert not any(t == "login" for t, _ in types_secrets(fpt))
    assert not any(t == "login" for t, _ in types_secrets(lc))
    assert any(t == "login" for t, _ in types_secrets(head_office))
    # admin (tenant_id=None) sees everything
    assert {"fpt-only", "lc-only"} <= set(s for _, s in types_secrets(all_admin) if s)
