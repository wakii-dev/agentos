"""Admin API for the MCP catalog (spec mcp-enablement R-2): gate, refresh-as-caller,
override with reason, allow-list, audit. The gateway is replaced at ``mcp_wire``."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.runtime.tools import mcp_wire

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"
TENANT = "fptshop"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"

_TOOLS = [
    {"name": "inside_leave_balance", "description": "d", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object"}, "outputSchema": {"type": "object"}},
    {"name": "ssc_ticket_create", "description": "d", "inputSchema": {"type": "object"}},
]


@pytest.fixture(autouse=True)
def _gateway_transport(monkeypatch):
    """Admin endpoint writes exist only on the gateway transport (see the legacy test)."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def gateway(monkeypatch):
    seen: dict = {}

    async def _list_tools(endpoint, *, token, timeout_s):
        seen.update(endpoint=endpoint, token=token)
        return list(_TOOLS)

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    monkeypatch.setattr(mcp_wire, "list_tools", _list_tools)
    return seen


def _audit(event: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event]


def test_every_route_requires_mcp_admin(client):
    h = _hdr(_NON_ADMIN)
    assert client.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=h).status_code == 403
    assert client.post("/admin/mcp/refresh", json={"tenant_id": TENANT},
                       headers=h).status_code == 403
    assert client.put("/admin/mcp/servers/inside/tools/x/label",
                      json={"tenant_id": TENANT, "effects": "read", "reason": "because"},
                      headers=h).status_code == 403
    assert client.put("/admin/mcp/servers/inside/allow-tools",
                      json={"tenant_id": TENANT, "tools": None, "reason": "because"},
                      headers=h).status_code == 403
    assert client.post("/admin/mcp/servers/inside/tools/x/approve",
                       json={"tenant_id": TENANT, "reason": "because",
                             "definition_hash": "0" * 64},
                       headers=h).status_code == 403


def test_refresh_forwards_the_admins_own_token_and_audits(client, gateway):
    h = _hdr(_ADMIN)
    resp = client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body["upserted"]) == {"mcp:inside.leave_balance", "mcp:ssc.ticket_create"}
    assert gateway["endpoint"] == GW
    assert gateway["token"] == h["Authorization"].removeprefix("Bearer ")
    assert _audit("admin.mcp.refresh")

    listing = client.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=h).json()
    tools = {t["name"]: t for s in listing["servers"] for t in s["tools"]}
    assert tools["mcp:inside.leave_balance"]["effects"] == "read"
    # No annotation (e.g. OpenAPI-generated) ⇒ WRITE until an admin says otherwise.
    assert tools["mcp:ssc.ticket_create"]["effects"] == "write"
    assert tools["mcp:ssc.ticket_create"]["label_source"] == "default"
    assert listing["gateway"]["configured"] is True


def test_refresh_without_a_gateway_url_is_configuration_required(client, monkeypatch):
    monkeypatch.delenv("AGENTOS_MCP_GATEWAY_URL", raising=False)
    resp = client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=_hdr(_ADMIN))
    assert resp.status_code == 409
    assert resp.json().get("code") == "CONFIGURATION_REQUIRED"


