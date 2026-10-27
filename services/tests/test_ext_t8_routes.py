"""External MCP gateway T-8 — the vendor "Kết nối" routes + vendor-profile admin routes
(spec mcp-external-gateway R-5/R-13): deny-by-default, the bearer-less callback that can
only park a code, the owner-bound completion, no token / code / vault key in any response,
redirect Location or log, JSON-Schema-validated + audited profile admin, and the endpoint
registry body accepting ``zone`` + ``allowed_hosts``.

Real PostgreSQL clone, real routes (TestClient), vault double; the hidden-tool caller is
the stand-in of ``test_ext_t8_vendor_oauth_flow``; since T-10 the gateway steps reach it
through the worker op (``test_ext_t10_oauth_worker.install``: the real ``run_op`` behind a
fake Temporal client), as in production.
"""
from __future__ import annotations

import json
import logging
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod
from services.api import routes_sessions
from services.runtime.tools import vendor_oauth as vo
from services.tests import test_ext_t8_vendor_oauth_flow as flow

OWNER = "finance.lead"          # fptshop, mcp.credential.manage
OTHER = "finance.approver"      # fptshop, not the owner
ADMIN = "admin.platform"        # mcp.admin
BASE = "/integrations/vendor-oauth"


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def env(monkeypatch, pg_store, pg_conn):
    from services.tests.conftest import TestSessionVault

    flow._seed(pg_conn)
    vault = TestSessionVault()
    caller = flow.Caller()
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa",
                                             "accounts": [flow._account()]}
    caller.answers["oauth_revoke"] = {"revoked": True, "vendor_supported": True}
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    monkeypatch.setenv("AGENTOS_PORTAL_PUBLIC_URL", flow.PORTAL)
    vo.set_caller_factory(lambda: caller)
    # AD-ORCH-1 (T-10): the gateway steps run in the worker — the in-process worker op
    from services.tests.test_ext_t10_oauth_worker import install
    install(monkeypatch, pg_store, vault, caller)
    yield TestClient(app_mod.app, raise_server_exceptions=False), pg_conn, vault, caller
    vo.set_caller_factory(None)


def _start(client, user=OWNER):
    r = client.post(f"{BASE}/zalo-oa/start", headers=_hdr(user),
                    json={"consent_text_version": vo.CONSENT_TEXT_VERSION, "label": "OA"})
    assert r.status_code == 200, r.text
    return parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]


def _no_secret(text: str) -> None:
    for value in flow.SECRETS:
        assert value not in text
    assert "api_cred:" not in text and "vault_ref" not in text and "verifier" not in text


# ── gates ────────────────────────────────────────────────────────────────────


def test_owner_routes_deny_without_a_bearer(env):
    client, *_ = env
    assert client.get(BASE).status_code == 401
    assert client.post(f"{BASE}/zalo-oa/start", json={}).status_code == 401
    assert client.post(f"{BASE}/zalo-oa/complete", json={"state": "x"}).status_code == 401
    assert client.post(f"{BASE}/meta-whatsapp/static-token", json={}).status_code == 401
    assert client.delete(f"{BASE}/connections/mcpc_x").status_code == 401


def test_profile_admin_needs_mcp_admin(env):
    client, *_ = env
    assert client.get("/admin/vendor-profiles").status_code == 401
    assert client.get("/admin/vendor-profiles", headers=_hdr(OTHER)).status_code == 403
    assert client.put("/admin/vendor-profiles/zalo-oa", headers=_hdr(OTHER),
                      json={"profile": {}, "reason": "because"}).status_code == 403


# ── the full flow over HTTP ──────────────────────────────────────────────────


