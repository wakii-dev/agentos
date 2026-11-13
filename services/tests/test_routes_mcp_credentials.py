"""Owner credential routes (mcp-enabler T-7, R-6/R-7/R-11): deny-by-default, tenant +
owner isolation, the PAT never in a response / log / audit row, readiness per usage,
bind / bulk bind / unbind / revoke, admin metadata + revoke.

Real PostgreSQL clone (``pg_store``), the real writers, the in-memory vault double.
"""
from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod
from services.api import routes_sessions
from services.tests import _mcp_credentials_support as sup

OWNER = "finance.lead"          # fptshop
OTHER = "finance.approver"      # fptshop, not the owner
FOREIGN = "builder.longchau"    # long_chau
ADMIN = "admin.platform"        # platform.admin (long_chau)
PAT = sup.PAT
PAT_2 = sup.PAT_2


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed(conn) -> None:
    sup.seed(conn)
    with conn.cursor() as cur:
        cur.execute("UPDATE workers SET owner_sub = %s WHERE worker_id = %s",
                    (OWNER, sup.WORKER))
        cur.execute("UPDATE workflows SET owner_sub = %s WHERE id = %s",
                    (OWNER, sup.WORKFLOW))
    conn.commit()


@pytest.fixture
def env(monkeypatch, pg_store, pg_conn):
    from services.tests.conftest import TestSessionVault

    _seed(pg_conn)
    vault = TestSessionVault()
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    return TestClient(app_mod.app, raise_server_exceptions=False), pg_conn, vault


def _register(client, user=OWNER, **extra):
    body = {"server_key": sup.SERVER, "secret": PAT, "label": "Tracker cá nhân",
            "expires_at": sup.future(30).isoformat(),
            "consent_text_version": "mcp-owner-consent-v1", **extra}
    return client.post("/mcp/credentials", json=body, headers=_hdr(user))


def _audit_text(conn) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT payload_json::text AS p FROM audit_events")
        return " ".join(r["p"] for r in cur.fetchall())


def _vault_value(vault, cred_id: str) -> bytes | None:
    """Read back as the worker the key gets bound to (the only service read allowed)."""
    key = f"api_cred:{sup.TENANT}:mcp_cred.{cred_id}:token"
    vault.bind_worker(key, sup.WORKER)
    return vault.get(key, tenant_id=sup.TENANT, caller_kind="service",
                     caller_worker_id=sup.WORKER)


def _no_secret(text: str) -> None:
    assert PAT not in text and PAT_2 not in text
    assert "api_cred:" not in text and "vault_ref" not in text


# ── deny-by-default + permission registry ───────────────────────────────────

