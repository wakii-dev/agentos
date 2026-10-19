"""Tenant isolation for run-scoped artifact/source-file access (#2).

`_assert_run_tenant` is the gate applied by the artifact endpoints: a principal
may read a run's files only when their tenant matches the run's chain. Admins
bypass; legacy runs with no recorded chain are allowed; unknown runs 404.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.api.routes_runs_views import _assert_run_tenant, _run_chain


class _Store:
    def __init__(self, runs: dict):
        self._runs = runs

    def get_run(self, run_id: str):
        return self._runs.get(run_id)


def _principal(tenant=None, admin=False):
    return SimpleNamespace(tenant_id=tenant, is_admin=admin, username="u")


def test_same_tenant_allowed():
    store = _Store({"r1": {"inputs_json": {"chain": "fptshop"}, "initiator": "u"}})
    _assert_run_tenant(store, "r1", _principal("fptshop"))  # owner → no raise


def test_cross_tenant_forbidden():
    store = _Store({"r1": {"inputs_json": {"chain": "long_chau"}}})
    with pytest.raises(HTTPException) as exc:
        _assert_run_tenant(store, "r1", _principal("fptshop"))
    assert exc.value.status_code == 403


def test_admin_bypasses_tenant():
    store = _Store({"r1": {"inputs_json": {"chain": "long_chau"}}})
    _assert_run_tenant(store, "r1", _principal("fptshop", admin=True))  # no raise


def test_legacy_run_without_chain_allowed():
    # A real run row is always truthy; legacy ones simply lack a chain. Both
    # "inputs_json without chain" and "no inputs_json key" are allowed.
    _assert_run_tenant(_Store({"r1": {"run_id": "r1", "inputs_json": {}, "initiator": "u"}}), "r1", _principal("fptshop"))
    _assert_run_tenant(_Store({"r1": {"run_id": "r1", "status": "done", "initiator": "u"}}), "r1", _principal("fptshop"))


def test_missing_run_404():
    with pytest.raises(HTTPException) as exc:
        _assert_run_tenant(_Store({}), "ghost", _principal("fptshop"))
    assert exc.value.status_code == 404


def test_tenantless_principal_vs_tenanted_run_forbidden():
    store = _Store({"r1": {"inputs_json": {"chain": "fptshop"}}})
    with pytest.raises(HTTPException) as exc:
        _assert_run_tenant(store, "r1", _principal(None))
    assert exc.value.status_code == 403


# ── _run_chain: mirror the real store._row row shapes ────────────────────────
# store._row leaves inputs_json raw (a dict under psycopg/JSONB, a JSON *string*
# under SQLite) and writes the parsed dict under the `inputs` key.

def test_run_chain_from_parsed_inputs_key():
    # psycopg path: inputs_json is a dict AND inputs is the parsed dict.
    run = {"inputs": {"chain": "fptshop"}, "inputs_json": {"chain": "fptshop"}}
    assert _run_chain(run) == "fptshop"


def test_run_chain_from_inputs_json_string_fallback():
    # SQLite path: inputs_json is a JSON STRING; inputs holds the parsed dict.
    run = {"inputs": {"chain": "long_chau"}, "inputs_json": '{"chain": "long_chau"}'}
    assert _run_chain(run) == "long_chau"


def test_run_chain_string_only_does_not_raise():
    # Defensive: only the raw string present (no parsed `inputs`) must still parse,
    # never AttributeError on str.get.
    assert _run_chain({"inputs_json": '{"chain": "fptshop"}'}) == "fptshop"
    assert _run_chain({"inputs_json": "not json"}) is None
    assert _run_chain({}) is None


def test_assert_run_tenant_with_string_inputs_json():
    # The exact failure mode the fix closes: a SQLite-shaped row (string column)
    # must 403 on mismatch, not raise AttributeError.
    store = _Store({"r1": {"inputs": {"chain": "long_chau"},
                           "inputs_json": '{"chain": "long_chau"}'}})
    with pytest.raises(HTTPException) as exc:
        _assert_run_tenant(store, "r1", _principal("fptshop"))
    assert exc.value.status_code == 403


# ── _run_visible_to: list-level tenant filtering (GET /runs) ─────────────────

def test_run_visible_same_tenant():
    from services.api.routes_runs_views import _run_visible_to
    assert _run_visible_to({"inputs": {"chain": "fptshop"}, "initiator": "u"}, _principal("fptshop")) is True


def test_run_visible_cross_tenant_hidden():
    from services.api.routes_runs_views import _run_visible_to
    assert _run_visible_to({"inputs": {"chain": "long_chau"}}, _principal("fptshop")) is False


def test_run_visible_admin_sees_all():
    from services.api.routes_runs_views import _run_visible_to
    assert _run_visible_to({"inputs": {"chain": "long_chau"}}, _principal("fptshop", admin=True)) is True


def test_run_visible_legacy_no_chain_is_owner_scoped():
    # Security fix: a legacy (no-chain) run is NO LONGER visible to everyone — only
    # its initiator (owner) or admin. A co-tenant peer cannot see it.
    from services.api.routes_runs_views import _run_visible_to
    owner = {"run_id": "r", "status": "done", "initiator": "u"}
    assert _run_visible_to(owner, _principal("fptshop")) is True            # owner
    assert _run_visible_to({"run_id": "r", "initiator": "other"}, _principal("fptshop")) is False


# ── P0-A: HTTP-level cross-tenant 403 on run-views read endpoints ────────────
# Asserts the _assert_run_tenant gate is actually wired into the real routes:
# tenant B cannot read tenant A's run contributions / worker-work / audit. The
# run is stamped chain=long_chau (tenant A) and the caller is finance.auditor
# (chain=fptshop, has the read role, NOT admin → no bypass) → 403 on all three.

class TestRunViewsCrossTenant403:
    def test_cross_tenant_reader_403_on_run_views(self, pg_store):
        from fastapi.testclient import TestClient
        from pytest import MonkeyPatch

        with MonkeyPatch.context() as mp:
            mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
            mp.setenv("AGENTOS_DEV_AUTH", "1")
            import importlib
            import services.api.app as app_mod
            importlib.reload(app_mod)
            app_mod._store = pg_store
            try:
                store = app_mod._store
                # runs.workflow_id → workflows.id FK is enforced on PG: seed parent.
                with store._conn() as c:
                    store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                                "ON CONFLICT (id) DO NOTHING", ("wf1", "wf1", "published"))
                # A long_chau-owned run (server-authoritative chain in inputs_json).
                rid = store.create_run(
                    workflow_id="wf1", workflow_version="1.0",
                    inputs={"chain": "long_chau"}, workspace="ws",
                    initiator="someone",
                )

                client = TestClient(app_mod.app)
                # finance.auditor → chain=fptshop, has run-views read role, not admin.
                login = client.post("/auth/login",
                                    json={"username": "finance.auditor", "password": "demo"})
                assert login.status_code == 200, login.text
                token = login.json()["access_token"]
                h = {"Authorization": f"Bearer {token}"}

                assert client.get(f"/runs/{rid}/contributions", headers=h).status_code == 403
                assert client.get(f"/runs/{rid}/skill-work", headers=h).status_code == 403
                assert client.get(f"/runs/{rid}/audit", headers=h).status_code == 403

                # Sanity: an admin (bypasses tenant) is NOT blocked by the gate.
                alogin = client.post("/auth/login",
                                     json={"username": "admin.platform", "password": "demo"})
                atoken = alogin.json()["access_token"]
                ah = {"Authorization": f"Bearer {atoken}"}
                assert client.get(f"/runs/{rid}/contributions", headers=ah).status_code == 200
            finally:
                importlib.reload(app_mod)


# ── P0-A (mutations): cross-tenant run WRITE endpoints must 403, not write ────
# The run-views read fix left two run-scoped MUTATIONS in routes_runs.py
# role-gated only — POST /runs/{id}/cancel and POST /runs/{id}/skills/{a}/rerun.
# Both now call _assert_run_tenant before any write. A long_chau run + a
# finance.tax_lead caller (chain=fptshop, holds the cancel/rerun role, not admin)
# must 403 with the run left untouched.

class TestRunMutationsCrossTenant403:
    def test_cross_tenant_cancel_and_rerun_403(self, pg_store):
        from fastapi.testclient import TestClient
        from pytest import MonkeyPatch

        with MonkeyPatch.context() as mp:
            mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
            mp.setenv("AGENTOS_DEV_AUTH", "1")
            import importlib
            import services.api.app as app_mod
            importlib.reload(app_mod)
            app_mod._store = pg_store
            try:
                store = app_mod._store
                # runs.workflow_id → workflows.id FK is enforced on PG: seed parent.
                with store._conn() as c:
                    store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                                "ON CONFLICT (id) DO NOTHING", ("wf1", "wf1", "published"))
                rid = store.create_run(
                    workflow_id="wf1", workflow_version="1.0",
                    inputs={"chain": "long_chau"}, workspace="ws",
                    initiator="someone",
                )
                store.set_run_status(rid, "running")

                client = TestClient(app_mod.app)
                # finance.lead → chain=fptshop, holds the finance.tax_lead role
                # (cancel+rerun), NOT admin → no tenant bypass.
                login = client.post("/auth/login",
                                    json={"username": "finance.lead", "password": "demo"})
                assert login.status_code == 200, login.text
                h = {"Authorization": f"Bearer {login.json()['access_token']}"}

                # Cross-tenant mutations 403 (gate fires before any state change).
                assert client.post(f"/runs/{rid}/cancel", headers=h).status_code == 403
                assert client.post(f"/runs/{rid}/skills/some_worker/rerun",
                                   json={"reason": "x"}, headers=h).status_code == 403

                # Run untouched: still running, no queued rerun invocation landed.
                assert store.get_run(rid)["status"] == "running"
                with store._conn() as c:
                    invs = store._fetchall(
                        c, "SELECT invocation_id FROM worker_invocations WHERE run_id = ?",
                        (rid,))
                assert len(invs) == 0
            finally:
                importlib.reload(app_mod)
