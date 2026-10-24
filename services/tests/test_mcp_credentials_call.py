"""``skill_owner_secret`` through the hub and the ``mcp_call`` activity (T-4/T-5, R-12).

Red when reverted:
  * hub strategy branch → ``test_owner_credential_is_sent_in_the_declared_header``
  * per-usage lookup → ``test_usage_b_never_borrows_usage_a_binding``
  * fail-closed → ``test_missing_binding_fails_closed_before_the_network``
  * error scrub → ``test_echoed_secret_is_masked_in_the_error``
  * audit fields → ``test_activity_audits_requester_and_acting_as``
"""
from __future__ import annotations

import json
import logging

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import http_gateway, mcp_client_hub
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_client_hub import McpCallError

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    HEADER,
    OWNER,
    PAT,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    captured,
    cred_db,
    future,
    seed,
    vault,
)


def _ready(conn, vault, usages=("s_search_a",)) -> str:
    cred = mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    for usage in usages:
        mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                           usage_id=usage, server_key=SERVER, credential_id=cred["id"],
                           actor=OWNER)
    return cred["id"]


async def _call(conn, vault, *, usage="s_search_a", **kw):
    args = dict(tenant_id=TENANT, server_key=SERVER, tool_name="search",
                arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id=usage,
                principal_token="requester-jwt", principal_sub=REQUESTER)
    args.update(kw)
    return await mcp_client_hub.call_tool(conn, **args)


@pytest.mark.asyncio
async def test_owner_credential_is_sent_in_the_declared_header(cred_db, vault, captured):
    cred_id = _ready(cred_db, vault)
    outcome = await _call(cred_db, vault)
    sent = captured[0]["headers"]
    assert sent[HEADER] == PAT
    assert sent["Authorization"] == "Bearer requester-jwt"   # the caller, not the PAT
    assert outcome.identity.kind == "owner" and outcome.identity.sub == OWNER
    assert outcome.identity.credential_id == cred_id
    assert outcome.identity.skill_id == "tracker-search"
    assert PAT not in repr(outcome)


@pytest.mark.asyncio
async def test_unattended_legacy_call_sends_no_authorization(cred_db, vault, captured):
    _ready(cred_db, vault)
    await _call(cred_db, vault, principal_token=None)
    assert "Authorization" not in captured[0]["headers"]
    assert captured[0]["headers"][HEADER] == PAT


@pytest.mark.asyncio
async def test_usage_b_never_borrows_usage_a_binding(cred_db, vault, captured):
    _ready(cred_db, vault, usages=("s_search_a",))
    with pytest.raises(McpCallError) as caught:
        await _call(cred_db, vault, usage="s_search_b")
    assert caught.value.reason == "auth"
    assert captured == []


@pytest.mark.asyncio
async def test_missing_binding_fails_closed_before_the_network(cred_db, vault, captured):
    with pytest.raises(McpCallError) as caught:
        await _call(cred_db, vault)
    assert caught.value.reason == "auth"
    assert "Kỹ năng 'tracker-search'" not in str(caught.value)  # no binding → step id
    assert "'s_search_a' của quy trình 'Tra cứu' chưa có kết nối Tracker" in str(
        caught.value)
    assert captured == []


@pytest.mark.asyncio
async def test_missing_usage_identity_fails_closed(cred_db, vault, captured):
    _ready(cred_db, vault)
    with pytest.raises(McpCallError) as caught:
        await _call(cred_db, vault, usage=None)
    assert caught.value.reason == "auth" and captured == []


@pytest.mark.asyncio
async def test_revoked_credential_fails_closed(cred_db, vault, captured):
    cred_id = _ready(cred_db, vault)
    mc.revoke_credential(cred_db, vault, tenant_id=TENANT, credential_id=cred_id,
                         actor=OWNER)
    with pytest.raises(McpCallError, match="gỡ kết nối"):
        await _call(cred_db, vault)
    assert captured == []


@pytest.mark.asyncio
async def test_run_on_another_worker_is_refused(cred_db, vault, captured):
    _ready(cred_db, vault)
    with pytest.raises(McpCallError) as caught:
        await _call(cred_db, vault, worker_id="wk_somebody_else")
    assert caught.value.reason == "auth" and captured == []


