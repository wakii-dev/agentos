"""Phase-1 — tenant isolation as a schema invariant.

Covers the five deliverables:
  1. runs.tenant_id is stamped on create + ``list_runs(tenant_id=...)`` scopes in
     SQL BEFORE limit (legacy '' runs stay visible to all).
  2. ``require_run_access`` dependency: cross-tenant 403 on a representative
     run-views endpoint.
  3. policy_decisions tenant-scoping: A's decisions visible to A not B; admin
     sees all; cross-tenant get 404.
  4. objectives / bottleneck_snapshots: tenant_id column stamped (= workspace).
  5. runs.workflow_id FK migration: idempotent + skips gracefully on orphans
     (Postgres-only; verified at the migration-module level).
"""
from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch


@pytest.fixture
def store(pg_store):
    """Real PgStore on an isolated cluster-PG database (Stage 2 PG-only harness).

    Seeds the ``wf1`` workflow every run in this file uses so ``create_run('wf1',
    …)`` satisfies the PG ``runs.workflow_id → workflows.id`` FK (RESTRICT). The
    old SQLite TestStore had no FK, so this precondition was invisible there."""
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                          "ON CONFLICT (id) DO NOTHING", ("wf1", "n", "published"))
    return pg_store


def _seed_worker(store, worker_id: str, skill_type: str = "tax_calc") -> None:
    """Seed an ``workers`` row so an invocation's ``worker_id`` FK is satisfied (PG
    enforces ``worker_invocations.worker_id → workers.worker_id``, RESTRICT)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))


# ── Deliverable 1: runs.tenant_id stamped + list_runs SQL scope ──────────────


def test_create_run_stamps_tenant_id_from_chain(store):
    s = store
    rid = s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u")
    with s._conn() as c:
        row = s._fetchone(c, "SELECT tenant_id FROM runs WHERE run_id=?", (rid,))
    assert row["tenant_id"] == "fptshop"


def test_create_run_no_chain_stamps_empty_legacy(store):
    s = store
    rid = s.create_run("wf1", "1.0", {}, "ws", "u")
    with s._conn() as c:
        row = s._fetchone(c, "SELECT tenant_id FROM runs WHERE run_id=?", (rid,))
    assert row["tenant_id"] == ""


def test_list_runs_tenant_filter_excludes_other_tenant(store):
    s = store
    s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u")
    s.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
    runs, _total = s.list_runs(tenant_id="fptshop")
    chains = {r.get("tenant_id") for r in runs}
    assert "long_chau" not in chains
    assert "fptshop" in chains


def test_list_runs_tenant_filter_includes_legacy_empty_runs(store):
    s = store
    s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u")
    s.create_run("wf1", "1.0", {}, "ws", "u")  # legacy '' run
    runs, _total = s.list_runs(tenant_id="fptshop")
    tids = sorted(r.get("tenant_id") for r in runs)
    assert tids == ["", "fptshop"]


def test_list_runs_filter_applies_before_limit(store):
    """A tenant with more than `page_size` rows still gets its newest — the filter
    must run in SQL BEFORE LIMIT/OFFSET, not be a post-page python filter. ``total``
    must also be the post-filter count (only the tenant's rows), not all rows."""
    s = store
    # 5 long_chau runs first (older), then 3 fptshop runs (newest).
    for _ in range(5):
        s.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
    fpt = [s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u") for _ in range(3)]
    # With page_size=3 and a naive post-page filter, the newest 3 are all fptshop
    # here — so to truly exercise pre-limit, interleave an extra long_chau run
    # as the absolute newest.
    s.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
    runs, total = s.list_runs(page=1, page_size=3, tenant_id="fptshop")
    got = {r["run_id"] for r in runs}
    # All 3 fptshop runs returned despite a newer long_chau run + a page of 3.
    assert got == set(fpt)
    # total is the post-filter count: exactly the 3 fptshop runs (NOT all 9 rows).
    assert total == 3


def test_list_runs_admin_none_sees_all(store):
    s = store
    s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u")
    s.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
    runs, _total = s.list_runs(tenant_id=None)
    assert {r["tenant_id"] for r in runs} == {"fptshop", "long_chau"}


# ── Deliverable 2: require_run_access dependency (HTTP 403) ───────────────────

class TestRequireRunAccessDependency:
    def test_cross_tenant_403_via_dependency(self, pg_store):
        with MonkeyPatch.context() as mp:
            mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
            mp.setenv("AGENTOS_DEV_AUTH", "1")
            import services.api.app as app_mod
            importlib.reload(app_mod)
            try:
                store = app_mod._store
                # PG enforces runs.workflow_id → workflows.id; seed the workflow.
                with store._conn() as c:
                    store._exec(c, "INSERT INTO workflows (id, name, status) "
                                   "VALUES (?, ?, ?) ON CONFLICT (id) DO NOTHING",
                                ("wf1", "n", "published"))
                rid = store.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
                client = TestClient(app_mod.app)
                tok = client.post("/auth/login",
                                  json={"username": "finance.auditor", "password": "demo"}
                                  ).json()["access_token"]
                h = {"Authorization": f"Bearer {tok}"}
                # Dependency-gated endpoints → 403 for the cross-tenant reader.
                assert client.get(f"/runs/{rid}/contributions", headers=h).status_code == 403
                assert client.get(f"/runs/{rid}/skill-work", headers=h).status_code == 403
                assert client.get(f"/runs/{rid}/audit", headers=h).status_code == 403
                # Admin bypass still works through the dependency.
                atok = client.post("/auth/login",
                                   json={"username": "admin.platform", "password": "demo"}
                                   ).json()["access_token"]
                ah = {"Authorization": f"Bearer {atok}"}
                assert client.get(f"/runs/{rid}/contributions", headers=ah).status_code == 200
            finally:
                importlib.reload(app_mod)


# ── Deliverable 3: policy_decisions tenant-scoping ───────────────────────────

class TestPolicyDecisionsTenantScope:
    def test_tenant_isolation_list_and_get(self, store):
        from services.api.repos import policy_decisions as repo
        s = store
        # PG enforces worker_invocations.worker_id → workers (RESTRICT); seed "ag".
        _seed_worker(s, "ag")
        # Two runs in two tenants, each with an invocation + a decision.
        rid_a = s.create_run("wf1", "1.0", {"chain": "fptshop"}, "ws", "u")
        rid_b = s.create_run("wf1", "1.0", {"chain": "long_chau"}, "ws", "u")
        with s._conn() as c:
            s._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "status) VALUES (?,?,?,?)", ("inv_a", "ag", rid_a, "succeeded"))
            s._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "status) VALUES (?,?,?,?)", ("inv_b", "ag", rid_b, "succeeded"))
        id_a = repo.insert_decision(s, {"invocation_id": "inv_a", "policy_name": "p",
                                        "policy_version": "1.0", "effect": "allow"})
        id_b = repo.insert_decision(s, {"invocation_id": "inv_b", "policy_name": "p",
                                        "policy_version": "1.0", "effect": "deny"})

        # Insert stamps the tenant from the linked run.
        with s._conn() as c:
            ta = s._fetchone(c, "SELECT tenant_id FROM policy_decisions WHERE id=?", (id_a,))
        assert ta["tenant_id"] == "fptshop"

        # Tenant A sees only its decision (compare ids as strings — the repo
        # serialises id to str on read but insert returns it as str too).
        la = repo.list_decisions(s, tenant_id="fptshop")
        assert {str(i["id"]) for i in la["items"]} == {str(id_a)}
        # Tenant B does not see A's; admin (None) sees both.
        lb = repo.list_decisions(s, tenant_id="long_chau")
        assert {str(i["id"]) for i in lb["items"]} == {str(id_b)}
        ladmin = repo.list_decisions(s, tenant_id=None)
        assert {str(id_a), str(id_b)} <= {str(i["id"]) for i in ladmin["items"]}

        # Cross-tenant single get → None (→ 404 at the route).
        assert repo.get_decision(s, id_a, tenant_id="long_chau") is None
        assert str(repo.get_decision(s, id_a, tenant_id="fptshop")["id"]) == str(id_a)
        assert str(repo.get_decision(s, id_a, tenant_id=None)["id"]) == str(id_a)

    def test_unlinked_decision_hidden_from_nonadmin_visible_to_admin(self, store):
        from services.api.repos import policy_decisions as repo
        s = store
        # PG enforces policy_decisions.invocation_id → worker_invocations (which in
        # turn → workers). Model an "unlinked" decision PG-correctly: a REAL
        # invocation with NO run (run_id NULL) resolves to no tenant — the same
        # observable behaviour the SQLite shim got from a dangling "orphan" ref it
        # never enforced. The decision is hidden from non-admin, visible to admin.
        _seed_worker(s, "ag")
        with s._conn() as c:
            s._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, status) "
                       "VALUES (?, ?, ?)", ("orphan_inv", "ag", "succeeded"))
        did = repo.insert_decision(s, {"invocation_id": "orphan_inv", "policy_name": "p",
                                       "policy_version": "1.0", "effect": "allow"})
        assert repo.list_decisions(s, tenant_id="fptshop")["total"] == 0
        assert repo.get_decision(s, did, tenant_id="fptshop") is None
        # Admin sees it.
        assert str(repo.get_decision(s, did, tenant_id=None)["id"]) == str(did)


