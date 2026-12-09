"""MCP client hub — ordering, both-direction schema validation, SSRF, token strategy.

Two deliberate testing choices:

* The happy path monkeypatches ``services.runtime.tools.http_gateway.fetch`` — the
  CANONICAL outbound door. That is not just a convenience stub: if the hub ever
  opened a second HTTP path, the stub would never be hit and these tests would
  fail (or attempt real network), so they also assert "the hub uses the one door".
* The SSRF test uses the REAL gateway against a loopback URL. Loopback is blocked
  for every caller regardless of the operator allow-list
  (``api_fetch._ip_is_blocked``), so this exercises the actual guard rather than a
  mocked one.
"""
from __future__ import annotations

import pytest

from services.runtime.tools import http_gateway, mcp_client_hub
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
IN_SCHEMA = (
    '{"type":"object","required":["employee_id"],'
    '"properties":{"employee_id":{"type":"string"}}}'
)
OUT_SCHEMA = (
    '{"type":"object","required":["balance_days"],'
    '"properties":{"balance_days":{"type":"integer"}}}'
)


def _insert_server(conn, *, base_url: str, token_strategy: str = "user") -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
            " token_strategy, delegation_level, timeout_s) "
            "VALUES ('mcps_1', %s, 'inside', %s, %s, 'L1', 30)",
            (TENANT, base_url, token_strategy),
        )
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_1', %s, 'inside', 'leave_balance', %s::jsonb, "
            " %s::jsonb, 'read', 'L1', 'none')",
            (TENANT, IN_SCHEMA, OUT_SCHEMA),
        )
    conn.commit()


@pytest.fixture
def hub_db(pg_conn):
    apply_to(pg_conn)
    _insert_server(pg_conn, base_url="http://inside.svc.cluster.local:8000")
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def captured(monkeypatch):
    """Replace the canonical gateway door and record what the hub sent."""
    calls: list[dict] = []
    body = b'{"balance_days": 7}'

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        calls.append({
            "method": method, "url": url, "cap": cap, "policy": policy,
            "headers": dict(headers or {}), "json_body": json_body,
        })
        return HttpFetchResult(status_code=200, body=body)

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls


async def _call(conn, **kwargs):
    defaults = {
        "tenant_id": TENANT, "server_key": "inside", "tool_name": "leave_balance",
        "arguments": {"employee_id": "finance.lead"}, "principal_token": "usertok",
    }
    return await mcp_client_hub.call_tool(conn, **{**defaults, **kwargs})


# ── URL + the one outbound door ──────────────────────────────────────────────


def test_tool_url_joins_with_exactly_one_slash():
    assert mcp_client_hub.tool_url("http://h:8000/", "t") == "http://h:8000/tools/t"
    assert mcp_client_hub.tool_url("http://h:8000", "t") == "http://h:8000/tools/t"


@pytest.mark.asyncio
async def test_call_goes_through_the_canonical_gateway_once(hub_db, captured):
    outcome = await _call(hub_db)
    assert outcome.output == {"balance_days": 7}
    assert outcome.status_code == 200
    assert len(captured) == 1, "exactly ONE outbound request per call"
    sent = captured[0]
    assert sent["method"] == "POST"
    assert sent["url"] == "http://inside.svc.cluster.local:8000/tools/leave_balance"
    assert sent["json_body"] == {"employee_id": "finance.lead"}
    assert sent["cap"] == mcp_client_hub.MCP_RESPONSE_MAX_BYTES


@pytest.mark.asyncio
async def test_egress_is_pinned_to_the_registered_host_and_refuses_redirects(
    hub_db, captured,
):
    """The operator-configured host is both the allow-list and the trusted host,
    so a step can never steer the fetcher elsewhere — nor follow a redirect to it."""
    await _call(hub_db)
    policy = captured[0]["policy"]
    assert policy.redirect == "reject"
    assert policy.allowed_hosts == frozenset({"inside.svc.cluster.local"})
    assert policy.trusted_hosts == frozenset({"inside.svc.cluster.local"})


@pytest.mark.asyncio
async def test_idempotency_key_is_forwarded_as_a_header(hub_db, captured):
    await _call(hub_db, idempotency_key="sha256:abc")
    assert captured[0]["headers"]["Idempotency-Key"] == "sha256:abc"


# ── validation, both directions ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_bad_arguments_are_refused_before_any_network_call(hub_db, captured):
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, arguments={"employee_id": 123})
    assert err.value.reason == "schema"
    assert captured == [], "a malformed argument must never reach upstream"


@pytest.mark.asyncio
async def test_output_violating_its_schema_is_refused(hub_db, monkeypatch):
    async def _bad(client, method, url, **kwargs):
        return HttpFetchResult(status_code=200, body=b'{"balance_days": "seven"}')

    monkeypatch.setattr(http_gateway, "fetch", _bad)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "schema"


@pytest.mark.asyncio
async def test_non_json_response_is_refused(hub_db, monkeypatch):
    async def _html(client, method, url, **kwargs):
        return HttpFetchResult(status_code=200, body=b"<html>nope</html>")

    monkeypatch.setattr(http_gateway, "fetch", _html)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "schema"


@pytest.mark.asyncio
async def test_upstream_error_status_is_surfaced_as_http(hub_db, monkeypatch):
    async def _500(client, method, url, **kwargs):
        return HttpFetchResult(status_code=503, body=b"{}")

    monkeypatch.setattr(http_gateway, "fetch", _500)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "http"