@pytest.mark.asyncio
async def test_server_without_credential_headers_is_a_policy_refusal(pg_conn, vault,
                                                                     captured):
    seed(pg_conn, headers={})
    with pytest.raises(McpCallError) as caught:
        await _call(pg_conn, vault)
    assert caught.value.reason == "policy" and captured == []


@pytest.mark.parametrize("bad", [{"Authorization": "secret"}, {"X-T": "Bearer {s}"},
                                 {"bad header": "secret"}])
@pytest.mark.asyncio
async def test_reserved_or_malformed_headers_are_refused(pg_conn, vault, captured, bad):
    seed(pg_conn, headers=bad)
    with pytest.raises(McpCallError) as caught:
        await _call(pg_conn, vault)
    assert caught.value.reason == "policy" and captured == []


@pytest.mark.asyncio
async def test_echoed_secret_is_masked_in_the_error(cred_db, vault, monkeypatch, caplog):
    _ready(cred_db, vault)

    async def _echo(client, method, url, *, headers=None, **_kw):
        from services.runtime.activities.api_fetch import ApiFetchError

        raise ApiFetchError(f"upstream said: bad token {headers[HEADER]}")

    monkeypatch.setattr(http_gateway, "fetch", _echo)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(McpCallError) as caught:
        await _call(cred_db, vault)
    assert PAT not in str(caught.value) and "[đã ẩn]" in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert PAT not in caplog.text


@pytest.mark.asyncio
async def test_gateway_path_carries_the_credential_header(cred_db, vault, monkeypatch):
    _ready(cred_db, vault)
    from services.runtime.tools import mcp_wire

    seen: dict = {}

    async def _post_once(endpoint, body, headers, *, timeout_s):
        seen.update(headers)
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    # OQ-A (Stage 0B B-gate): an owner call presents the platform service identity to
    # the gateway, never the requester's JWT (test_dwf_gate_identity pins the rest).
    from services.runtime.tools import mcp_gateway_identity
    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt")
    await _call(cred_db, vault)
    assert seen[HEADER] == PAT and seen["Authorization"] == "Bearer svc-jwt"


# ── through the activity: Temporal-visible output, ledger, audit, logs ───────

@pytest.mark.asyncio
async def test_activity_audits_requester_and_acting_as(pg_store, vault, captured, caplog):
    with pg_store._conn() as conn:
        seed(conn)
        cred_id = _ready(conn, vault)
    caplog.set_level(logging.DEBUG)
    ctx = {"store": pg_store, "run_id": RUN, "vars": {"chain": TENANT}, "vault": vault,
           "inputs": {"initiator": REQUESTER, "worker_id": WORKER},
           "principal_token": "requester-jwt"}
    result = await mcp_call_mod.mcp_call(
        ctx, run_id=RUN, step_id="s_search_a", server=SERVER, tool="search",
        arguments={"q": "x"}, idempotency="none")
    assert PAT not in json.dumps(result, default=str)      # activity output = history
    with pg_store._conn() as conn:
        row = pg_store._fetchone(
            conn, "SELECT principal_sub, identity_kind, identity_sub, credential_id, "
            "skill_id, row_to_json(t)::text AS j FROM tool_invocations t", ())
        audit = pg_store._fetchone(
            conn, "SELECT payload_json FROM audit_events WHERE event_type = "
            "'tool.call.succeeded'", ())
    assert (row["principal_sub"], row["identity_kind"], row["identity_sub"],
            row["credential_id"], row["skill_id"]) == (
        REQUESTER, "owner", OWNER, cred_id, "tracker-search")
    assert PAT not in row["j"]
    payload = audit["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert (payload["requester"], payload["acting_as"], payload["credential_id"],
            payload["skill_id"], payload["token_strategy"]) == (
        REQUESTER, OWNER, cred_id, "tracker-search", "skill_owner_secret")
    assert PAT not in json.dumps(payload) and PAT not in caplog.text


@pytest.mark.asyncio
async def test_strategy_metric_counts_by_token_strategy(cred_db, vault, captured):
    _ready(cred_db, vault)
    metric = mcp_client_hub.MCP_CALLS_BY_STRATEGY.labels(SERVER, "skill_owner_secret", "ok")
    before = metric._value.get()
    await _call(cred_db, vault)
    assert metric._value.get() == before + 1
