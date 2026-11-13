"""X1 — the owner of an HO-shared worker manages credentials + bindings of EVERY tenant
instance of that worker (factory R-14 / OQ-E3-1), and nobody else crosses a tenant.

Real PostgreSQL clone, the real routes and writers, the in-memory vault double. A shared
family = workers carrying ``config_json.pack_ref`` (``pack_v2.instance_view``) with ids
``<worker>.<tenant>``; ordinary rows carry no ``pack_ref``.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod
from services.api import routes_sessions
from services.tests import _mcp_credentials_support as sup

OWNER = "finance.lead"          # home fptshop — owns both instances of the family
OTHER = "finance.approver"      # fptshop, not an owner
FOREIGN = "builder.longchau"    # long_chau, not an owner
ADMIN = "admin.platform"        # platform.admin (long_chau)
HOME, AWAY = sup.TENANT, sup.OTHER_TENANT
PACK = {"pack_id": "pk_x1", "worker_id": "wk_x1"}
WK_HOME, WK_AWAY = "wk_x1.fptshop", "wk_x1.long_chau"
WF_HOME, WF_AWAY = "wf_x1.fptshop", "wf_x1.long_chau"
WK_PLAIN, WF_PLAIN = "wk_x1_plain", "wf_x1_plain"   # ordinary long_chau row, same owner


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed(conn) -> None:
    sup.seed(conn)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) "
            "VALUES ('mcps_tr_lc', %s, %s, 'Tracker', 'http://tracker.svc.cluster.local:8000',"
            " 'skill_owner_secret', 'L0', 30, %s::jsonb)",
            (AWAY, sup.SERVER, json.dumps({sup.HEADER: "secret"})))
        rows = [(WK_HOME, HOME, WF_HOME, True), (WK_AWAY, AWAY, WF_AWAY, True),
                (WK_PLAIN, AWAY, WF_PLAIN, False)]
        for worker, tenant, workflow, shared in rows:
            cfg = {"pack_ref": {**PACK, "tenant_id": tenant}} if shared else {}
            cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub, "
                        " config_json) VALUES (%s, %s, %s, %s, %s::jsonb)",
                        (worker, tenant, f"An X1 {worker}", OWNER, json.dumps(cfg)))
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, "
                " definition_json) VALUES (%s, %s, 'Tra cứu X1', %s, %s, %s::jsonb)",
                (workflow, tenant, worker, OWNER, json.dumps(sup.DEFINITION)))
    conn.commit()


@pytest.fixture
def env(monkeypatch, pg_store, pg_conn):
    from services.tests.conftest import TestSessionVault

    _seed(pg_conn)
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", TestSessionVault())
    return TestClient(app_mod.app, raise_server_exceptions=False), pg_conn


def _register(client, user=OWNER, tenant=None, secret=sup.PAT):
    body = {"server_key": sup.SERVER, "secret": secret, "label": "Tracker",
            "expires_at": sup.future(30).isoformat(),
            "consent_text_version": "mcp-owner-consent-v1"}
    if tenant:
        body["tenant"] = tenant
    return client.post("/mcp/credentials", json=body, headers=_hdr(user))


def _bind(client, workflow, cred, user=OWNER, tenant=None, usage="s_search_a"):
    q = f"?tenant={tenant}" if tenant else ""
    return client.put(f"/mcp/credentials/workflows/{workflow}/usages/{usage}{q}",
                      json={"server_key": sup.SERVER, "credential_id": cred},
                      headers=_hdr(user))


def _audit(conn, event: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, actor, payload_json FROM audit_events "
                    "WHERE event_type = %s ORDER BY id", (event,))
        return [dict(r) for r in cur.fetchall()]


# ── the owner of the family acts in both tenants ────────────────────────────

def test_owner_registers_and_binds_both_tenant_instances(env):
    client, conn = env
    home = _register(client)
    away = _register(client, tenant=AWAY, secret=sup.PAT_2)
    assert home.status_code == 201 and away.status_code == 201, away.text
    assert home.json()["tenant_id"] == HOME and away.json()["tenant_id"] == AWAY
    # the listing names every tenant the owner may manage, and lists per tenant
    mine = client.get("/mcp/credentials", headers=_hdr(OWNER)).json()
    assert mine["tenant_id"] == HOME and mine["tenants"] == [HOME, AWAY]
    lc = client.get(f"/mcp/credentials?tenant={AWAY}", headers=_hdr(OWNER)).json()
    assert [c["id"] for c in lc["items"]] == [away.json()["id"]]
    assert [s["server_key"] for s in lc["servers"]] == [sup.SERVER]

    assert _bind(client, WF_HOME, home.json()["id"]).status_code == 200
    resp = _bind(client, WF_AWAY, away.json()["id"], tenant=AWAY)
    assert resp.status_code == 200, resp.text
    ready = client.get(f"/mcp/credentials/workflows/{WF_AWAY}?tenant={AWAY}",
                       headers=_hdr(OWNER)).json()
    assert ready["tenant_id"] == AWAY
    assert {u["usage_id"]: u["status"] for u in ready["usages"]}["s_search_a"] == "ready"
    assert [c["id"] for c in ready["candidates"]] == [away.json()["id"]]
    # a credential of the OTHER tenant never binds (run-time resolver joins on tenant)
    assert _bind(client, WF_AWAY, home.json()["id"], tenant=AWAY).status_code in (404, 422)

    # audit lands in the target tenant and names the acting (home) tenant
    bound = _audit(conn, "mcp.credential.bound")
    away_rows = [r for r in bound if r["tenant_id"] == AWAY]
    assert away_rows and away_rows[0]["payload_json"]["acting_tenant"] == HOME
    assert all("acting_tenant" not in r["payload_json"] for r in bound if r["tenant_id"] == HOME)
    reg = [r for r in _audit(conn, "mcp.credential.registered") if r["tenant_id"] == AWAY]
    assert reg[0]["payload_json"]["acting_tenant"] == HOME


def test_owner_bulk_binds_unbinds_rotates_and_revokes_in_the_other_tenant(env):
    client, conn = env
    cred = _register(client, tenant=AWAY).json()["id"]
    worker = client.get(f"/mcp/credentials/workers/{WK_HOME}", headers=_hdr(OWNER)).json()
    assert worker["tenant_id"] == HOME
    assert worker["instances"] == [{"worker_id": WK_HOME, "tenant_id": HOME},
                                   {"worker_id": WK_AWAY, "tenant_id": AWAY}]
    bulk = client.put(f"/mcp/credentials/workers/{WK_AWAY}/servers/{sup.SERVER}?tenant={AWAY}",
                      json={"credential_id": cred}, headers=_hdr(OWNER))
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["bound"] == 2 and bulk.json()["ready"] is True
    un = client.delete(f"/mcp/credentials/workflows/{WF_AWAY}/usages/s_search_b"
                       f"?server_key={sup.SERVER}&tenant={AWAY}", headers=_hdr(OWNER))
    assert un.status_code == 200 and un.json()["ready"] is False
    rot = client.put(f"/mcp/credentials/{cred}?tenant={AWAY}", headers=_hdr(OWNER),
                     json={"secret": sup.PAT_2, "expires_at": sup.future(60).isoformat()})
    assert rot.status_code == 200 and rot.json()["id"] == cred
    rev = client.delete(f"/mcp/credentials/{cred}?tenant={AWAY}", headers=_hdr(OWNER))
    assert rev.status_code == 200 and rev.json()["bindings_revoked"] == 1
    # without the tenant the credential is not found in the home tenant (no leak)
    assert client.delete(f"/mcp/credentials/{cred}", headers=_hdr(OWNER)).status_code == 404


# ── nobody else crosses the tenant ─────────────────────────────────────────

def _cross_tenant_calls(client, user, cred):
    return [
        _register(client, user=user, tenant=AWAY),
        client.get(f"/mcp/credentials?tenant={AWAY}", headers=_hdr(user)),
        client.get(f"/mcp/credentials/workflows/{WF_AWAY}?tenant={AWAY}", headers=_hdr(user)),
        _bind(client, WF_AWAY, cred, user=user, tenant=AWAY),
        client.delete(f"/mcp/credentials/workflows/{WF_AWAY}/usages/s_search_a"
                      f"?server_key={sup.SERVER}&tenant={AWAY}", headers=_hdr(user)),
        client.get(f"/mcp/credentials/workers/{WK_AWAY}?tenant={AWAY}", headers=_hdr(user)),
        client.put(f"/mcp/credentials/workers/{WK_AWAY}/servers/{sup.SERVER}?tenant={AWAY}",
                   json={"credential_id": cred}, headers=_hdr(user)),
        client.delete(f"/mcp/credentials/{cred}?tenant={AWAY}", headers=_hdr(user)),
    ]


def test_a_non_owner_in_tenant_a_cannot_touch_tenant_b(env):
    client, conn = env
    cred = _register(client, tenant=AWAY).json()["id"]
    for resp in _cross_tenant_calls(client, OTHER, cred):
        assert resp.status_code == 404, (resp.request.url, resp.status_code, resp.text)
    # the instance in B is still untouched (no binding, credential active)
    ready = client.get(f"/mcp/credentials/workflows/{WF_AWAY}?tenant={AWAY}",
                       headers=_hdr(OWNER)).json()
    assert all(u["status"] == "missing" for u in ready["usages"])
    assert not _audit(conn, "mcp.credential.bound")


def test_a_person_of_tenant_b_who_is_not_the_owner_is_refused_too(env):
    client, _ = env
    cred = _register(client, tenant=AWAY).json()["id"]
    # tenant B is FOREIGN's own tenant: the ordinary owner rule (not the owner) answers
    for resp in _cross_tenant_calls(client, FOREIGN, cred)[2:7]:
        assert resp.status_code == 404, (resp.request.url, resp.status_code)


def test_the_owner_still_cannot_reach_an_ordinary_row_of_another_tenant(env):
    """Tenant isolation of ordinary (non-shared) rows is unchanged: owning the row is not
    enough, only an instance of a shared family the caller owns at home is."""
    client, _ = env
    assert client.get(f"/mcp/credentials/workflows/{WF_PLAIN}?tenant={AWAY}",
                      headers=_hdr(OWNER)).status_code == 404
    assert client.get(f"/mcp/credentials/workers/{WK_PLAIN}?tenant={AWAY}",
                      headers=_hdr(OWNER)).status_code == 404
    # and without a tenant parameter nothing crosses either (home-tenant predicate)
    assert client.get(f"/mcp/credentials/workflows/{WF_AWAY}",
                      headers=_hdr(OWNER)).status_code == 404
    assert client.get(f"/mcp/credentials/workers/{WK_AWAY}",
                      headers=_hdr(OWNER)).status_code == 404


def test_an_owner_of_another_family_cannot_use_this_one(env):
    client, conn = env
    with conn.cursor() as cur:  # OTHER owns a DIFFERENT shared family at home
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub, "
                    " config_json) VALUES ('wk_y.fptshop', %s, 'An Y', %s, %s::jsonb)",
                    (HOME, OTHER, json.dumps({"pack_ref": {"pack_id": "pk_y",
                                                           "worker_id": "wk_y",
                                                           "tenant_id": HOME}})))
        # …and is made owner of the long_chau instance of OUR family only
        cur.execute("UPDATE workers SET owner_sub = %s WHERE worker_id = %s", (OTHER, WK_AWAY))
    conn.commit()
    assert client.get(f"/mcp/credentials/workers/{WK_AWAY}?tenant={AWAY}",
                      headers=_hdr(OTHER)).status_code == 404
    assert _register(client, user=OTHER, tenant=AWAY).status_code == 404


def test_a_malformed_tenant_is_a_validation_problem(env):
    client, _ = env
    resp = client.get("/mcp/credentials?tenant=NOT%20A%20TENANT", headers=_hdr(OWNER))
    assert resp.status_code in (404, 422)


# ── admin oversight ─────────────────────────────────────────────────────────

def test_admin_can_read_and_bind_the_owner_credential_in_any_tenant(env):
    client, conn = env
    cred = _register(client, tenant=AWAY).json()["id"]
    ready = client.get(f"/mcp/credentials/workflows/{WF_AWAY}?tenant={AWAY}",
                       headers=_hdr(ADMIN))
    assert ready.status_code == 200 and ready.json()["owner_sub"] == OWNER
    assert _bind(client, WF_AWAY, cred, user=ADMIN, tenant=AWAY).status_code == 200
    home_ready = client.get(f"/mcp/credentials/workflows/{WF_HOME}?tenant={HOME}",
                            headers=_hdr(ADMIN))
    assert home_ready.status_code == 200
    worker = client.get(f"/mcp/credentials/workers/{WK_HOME}?tenant={HOME}",
                        headers=_hdr(ADMIN)).json()
    assert [i["tenant_id"] for i in worker["instances"]] == [HOME, AWAY]
    assert _audit(conn, "mcp.credential.bound")[0]["actor"] == ADMIN
