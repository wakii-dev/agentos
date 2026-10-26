"""External MCP gateway T-10 — AD-ORCH-1: the vendor "Kết nối" steps and the external
catalog refresh run in the WORKER (R-4 keeps api pods off the external gateway).

Real PostgreSQL clone + DDL, the vault double, the real worker op (``run_op``) behind a
fake Temporal client that serialises the workflow payload/result exactly as history would.
Red when reverted:
  * routes call the gateway in-process → ``test_routes_reach_the_gateway_only_through_the_worker``
  * a refusal loses its code → ``test_a_refusal_comes_back_with_its_code``
  * no secret in history → ``test_no_secret_crosses_temporal``
  * refresh schedule not armed → ``test_refresh_tick_is_a_ten_minute_schedule``
  * external rows keep strategy 'user' / vendor-oauth registered →
    ``test_external_refresh_registers_owner_secret_servers_and_skips_hidden_tools``
  * external refresh dials the internal gateway → ``test_external_refresh_needs_its_own_url``
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.tools import vendor_oauth as vo
from services.runtime.tools import vendor_oauth_worker as vw
from services.runtime.vendor_oauth_workflow import (OP_ACTIVITY, OP_WORKFLOW, REFRESH_ACTIVITY,
                                                    REFRESH_WORKFLOW, REFUSED_TYPE)
from services.tests import test_ext_t8_vendor_oauth_flow as flow

EXT_URL = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"


class _Failure(Exception):
    """What the Temporal client raises for a failed workflow (``.cause`` chain)."""

    def __init__(self, cause):
        super().__init__("workflow failed")
        self.cause = cause


class FakeTemporal:
    """``execute_workflow`` → the REAL worker op, with JSON round-trips standing in for
    Temporal history. Records every payload + result so a test can scan them."""

    def __init__(self, store, vault, caller) -> None:
        self.store, self.vault, self.caller = store, vault, caller
        self.history: list[str] = []

    async def execute_workflow(self, name, payload, *, id, task_queue, execution_timeout):
        assert name == OP_WORKFLOW and task_queue == "agentos-default"
        assert id.startswith("vendor-oauth:") and execution_timeout.total_seconds() <= 60
        self.history.append(json.dumps(payload))
        with self.store._conn() as conn:
            try:
                result = await vw.run_op(conn, self.vault, json.loads(self.history[-1]),
                                         caller_factory=lambda _tenant: self.caller)
            except Exception as exc:
                mapped = vw.as_application_error(exc)
                if mapped is None:
                    raise
                self.history.append(json.dumps([mapped.type, *mapped.details]))
                raise _Failure(mapped) from None
        self.history.append(json.dumps(result))
        return json.loads(self.history[-1])


def install(monkeypatch, store, vault, caller) -> FakeTemporal:
    """Route the api's dispatch to the in-process worker op (used by the T-8 route tests)."""
    from services.api import _vendor_oauth_dispatch as dispatch

    fake = FakeTemporal(store, vault, caller)

    async def _client():
        return fake

    monkeypatch.setattr(dispatch, "_temporal_client", _client)
    return fake


def test_routes_reach_the_gateway_only_through_the_worker():
    """No api module imports a gateway step: start/complete/disconnect and the external
    refresh are dispatched (AD-ORCH-1)."""
    from pathlib import Path

    api = Path(vw.__file__).resolve().parents[2] / "api"
    oauth = (api / "routes_vendor_oauth.py").read_text()
    for step in ("start_connect", "complete_connect", "import disconnect", "gateway_caller"):
        assert step not in oauth, step
    assert oauth.count("await run_op(") == 3
    servers = (api / "routes_mcp_servers.py").read_text()
    assert 'run_op("catalog_refresh"' in servers


