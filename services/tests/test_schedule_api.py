"""Tests for Schedule CRUD endpoints (D6–D8)."""
from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(pg_store):
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        # Seed a workflow — stamp the caller's tenant (admin.platform → long_chau)
        # so the now-tenant-scoped schedule endpoints can resolve ownership.
        from services.api.app import _store
        with _store._conn() as conn:
            _store._exec(conn,
                "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) VALUES (%s, %s, %s, %s, %s, %s)",
                ("test.sched.v1", "Test Schedule", "1.0.0", "published", "seed", "long_chau"))
            _store._exec(conn,
                "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) VALUES (%s, %s, %s, %s, %s, %s)",
                ("test.sched2.v1", "Test 2", "1.0.0", "published", "seed", "long_chau"))
        yield c


def test_schedule_crud(client):
    # Create
    r = client.post("/workflows/test.sched.v1/schedule", json={
        "cron_expression": "0 8 * * 1-5",
        "timezone": "Asia/Ho_Chi_Minh",
        "default_inputs": {"key": "val"},
    })
    assert r.status_code == 200
    data = r.json()
    assert data["cron_expression"] == "0 8 * * 1-5"
    assert data["enabled"] is True

    # Get
    r = client.get("/workflows/test.sched.v1/schedule")
    assert r.status_code == 200
    assert r.json()["schedule"] is not None

    # Update
    r = client.put("/workflows/test.sched.v1/schedule", json={"enabled": False})
    assert r.status_code == 200

    # Delete
    r = client.delete("/workflows/test.sched.v1/schedule")
    assert r.status_code == 200
    assert r.json()["deleted"] is True

    # Get after delete
    r = client.get("/workflows/test.sched.v1/schedule")
    assert r.json()["schedule"] is None


def test_schedule_409_duplicate(client):
    r = client.post("/workflows/test.sched2.v1/schedule", json={"cron_expression": "0 9 * * *"})
    assert r.status_code == 200

    r = client.post("/workflows/test.sched2.v1/schedule", json={"cron_expression": "0 10 * * *"})
    assert r.status_code == 409


def test_schedule_404_no_workflow(client):
    r = client.post("/workflows/nonexistent/schedule", json={"cron_expression": "0 9 * * *"})
    assert r.status_code == 404


def test_schedule_422_invalid_cron(client):
    r = client.post("/workflows/test.sched.v1/schedule", json={"cron_expression": "not a cron"})
    assert r.status_code == 422