# ── Deliverable 4: objectives / bottleneck_snapshots tenant_id stamp ─────────

def test_objectives_writer_stamps_tenant_id(store):
    from services.runtime.analytics.goals_store import GoalsStore
    s = store
    gs = GoalsStore(s)
    obj = gs.create(workspace="fptshop", created_by="u", payload={
        "title": "Cut cycle time", "metric_key": "cycle_time", "direction": "decrease",
        "baseline_value": 10, "target_value": 5,
        "baseline_at": "2026-01-01T00:00:00+00:00", "horizon_date": "2026-12-31",
    })
    with s._conn() as c:
        row = s._fetchone(c, "SELECT tenant_id, workspace FROM objectives WHERE objective_id=?",
                          (obj["objective_id"],))
    assert row["tenant_id"] == "fptshop" == row["workspace"]


def test_bottleneck_snapshot_writer_stamps_tenant_id(store):
    from services.runtime.analytics.bottleneck_service import BottleneckService
    from services.runtime.analytics.bottleneck_scorer import SignalWeights
    s = store
    svc = BottleneckService(s, weights=SignalWeights(1, 1, 1, 1), min_sample=1)
    svc.refresh_snapshot(workspace="long_chau", window_days=30)
    with s._conn() as c:
        row = s._fetchone(c, "SELECT tenant_id, workspace FROM bottleneck_snapshots "
                             "ORDER BY id DESC LIMIT 1")
    assert row["tenant_id"] == "long_chau" == row["workspace"]


# ── Deliverable 5: runs.workflow_id FK — now INLINE, not a conditional step ───

def test_runs_declares_its_workflow_fk_inline():
    """v2 added this FK with a conditional migration that counted orphans first and
    skipped when a dirty database had any. v3 creates the table with the FK already
    on it (``migrations/agentos_core`` → ``_core_ddl_lifecycle.RUNS``), so there is
    nothing to detect and nothing to skip — assert the declaration instead of the
    deleted repair step."""
    from services.runtime.migrations._core_ddl_lifecycle import RUNS

    ddl = " ".join(" ".join(stmt.split()) for stmt in RUNS)
    assert "CREATE TABLE IF NOT EXISTS runs" in ddl
    assert "REFERENCES workflows(id)" in ddl
    assert "REFERENCES workflow_versions(id)" in ddl
