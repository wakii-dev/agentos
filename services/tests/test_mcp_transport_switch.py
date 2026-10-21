"""Hub transport switch (spec mcp-enablement R-3) — contract tests for BOTH wire paths.

``AGENTOS_MCP_TRANSPORT=legacy_http`` keeps the pre-gateway ``POST {base_url}/tools/{tool}``
for the migration window; ``gateway`` speaks MCP ``tools/call`` to the ONE endpoint.
Governance (policy, schemas, credential) is shared, so the same server/tool rows drive
both — only the request on the wire differs, and that is what is pinned here.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import http_gateway, mcp_client_hub, mcp_wire
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
BASE = "http://mcp-mock-inside.agentos.svc.cluster.local:8000"


def _seed(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, token_strategy, "
            " delegation_level, timeout_s) VALUES ('s1', %s, 'inside', %s, 'user', 'L1', 30), "
            " ('s2', %s, 'ssc', 'http://mcp-mock-ssc:8000', 'user', 'L3', 30)",
            (TENANT, BASE, TENANT))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema, "
            " output_schema, effects, delegation_level, idempotency) VALUES "
            "('t1', %s, 'inside', 'leave_balance', %s::jsonb, %s::jsonb, 'read', 'L0', 'none'),"
            "('t2', %s, 'ssc', 'ticket_create', '{\"type\":\"object\"}'::jsonb, "
            " '{}'::jsonb, 'write', 'L3', 'run_step')",
            (TENANT, json.dumps({"type": "object", "required": ["employee_id"],
                                 "properties": {"employee_id": {"type": "string"}}}),
             json.dumps({"type": "object", "required": ["balance_days"],
                         "properties": {"balance_days": {"type": "integer"}}}), TENANT))
    conn.commit()


@pytest.fixture
def hub_db(pg_conn):
    apply_to(pg_conn)
    _seed(pg_conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def wire(monkeypatch):
    """Stub the ONE door; answer like the gateway (SSE) or like the legacy mock (JSON)."""
    calls: list[dict] = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        calls.append({"url": url, "headers": dict(headers or {}), "body": json_body,
                      "policy": policy})
        if url == GW:
            msg = {"jsonrpc": "2.0", "id": json_body["id"], "result": {
                "content": [{"type": "text", "text": '{"balance_days": 7}'}],
                "structuredContent": {"balance_days": 7}, "isError": False}}
            return HttpFetchResult(200, f"event: message\ndata: {json.dumps(msg)}\n\n".encode(),
                                   content_type="text/event-stream")
        return HttpFetchResult(200, b'{"balance_days": 7}', content_type="application/json")

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls


async def _call(conn, **kw):
    args = {"tenant_id": TENANT, "server_key": "inside", "tool_name": "leave_balance",
            "arguments": {"employee_id": "finance.lead"}, "principal_token": "usertok"}
    return await mcp_client_hub.call_tool(conn, **{**args, **kw})


@pytest.mark.asyncio
async def test_legacy_path_posts_plain_json_to_the_server_base_url(hub_db, wire, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "legacy_http")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    outcome = await _call(hub_db)
    assert outcome.output == {"balance_days": 7}
    assert [c["url"] for c in wire] == [f"{BASE}/tools/leave_balance"]
    assert wire[0]["body"] == {"employee_id": "finance.lead"}
    assert wire[0]["headers"]["Authorization"] == "Bearer usertok"


@pytest.mark.asyncio
async def test_gateway_path_speaks_mcp_tools_call_to_the_one_endpoint(hub_db, wire, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    outcome = await _call(hub_db)
    assert outcome.output == {"balance_days": 7}
    assert [c["url"] for c in wire] == [GW]  # never the per-server base_url
    body, headers = wire[0]["body"], wire[0]["headers"]
    assert body["method"] == "tools/call"
    assert body["params"]["name"] == "inside_leave_balance"
    assert body["params"]["arguments"] == {"employee_id": "finance.lead"}
    assert headers["Authorization"] == "Bearer usertok"  # BYOT
    assert headers["MCP-Protocol-Version"] == "2026-07-28"
    assert headers["Mcp-Name"] == "inside_leave_balance"


@pytest.mark.asyncio
async def test_gateway_path_carries_the_idempotency_key_in_meta(hub_db, wire, monkeypatch):
    """The gateway forwards ``_meta``, not an ``Idempotency-Key`` header, so the key must
    ride in ``params._meta`` (Golden 2 b14 was red on the gateway transport, S3 kind)."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    await _call(hub_db, idempotency_key="k-run-step")
    meta = wire[0]["body"]["params"]["_meta"]
    assert meta[mcp_wire.IDEMPOTENCY_META_KEY] == "k-run-step"
    assert meta["io.modelcontextprotocol/protocolVersion"] == "2026-07-28"  # merged, kept


