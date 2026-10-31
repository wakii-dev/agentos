"""Multi-tenant isolation for the user-facing /workflows endpoints
(fix/workflows-tenant-scope-and-invalidate).

Workflows are tenant-scoped DATA: a workflow created/activated under tenant A
must never appear on tenant B's /templates list nor be readable by id, and
legacy NULL-tenant rows are served to no one. tenant comes ONLY from the JWT
chain claim (fail-closed).

Seed identities (services/api/auth.py):
  * finance.lead  → chain = fptshop
  * admin.platform → chain = long_chau
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against a real cloned-cluster PostgreSQL DB (PG lane)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        yield app_mod
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


def _client_for(app_mod, username: str) -> TestClient:
    c = TestClient(app_mod.app)
    resp = c.post("/auth/login", json={"username": username, "password": "demo"})
    token = resp.json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def _create_workflow(client: TestClient, name: str) -> str:
    resp = client.post("/workflows", json={"name": name, "domain": "finance",
                                           "definition": {"steps": []}})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


class TestWorkflowTenantIsolation:
    def test_create_stamps_tenant_and_list_scoped(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")      # chain=fptshop
        long_chau = _client_for(app_mod, "builder.longchau")  # chain=long_chau

        a_id = _create_workflow(fptshop, "FPTShop WF")
        b_id = _create_workflow(long_chau, "LongChau WF")

        # Each tenant sees ONLY its own workflow. (Paginated envelope: read .items.)
        a_list = fptshop.get("/workflows").json()["items"]
        a_ids = {w["id"] for w in a_list}
        assert a_id in a_ids
        assert b_id not in a_ids  # tenant A can't see tenant B's workflow

        b_list = long_chau.get("/workflows").json()["items"]
        b_ids = {w["id"] for w in b_list}
        assert b_id in b_ids
        assert a_id not in b_ids  # tenant B can't see tenant A's workflow

    def test_get_cross_tenant_404(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        long_chau = _client_for(app_mod, "builder.longchau")

        a_id = _create_workflow(fptshop, "FPTShop Private")

        # Owner can read it.
        assert fptshop.get(f"/workflows/{a_id}").status_code == 200
        # Other tenant gets 404 (no cross-tenant read, no existence leak).
        assert long_chau.get(f"/workflows/{a_id}").status_code == 404

    def test_get_legacy_null_tenant_404(self, app_mod):
        # A legacy NULL-tenant row (e.g. test junk) must be served to no one.
        store = app_mod._store
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflows (id, name, status, tenant_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("legacy_wf_1", "legacy finance", "published", None,
                 store._now(), store._now()),
            )
        fptshop = _client_for(app_mod, "finance.lead")
        long_chau = _client_for(app_mod, "builder.longchau")
        assert fptshop.get("/workflows/legacy_wf_1").status_code == 404
        assert long_chau.get("/workflows/legacy_wf_1").status_code == 404
        # And it appears on no one's /templates list.
        assert all(w["id"] != "legacy_wf_1" for w in fptshop.get("/workflows").json()["items"])
        assert all(w["id"] != "legacy_wf_1" for w in long_chau.get("/workflows").json()["items"])

    def test_clone_scoped_and_stamps_tenant(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        long_chau = _client_for(app_mod, "builder.longchau")
        a_id = _create_workflow(fptshop, "Clone Source")

        # Other tenant can't clone a workflow it doesn't own.
        assert long_chau.post(f"/workflows/{a_id}/clone",
                              json={"name": "Stolen"}).status_code == 404

        # Owner clones → clone is visible to the owner only.
        clone_resp = fptshop.post(f"/workflows/{a_id}/clone", json={"name": "My Clone"})
        assert clone_resp.status_code == 200
        clone_id = clone_resp.json()["id"]
        assert any(w["id"] == clone_id for w in fptshop.get("/workflows").json()["items"])
        assert all(w["id"] != clone_id for w in long_chau.get("/workflows").json()["items"])

    def test_mutations_cross_tenant_404(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        long_chau = _client_for(app_mod, "builder.longchau")
        a_id = _create_workflow(fptshop, "Owned WF")

        # update / publish / delete / versions all 404 cross-tenant.
        assert long_chau.put(f"/workflows/{a_id}",
                             json={"name": "x"}).status_code == 404
        assert long_chau.post(f"/workflows/{a_id}/publish").status_code == 404
        assert long_chau.get(f"/workflows/{a_id}/versions").status_code == 404
        assert long_chau.delete(f"/workflows/{a_id}").status_code == 404


class TestWorkflowRequiredSessions:
    """GET /workflows/{id} surfaces required_sessions derived from the definition
    so the run-new page only gates on the portals THIS workflow uses."""

    def test_detail_includes_required_sessions_for_tax_recon(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        resp = fptshop.post("/workflows", json={
            "name": "Tax Recon", "domain": "finance",
            "definition": {"steps": [
                {"id": "cqt", "inputs": {"cqt_session_key": "${cqt_session_key}"}},
                {"id": "bi", "inputs": {"bi_session_key": "${bi_session_key}"}},
                {"id": "einv", "inputs": {"einvoice_session_key": "${einvoice_session_key}"}},
            ]},
        })
        wf_id = resp.json()["id"]
        detail = fptshop.get(f"/workflows/{wf_id}")
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert "required_sessions" in body
        assert {s["source_system"] for s in body["required_sessions"]} == {
            "cqt_portal", "bi_report", "einvoice"}

    def test_detail_required_sessions_empty_for_node_graph(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        resp = fptshop.post("/workflows", json={
            "name": "Generic Team WF", "domain": "finance",
            "definition": {"nodes": [{"id": "n1", "type": "worker"}],
                           "edges": []},
        })
        wf_id = resp.json()["id"]
        detail = fptshop.get(f"/workflows/{wf_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["required_sessions"] == []


class TestSeedTemplateTenantMapping:
    """The baked-template seeder MUST stamp a concrete tenant on each seed row.

    Regression guard for fix/workflows-tenant-scope-and-invalidate: a NULL-tenant
    seed row would be hidden from EVERY tenant by the strict /workflows filter,
    leaving the /templates catalog empty. Long Châu templates → long_chau, the
    rest (finance/hr/legal/support/operations + FPTShop cross-domain) → fptshop.
    """

    def test_longchau_templates_map_to_long_chau(self):
        from services.runtime.migrations_phase3 import _seed_tenant_for
        assert _seed_tenant_for("longchau.cod_gsm.v1", "longchau") == "long_chau"
        assert _seed_tenant_for("longchau.tax.v1", "longchau") == "long_chau"
        # id-prefix path even if domain is mislabelled.
        assert _seed_tenant_for("longchau.cash.v1", "") == "long_chau"

    def test_other_domains_map_to_fptshop(self):
        from services.runtime.migrations_phase3 import _seed_tenant_for
        assert _seed_tenant_for("finance.tax_reconciliation.v1", "finance") == "fptshop"
        assert _seed_tenant_for("hr.payroll_anomaly.v1", "hr") == "fptshop"
        assert _seed_tenant_for("contract_review.s4.v1", "legal") == "fptshop"
        # The cross-domain FPTShop overview (id is None on disk → path stem).
        assert _seed_tenant_for("cross_domain.fptshop_overview.v1", "cross_domain_demo") == "fptshop"

    def test_never_returns_null(self):
        # Every seed row gets a concrete tenant — never None/empty (which the
        # strict filter would hide).
        from services.runtime.migrations_phase3 import _seed_tenant_for
        assert _seed_tenant_for("", "") == "fptshop"


class TestAdminReadPolicyConsistency:
    """#1643: a platform.admin sees every tenant's workflows on the list and may READ
    their detail, so the schedule sub-resource and the v2 detail facade (which joins it)
    must apply the SAME ownership policy — not 404 an item the list just returned.
    Non-admins keep strict tenant isolation; mutations stay tenant-scoped for admin too.

    Seed identities: finance.lead → fptshop · builder.longchau / admin.platform → long_chau."""

    def _seed_presentation(self, app_mod, wf_id: str, tenant_id: str) -> None:
        store = app_mod._store
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflow_presentations "
                "(workflow_id, tenant_id, activated_by_session, presentation_json) "
                "VALUES (?, ?, ?, ?)",
                (wf_id, tenant_id, "sess_1643", store._json({"headline": "seeded"})))

    def test_admin_reads_listed_cross_tenant_schedule_and_v2_detail(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        admin = _client_for(app_mod, "admin.platform")
        a_id = _create_workflow(fptshop, "FPTShop listed WF")
        self._seed_presentation(app_mod, a_id, "fptshop")

        listed = {w["id"] for w in admin.get("/workflows", params={"page_size": 200}).json()["items"]}
        assert a_id in listed
        assert admin.get(f"/workflows/{a_id}").status_code == 200
        sched = admin.get(f"/workflows/{a_id}/schedule")
        assert sched.status_code == 200, sched.text
        assert sched.json() == {"schedule": None}
        detail = admin.get(f"/v2/workflows/{a_id}")
        assert detail.status_code == 200, detail.text
        # The presentation snapshot is read under the WORKFLOW's tenant, not the admin's.
        assert detail.json()["presentation"] == {"headline": "seeded"}

    def test_admin_reads_legacy_null_tenant_row_it_lists(self, app_mod):
        store = app_mod._store
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflows (id, name, status, tenant_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("legacy_wf_1643", "legacy", "published", None, store._now(), store._now()))
        admin = _client_for(app_mod, "admin.platform")
        assert admin.get("/workflows/legacy_wf_1643/schedule").status_code == 200
        assert admin.get("/v2/workflows/legacy_wf_1643").status_code == 200

    def test_non_admin_still_isolated_and_admin_mutation_still_scoped(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")
        long_chau = _client_for(app_mod, "builder.longchau")
        admin = _client_for(app_mod, "admin.platform")
        a_id = _create_workflow(fptshop, "FPTShop private WF")

        assert long_chau.get(f"/workflows/{a_id}/schedule").status_code == 404
        assert long_chau.get(f"/v2/workflows/{a_id}").status_code == 404
        assert fptshop.get(f"/workflows/{a_id}/schedule").status_code == 200
        # The admin READ widening must not leak into writes.
        assert admin.delete(f"/workflows/{a_id}/schedule").status_code == 404
