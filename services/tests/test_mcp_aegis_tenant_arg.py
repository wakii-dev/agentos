"""The hub owns the reserved tenant argument and keeps sending the tenant header."""
from __future__ import annotations

import pytest

from services.infra.object_key_scope import TENANT_ARG, TENANT_HEADER
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_aegis_result import wire_arguments
from services.runtime.tools.mcp_client_hub import _dial
from services.runtime.tools.mcp_policy import McpToolPolicy
from services.tests.test_mcp_aegis_transport import TENANT, _call, _ok_text
from services.tests.test_mcp_aegis_transport import hub_db, wire  # noqa: F401 - fixtures


@pytest.mark.parametrize("caller_arguments", [{}, {TENANT_ARG: "caller-tenant"}])
@pytest.mark.asyncio
async def test_aegis_sends_the_run_tenant(hub_db, wire, caller_arguments):
    calls, _ = wire
    arguments = {"filter": "active", **caller_arguments}
    outcome = await _call(hub_db, arguments=arguments)

    [call] = calls
    assert call["body"]["params"]["arguments"] == {"filter": "active", TENANT_ARG: TENANT}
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
        policy_revision="", zone="external", transport="aegis",
    )
    arguments = {"filter": "active", **caller_arguments}

    await _dial(policy, arguments, token="test-bearer", idempotency_key=None,
                extra_headers={TENANT_HEADER: TENANT})

    [call] = calls
    assert call["url"] == endpoint
    assert call["body"]["params"]["arguments"] == {"filter": "active"}
    assert call["headers"][TENANT_HEADER] == TENANT
    assert arguments == {"filter": "active", **caller_arguments}
