"""The hub owns the reserved tenant argument and keeps sending the tenant header."""
from __future__ import annotations

import json

import pytest

from services.infra.object_key_scope import TENANT_ARG, TENANT_HEADER
from services.runtime.activities.mcp_call import mcp_call
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_aegis_result import wire_arguments
from services.runtime.tools.mcp_client_hub import _dial
from services.runtime.tools.mcp_policy import McpToolPolicy
from services.tests.test_mcp_aegis_transport import SSO_TOKEN, TENANT, _call, _ok_text
from services.tests.test_mcp_aegis_transport import hub_db, wire  # noqa: F401 - fixtures


def _opt_in(conn, server_key):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE mcp_servers SET tenant_via_args = TRUE WHERE tenant_id = %s AND server_key = %s",
            (TENANT, server_key),
        )
    conn.commit()


@pytest.mark.parametrize("tenant_via_args", [True, False])
@pytest.mark.parametrize("caller_arguments", [{}, {TENANT_ARG: "caller-tenant"}])
@pytest.mark.asyncio
async def test_aegis_sends_the_run_tenant_only_with_opt_in(
    hub_db, wire, tenant_via_args, caller_arguments,
):
    if tenant_via_args:
        _opt_in(hub_db, "lcinside")
    calls, _ = wire
    arguments = {"filter": "active", **caller_arguments}
    outcome = await _call(hub_db, arguments=arguments)

    [call] = calls
    expected = {"filter": "active", TENANT_ARG: TENANT} if tenant_via_args else {"filter": "active"}
    assert outcome.policy.tenant_via_args is tenant_via_args
    assert call["body"]["params"]["arguments"] == expected
    assert call["headers"][TENANT_HEADER] == TENANT
    assert arguments == {"filter": "active", **caller_arguments}

    copied = wire_arguments(outcome.policy, arguments)
    assert copied is not arguments
    assert copied == call["body"]["params"]["arguments"]
    assert arguments == {"filter": "active", **caller_arguments}


@pytest.mark.parametrize("switch", ["gateway", "legacy_http"])
@pytest.mark.parametrize("caller_arguments", [{}, {TENANT_ARG: "caller-tenant"}])
@pytest.mark.asyncio
async def test_non_aegis_strips_the_reserved_argument(
    hub_db, wire, monkeypatch, switch, caller_arguments,
):
    _opt_in(hub_db, "inside")
    calls, script = wire
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", switch)
    if switch == "gateway":
        script.append(_ok_text('{"balance_days": 7}'))
    else:
        script.append(lambda _: HttpFetchResult(200, b'{"balance_days": 7}'))
    arguments = {"filter": "active", **caller_arguments}

    outcome = await _call(hub_db, server_key="inside", tool_name="leave_balance",
                          arguments=arguments)

    [call] = calls
    assert outcome.policy.tenant_via_args is True
    sent = call["body"]["params"]["arguments"] if switch == "gateway" else call["body"]
    assert sent == {"filter": "active"}
    assert call["headers"][TENANT_HEADER] == TENANT
    copied = wire_arguments(outcome.policy, arguments)
    assert copied is not arguments
    assert copied == sent
    assert arguments == {"filter": "active", **caller_arguments}


@pytest.mark.parametrize("caller_arguments", [{}, {TENANT_ARG: "caller-tenant"}])
@pytest.mark.asyncio
async def test_external_gateway_strips_tenant_argument_even_with_aegis_transport(
    wire, monkeypatch, caller_arguments,
):
    calls, script = wire
    endpoint = "https://external.example/mcp"
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", endpoint)
    script.append(_ok_text('{"balance_days": 7}'))
    # New external rows cannot set transport, but a legacy row may still carry it.
    policy = McpToolPolicy(
        tenant_id=TENANT, server_key="inside", tool_name="leave_balance",
        base_url="https://aegis.example/mcp/inside", token_strategy="user", timeout_s=30,
        input_schema={"type": "object"}, output_schema={}, effects="read",
        delegation_level="L0", tool_delegation_level="L0", idempotency="none",
        policy_revision="", zone="external", transport="aegis", tenant_via_args=True,
    )
    arguments = {"filter": "active", **caller_arguments}

    await _dial(policy, arguments, token="test-bearer", idempotency_key=None,
                extra_headers={TENANT_HEADER: TENANT})

    [call] = calls
    assert call["url"] == endpoint
    assert call["body"]["params"]["arguments"] == {"filter": "active"}
    assert call["headers"][TENANT_HEADER] == TENANT
    assert arguments == {"filter": "active", **caller_arguments}


@pytest.mark.asyncio
async def test_wire_tenant_stays_out_of_the_invocation_ledger_and_audit(pg_store, hub_db, wire):
    _opt_in(hub_db, "lcinside")
    arguments = {"filter": "active"}
    result = await mcp_call(
        {"store": pg_store, "vars": {"chain": TENANT}, "principal_token": SSO_TOKEN},
        run_id="tenant-arg-run", step_id="list_types", server="lcinside", tool="getLeaveTypes",
        compiled_effects="read", idempotency="none", arguments=arguments,
    )

    calls, _ = wire
    [call] = calls
    assert call["body"]["params"]["arguments"] == {**arguments, TENANT_ARG: TENANT}
    with hub_db.cursor() as cur:
        cur.execute("SELECT request_redacted FROM tool_invocations WHERE idempotency_key = %s",
                    (result["idempotency_key"],))
        assert cur.fetchone()["request_redacted"] == arguments
        cur.execute("SELECT payload_json FROM audit_events WHERE event_type = 'tool.call.succeeded'"
                    " AND payload_json->>'idempotency_key' = %s", (result["idempotency_key"],))
        payload = cur.fetchone()["payload_json"]
    assert payload["tool"] == "getLeaveTypes"
    assert TENANT_ARG not in json.dumps(payload)