def test_connect_end_to_end_over_the_routes(env, caplog):
    client, db, vault, caller = env
    caplog.set_level(logging.DEBUG)
    listing = client.get(BASE, headers=_hdr(OWNER)).json()
    assert {v["server_key"]: v["mode"] for v in listing["vendors"]} == {
        "zalo-oa": "oauth", "meta-pages": "oauth", "meta-whatsapp": "static_token"}
    state = _start(client)
    assert caller.calls[0][1]["redirect_uri"] == \
        f"{flow.PORTAL}/api/integrations/vendor-oauth/zalo-oa/callback"
    # the vendor's redirect: NO bearer; it parks the code and returns to the Portal
    r = client.get(f"{BASE}/zalo-oa/callback", params={"code": flow.CODE, "state": state,
                                                       "oa_id": "4400123"},
                   follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/my-connections?")
    assert parse_qs(urlsplit(location).query) == {
        "vendor_connect": ["zalo-oa"], "outcome": ["pending"], "state": [state]}
    assert flow.CODE not in location
    # someone else cannot finish it
    assert client.post(f"{BASE}/zalo-oa/complete", headers=_hdr(OTHER),
                       json={"state": state}).status_code == 422
    r = client.post(f"{BASE}/zalo-oa/complete", headers=_hdr(OWNER), json={"state": state})
    assert r.status_code == 200, r.text
    [conn] = r.json()["connected"]
    assert (conn["account_ref"], conn["owner_sub"], conn["status"]) == \
        ("4400123", OWNER, "active")
    assert caller.calls[-1][1]["callback"] == {"oa_id": "4400123"}
    mine = client.get(BASE, headers=_hdr(OWNER)).json()
    assert [i["id"] for i in mine["items"]] == [conn["id"]]
    # the PAT list shows the row as a vendor connection; the PAT rotate route refuses it
    pats = client.get("/mcp/credentials", headers=_hdr(OWNER)).json()
    assert [(i["id"], i["credential_kind"]) for i in pats["items"]] == \
        [(conn["id"], "vendor_oauth")]
    assert client.put(f"/mcp/credentials/{conn['id']}", headers=_hdr(OWNER), json={
        "secret": flow.SYSTEM_TOKEN, "expires_at": "2030-01-01T00:00:00+00:00"}
    ).status_code == 422
    # disconnect: another owner sees 404; the owner revokes at the vendor + locally
    assert client.delete(f"{BASE}/connections/{conn['id']}",
                         headers=_hdr(OTHER)).status_code == 404
    r = client.delete(f"{BASE}/connections/{conn['id']}", headers=_hdr(OWNER))
    assert r.status_code == 200 and r.json()["vendor_revoke"] == "revoked"
    bodies = json.dumps([listing, mine, pats, r.json()]) + location
    _no_secret(bodies)
    # every platform log line (the test client's own request log is not the platform's)
    _no_secret("\n".join(r.getMessage() for r in caplog.records
                         if not r.name.startswith("httpx")))


def test_a_denied_or_forged_callback_never_parks_a_code(env):
    client, db, vault, caller = env
    r = client.get(f"{BASE}/zalo-oa/callback", params={"code": flow.CODE, "state": "Z" * 43},
                   follow_redirects=False)
    assert r.status_code == 303 and "outcome=invalid_state" in r.headers["location"]
    state = _start(client)
    r = client.get(f"{BASE}/zalo-oa/callback", params={"error": "access_denied",
                                                       "state": state},
                   follow_redirects=False)
    assert "outcome=denied" in r.headers["location"] and "state=" not in r.headers["location"]
    assert client.post(f"{BASE}/zalo-oa/complete", headers=_hdr(OWNER),
                       json={"state": state}).status_code == 422
    assert [c[0] for c in caller.calls] == ["oauth_authorize_url"]


def test_start_refusals_are_canonical_problems(env, monkeypatch):
    client, *_ = env
    r = client.post(f"{BASE}/zalo-oa/start", headers=_hdr(OWNER),
                    json={"consent_text_version": "old"})
    assert r.status_code == 422
    assert client.post(f"{BASE}/no-such/start", headers=_hdr(OWNER), json={
        "consent_text_version": vo.CONSENT_TEXT_VERSION}).status_code == 404
    monkeypatch.delenv("AGENTOS_PORTAL_PUBLIC_URL")
    r = client.post(f"{BASE}/zalo-oa/start", headers=_hdr(OWNER),
                    json={"consent_text_version": vo.CONSENT_TEXT_VERSION})
    assert r.status_code == 409 and r.json()["code"] == "CONFIGURATION_REQUIRED", r.text


def test_static_token_never_echoed_even_when_refused(env):
    client, *_ = env
    r = client.post(f"{BASE}/meta-whatsapp/static-token", headers=_hdr(OWNER), json={
        "account_ref": "not an id!", "secret": flow.SYSTEM_TOKEN,
        "expires_at": "2030-01-01T00:00:00+00:00",
        "consent_text_version": vo.CONSENT_TEXT_VERSION})
    assert r.status_code == 422 and flow.SYSTEM_TOKEN not in r.text
    r = client.post(f"{BASE}/meta-whatsapp/static-token", headers=_hdr(OWNER), json={
        "account_ref": "1098765", "secret": flow.SYSTEM_TOKEN, "label": "WABA",
        "expires_at": "2030-01-01T00:00:00+00:00",
        "consent_text_version": vo.CONSENT_TEXT_VERSION})
    assert r.status_code == 201, r.text
    assert r.json()["account_kind"] == "waba_phone"
    _no_secret(r.text)


# ── vendor profile admin ─────────────────────────────────────────────────────


def _audit(conn, event: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT payload_json FROM audit_events WHERE event_type = %s", (event,))
        return [r["payload_json"] for r in cur.fetchall()]


def test_profile_admin_round_trip_validated_and_audited(env):
    client, db, *_ = env
    h = _hdr(ADMIN)
    items = {p["server_key"]: p for p in client.get("/admin/vendor-profiles",
                                                    headers=h).json()["items"]}
    assert {"meta-pages", "zalo-oa", "tiktok-shop"} <= set(items)
    doc = dict(items["zalo-oa"]["profile"], display_name="Zalo OA (đổi tên)")
    r = client.put("/admin/vendor-profiles/zalo-oa", headers=h,
                   json={"profile": doc, "reason": "đổi tên hiển thị"})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] and r.json()["version"] == items["zalo-oa"]["version"] + 1
    assert _audit(db, "admin.vendor_profile_upsert")[-1]["reason"] == "đổi tên hiển thị"
    # JSON Schema + rules: a secret-shaped value / bad field ⇒ 422 naming the field
    bad = dict(doc, timeout_s="fast")
    r = client.put("/admin/vendor-profiles/zalo-oa", headers=h,
                   json={"profile": bad, "reason": "thử sai kiểu"})
    assert r.status_code == 422 and "timeout_s" in r.text
    assert client.put("/admin/vendor-profiles/other-key", headers=h, json={
        "profile": doc, "reason": "sai khoá"}).status_code == 422
    r = client.post("/admin/vendor-profiles/zalo-oa/retire", headers=h,
                    json={"reason": "tạm ngưng hãng"})
    assert r.status_code == 200 and r.json()["status"] == "retired"
    # a retired vendor no longer offers "Kết nối"
    keys = {v["server_key"] for v in client.get(BASE, headers=_hdr(OWNER)).json()["vendors"]}
    assert "zalo-oa" not in keys
    assert client.post("/admin/vendor-profiles/zalo-oa/restore", headers=h,
                       json={"reason": "bật lại hãng"}).json()["status"] == "active"
    versions = client.get("/admin/vendor-profiles/zalo-oa/versions", headers=h).json()
    assert [v["action"] for v in versions["versions"]][-3:] == ["update", "retire", "restore"]
    assert client.get("/admin/vendor-profiles/nope/versions", headers=h).status_code == 404


def test_endpoint_registry_route_takes_zone_and_hosts(env):
    client, *_ = env
    h = _hdr(ADMIN)
    r = client.put("/admin/mcp/endpoints/zalo-oa/uat", headers=h, json={
        "base_url": "https://openapi.zalo.me", "zone": "external",
        "allowed_hosts": ["openapi.zalo.me", "oauth.zaloapp.com"], "reason": "checklist BCN"})
    assert r.status_code == 200, r.text
    assert r.json()["zone"] == "external"
    assert r.json()["allowed_hosts"] == ["oauth.zaloapp.com", "openapi.zalo.me"] or \
        set(r.json()["allowed_hosts"]) == {"openapi.zalo.me", "oauth.zaloapp.com"}
    assert "external" in client.get("/admin/mcp/endpoints", headers=h).json()["zones"]
