"""Tests for services/api/routes_notification.py — B3.2."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row


@pytest.fixture(autouse=True)
def _tmp_db(monkeypatch, pg_store):
    """Point routes_notification at a real per-test PostgreSQL DB (``pg_store``).

    The notification tables (``notification_templates`` /
    ``notification_escalation_groups`` / ``notification_role_overrides``) are part
    of the PG migration (``POSTGRES_SCHEMA`` in ``services/runtime/migrations``), so
    the cloned ``pg_store`` DB already has them — we only repoint ``_conn`` at its
    DSN. ``_db_query`` / ``_db_execute`` then run UNCHANGED against real Postgres
    (their ``%s`` placeholders + ``ON CONFLICT ... excluded`` are PG-native), so no
    SQL-translation shim is needed.
    """
    def _mock_conn():
        return psycopg.connect(pg_store.dsn, row_factory=dict_row)

    monkeypatch.setattr("services.api.routes_notification._conn", _mock_conn)

    # Patch settings fields used by routes_notification
    from services.api.routes_notification import settings as _s
    monkeypatch.setattr(_s, "fptchat_enabled", False)
    monkeypatch.setattr(_s, "fptchat_base_url", "https://test.fptchat.vn")
    monkeypatch.setattr(_s, "fptchat_rate_limit_rpm", 30)
    monkeypatch.setattr(_s, "fptchat_timeout_s", 10.0)
    monkeypatch.setattr(_s, "fptchat_max_retries", 3)
    monkeypatch.setattr(_s, "fptchat_escalation_group", "")


@pytest.fixture()
def client():
    from services.api.routes_notification import router
    from services.api.auth import current_principal, Principal
    from fastapi import FastAPI

    test_app = FastAPI()
    test_app.include_router(router)
    # Override auth dependency for tests
    test_app.dependency_overrides[current_principal] = lambda: Principal(
        username="test", email="test@test.com", name="Test", roles=["platform.admin"], groups=[]
    )
    return TestClient(test_app)


def test_health_returns_circuit_state(client):
    resp = client.get("/notifications/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["circuit_state"] in ("open", "closed")
    assert "circuit_failures" in data
    assert data["enabled"] is False


def test_config_returns_settings(client):
    resp = client.get("/notifications/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["enabled"] is False
    assert data["base_url"] == "https://test.fptchat.vn"
    assert data["rate_limit_rpm"] == 30


def test_templates_list_returns_yaml_defaults(client):
    resp = client.get("/notifications/templates")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] > 0
    assert all(t["source"] == "yaml" for t in data["templates"])


def test_templates_get_yaml_default(client):
    # Get list first to find a name
    resp = client.get("/notifications/templates")
    templates = resp.json()["templates"]
    assert len(templates) > 0
    name = templates[0]["name"]

    resp = client.get(f"/notifications/templates/{name}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == name
    assert data["source"] == "yaml"


def test_templates_get_404_for_unknown(client):
    resp = client.get("/notifications/templates/nonexistent_xyz_999")
    assert resp.status_code == 404


def test_templates_put_creates_db_override(client):
    resp = client.put(
        "/notifications/templates/test_tpl",
        json={"content": "Hello {name}", "updated_by": "tester"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "updated"


def test_templates_put_then_get_returns_db_source(client):
    client.put(
        "/notifications/templates/test_tpl2",
        json={"content": "DB override content", "updated_by": "tester"},
    )
    resp = client.get("/notifications/templates/test_tpl2")
    assert resp.status_code == 200
    data = resp.json()
    assert data["source"] == "db"
    assert data["content"] == "DB override content"


def test_templates_reset_deletes_override(client):
    client.put(
        "/notifications/templates/reset_me",
        json={"content": "temp", "updated_by": "tester"},
    )
    resp = client.post("/notifications/templates/reset_me/reset")
    assert resp.status_code == 200
    assert resp.json()["status"] == "reset_to_default"
    # Now get should 404 (not in yaml either)
    resp = client.get("/notifications/templates/reset_me")
    assert resp.status_code == 404


def test_test_send_with_disabled_returns_not_sent(client, monkeypatch):
    monkeypatch.setenv("AGENTOPS_FPTCHAT_ENABLED", "false")
    resp = client.post(
        "/notifications/test-send",
        json={"recipient": "user@test.com", "event_type": "custom", "data": {"msg": "hi"}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["sent"] is False


def test_role_overrides_put_then_get_roundtrip(client):
    resp = client.put(
        "/notifications/role-overrides",
        json={"overrides": [{"chain_id": "C01", "role": "reviewer", "emails": ["a@b.com", "c@d.com"], "updated_by": "tester"}]},
    )
    assert resp.status_code == 200
    assert resp.json()["count"] == 1

    resp = client.get("/notifications/role-overrides")
    assert resp.status_code == 200
    overrides = resp.json()["overrides"]
    assert len(overrides) == 1
    assert overrides[0]["chain_id"] == "C01"
    assert overrides[0]["role"] == "reviewer"
    assert overrides[0]["emails"] == ["a@b.com", "c@d.com"]


def test_escalation_groups_put_then_get_roundtrip(client):
    resp = client.put(
        "/notifications/escalation-groups",
        json={"groups": [{"chain_id": "C01", "group_id": "grp_123", "updated_by": "tester"}]},
    )
    assert resp.status_code == 200
    assert resp.json()["count"] == 1

    resp = client.get("/notifications/escalation-groups")
    assert resp.status_code == 200
    groups = resp.json()["groups"]
    assert len(groups) == 1
    assert groups[0]["chain_id"] == "C01"
    assert groups[0]["group_id"] == "grp_123"