def test_the_mock_reads_the_same_meta_key():
    """``tools/mcp_mock/server.py`` cannot import the platform; pin its copy of the key."""
    from pathlib import Path

    src = (Path(__file__).resolve().parents[2] / "tools/mcp_mock/server.py").read_text("utf-8")
    assert f'IDEMPOTENCY_META_KEY = "{mcp_wire.IDEMPOTENCY_META_KEY}"' in src
    assert "(params.meta or {}).get(IDEMPOTENCY_META_KEY)" in src


@pytest.mark.asyncio
async def test_gateway_output_is_still_validated_against_the_stored_schema(
        hub_db, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)

    async def _bad(client, method, url, **kw):
        msg = {"jsonrpc": "2.0", "id": kw["json_body"]["id"],
               "result": {"structuredContent": {"balance_days": "seven"}}}
        return HttpFetchResult(200, json.dumps(msg).encode(), content_type="application/json")

    monkeypatch.setattr(http_gateway, "fetch", _bad)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "schema"


@pytest.mark.asyncio
async def test_gateway_mode_without_a_url_fails_loud_not_back_to_base_url(
        hub_db, wire, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.delenv("AGENTOS_MCP_GATEWAY_URL", raising=False)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "policy"
    assert wire == []


@pytest.mark.asyncio
async def test_unknown_transport_value_fails_loud(hub_db, wire, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gatewya")
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "policy"
    assert wire == []


@pytest.mark.parametrize("transport", ["gateway", "legacy_http"])
@pytest.mark.asyncio
async def test_missing_user_token_is_auth_and_never_dials(hub_db, wire, monkeypatch, transport):
    """BYOT: no requester token ⇒ the existing ``reason='auth'`` the activity parks on,
    on BOTH paths — never an anonymous call, never a platform identity."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", transport)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, principal_token=None)
    assert err.value.reason == "auth"
    assert wire == []


@pytest.mark.asyncio
async def test_gateway_401_on_an_expired_token_is_auth(hub_db, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)

    async def _401(client, method, url, **kw):
        return HttpFetchResult(401, b"authentication failure: token expired",
                               content_type="text/plain")

    monkeypatch.setattr(http_gateway, "fetch", _401)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "auth"


@pytest.mark.asyncio
async def test_policy_is_resolved_before_the_gateway_is_dialled(hub_db, wire, monkeypatch):
    """The gateway's CEL RBAC is a second gate, not the first: a tool the tenant's
    policy refuses never leaves the process."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, tool_name="not_a_tool")
    assert err.value.reason == "not_permitted"
    assert wire == []


@pytest.mark.asyncio
async def test_a_step_compiled_as_a_read_never_dials_a_tool_that_became_a_write(
        hub_db, wire, monkeypatch):
    """Review Pass 2 P1: the R-5 gate ran when the definition was made runnable. A
    ``fetch`` step on a tool the catalog has since relabelled WRITE (admin override or
    upstream) has no approval ancestor, so the hub refuses it before any network.
    RED when ``call_tool`` ignores ``compiled_effects``."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, server_key="ssc", tool_name="ticket_create", arguments={},
                    compiled_effects="read")
    assert err.value.reason == "not_permitted"
    assert wire == []
    outcome = await _call(hub_db, compiled_effects="read")  # a real read still runs
    assert outcome.output == {"balance_days": 7}
