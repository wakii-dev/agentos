"""Multi-tenant isolation for the agent Work Inbox /inbox/tasks endpoints
(fix/phase0-tenant-leaks-runviews-inbox).

P0 leak closed: the ``tasks`` table had no tenant column, so any user holding
``inbox.read`` saw EVERY tenant's tasks. Tasks are now tenant-scoped DATA — a
task created under tenant A must never appear on tenant B's list nor be readable
/ mutable by id, and legacy NULL-tenant rows are served to no one. tenant comes
ONLY from the JWT chain claim (fail-closed via ``tenant_of``).

Seed identities (services/api/auth.py):
  * finance.lead  → chain = fptshop   (tenant A — inbox.read + inbox.write)
  * admin.platform → chain = long_chau (tenant B — platform.admin)
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from services.api.repos import tasks as tasks_repo


@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against a real cloned-cluster PostgreSQL DB (PG lane)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOPS_DEV_AUTH", "1")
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
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def _create_task(client: TestClient, title: str) -> str:
    resp = client.post("/inbox/tasks", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


class TestInboxTenantIsolation:
    def test_create_stamps_tenant_and_list_scoped(self, app_mod):
        a = _client_for(app_mod, "finance.lead")      # chain=fptshop
        b = _client_for(app_mod, "admin.platform")    # chain=long_chau

        a_id = _create_task(a, "FPTShop task")
        b_id = _create_task(b, "LongChau task")

        # The stored row carries the creator's tenant (stamped from JWT, not body).
        store = app_mod._store
        with store._conn() as c:
            row = store._fetchone(c, "SELECT tenant_id FROM tasks WHERE id = ?", (a_id,))
        assert (row["tenant_id"] if hasattr(row, "keys") else row[0]) == "fptshop"

        # Each tenant sees ONLY its own task.
        a_ids = {t["id"] for t in a.get("/inbox/tasks").json()["items"]}
        assert a_id in a_ids
        assert b_id not in a_ids  # tenant A can't see tenant B's task

        b_ids = {t["id"] for t in b.get("/inbox/tasks").json()["items"]}
        assert b_id in b_ids
        assert a_id not in b_ids  # tenant B can't see tenant A's task

    def test_get_cross_tenant_404(self, app_mod):
        a = _client_for(app_mod, "finance.lead")
        b = _client_for(app_mod, "admin.platform")
        a_id = _create_task(a, "FPTShop private")

        assert a.get(f"/inbox/tasks/{a_id}").status_code == 200      # owner reads
        assert b.get(f"/inbox/tasks/{a_id}").status_code == 404      # no cross-tenant read / existence leak

    def test_mutations_cross_tenant_404(self, app_mod):
        a = _client_for(app_mod, "finance.lead")
        b = _client_for(app_mod, "admin.platform")
        a_id = _create_task(a, "Owned task")

        # Seed an agent so a *same-tenant* claim/complete would otherwise succeed.
        store = app_mod._store
        with store._conn() as c:
            store._exec(c, "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
                        "ON CONFLICT (agent_id) DO NOTHING", ("agent_b", "tax_calc"))

        # Every mutation 404s cross-tenant BEFORE any write lands.
        assert b.patch(f"/inbox/tasks/{a_id}", json={"priority": 9}).status_code == 404
        assert b.post(f"/inbox/tasks/{a_id}/claim", json={"agent_id": "agent_b"}).status_code == 404
        assert b.post(f"/inbox/tasks/{a_id}/complete",
                      json={"contribution": {"role": "contributor", "action": "x"}}).status_code == 404
        assert b.delete(f"/inbox/tasks/{a_id}").status_code == 404

        # And the task is untouched: still pending, still owned by A.
        owner_view = a.get(f"/inbox/tasks/{a_id}").json()
        assert owner_view["status"] == "pending"
        assert owner_view["priority"] == 0

    def test_legacy_null_tenant_hidden_from_all(self, app_mod):
        # A legacy NULL-tenant row (pre-migration junk) must be served to no one.
        store = app_mod._store
        now = store._now()
        legacy_id = str(uuid.uuid4())  # tasks.id is a real uuid column on PG
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO tasks (id, title, status, creator_role, priority, "
                " payload, created_at, updated_at, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (legacy_id, "legacy inbox", "pending", "finance.tax_lead",
                 0, store._json({}), now, now, None),
            )
        a = _client_for(app_mod, "finance.lead")
        b = _client_for(app_mod, "admin.platform")
        assert a.get(f"/inbox/tasks/{legacy_id}").status_code == 404
        assert b.get(f"/inbox/tasks/{legacy_id}").status_code == 404
        assert all(t["id"] != legacy_id for t in a.get("/inbox/tasks").json()["items"])
        assert all(t["id"] != legacy_id for t in b.get("/inbox/tasks").json()["items"])


class TestTasksRepoTenantParam:
    """Repo-level unit coverage for the new tenant_id parameter (strict filter)."""

    @pytest.fixture
    def store(self, pg_store):
        # PG lane: the cloned cluster DB already carries the full migrated schema.
        return pg_store

    def test_create_stamps_and_get_scoped(self, store):
        row = tasks_repo.create_task(store, title="t1", tenant_id="fptshop")
        # Same-tenant get returns it.
        assert tasks_repo.get_task(store, row["id"], tenant_id="fptshop") is not None
        # Cross-tenant get returns None (route → 404).
        assert tasks_repo.get_task(store, row["id"], tenant_id="long_chau") is None
        # Un-scoped get (legacy callers) still works.
        assert tasks_repo.get_task(store, row["id"]) is not None

    def test_list_strict_tenant_filter_hides_others_and_null(self, store):
        a = tasks_repo.create_task(store, title="a", tenant_id="fptshop")
        b = tasks_repo.create_task(store, title="b", tenant_id="long_chau")
        legacy = tasks_repo.create_task(store, title="legacy", tenant_id=None)

        a_ids = {t["id"] for t in tasks_repo.list_tasks(store, tenant_id="fptshop")["items"]}
        assert a["id"] in a_ids
        assert b["id"] not in a_ids        # other tenant hidden
        assert legacy["id"] not in a_ids   # NULL-tenant hidden under strict filter