def test_label_override_needs_a_reason_and_is_audited(client, gateway):
    h = _hdr(_ADMIN)
    client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h)
    url = "/admin/mcp/servers/ssc/tools/ticket_create/label"
    bad = client.put(url, json={"tenant_id": TENANT, "effects": "read", "reason": "x"},
                     headers=h)
    assert bad.status_code == 422
    ok = client.put(url, json={"tenant_id": TENANT, "delegation_level": "L4",
                               "reason": "money moves — tighten"}, headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["delegation_level"] == "L4"
    assert ok.json()["override"]["reason"] == "money moves — tighten"
    events = _audit("admin.mcp.tool_label")
    assert events and events[0]["payload"]["tool"] == "mcp:ssc.ticket_create"


def test_allow_list_round_trip_and_unknown_tool_refused(client, gateway):
    h = _hdr(_ADMIN)
    client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h)
    url = "/admin/mcp/servers/inside/allow-tools"
    assert client.put(url, json={"tenant_id": TENANT, "tools": ["nope"], "reason": "narrow it"},
                      headers=h).status_code == 422
    ok = client.put(url, json={"tenant_id": TENANT, "tools": ["leave_balance"],
                               "reason": "only balance for now"}, headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["allow_tools"] == ["leave_balance"]
    assert _audit("admin.mcp.allow_tools")


def test_responses_match_the_openapi_contract_field_by_field(client, gateway):
    """Boundary shape: every key the routes emit is exactly the contract's
    ``properties`` (and every ``required`` key is present) — both sides read here."""
    from pathlib import Path

    import yaml

    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts" / "openapi"
                           / "agentos-core.yaml").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]

    def same(obj: dict, name: str) -> None:
        schema = schemas[name]
        assert set(obj) == set(schema["properties"]), (name, set(obj) ^ set(schema["properties"]))
        assert set(schema["required"]) <= set(obj), name

    h = _hdr(_ADMIN)
    report = client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h).json()
    same(report, "McpRefreshReport")
    listing = client.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=h).json()
    same(listing, "McpServerList")
    server = next(s for s in listing["servers"] if s["server_key"] == "ssc")
    same(server, "McpServer")
    same(server["tools"][0], "McpTool")
    label = client.put("/admin/mcp/servers/ssc/tools/ticket_create/label",
                       json={"tenant_id": TENANT, "delegation_level": "L4",
                             "reason": "tighten the write"}, headers=h).json()
    same(label, "McpTool")
    same(label["override"], "McpToolOverride")
    allow = client.put("/admin/mcp/servers/ssc/allow-tools",
                       json={"tenant_id": TENANT, "tools": None, "reason": "inherit all"},
                       headers=h).json()
    same(allow, "McpAllowTools")


# ── R-12: add / edit / disable a server ───────────────────────────────────────

_NEW = {"tenant_id": TENANT, "server_key": "hrm", "display_name": "HRM",
        "base_url": "https://hrm.example.test/mcp", "reason": "onboard HRM"}


def test_server_routes_require_mcp_admin(client):
    h = _hdr(_NON_ADMIN)
    assert client.post("/admin/mcp/servers", json=_NEW, headers=h).status_code == 403
    assert client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT, "enabled": False,
                                                       "reason": "kill it"},
                        headers=h).status_code == 403


def test_create_edit_disable_server_round_trip_and_audit(client):
    h = _hdr(_ADMIN)
    created = client.post("/admin/mcp/servers", json=_NEW, headers=h)
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["server_key"], body["enabled"], body["source"], body["timeout_s"]) == (
        "hrm", True, "seed", 30)
    assert body["tools"] == [] and body["allow_tools"] is None
    # Never overwritten: same key again is refused.
    assert client.post("/admin/mcp/servers", json=_NEW, headers=h).status_code == 422

    url = "/admin/mcp/servers/hrm"
    edited = client.patch(url, json={"tenant_id": TENANT, "display_name": "HRM (mới)",
                                     "timeout_s": 45, "reason": "rename it"}, headers=h)
    assert edited.status_code == 200, edited.text
    assert (edited.json()["display_name"], edited.json()["timeout_s"]) == ("HRM (mới)", 45)
    assert edited.json()["base_url"] == _NEW["base_url"]  # untouched field kept

    off = client.patch(url, json={"tenant_id": TENANT, "enabled": False, "reason": "incident"},
                       headers=h)
    assert off.status_code == 200 and off.json()["enabled"] is False
    listing = client.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=h).json()
    assert next(s for s in listing["servers"] if s["server_key"] == "hrm")["enabled"] is False

    assert _audit("admin.mcp.server_create")
    upd = _audit("admin.mcp.server_update")
    assert {e["payload"]["reason"] for e in upd} >= {"rename it", "incident"}


@pytest.mark.parametrize("patch", [
    {"base_url": "ftp://hrm.example.test"},
    {"base_url": "https://user:pw@hrm.example.test/mcp"},
    {"base_url": "/relative"},
])
def test_server_endpoint_must_be_absolute_http_without_credentials(client, patch):
    h = _hdr(_ADMIN)
    assert client.post("/admin/mcp/servers", json={**_NEW, **patch},
                       headers=h).status_code == 422


