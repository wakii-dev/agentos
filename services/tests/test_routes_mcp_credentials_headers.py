"""Admin server door ``credential_headers`` (mcp-enabler R-6/R-11): validated by THE rule
the hub applies at call time, required for ``skill_owner_secret``, and a server created in
the Portal can take a PAT end to end."""
from __future__ import annotations

import pytest

from services.tests import _mcp_credentials_support as sup
from services.tests.test_routes_mcp_credentials import ADMIN, OWNER, _hdr, env  # noqa: F401

TENANT = sup.TENANT


@pytest.fixture(autouse=True)
def _gateway(monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")


def _create(client, key: str, **over):
    body = {"tenant_id": TENANT, "server_key": key, "display_name": f"Srv {key}",
            "base_url": f"https://{key}.example.test/mcp", "token_strategy": "skill_owner_secret",
            "credential_headers": ["X-Jira-Token"], "reason": "pilot owner PAT", **over}
    return client.post("/admin/mcp/servers", headers=_hdr(ADMIN), json=body)


def _field(resp) -> str:
    body = resp.json()
    return (body.get("location") or {}).get("field") or str(body)


@pytest.mark.parametrize("headers,code", [
    ([], "credential_headers_required"),
    (["Authorization"], "invalid_credential_headers"),
    (["cookie"], "invalid_credential_headers"),
    (["X-AgentOS-Acting-As"], "invalid_credential_headers"),
    (["X Bad"], "invalid_credential_headers"),
    (["-leading"], "invalid_credential_headers"),
    (["A1", "A2", "A3", "A4", "A5"], "invalid_credential_headers"),
])
def test_door_refuses_a_header_the_hub_would_refuse(env, headers, code):  # noqa: F811
    client, conn, _ = env
    resp = _create(client, "srv-bad", credential_headers=headers)
    assert resp.status_code == 422, resp.text
    assert code in _field(resp)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM mcp_servers WHERE server_key = 'srv-bad'")
        assert cur.fetchone()["n"] == 0


def test_ui_created_server_stores_headers_and_takes_a_pat(env):  # noqa: F811
    client, conn, _ = env
    resp = _create(client, "jira-ui")
    assert resp.status_code == 201, resp.text
    assert resp.json()["credential_headers"] == ["X-Jira-Token"]
    with conn.cursor() as cur:
        cur.execute("SELECT credential_headers FROM mcp_servers WHERE server_key = 'jira-ui'")
        assert cur.fetchone()["credential_headers"] == {"X-Jira-Token": "secret"}
    pat = client.post("/mcp/credentials", headers=_hdr(OWNER), json={
        "server_key": "jira-ui", "secret": sup.PAT, "expires_at": sup.future(30).isoformat(),
        "consent_text_version": "mcp-owner-consent-v1"})
    assert pat.status_code == 201, pat.text
    assert sup.PAT not in pat.text


def test_update_cannot_strip_headers_from_an_owner_secret_server(env):  # noqa: F811
    client, _, _ = env
    assert _create(client, "jira-edit").status_code == 201
    url = "/admin/mcp/servers/jira-edit"
    cleared = client.patch(url, headers=_hdr(ADMIN), json={
        "tenant_id": TENANT, "credential_headers": [], "reason": "clear headers"})
    assert cleared.status_code == 422 and "credential_headers_required" in _field(cleared)
    reserved = client.patch(url, headers=_hdr(ADMIN), json={
        "tenant_id": TENANT, "credential_headers": ["Host"], "reason": "bad header"})
    assert reserved.status_code == 422 and "invalid_credential_headers" in _field(reserved)
    renamed = client.patch(url, headers=_hdr(ADMIN), json={
        "tenant_id": TENANT, "credential_headers": ["X-Confluence-Token"], "reason": "rename"})
    assert renamed.status_code == 200 and renamed.json()["credential_headers"] == [
        "X-Confluence-Token"]
    switched = client.patch(url, headers=_hdr(ADMIN), json={
        "tenant_id": TENANT, "token_strategy": "user", "credential_headers": [],
        "reason": "back to SSO"})
    assert switched.status_code == 200, switched.text


def test_switching_a_headerless_server_to_owner_secret_is_refused(env):  # noqa: F811
    client, _, _ = env
    assert _create(client, "plain", token_strategy="user", credential_headers=[]).status_code == 201
    resp = client.patch("/admin/mcp/servers/plain", headers=_hdr(ADMIN), json={
        "tenant_id": TENANT, "token_strategy": "skill_owner_secret", "reason": "switch"})
    assert resp.status_code == 422 and "credential_headers_required" in _field(resp)


def test_listing_publishes_the_same_rule_for_the_form(env):  # noqa: F811
    from services.runtime.tools.mcp_credentials_resolve import RESERVED_HEADERS

    client, _, _ = env
    rules = client.get(f"/admin/mcp/servers?tenant_id={TENANT}",
                       headers=_hdr(ADMIN)).json()["credential_header_rules"]
    assert set(rules["reserved"]) == set(RESERVED_HEADERS) and rules["max"] == 4
    assert rules["pattern"].startswith("^[A-Za-z0-9]")
