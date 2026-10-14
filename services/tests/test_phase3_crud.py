"""Tests for Phase 3 — Agents CRUD + Workflows CRUD APIs."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(pg_store):
    """Create test client with dev auth on a real cloned-cluster PostgreSQL DB.

    PG fidelity lane (Stage 2): ``pg_store`` is a real ``PgStore`` on an isolated
    cloned DB. We set ``AGENTOPS_DB_URL`` to its DSN BEFORE reloading the app so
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
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOPS_DEV_AUTH", "1")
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


# ── Agents CRUD ─────────────────────────────────────────────────────────────

class TestAgentsCRUD:
    def test_create_agent(self, client):
        resp = client.post("/agents", json={
            "display_name": "An Test",
            "archetype": "action",
            "config": {"endpoint": "http://example.com", "method": "api_call"},
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_id"].startswith("agent_")
        assert data["display_name"] == "An Test"
        assert data["status"] == "active"

    def test_create_agent_name_must_start_with_an(self, client):
        resp = client.post("/agents", json={
            "display_name": "Bad Name",
            "archetype": "action",
            "config": {},
        })
        assert resp.status_code == 400
        assert "An " in resp.json()["detail"]

    def test_create_agent_unique_name(self, client):
        client.post("/agents", json={
            "display_name": "An Unique",
            "archetype": "action",
            "config": {},
        })
        resp = client.post("/agents", json={
            "display_name": "An Unique",
            "archetype": "action",
            "config": {},
        })
        assert resp.status_code == 409

    def test_create_agent_validates_config(self, client):
        # ``kind`` is the archetype = the config-schema key (the vestigial
        # ``type_id`` field was retired). Config is validated against the
        # transform schema, whose ``filters`` MUST be an array.
        resp = client.post("/agents", json={
            "display_name": "An Invalid",
            "archetype": "transform",
            "config": {"filters": "not_an_array"},  # should be array
        })
        assert resp.status_code == 400
        assert resp.json()["code"] == "AGENT_CONFIG_INVALID"

    def test_list_agents(self, client):
        client.post("/agents", json={
            "display_name": "An Listed",
            "archetype": "action",
            "config": {},
        })
        resp = client.get("/agents")
        assert resp.status_code == 200
        agents = resp.json()
        assert any(a["display_name"] == "An Listed" for a in agents)

    def test_get_agent(self, client):
        create_resp = client.post("/agents", json={
            "display_name": "An GetMe",
            "archetype": "action",
            "config": {"endpoint": "http://x.com", "method": "webhook"},
        })
        agent_id = create_resp.json()["agent_id"]
        resp = client.get(f"/agents/{agent_id}")
        assert resp.status_code == 200
        assert resp.json()["display_name"] == "An GetMe"

    def test_get_agent_404(self, client):
        resp = client.get("/agents/nonexistent")
        assert resp.status_code == 404

    def test_update_agent(self, client):
        create_resp = client.post("/agents", json={
            "display_name": "An Update",
            "archetype": "action",
            "config": {},
        })
        agent_id = create_resp.json()["agent_id"]
        resp = client.put(f"/agents/{agent_id}", json={
            "description": "Updated description",
        })
        assert resp.status_code == 200
        assert resp.json()["updated"] is True

    def test_update_agent_config(self, client):
        create_resp = client.post("/agents", json={
            "display_name": "An ConfigUpdate",
            "archetype": "action",
            "config": {},
        })
        agent_id = create_resp.json()["agent_id"]
        resp = client.put(f"/agents/{agent_id}/config", json={
            "config": {"endpoint": "http://new.com", "method": "resubmit"},
        })
        assert resp.status_code == 200
        assert resp.json()["config_updated"] is True

    def test_delete_agent_soft(self, client):
        create_resp = client.post("/agents", json={
            "display_name": "An Delete",
            "archetype": "action",
            "config": {},
        })
        agent_id = create_resp.json()["agent_id"]
        resp = client.delete(f"/agents/{agent_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"
        # Should not appear in list
        list_resp = client.get("/agents")
        assert not any(a["agent_id"] == agent_id for a in list_resp.json())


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
                "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, enabled, schedule_mode) "
                "VALUES (%s, %s, %s, TRUE, 'auto')",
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

    def test_publish_workflow(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Publish WF",
            "domain": "test",
            "definition": {"steps": []},
        })
        wf_id = create_resp.json()["id"]
        resp = client.post(f"/workflows/{wf_id}/publish")
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"
        assert "version_id" in resp.json()

    def test_workflow_versions(self, client):
        create_resp = client.post("/workflows", json={
            "name": "Versioned WF",
            "domain": "test",
            "definition": {"steps": []},
        })
        wf_id = create_resp.json()["id"]
        client.post(f"/workflows/{wf_id}/publish")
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
                "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, enabled, schedule_mode) "
                "VALUES (%s, %s, %s, TRUE, 'auto')",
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