def test_server_edit_refuses_unknown_server_short_reason_and_empty_change(client):
    h = _hdr(_ADMIN)
    assert client.patch("/admin/mcp/servers/nope", json={"tenant_id": TENANT, "enabled": False,
                                                        "reason": "incident"},
                        headers=h).status_code == 422
    client.post("/admin/mcp/servers", json=_NEW, headers=h)
    assert client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT, "enabled": False,
                                                       "reason": "x"},
                        headers=h).status_code == 422
    assert client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT,
                                                       "reason": "nothing here"},
                        headers=h).status_code == 422


def test_server_responses_match_the_openapi_contract(client):
    from pathlib import Path

    import yaml

    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts" / "openapi"
                           / "agentos-core.yaml").read_text(encoding="utf-8"))
    schema = spec["components"]["schemas"]["McpServer"]
    h = _hdr(_ADMIN)
    for body in (client.post("/admin/mcp/servers", json=_NEW, headers=h).json(),
                 client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT,
                              "enabled": False, "reason": "incident"}, headers=h).json()):
        assert set(body) == set(schema["properties"])
        assert set(schema["required"]) <= set(body)
    req = spec["components"]["schemas"]["McpServerUpdateRequest"]["properties"]
    from services.runtime.tools.mcp_server_admin import EDITABLE
    assert set(EDITABLE) | {"tenant_id", "reason", "allowed_roles"} == set(req)


def test_a_server_endpoint_cannot_be_written_on_the_legacy_transport(client, monkeypatch):
    """Review Pass 2 (SSRF / BYOT exfiltration): on ``legacy_http`` the admin-entered
    host is dialled with every caller's bearer. RED when ``_check_url`` stops refusing."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "legacy_http")
    h = _hdr(_ADMIN)
    created = client.post("/admin/mcp/servers", json={**_NEW, "base_url": "http://10.0.0.5/"},
                          headers=h)
    assert created.status_code == 422 and "base_url_locked" in created.text
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    assert client.post("/admin/mcp/servers", json=_NEW, headers=h).status_code == 201
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "legacy_http")
    moved = client.patch("/admin/mcp/servers/hrm", json={
        "tenant_id": TENANT, "base_url": "https://evil.example.test/", "reason": "move it"},
        headers=h)
    assert moved.status_code == 422
    off = client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT, "enabled": False,
                                                      "reason": "incident"}, headers=h)
    assert off.status_code == 200  # the kill-switch still works on legacy


# ── R6 #3140: approve route ──────────────────────────────────────────────────────


def test_approve_runs_the_catalog_off_the_event_loop(client, monkeypatch):
    from services.runtime.ai.guard import guard_plane_catalog

    seen: dict = {}

    def fake_approve(conn, **kwargs):
        # to_thread workers run no event loop; the API loop's thread does.
        try:
            asyncio.get_running_loop()
            seen["on_loop"] = True
        except RuntimeError:
            seen["on_loop"] = False
        return {"name": f"mcp:{kwargs['server_key']}.{kwargs['tool_name']}", "enabled": True}

    monkeypatch.setattr(guard_plane_catalog, "approve", fake_approve)
    resp = client.post("/admin/mcp/servers/inside/tools/t1/approve",
                       json={"tenant_id": TENANT, "reason": "reviewed",
                             "definition_hash": "0" * 64}, headers=_hdr(_ADMIN))
    assert resp.status_code == 200, resp.text
    assert seen == {"on_loop": False}


def test_an_external_refresh_by_an_older_worker_reports_no_quarantine(client, monkeypatch):
    """During a rolling deploy the worker's report may lack the key; the refresh is done."""
    from services.api import routes_mcp_servers

    async def old_worker(tenant_id, actor):
        return {"tenant_id": tenant_id, "seen": 0, "upserted": [], "disabled": [], "skipped": [],
                "label_drift": [], "per_server_errors": []}

    monkeypatch.setattr(routes_mcp_servers, "_ext_refresh", old_worker)
    resp = client.post("/admin/mcp/refresh", json={"tenant_id": TENANT, "zone": "external"},
                       headers=_hdr(_ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["quarantined"] == []
