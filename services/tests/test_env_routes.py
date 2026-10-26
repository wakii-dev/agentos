"""Admin API ``/admin/mcp/endpoints`` (B 2026-10-25): gate, round-trip per environment,
cross-env marker, verify, refusals (422, nothing written), audit with the diff."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store

ADMIN = "admin.platform"
NON_ADMIN = "finance.approver"
SK = "jira-confluence"
BASE = "/admin/mcp/endpoints"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _audit(event: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0] if e.get("event_type") == event]


def _server(body: dict, key: str = SK) -> dict:
    return next(s for s in body["servers"] if s["server_key"] == key)


def test_every_route_requires_mcp_admin(client):
    h = _hdr(NON_ADMIN)
    assert client.get(BASE, headers=h).status_code == 403
    assert client.put(f"{BASE}/{SK}/ci", json={"reason": "because"}, headers=h).status_code == 403
    assert client.post(f"{BASE}/{SK}/ci/verify", json={"reason": "because"},
                       headers=h).status_code == 403
    assert client.get(BASE).status_code == 401


def test_round_trip_three_environments_with_cross_env_and_verify(client):
    h = _hdr(ADMIN)
    r = client.put(f"{BASE}/{SK}/uat", headers=h, json={
        "base_url": "https://jira-uat.example.com", "auth_method": "pat",
        "credential_headers": ["X-Jira-Token"], "test_account": "svc.agentos",
        "rate_limit": "60/phút", "reason": "B điền checklist"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ready"
    r = client.put(f"{BASE}/{SK}/ci", headers=h,
                   json={"cross_env_of": "uat", "notes": "Jira chưa có CI", "reason": "B quyết"})
    assert r.status_code == 200, r.text
    r = client.post(f"{BASE}/{SK}/uat/verify", headers=h, json={"reason": "conformance xanh"})
    assert r.status_code == 200 and r.json()["status"] == "verified"

    body = client.get(BASE, headers=h).json()
    assert body["active_environment"] == "ci" and body["environments"] == ["ci", "uat", "prod"]
    srv = _server(body)
    assert srv["environments"]["prod"] is None
    assert srv["environments"]["ci"]["cross_env_of"] == "uat"
    assert srv["active"]["base_url"] == "https://jira-uat.example.com"
    assert srv["active"]["cross_env"] is True and srv["active"]["source_environment"] == "uat"

    [upsert] = [e for e in _audit("admin.mcp.endpoint_upsert")
                if e["payload"]["environment"] == "ci"]
    assert upsert["payload"]["changes"]["cross_env_of"] == [None, "uat"]
    assert upsert["payload"]["reason"] == "B quyết" and upsert["actor"] == ADMIN
    assert _audit("admin.mcp.endpoint_verify")


@pytest.mark.parametrize("body,field", [
    ({"base_url": "https://169.254.169.254"}, "base_url"),
    ({"base_url": "http://jira.example.com"}, "base_url"),
    ({"test_account": "svc:" + "hunter2"}, "test_account"),
    ({"notes": "pass" + "word: abc"}, "notes"),
    ({"credential_headers": ["Authorization"]}, "credential_headers"),
    ({"cross_env_of": "ci"}, "cross_env_of"),
])
def test_refusals_are_422_and_write_nothing(client, body, field):
    h = _hdr(ADMIN)
    r = client.put(f"{BASE}/{SK}/ci", headers=h, json={**body, "reason": "thử từ chối"})
    assert r.status_code == 422, r.text
    assert (r.json().get("location") or {}).get("field") == field, r.text
    for value in body.values():
        if isinstance(value, str) and ("hunter2" in value or "abc" in value):
            assert value not in r.text
    srv = _server(client.get(BASE, headers=h).json())
    assert srv["environments"]["ci"] is None


def test_unknown_server_and_environment(client):
    h = _hdr(ADMIN)
    assert client.put(f"{BASE}/nope-system/ci", headers=h,
                      json={"notes": "x", "reason": "because"}).status_code == 422
    assert client.put(f"{BASE}/{SK}/staging", headers=h,
                      json={"notes": "x", "reason": "because"}).status_code == 422


def test_missing_platform_environment_is_shown_not_defaulted(client, monkeypatch):
    monkeypatch.delenv("AGENTOS_PLATFORM_ENVIRONMENT")
    body = client.get(BASE, headers=_hdr(ADMIN)).json()
    assert body["active_environment"] is None
    assert "AGENTOS_PLATFORM_ENVIRONMENT" in body["active_environment_error"]
