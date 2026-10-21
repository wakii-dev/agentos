"""In-cluster proof: the MCP client against the mocks THROUGH agentgateway on kind
(spec mcp-enablement R-3 / R-11). Not part of the normal suite — it needs the live
gateway and real Keycloak tokens, so it SKIPS unless both are provided.

Run inside the cluster (the gateway is ClusterIP-only), from a pod carrying this tree:

    MCP_PROOF_TOKEN_LEAD=… MCP_PROOF_TOKEN_AUDITOR=… MCP_PROOF_TOKEN_APPROVER=… \\
    MCP_PROOF_TOKEN_ADMIN=… AGENTOS_MCP_GATEWAY_URL=http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp \\
    python -m pytest services/tests/test_mcp_gateway_kind.py --noconftest -p no:cacheprovider -q

Tokens are real ``agentos`` realm access tokens (``POST /api/auth/login`` for the seed
users finance.lead / finance.auditor / finance.approver / admin.platform).
"""
from __future__ import annotations

import os

import httpx
import pytest

GW = os.environ.get("AGENTOS_MCP_GATEWAY_URL", "")
TOK = {k: os.environ.get(f"MCP_PROOF_TOKEN_{k.upper()}", "")
       for k in ("lead", "auditor", "approver", "admin")}

pytestmark = pytest.mark.skipif(
    not (GW and all(TOK.values())), reason="in-cluster MCP gateway proof (needs live tokens)")


@pytest.mark.asyncio
async def test_tools_list_with_a_user_token_federates_both_mocks():
    from services.runtime.tools import mcp_wire

    tools = await mcp_wire.list_tools(GW, token=TOK["lead"], timeout_s=20)
    by_name = {t["name"]: t for t in tools}
    print("tools/list (finance.lead):", sorted(by_name))
    assert {"inside_leave_balance", "inside_manager_of", "ssc_ticket_create"} <= set(by_name)
    assert by_name["inside_leave_balance"]["annotations"]["readOnlyHint"] is True
    assert by_name["ssc_ticket_create"]["annotations"]["readOnlyHint"] is False


def test_gateway_answers_401_without_a_token():
    """The gateway itself (jwtAuth strict) — raw request, no Authorization header."""
    resp = httpx.post(GW, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                      headers={"Accept": "application/json, text/event-stream",
                               "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list"},
                      timeout=20)
    print("no token:", resp.status_code, resp.text[:80])
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_an_invalid_token_maps_to_reason_auth():
    from services.runtime.tools import mcp_wire
    from services.runtime.tools.mcp_client_hub import McpCallError

    with pytest.raises(McpCallError) as err:
        await mcp_wire.list_tools(GW, token="not-a-jwt", timeout_s=20)
    print("invalid token:", err.value.reason, str(err.value))
    assert err.value.reason == "auth"


@pytest.mark.asyncio
async def test_cel_rbac_filters_tools_list_per_caller():
    from services.runtime.tools import mcp_wire

    auditor = await mcp_wire.list_tools(GW, token=TOK["auditor"], timeout_s=20)
    approver = await mcp_wire.list_tools(GW, token=TOK["approver"], timeout_s=20)
    print("tools/list (finance.auditor):", [t["name"] for t in auditor])
    print("tools/list (finance.approver):", sorted(t["name"] for t in approver))
    assert auditor == []
    assert "ssc_ticket_create" not in {t["name"] for t in approver}
    assert "inside_leave_balance" in {t["name"] for t in approver}
    # The Inside rule is reads-only: the onboarding WRITE has its own rule (T-8).
    assert "inside_new_hires" in {t["name"] for t in approver}
    assert "inside_onboarding_update" not in {t["name"] for t in approver}


@pytest.mark.asyncio
async def test_tools_call_reaches_the_mock_with_the_passed_through_token():
    """The mock's /mcp refuses a request with no bearer, so a 200 here proves the
    gateway's backendAuth.passthrough re-sent the caller's JWT."""
    from services.runtime.tools import mcp_wire

    out = await mcp_wire.call_tool(GW, "inside_leave_balance", {"employee_id": "finance.lead"},
                                   token=TOK["lead"], timeout_s=20, repeatable=True)
    print("tools/call inside_leave_balance:", out)
    assert out["balance_days"] == 7


@pytest.mark.asyncio
async def test_a_tool_the_caller_may_not_use_is_refused_by_the_gateway():
    from services.runtime.tools import mcp_wire
    from services.runtime.tools.mcp_client_hub import McpCallError

    with pytest.raises(McpCallError) as err:
        await mcp_wire.call_tool(
            GW, "ssc_ticket_create",
            {"type": "annual", "start_date": "2026-11-02", "days": 1, "requester": "x"},
            token=TOK["approver"], timeout_s=20, repeatable=False)
    print("approver -> ssc_ticket_create:", err.value.reason, str(err.value)[:160])
    assert err.value.reason == "http"  # gateway answers 400 for a tool CEL hides


@pytest.mark.asyncio
async def test_hub_gateway_path_end_to_end(monkeypatch):
    """hub.call_tool: policy (kind DB, tenant fptshop) → schema → BYOT → gateway → mock."""
    import psycopg
    from psycopg.rows import dict_row

    from services.runtime.tools import mcp_client_hub

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    with psycopg.connect(os.environ["AGENTOS_DB_URL"], row_factory=dict_row) as conn:
        outcome = await mcp_client_hub.call_tool(
            conn, tenant_id="fptshop", server_key="inside", tool_name="leave_balance",
            arguments={"employee_id": "finance.lead"}, principal_token=TOK["lead"])
        print("hub gateway path:", outcome.output, outcome.identity.kind, outcome.latency_ms, "ms")
        assert outcome.output["balance_days"] == 7
        with pytest.raises(mcp_client_hub.McpCallError) as err:
            await mcp_client_hub.call_tool(
                conn, tenant_id="fptshop", server_key="inside", tool_name="leave_balance",
                arguments={"employee_id": "finance.lead"}, principal_token=None)
        print("hub without a user token:", err.value.reason)
        assert err.value.reason == "auth"


@pytest.mark.asyncio
async def test_admin_refresh_lands_in_the_one_catalog():
    """Refresh into a PROOF tenant (never touches fptshop's seeded rows)."""
    import psycopg
    from psycopg.rows import dict_row

    from services.runtime.tools import mcp_catalog_sync
    from services.runtime.tools.mcp_schema_ddl import apply_to

    with psycopg.connect(os.environ["AGENTOS_DB_URL"], row_factory=dict_row) as conn:
        apply_to(conn)  # idempotent; the same statements the migration runs
        report = await mcp_catalog_sync.refresh_catalog(
            conn, tenant_id="mcpproof", token=TOK["admin"], actor="s1b-proof")
        print("refresh report:", report.as_dict())
        assert {"mcp:inside.leave_balance", "mcp:inside.manager_of",
                "mcp:ssc.ticket_create"} <= set(report.upserted)
        servers = mcp_catalog_sync.list_servers(conn, tenant_id="mcpproof")
        labels = {t["name"]: (t["effects"], t["delegation_level"], t["label_source"])
                  for s in servers for t in s["tools"]}
        print("labels:", labels)
        assert labels["mcp:inside.leave_balance"] == ("read", "L0", "annotation")
        assert labels["mcp:ssc.ticket_create"] == ("write", "L3", "annotation")
        names = {d.name for d in mcp_catalog_sync.registry_descriptors(conn)}
        assert "mcp:ssc.ticket_create" in names