def test_registered_names_match_the_workflow_literals():
    assert vw.vendor_oauth_op.__temporal_activity_definition.name == OP_ACTIVITY
    assert vw.vendor_oauth_refresh_tick.__temporal_activity_definition.name == REFRESH_ACTIVITY
    from services.runtime.vendor_oauth_workflow import VENDOR_OAUTH_WORKFLOWS

    names = {w.__temporal_workflow_definition.name for w in VENDOR_OAUTH_WORKFLOWS}
    assert names == {OP_WORKFLOW, REFRESH_WORKFLOW}


def test_worker_registers_the_vendor_workflows_and_activities():
    from pathlib import Path

    text = Path(vw.__file__).resolve().parents[1].joinpath("worker.py").read_text()
    assert "*VENDOR_OAUTH_WORKFLOWS]" in text and "*VENDOR_OAUTH_ACTIVITIES," in text


def test_a_refusal_comes_back_with_its_code(monkeypatch):
    from services.api import _vendor_oauth_dispatch as dispatch

    class Client:
        async def execute_workflow(self, *a, **kw):
            raise _Failure(vw.as_application_error(vo.VendorOAuthRefused("invalid_state", "hết")))

    async def _client():
        return Client()

    monkeypatch.setattr(dispatch, "_temporal_client", _client)
    with pytest.raises(vo.VendorOAuthRefused) as caught:
        asyncio.run(dispatch.run_op("complete", {"state": "x"}))
    assert caught.value.code == "invalid_state" and str(caught.value).endswith("hết")
    assert vw.as_application_error(vo.VendorOAuthRefused("x", "y")).non_retryable
    assert vw.as_application_error(vo.VendorOAuthRefused("x", "y")).type == REFUSED_TYPE


def test_temporal_down_is_a_configuration_refusal(monkeypatch):
    from services.api import _vendor_oauth_dispatch as dispatch

    async def _none():
        return None

    monkeypatch.setattr(dispatch, "_temporal_client", _none)
    with pytest.raises(vo.VendorOAuthRefused) as caught:
        asyncio.run(dispatch.run_op("start", {}))
    assert caught.value.code == "gateway_not_wired"


def test_no_secret_crosses_temporal(monkeypatch, pg_store, pg_conn):
    from services.api import _vendor_oauth_dispatch as dispatch
    from services.tests.conftest import TestSessionVault

    flow._seed(pg_conn)
    vault, caller = TestSessionVault(), flow.Caller()
    fake = install(monkeypatch, pg_store, vault, caller)
    out = asyncio.run(dispatch.run_op("start", {
        "tenant_id": flow.TENANT, "owner_sub": flow.OWNER, "server_key": "zalo-oa",
        "environment": "ci", "portal_base": flow.PORTAL,
        "consent_text_version": vo.CONSENT_TEXT_VERSION, "label": "OA", "acting_tenant": None}))
    state = caller.calls[-1][1]["state"]
    assert vo.stash_callback(pg_conn, vault, server_key="zalo-oa", state=state,
                             code=flow.CODE, callback={}) == "pending"
    caller.answers["oauth_exchange_code"] = {"server_key": "zalo-oa",
                                             "accounts": [flow._account()]}
    done = asyncio.run(dispatch.run_op("complete", {"server_key": "zalo-oa",
                                                    "owner_sub": flow.OWNER, "state": state}))
    cred = done["connected"][0]["id"]
    caller.answers["oauth_revoke"] = {"revoked": True, "vendor_supported": True}
    gone = asyncio.run(dispatch.run_op("disconnect", {
        "tenant_id": flow.TENANT, "credential_id": cred, "actor": flow.OWNER,
        "is_admin": False, "acting_tenant": None}))
    assert out["authorize_url"] and gone["status"] == "revoked"
    # the code reached the gateway (exchange) and the token the revoke — never history
    assert caller.calls[1][1]["code"] == flow.CODE and caller.calls[2][2] == flow.ACCESS
    history = "\n".join(fake.history)
    for secret in flow.SECRETS:
        assert secret not in history
    assert "api_cred:" not in history and "verifier" not in history


