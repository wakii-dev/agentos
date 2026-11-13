"""Tests for Phase 3 — Workers CRUD + Workflows CRUD APIs."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.tests._workflow_owner_support import give_workflow_an_owner


@pytest.fixture
def client(pg_store):
    """Create test client with dev auth on a real cloned-cluster PostgreSQL DB.

    PG fidelity lane (Stage 2): ``pg_store`` is a real ``PgStore`` on an isolated
    cloned DB. We set ``AGENTOS_DB_URL`` to its DSN BEFORE reloading the app so
    the reloaded singleton boots (and seeds) on that same DB, then rebind
    ``app_mod._store = pg_store`` so the routes (``get_store()`` reads the module
    global) and any direct test seeding share the exact same store/DB.

    NOTE: Test isolation: after `importlib.reload(app_mod)` with a temp DB
    env override, the reloaded module persists in `sys.modules`. We must
    reload AGAIN without the override at teardown so subsequent test
    modules (e.g. `tests/uat/`) see the default `_store` with seeded
    workflows. Without this, `_seed_uat_workflows` (session-scoped autouse)
    seeded a stale module instance and UAT tests see empty `/workflows`.
    """
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        yield c
    # Teardown: restore default app module so other test modules' references
    # to `services.api.app._store` still point to a valid DB.
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


# ── Workers CRUD ─────────────────────────────────────────────────────────────

class TestWorkersCRUD:
    """``/workers`` through the dev-auth admin path (T-2 contract).

    Ported from the v2 CRUD shape: ``skill_type``/``config`` are gone (a worker's
    skill types come from its job role — OQ-22 / ADR-0058 §6), ids are ``wk_``
    (``WorkerId`` pattern), ``POST`` answers 201, ``PATCH`` replaces ``PUT``, and
    ``POST …/archive`` replaces ``DELETE``. Field-by-field schema comparison lives
    in ``test_workforce_contract.py``; this class keeps the surface covered through
    THIS fixture (reloaded app + ``admin.platform`` + dev auth), a different path
    from ``test_workforce_workers_api.py``.
    """

    def test_create_worker(self, client):
        resp = client.post("/workers", json={"display_name": "An Test"})
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["worker_id"].startswith("wk_")
        assert data["display_name"] == "An Test"
        assert data["status"] == "active"
        assert data["visibility"] == "personal"

    def test_create_worker_rejects_the_retired_v2_fields(self, client):
        """``WorkerCreate.additionalProperties`` is false, so the v2 body is a 422
        rather than a silently-dropped payload."""
        resp = client.post("/workers", json={
            "display_name": "An Legacy",
            "skill_type": "action",
            "config": {"endpoint": "http://example.com"},
        })
        assert resp.status_code == 422, resp.text

    def test_create_worker_requires_a_display_name(self, client):
        resp = client.post("/workers", json={"display_name": "   "})
        assert resp.status_code == 422, resp.text

    def test_create_worker_unique_name(self, client):
        assert client.post("/workers", json={"display_name": "An Unique"}).status_code == 201
        resp = client.post("/workers", json={"display_name": "An Unique"})
        assert resp.status_code == 409
        assert resp.json()["code"] == "WORKER_DUPLICATE"

    def test_list_workers(self, client):
        client.post("/workers", json={"display_name": "An Listed"})
        resp = client.get("/workers")
        assert resp.status_code == 200
        page = resp.json()
        # WorkerPage envelope, not a bare list.
        assert set(page) == {"items", "next_cursor", "has_more"}
        assert any(w["display_name"] == "An Listed" for w in page["items"])

    def test_get_worker(self, client):
        worker_id = client.post(
            "/workers", json={"display_name": "An GetMe"}).json()["worker_id"]
        resp = client.get(f"/workers/{worker_id}")
        assert resp.status_code == 200
        assert resp.json()["display_name"] == "An GetMe"

    def test_get_worker_404(self, client):
        resp = client.get("/workers/nonexistent")
        assert resp.status_code == 404

    def test_patch_worker(self, client):
        worker_id = client.post(
            "/workers", json={"display_name": "An Update"}).json()["worker_id"]
        resp = client.patch(f"/workers/{worker_id}",
                            json={"workplace": "workstation"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["workplace"] == "workstation"

    def test_transfer_worker(self, client):
        worker_id = client.post(
            "/workers", json={"display_name": "An Handover"}).json()["worker_id"]
        resp = client.post(f"/workers/{worker_id}/transfer",
                           json={"to_sub": "another.person"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["owner_sub"] == "another.person"

    def test_archive_worker_soft(self, client):
        worker_id = client.post(
            "/workers", json={"display_name": "An Delete"}).json()["worker_id"]
        resp = client.post(f"/workers/{worker_id}/archive")
        assert resp.status_code == 200
        assert resp.json() == {"status": "archived", "worker_id": worker_id}
        page = client.get("/workers").json()
        assert not any(w["worker_id"] == worker_id for w in page["items"])


# ── Workflows CRUD ──────────────────────────────────────────────────────────

class TestWorkflowsCRUD:
    def test_create_workflow(self, client):
        resp = client.post("/workflows", json={
            "name": "Test Workflow",
            "domain": "finance",
            "description": "A test workflow",
            "definition": {"steps": []},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"].startswith("finance.")
        assert data["status"] == "draft"

    def test_list_workflows(self, client):
        client.post("/workflows", json={
            "name": "Listed WF",
            "domain": "test",
        })
        resp = client.get("/workflows")
        assert resp.status_code == 200
        wfs = resp.json()["items"]
        assert any(w["name"] == "Listed WF" for w in wfs)

    def test_list_marks_is_scheduled(self, client):
        # The /workflows LIST must surface is_scheduled per item (an ENABLED auto schedule
        # exists) so /templates can filter by trigger + show the schedule badge without an
        # N+1 per-workflow GET. Same predicate as get_workflow's is_scheduled.
        from services.api.app import get_store
        a = client.post("/workflows", json={"name": "Sched WF", "domain": "test"}).json()["id"]
        b = client.post("/workflows", json={"name": "Manual WF", "domain": "test"}).json()["id"]
        store = get_store()
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, enabled, schedule_mode, tenant_id) "
                "VALUES (%s, %s, %s, TRUE, 'auto', 'frt')",
                (f"sch_{a}", a, "0 17 * * *"),
            )
        items = {w["id"]: w for w in client.get("/workflows").json()["items"]}
        assert items[a]["is_scheduled"] is True
        assert items[b]["is_scheduled"] is False

    def test_get_workflow(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Get WF",
            "domain": "test",
            "definition": {"steps": [{"id": "s1"}]},
        })
        wf_id = create_resp.json()["id"]
        resp = client.get(f"/workflows/{wf_id}")
        assert resp.status_code == 200
        assert resp.json()["name"] == "Get WF"

    def test_get_workflow_404(self, client):
        resp = client.get("/workflows/nonexistent")
        assert resp.status_code == 404

    def test_update_workflow(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Update WF",
            "domain": "test",
        })
        wf_id = create_resp.json()["id"]
        resp = client.put(f"/workflows/{wf_id}", json={
            "name": "Updated WF",
            "description": "New desc",
        })
        assert resp.status_code == 200
        # Verify
        get_resp = client.get(f"/workflows/{wf_id}")
        assert get_resp.json()["name"] == "Updated WF"

    def test_clone_workflow(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Clone Source",
            "domain": "finance",
            "definition": {"steps": [{"id": "s1"}]},
        })
        wf_id = create_resp.json()["id"]
        resp = client.post(f"/workflows/{wf_id}/clone", json={
            "name": "Cloned WF",
        })
        assert resp.status_code == 200
        assert resp.json()["name"] == "Cloned WF"
        assert resp.json()["id"] != wf_id

    def test_publish_workflow(self, client, pg_store):
        create_resp = client.post("/workflows", json={
            "name": "Publish WF",
            "domain": "test",
            "definition": {"steps": []},
        })
        wf_id = create_resp.json()["id"]
        # O-7 (spec v3-teach-byot, handoff v3-teach-byot-byot-done.md IR-3):
        # publish refuses a process with no owning digital employee. The product
        # assigns it at activation (POST /teach/{sid}/activate); this surface has
        # no owner verb, so stand in for that writer. The refusal path itself is
        # pinned in test_workflow_lifecycle_api.py.
        give_workflow_an_owner(pg_store, wf_id)
        resp = client.post(f"/workflows/{wf_id}/publish")
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "published"
        assert "version_id" in resp.json()

    def test_workflow_versions(self, client, pg_store):
        create_resp = client.post("/workflows", json={
            "name": "Versioned WF",
            "domain": "test",
            "definition": {"steps": []},
        })
        wf_id = create_resp.json()["id"]
        give_workflow_an_owner(pg_store, wf_id)  # O-7 publish gate, as above
        assert client.post(f"/workflows/{wf_id}/publish").status_code == 200
        resp = client.get(f"/workflows/{wf_id}/versions")
        assert resp.status_code == 200
        versions = resp.json()
        assert len(versions) == 1

    def test_delete_workflow_soft(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Delete WF",
            "domain": "test",
        })
        wf_id = create_resp.json()["id"]
        resp = client.delete(f"/workflows/{wf_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"
        # Should not appear in list
        list_resp = client.get("/workflows")
        assert not any(w["id"] == wf_id for w in list_resp.json()["items"])


# ── Phase-2: server-side filtering (COUNT + page reflect the filter) ──────────────
class TestWorkflowListFilters:
    def _mk(self, client, name, domain):
        return client.post("/workflows", json={"name": name, "domain": domain}).json()["id"]

    def test_search_q_filters_and_count_reflects(self, client):
        import uuid
        tag = f"pf{uuid.uuid4().hex[:6]}"
        self._mk(client, f"{tag} Alpha", "finance")
        self._mk(client, f"{tag} Beta", "finance")
        self._mk(client, "Unrelated Gamma", "finance")
        data = client.get(f"/workflows?q={tag}").json()
        assert data["total"] == 2  # COUNT reflects the filter, not the whole table
        assert all(tag in w["name"] for w in data["items"])

    def test_domains_filter(self, client):
        import uuid
        tag = f"pd{uuid.uuid4().hex[:6]}"
        self._mk(client, "In zone", f"{tag}zone")
        self._mk(client, "Out zone", "finance")
        data = client.get(f"/workflows?domains={tag}zone").json()
        assert data["total"] == 1
        assert data["items"][0]["domain"] == f"{tag}zone"

    def test_created_after_filter(self, client):
        import uuid
        from datetime import datetime, timedelta, timezone
        tag = f"pc{uuid.uuid4().hex[:6]}"
        self._mk(client, "Recent", f"{tag}c")
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        # Pass via params= so the '+' in the ISO offset is URL-encoded (a raw '+' in a
        # query string decodes to a space). The FE uses toISOString() ("…Z"), also safe.
        assert client.get("/workflows", params={"domains": f"{tag}c", "created_after": future}).json()["total"] == 0
        past = "2000-01-01T00:00:00+00:00"
        assert client.get("/workflows", params={"domains": f"{tag}c", "created_after": past}).json()["total"] == 1

    def test_trigger_filter_scheduled_vs_manual(self, client):
        import uuid
        from services.api.app import get_store
        tag = f"pt{uuid.uuid4().hex[:6]}"
        a = self._mk(client, f"{tag} Sched", f"{tag}t")
        b = self._mk(client, f"{tag} Manual", f"{tag}t")
        store = get_store()
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, enabled, schedule_mode, tenant_id) "
                "VALUES (%s, %s, %s, TRUE, 'auto', 'frt')",
                (f"sch_{a}", a, "0 17 * * *"),
            )
        sc = client.get(f"/workflows?domains={tag}t&trigger=scheduled").json()
        assert sc["total"] == 1 and sc["items"][0]["id"] == a
        mn = client.get(f"/workflows?domains={tag}t&trigger=manual").json()
        assert mn["total"] == 1 and mn["items"][0]["id"] == b

    def test_sort_name_asc_desc(self, client):
        import uuid
        tag = f"ps{uuid.uuid4().hex[:6]}"
        self._mk(client, f"{tag} Zebra", f"{tag}s")
        self._mk(client, f"{tag} Apple", f"{tag}s")
        asc = client.get(f"/workflows?domains={tag}s&sort=name_asc").json()["items"]
        assert [w["name"] for w in asc] == [f"{tag} Apple", f"{tag} Zebra"]
        desc = client.get(f"/workflows?domains={tag}s&sort=name_desc").json()["items"]
        assert [w["name"] for w in desc] == [f"{tag} Zebra", f"{tag} Apple"]


# ── #1679: the portal facade GET /v2/workflows forwards every engine filter ──────
class TestV2WorkflowListForwardsFilters:
    """``/v2/workflows`` calls the engine handler directly, so each filter must be
    forwarded explicitly; ``total`` must be the engine's filtered count."""

    def _mk(self, client, name, domain):
        return client.post("/workflows", json={"name": name, "domain": domain}).json()["id"]

    def test_domains_and_total(self, client):
        import uuid
        tag = f"vd{uuid.uuid4().hex[:6]}"
        a = self._mk(client, "In zone", f"{tag}zone")
        self._mk(client, "Out zone", f"{tag}other")
        data = client.get("/v2/workflows", params={"domains": f"{tag}zone"}).json()
        assert data["total"] == 1
        assert [w["id"] for w in data["items"]] == [a]
        both = client.get("/v2/workflows", params={"domains": f"{tag}zone,{tag}other"}).json()
        assert both["total"] == 2

    def test_created_after(self, client):
        import uuid
        from datetime import datetime, timedelta, timezone
        tag = f"vc{uuid.uuid4().hex[:6]}"
        self._mk(client, "Recent", f"{tag}c")
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        params = {"domains": f"{tag}c", "created_after": future}
        assert client.get("/v2/workflows", params=params).json()["total"] == 0
        params["created_after"] = "2000-01-01T00:00:00+00:00"
        assert client.get("/v2/workflows", params=params).json()["total"] == 1

    def test_trigger_scheduled_vs_manual(self, client):
        import uuid
        from services.api.app import get_store
        tag = f"vt{uuid.uuid4().hex[:6]}"
        a = self._mk(client, f"{tag} Sched", f"{tag}t")
        b = self._mk(client, f"{tag} Manual", f"{tag}t")
        store = get_store()
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, enabled, "
                "schedule_mode, tenant_id) VALUES (%s, %s, %s, TRUE, 'auto', 'frt')",
                (f"sch_{a}", a, "0 17 * * *"),
            )
        sc = client.get("/v2/workflows", params={"domains": f"{tag}t", "trigger": "scheduled"})
        assert sc.json()["total"] == 1 and sc.json()["items"][0]["id"] == a
        assert sc.json()["items"][0]["scheduled"] is True
        mn = client.get("/v2/workflows", params={"domains": f"{tag}t", "trigger": "manual"})
        assert mn.json()["total"] == 1 and mn.json()["items"][0]["id"] == b

    def test_sort_and_no_params_unchanged(self, client):
        import uuid
        tag = f"vs{uuid.uuid4().hex[:6]}"
        self._mk(client, f"{tag} Zebra", f"{tag}s")
        self._mk(client, f"{tag} Apple", f"{tag}s")
        asc = client.get("/v2/workflows", params={"domains": f"{tag}s", "sort": "name_asc"})
        assert [w["name"] for w in asc.json()["items"]] == [f"{tag} Apple", f"{tag} Zebra"]
        desc = client.get("/v2/workflows", params={"domains": f"{tag}s", "sort": "name_desc"})
        assert [w["name"] for w in desc.json()["items"]] == [f"{tag} Zebra", f"{tag} Apple"]
        # No new params ⇒ same set + total as the engine default list.
        v2 = client.get("/v2/workflows", params={"page_size": 200}).json()
        engine = client.get("/workflows", params={"page_size": 200}).json()
        assert v2["total"] == engine["total"]
        assert [w["id"] for w in v2["items"]] == [w["id"] for w in engine["items"]]