_OWNER_ROUTES = [
    ("get", "/mcp/credentials"), ("post", "/mcp/credentials"),
    ("put", "/mcp/credentials/mcpc_x"), ("delete", "/mcp/credentials/mcpc_x"),
    ("get", f"/mcp/credentials/workflows/{sup.WORKFLOW}"),
    ("put", f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/s_search_a"),
    ("delete", f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/s_search_a?server_key=x"),
    ("get", f"/mcp/credentials/workers/{sup.WORKER}"),
    ("put", f"/mcp/credentials/workers/{sup.WORKER}/servers/{sup.SERVER}"),
    ("get", "/admin/mcp/credentials?tenant_id=fptshop"),
    ("post", "/admin/mcp/credentials/mcpc_x/revoke"),
]


@pytest.mark.parametrize("method,path", _OWNER_ROUTES)
def test_every_route_denies_an_anonymous_caller(env, method, path):
    client, _, _ = env
    assert getattr(client, method)(path).status_code == 401


def test_admin_routes_need_the_admin_permission(env):
    client, _, _ = env
    h = _hdr(OWNER)
    assert client.get("/admin/mcp/credentials?tenant_id=fptshop", headers=h).status_code == 403
    assert client.post("/admin/mcp/credentials/mcpc_x/revoke", headers=h,
                       json={"tenant_id": "fptshop", "reason": "because"}).status_code == 403


def test_permissions_are_registered_with_the_right_posture():
    from services.api.permissions import PERMISSIONS, is_admin_floor, is_open_to_all

    assert is_open_to_all("mcp.credential.manage")
    assert is_admin_floor("mcp.credential.admin")
    assert PERMISSIONS["mcp.credential.admin"].default_roles == ("platform.admin",)


# ── register: PAT goes to the vault, never back out ─────────────────────────

def test_register_returns_metadata_only_and_stores_the_value_in_the_vault(env, caplog):
    client, conn, vault = env
    caplog.set_level(logging.DEBUG)
    resp = _register(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    _no_secret(resp.text)
    assert "secret" not in body
    assert body["status"] == "active" and body["owner_sub"] == OWNER
    assert body["consent_text_version"] == "mcp-owner-consent-v1"
    assert _vault_value(vault, body["id"]) == PAT.encode()
    listing = client.get("/mcp/credentials", headers=_hdr(OWNER))
    assert [c["id"] for c in listing.json()["items"]] == [body["id"]]
    _no_secret(listing.text)
    _no_secret(_audit_text(conn))
    _no_secret(caplog.text)


@pytest.mark.parametrize("override", [
    {"consent_text_version": "stale-v0"},
    {"consent_text_version": None},
    {"expires_at": "not-a-date"},
    {"expires_at": "2020-01-01T00:00:00+00:00"},
    {"server_key": ""},
    {"server_key": "unknown-server"},
])
def test_refused_register_never_echoes_the_pat(env, override, caplog):
    client, conn, _ = env
    caplog.set_level(logging.DEBUG)
    resp = _register(client, **override)
    assert resp.status_code == 422, resp.text
    _no_secret(resp.text)
    _no_secret(caplog.text)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM mcp_credentials")
        assert cur.fetchone()["n"] == 0


def test_register_needs_a_server_that_takes_owner_credentials(env):
    client, conn, _ = env
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_headers = '{}'::jsonb")
    conn.commit()
    resp = _register(client)
    assert resp.status_code == 409
    assert resp.json()["code"] == "CONFIGURATION_REQUIRED"
    _no_secret(resp.text)


def test_listing_offers_only_owner_secret_servers_and_the_consent_text(env):
    client, _, _ = env
    body = client.get("/mcp/credentials", headers=_hdr(OWNER)).json()
    assert [s["server_key"] for s in body["servers"]] == [sup.SERVER]
    assert body["consent"]["version"] == "mcp-owner-consent-v1" and body["max_days"] == 365


# ── isolation: owner, then tenant ───────────────────────────────────────────

def test_another_person_cannot_see_rotate_or_revoke_my_credential(env):
    client, _, _ = env
    cred = _register(client).json()["id"]
    for user in (OTHER, FOREIGN):
        assert client.get("/mcp/credentials", headers=_hdr(user)).json()["items"] == []
        rotate = client.put(f"/mcp/credentials/{cred}", headers=_hdr(user),
                            json={"secret": PAT_2, "expires_at": sup.future(9).isoformat()})
        assert rotate.status_code == 404
        _no_secret(rotate.text)
        assert client.delete(f"/mcp/credentials/{cred}", headers=_hdr(user)).status_code == 404
    mine = client.get("/mcp/credentials", headers=_hdr(OWNER)).json()["items"]
    assert mine[0]["status"] == "active"


def test_readiness_of_someone_elses_workflow_or_worker_is_404(env):
    client, _, _ = env
    for user in (OTHER, FOREIGN):
        h = _hdr(user)
        assert client.get(f"/mcp/credentials/workflows/{sup.WORKFLOW}",
                          headers=h).status_code == 404
        assert client.get(f"/mcp/credentials/workers/{sup.WORKER}", headers=h).status_code == 404
        assert client.put(f"/mcp/credentials/workers/{sup.WORKER}/servers/{sup.SERVER}",
                          headers=h, json={"credential_id": "mcpc_x"}).status_code == 404


def test_rotate_keeps_the_id_and_replaces_the_value(env):
    client, _, vault = env
    cred = _register(client).json()["id"]
    resp = client.put(f"/mcp/credentials/{cred}", headers=_hdr(OWNER),
                      json={"secret": PAT_2, "expires_at": sup.future(60).isoformat()})
    assert resp.status_code == 200, resp.text
    _no_secret(resp.text)
    assert _vault_value(vault, cred) == PAT_2.encode()


# ── readiness + bind / bulk bind / unbind / revoke ──────────────────────────

def _status(client, user=OWNER) -> dict[str, str]:
    body = client.get(f"/mcp/credentials/workflows/{sup.WORKFLOW}", headers=_hdr(user)).json()
    return {u["usage_id"]: u["status"] for u in body["usages"]}


def test_readiness_bind_one_usage_then_bulk_bind_the_server(env):
    client, _, _ = env
    cred = _register(client).json()["id"]
    first = client.get(f"/mcp/credentials/workflows/{sup.WORKFLOW}", headers=_hdr(OWNER)).json()
    assert first["ready"] is False
    assert {u["usage_id"]: u["status"] for u in first["usages"]} == {
        "s_search_a": "missing", "s_search_b": "missing"}
    assert "Tracker" in first["usages"][0]["message"]
    assert [c["id"] for c in first["candidates"]] == [cred]

    bound = client.put(f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/s_search_a",
                       headers=_hdr(OWNER), json={"server_key": sup.SERVER, "credential_id": cred})
    assert bound.status_code == 200, bound.text
    assert _status(client) == {"s_search_a": "ready", "s_search_b": "missing"}

    bulk = client.put(f"/mcp/credentials/workers/{sup.WORKER}/servers/{sup.SERVER}",
                      headers=_hdr(OWNER), json={"credential_id": cred})
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["bound"] == 2 and bulk.json()["ready"] is True
    worker = client.get(f"/mcp/credentials/workers/{sup.WORKER}", headers=_hdr(OWNER)).json()
    assert worker["ready"] is True and worker["servers"][0]["server_key"] == sup.SERVER
    _no_secret(bulk.text + json.dumps(worker))


def test_unbind_and_revoke_flip_readiness_with_the_right_reason(env):
    client, conn, _ = env
    cred = _register(client).json()["id"]
    client.put(f"/mcp/credentials/workers/{sup.WORKER}/servers/{sup.SERVER}",
               headers=_hdr(OWNER), json={"credential_id": cred})
    resp = client.delete(f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/s_search_b"
                         f"?server_key={sup.SERVER}", headers=_hdr(OWNER))
    assert resp.status_code == 200
    assert _status(client) == {"s_search_a": "ready", "s_search_b": "binding_revoked"}

    revoked = client.delete(f"/mcp/credentials/{cred}", headers=_hdr(OWNER))
    assert revoked.json() == {"status": "revoked", "credential_id": cred, "bindings_revoked": 1}
    assert set(_status(client).values()) <= {"credential_revoked", "binding_revoked"}
    again = client.put(f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/s_search_a",
                       headers=_hdr(OWNER), json={"server_key": sup.SERVER, "credential_id": cred})
    assert again.status_code == 409 and again.json()["code"] == "RESOURCE_CONFLICT"
    _no_secret(_audit_text(conn))


def test_bulk_bind_of_a_server_the_worker_never_calls_is_422(env):
    client, conn, _ = env
    cred = _register(client).json()["id"]
    resp = client.put(f"/mcp/credentials/workers/{sup.WORKER}/servers/other-server",
                      headers=_hdr(OWNER), json={"credential_id": cred})
    assert resp.status_code == 422


# ── admin: metadata + revoke with reason ────────────────────────────────────

def test_admin_lists_metadata_and_revokes_with_a_reason(env):
    client, conn, _ = env
    cred = _register(client).json()["id"]
    listing = client.get("/admin/mcp/credentials?tenant_id=fptshop", headers=_hdr(ADMIN))
    assert listing.status_code == 200
    assert [c["id"] for c in listing.json()["items"]] == [cred]
    _no_secret(listing.text)
    resp = client.post(f"/admin/mcp/credentials/{cred}/revoke", headers=_hdr(ADMIN),
                       json={"tenant_id": "fptshop", "reason": "nhân sự nghỉ việc"})
    assert resp.status_code == 200, resp.text
    assert client.get("/mcp/credentials", headers=_hdr(OWNER)).json()["items"][0][
        "status"] == "revoked"
    assert "admin.mcp.credential_revoke" in _events(conn)
    missing = client.post("/admin/mcp/credentials/mcpc_nope/revoke", headers=_hdr(ADMIN),
                          json={"tenant_id": "fptshop", "reason": "nhân sự nghỉ việc"})
    assert missing.status_code == 404


def _events(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT event_type FROM audit_events")
        return {r["event_type"] for r in cur.fetchall()}


# ── routes_mcp_servers Literal ──────────────────────────────────────────────

def test_admin_server_door_accepts_the_owner_secret_strategy(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    resp = client.post("/admin/mcp/servers", headers=_hdr(ADMIN), json={
        "tenant_id": "fptshop", "server_key": "tracker-two", "display_name": "Tracker 2",
        "base_url": "https://tracker-two.example.test/mcp",
        "token_strategy": "skill_owner_secret", "credential_headers": ["X-Tracker-Token"],
        "reason": "pilot owner PAT"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["token_strategy"] == "skill_owner_secret"