# ── policy + auth refusals ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_policy_denial_maps_to_not_permitted(hub_db, captured):
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, tool_name="ghost")
    assert err.value.reason == "not_permitted"
    assert captured == []


@pytest.mark.asyncio
async def test_user_strategy_without_a_token_fails_closed(hub_db, captured):
    """No anonymous call to a system of record: a missing user token is an error,
    not a fallback to some platform identity."""
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, principal_token=None)
    assert err.value.reason == "auth"
    assert captured == []


@pytest.mark.asyncio
async def test_user_token_is_forwarded_as_the_bearer(hub_db, captured):
    """``token_strategy='user'`` must present the PERSON's token so the upstream
    system authorises the real human (R-8b; still unverified upstream — OQ-8)."""
    await _call(hub_db, principal_token="the-user-token")
    assert captured[0]["headers"]["Authorization"] == "Bearer the-user-token"


@pytest.mark.asyncio
async def test_client_credentials_without_a_vault_fails_closed(pg_conn, captured):
    apply_to(pg_conn)
    _insert_server(pg_conn, base_url="http://inside.svc.cluster.local:8000",
                   token_strategy="client_credentials")
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(pg_conn, principal_token=None)
    assert err.value.reason == "auth"
    assert captured == []


# ── SSRF: the REAL guard, not a stub ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_loopback_base_url_is_blocked_by_the_real_ssrf_guard(pg_conn):
    """Loopback stays blocked even though the host is operator-registered — an
    allow-list grants reach into a private network, never into this pod."""
    apply_to(pg_conn)
    _insert_server(pg_conn, base_url="http://127.0.0.1:9/")
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(pg_conn)
    assert err.value.reason == "ssrf"


# ── #2904: client_credentials over aegis takes the tenant's runtime client token ──

def _cc_policy(transport, effects="read"):
    from types import SimpleNamespace
    return SimpleNamespace(token_strategy="client_credentials", zone="internal",
                           transport=transport, tenant_id=TENANT, server_key="mail-dispatch",
                           tool_name="get_mail_dispatch", effects=effects)


@pytest.fixture
def cc_doubles(monkeypatch):
    """Grant gate + runtime client + vault doubles; records what each was asked."""
    from types import SimpleNamespace
    from services.runtime.tools import mcp_gateway_identity, service_grants
    seen = {"bearer": [], "vault": []}

    def _gate(conn, **kw):
        if kw["effects"] == "write":
            raise service_grants.ServiceGrantDenied("write", reason="write_tool_requires_user_token")
        if kw["tool_name"] == "no_grant_tool":
            raise service_grants.ServiceGrantDenied("none", reason="no_grant")
        return SimpleNamespace(id="wsg_1", accountable_sub="owner.person")

    def _bearer(tenant):
        seen["bearer"].append(tenant)
        return "runtime-jwt"

    def _vault_secret(*a, **kw):
        seen["vault"].append(kw.get("op_ref"))
        return "stored-token"

    monkeypatch.setattr(service_grants, "assert_service_identity_allowed", _gate)
    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", _bearer)
    from services.runtime import api_credentials
    monkeypatch.setattr(api_credentials, "load_api_secret", _vault_secret)
    return seen


@pytest.mark.asyncio
async def test_aegis_client_credentials_uses_the_runtime_client_not_the_vault(cc_doubles):
    ident = await mcp_client_hub._resolve_token(
        _cc_policy("aegis"), principal_token=None, vault=object(), worker_id="wk_mail.fptshop",
        conn=object())
    assert ident.token == "runtime-jwt" and ident.kind == "service"
    assert ident.grant_id == "wsg_1" and ident.sub == "owner.person"
    assert cc_doubles["bearer"] == [TENANT] and cc_doubles["vault"] == []


@pytest.mark.asyncio
async def test_aegis_client_credentials_works_without_a_vault(cc_doubles):
    ident = await mcp_client_hub._resolve_token(
        _cc_policy("aegis"), principal_token=None, vault=None, worker_id="w", conn=object())
    assert ident.token == "runtime-jwt"


@pytest.mark.asyncio
async def test_aegis_client_credentials_still_needs_a_grant(cc_doubles):
    policy = _cc_policy("aegis")
    policy.tool_name = "no_grant_tool"
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_client_hub._resolve_token(policy, principal_token=None, vault=object(),
                                            worker_id="w", conn=object())
    assert err.value.reason == "auth" and cc_doubles["bearer"] == []


@pytest.mark.asyncio
async def test_aegis_client_credentials_still_refuses_a_write_tool(cc_doubles):
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_client_hub._resolve_token(_cc_policy("aegis", effects="write"),
                                            principal_token=None, vault=object(),
                                            worker_id="w", conn=object())
    assert err.value.reason == "not_permitted" and cc_doubles["bearer"] == []


@pytest.mark.asyncio
async def test_non_aegis_client_credentials_keeps_the_vault_token(cc_doubles):
    ident = await mcp_client_hub._resolve_token(
        _cc_policy(None), principal_token=None, vault=object(), worker_id="w", conn=object())
    assert ident.token == "stored-token"
    assert cc_doubles["vault"] and cc_doubles["bearer"] == []


@pytest.mark.asyncio
async def test_aegis_runtime_client_failure_is_auth(monkeypatch, cc_doubles):
    from services.runtime.tools import mcp_gateway_identity

    def _boom(tenant):
        raise mcp_client_hub.McpCallError("no runtime client", reason="auth")
    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", _boom)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_client_hub._resolve_token(_cc_policy("aegis"), principal_token=None,
                                            vault=object(), worker_id="w", conn=object())
    assert err.value.reason == "auth"