def test_refresh_tick_is_a_ten_minute_schedule():
    from temporalio.client import ScheduleOverlapPolicy

    s = vw.build_refresh_schedule()
    assert s.spec.intervals[0].every.total_seconds() == 600
    assert s.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert s.action.workflow == REFRESH_WORKFLOW and s.action.id == "job:vendor-oauth-refresh:run"


def test_refresh_tick_without_due_rows_calls_no_gateway(pg_conn):
    from services.tests.conftest import TestSessionVault

    flow._seed(pg_conn)

    def _never(_tenant):
        raise AssertionError("no due row ⇒ no identity minted, no gateway call")

    assert asyncio.run(vw.refresh_tick(pg_conn, TestSessionVault(), caller_factory=_never)) == {
        "due": 0, "outcomes": {}, "failed": []}


def _tool(name: str, *, read: bool = True) -> dict:
    return {"name": name, "description": "d",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            "outputSchema": {"type": "object"},
            "annotations": {"readOnlyHint": read, "destructiveHint": not read}}


def test_external_refresh_registers_owner_secret_servers_and_skips_hidden_tools(
        monkeypatch, pg_conn):
    from services.runtime.tools import mcp_external_identity, mcp_wire
    from services.tests.conftest import TestSessionVault

    flow._seed(pg_conn)
    with pg_conn.cursor() as cur:  # the refresh, not the seed, must create these rows
        cur.execute("DELETE FROM mcp_servers WHERE server_key = 'meta-pages'")
    pg_conn.commit()
    asked = {}

    async def _list_tools(endpoint, *, token, timeout_s):
        asked.update(endpoint=endpoint, token=token)
        return [_tool("meta-pages_list_comments"), _tool("vendor-oauth_oauth_refresh", read=False)]

    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", EXT_URL)
    monkeypatch.setattr(mcp_wire, "list_tools", _list_tools)
    monkeypatch.setattr(mcp_external_identity, "external_bearer", lambda t: f"ext-jwt-{t}")
    out = asyncio.run(vw.run_op(pg_conn, TestSessionVault(), {
        "op": "catalog_refresh", "tenant_id": flow.TENANT, "actor": "admin.platform"}))
    assert asked == {"endpoint": EXT_URL, "token": f"ext-jwt-{flow.TENANT}"}
    assert len(out["upserted"]) == 1 and "meta-pages" in out["upserted"][0]
    assert any("hidden_target" in s["reason"] for s in out["skipped"])
    with pg_conn.cursor() as cur:
        cur.execute("SELECT server_key, token_strategy, zone, base_url, credential_headers "
                    "FROM mcp_servers WHERE tenant_id = %s AND server_key IN "
                    "('meta-pages', 'vendor-oauth')", (flow.TENANT,))
        rows = {r["server_key"]: r for r in cur.fetchall()}
    assert set(rows) == {"meta-pages"}
    row = rows["meta-pages"]
    assert (row["token_strategy"], row["zone"], row["base_url"]) == (
        "skill_owner_secret", "external", EXT_URL)
    assert row["credential_headers"] == {"X-Vendor-Token": "secret"}


def test_external_refresh_needs_its_own_url(monkeypatch, pg_conn):
    from services.runtime.tools import mcp_external_identity
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests.conftest import TestSessionVault

    flow._seed(pg_conn)
    monkeypatch.delenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", raising=False)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://internal.example.test/mcp")
    monkeypatch.setattr(mcp_external_identity, "external_bearer", lambda t: "jwt")
    with pytest.raises(McpCallError) as caught:
        asyncio.run(vw.run_op(pg_conn, TestSessionVault(), {
            "op": "catalog_refresh", "tenant_id": flow.TENANT, "actor": "a"}))
    assert caught.value.reason == "policy" and "VÙNG NGOÀI".lower() in str(caught.value).lower()
    err = vw.as_application_error(caught.value)
    assert err.type == vw.MCP_ERROR_TYPE and list(err.details)[0] == "policy"
