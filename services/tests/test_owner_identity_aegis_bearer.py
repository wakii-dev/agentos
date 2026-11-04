"""Owner calls to an aegis server present the platform identity (approver-executor-split R-2).

A ``skill_owner_secret`` step that runs after a long approval wait still carries the
run's principal bearer, which may have expired. aegis needs a live platform bearer, so on
a ``transport='aegis'`` server whose caller bearer is absent or expired the identity
layer presents the tenant's service JWT +
``X-AgentOS-Acting-As: <owner>`` + the per-usage PAT header — whatever the global
``AGENTOS_MCP_TRANSPORT`` says, and never another person's credential. Real PG + real hub;
only the wire POST and the Keycloak mint are doubled.

Red when reverted (``owner_identity`` keyed on the global switch only):
  * ``test_aegis_owner_call_presents_the_service_identity_not_an_expired_bearer``
  * ``test_aegis_owner_call_without_any_principal_bearer_still_dials``
"""
from __future__ import annotations

import base64
import json
import time

import pytest

from services.runtime.tools import (
    http_gateway,
    mcp_client_hub,
    mcp_gateway_identity,
    mcp_policy,
    mcp_wire,
)
from services.runtime.tools.mcp_client_hub import McpCallError

from ._dwf_gate_support import bind_all
from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    HEADER,
    OWNER,
    PAT,
    RUN,
    SERVER,
    TENANT,
    cred_db,
    vault,
)

def _jwt(exp: float) -> str:
    """An unsigned JWT-shaped bearer (only ``exp`` is read, never verified here)."""
    def seg(obj) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{seg({'alg': 'none'})}.{seg({'exp': int(exp)})}.sig"


#: A principal bearer whose ``exp`` is long past / still ahead.
EXPIRED_BEARER = _jwt(time.time() - 3600)
LIVE_BEARER = _jwt(time.time() + 3600)
AEGIS_BASE = "http://aegis.svc.cluster.local:8080"


def _as_aegis(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = 'aegis' "
                    "WHERE tenant_id = %s AND server_key = %s", (TENANT, SERVER))
    conn.commit()
    mcp_policy.invalidate_policy_cache()


@pytest.fixture
def wire(monkeypatch):
    seen: list[tuple[str, dict]] = []

    async def _post_once(endpoint, body, headers, *, timeout_s):
        seen.append((endpoint, dict(headers)))
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    # The global switch is NOT the gateway: the aegis row alone must decide.
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "legacy_http")
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", AEGIS_BASE)
    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return seen


@pytest.fixture
def mint(monkeypatch):
    calls: list[str] = []

    def _bearer(tenant):
        calls.append(tenant)
        return "svc-jwt-" + tenant

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", _bearer)
    return calls


async def _call(conn, vault, **kw):
    args = dict(tenant_id=TENANT, server_key=SERVER, tool_name="search",
                arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_search_a")
    args.update(kw)
    return await mcp_client_hub.call_tool(conn, **args)


@pytest.mark.asyncio
async def test_aegis_owner_call_presents_the_service_identity_not_an_expired_bearer(
        cred_db, vault, wire, mint):
    _as_aegis(cred_db)
    bind_all(cred_db, vault)
    outcome = await _call(cred_db, vault, principal_token=EXPIRED_BEARER)
    endpoint, sent = wire[0]
    assert endpoint == f"{AEGIS_BASE}/mcp/{SERVER}"
    assert sent["Authorization"] == f"Bearer svc-jwt-{TENANT}"
    assert sent[HEADER] == PAT
    assert sent[mcp_gateway_identity.ACTING_AS_HEADER] == OWNER
    assert EXPIRED_BEARER not in json.dumps([h for _, h in wire])
    assert outcome.identity.kind == "owner" and outcome.identity.sub == OWNER
    assert mint == [TENANT]


@pytest.mark.asyncio
async def test_aegis_owner_call_without_any_principal_bearer_still_dials(
        cred_db, vault, wire, mint):
    _as_aegis(cred_db)
    bind_all(cred_db, vault)
    await _call(cred_db, vault, principal_token=None)
    assert wire[0][1]["Authorization"] == f"Bearer svc-jwt-{TENANT}"


@pytest.mark.asyncio
async def test_aegis_owner_call_with_a_live_bearer_keeps_it_and_mints_nothing(
        cred_db, vault, wire, mint):
    """The API hop (approval card lists): the signed-in approver's live bearer + the
    owner's PAT; no service secret needed in the API process."""
    _as_aegis(cred_db)
    bind_all(cred_db, vault)
    await _call(cred_db, vault, principal_token=LIVE_BEARER)
    sent = wire[0][1]
    assert sent["Authorization"] == f"Bearer {LIVE_BEARER}"
    assert sent[HEADER] == PAT
    assert mint == []


@pytest.mark.asyncio
async def test_aegis_missing_binding_mints_nothing_and_borrows_no_credential(
        cred_db, vault, wire, mint):
    _as_aegis(cred_db)
    with pytest.raises(McpCallError) as exc:
        await _call(cred_db, vault, principal_token=EXPIRED_BEARER)
    assert exc.value.reason == "auth"
    assert mint == [] and wire == []


@pytest.mark.asyncio
async def test_non_aegis_server_off_the_gateway_keeps_the_legacy_identity(
        cred_db, vault, monkeypatch, mint):
    """``legacy_http`` to a non-aegis server is unchanged: no service token minted."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "legacy_http")
    bind_all(cred_db, vault)
    policy = mcp_policy.resolve_tool_policy(cred_db, tenant_id=TENANT, server_key=SERVER,
                                       tool_name="search")
    identity = await mcp_gateway_identity.owner_identity(
        policy, principal_token="runner-bearer", vault=vault, worker_id=None,
        conn=cred_db, usage={"usage_id": "s_search_a", "run_id": RUN})
    assert identity.token == "runner-bearer"
    assert mcp_gateway_identity.ACTING_AS_HEADER not in identity.headers
    assert mint == []
