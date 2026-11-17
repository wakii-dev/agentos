"""MCP wire client (spec mcp-enablement R-3) — 2026-07-28 stateless JSON-RPC.

Every network test replaces ``http_gateway.fetch``, the ONE outbound door: if the wire
client ever opened a second HTTP path the stub would not be hit and these tests would
fail (or try real network), so they also prove "goes through http_gateway".
"""
from __future__ import annotations

import json

import httpx
import pytest

from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools import http_gateway, mcp_wire
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_client_hub import McpCallError

GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"


def _sse(obj: dict) -> bytes:
    return f"event: message\ndata: {json.dumps(obj)}\n\n".encode()


@pytest.fixture
def gateway(monkeypatch):
    """Scripted gateway: each call pops the next responder ``(request) -> result``."""
    calls: list[dict] = []
    script: list = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        req = {"method": method, "url": url, "cap": cap, "policy": policy,
               "headers": dict(headers or {}), "body": json_body}
        calls.append(req)
        responder = script.pop(0)
        return responder(req)

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    monkeypatch.setattr(mcp_wire, "_backoff", lambda attempt: 0)
    return calls, script


def _ok(result: dict, *, sse: bool = True):
    def responder(req):
        msg = {"jsonrpc": "2.0", "id": req["body"]["id"], "result": result}
        if sse:
            return HttpFetchResult(200, _sse(msg), content_type="text/event-stream")
        return HttpFetchResult(200, json.dumps(msg).encode(), content_type="application/json")
    return responder


# ── request shape (the 2026-07-28 contract) ──────────────────────────────────


def test_request_carries_stateless_headers_and_meta():
    body, headers = mcp_wire.build_request(
        "tools/call", {"name": "inside_leave_balance", "arguments": {"employee_id": "x"}},
        request_id=7, token="usertok")
    assert headers == {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/call",
        "Mcp-Name": "inside_leave_balance",
        "Authorization": "Bearer usertok",
    }
    meta = body["params"]["_meta"]
    assert meta["io.modelcontextprotocol/protocolVersion"] == headers["MCP-Protocol-Version"]
    assert "io.modelcontextprotocol/clientCapabilities" in meta
    assert meta["io.modelcontextprotocol/clientInfo"]["name"] == "agentos-mcp-hub"
    assert body["jsonrpc"] == "2.0" and body["id"] == 7
    assert "Mcp-Session-Id" not in headers  # stateless: no session


def test_missing_token_is_refused_before_any_network_call(gateway):
    calls, _ = gateway
    with pytest.raises(McpCallError) as err:
        mcp_wire.build_request("tools/list", {}, request_id=1, token="")
    assert err.value.reason == "auth"
    assert calls == []


def test_anonymous_ok_sends_no_authorization_header():
    """#2244: a caller that wants the gateway's own 401 (``item_actor_sso`` with no bearer)
    gets a request with NO Authorization header — never an empty ``Bearer``."""
    _, headers = mcp_wire.build_request("tools/list", {}, request_id=1, token="",
                                        anonymous_ok=True)
    assert "Authorization" not in headers
    _, headers = mcp_wire.build_request("tools/list", {}, request_id=1, token="t",
                                        anonymous_ok=True)
    assert headers["Authorization"] == "Bearer t"


def test_non_ascii_tool_name_is_refused_not_guessed():
    with pytest.raises(McpCallError) as err:
        mcp_wire.build_request("tools/call", {"name": "inside_ngày"}, request_id=1, token="t")
    assert err.value.reason == "policy"


# ── response parsing: JSON and SSE ───────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("sse", [True, False])
async def test_both_json_and_sse_bodies_are_understood(gateway, sse):
    calls, script = gateway
    script.append(_ok({"tools": [{"name": "inside_x", "inputSchema": {}}]}, sse=sse))
    tools = await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    assert [t["name"] for t in tools] == ["inside_x"]
    assert calls[0]["method"] == "POST" and calls[0]["url"] == GW


def test_sse_skips_notifications_and_other_ids():
    body = (b'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
            b'data: {"jsonrpc":"2.0","id":9,"result":{"a":1}}\n\n'
            b'data: {"jsonrpc":"2.0","id":5,"result":{"b":2}}\n\n')
    assert mcp_wire.parse_rpc_body(body, "text/event-stream", request_id=5) == {"b": 2}


def test_no_matching_response_fails_loud():
    with pytest.raises(McpCallError) as err:
        mcp_wire.parse_rpc_body(b"", "text/event-stream", request_id=1)
    assert err.value.reason == "schema"


def test_jsonrpc_error_carries_its_code():
    body = json.dumps({"jsonrpc": "2.0", "id": 3,
                       "error": {"code": -32022, "message": "unsupported"}}).encode()
    with pytest.raises(McpCallError) as err:
        mcp_wire.parse_rpc_body(body, "application/json", request_id=3)
    assert err.value.reason == "http" and "-32022" in str(err.value)


@pytest.mark.asyncio
async def test_pagination_follows_next_cursor(gateway):
    calls, script = gateway
    script.append(_ok({"tools": [{"name": "a_1"}], "nextCursor": "c2"}))
    script.append(_ok({"tools": [{"name": "a_2"}]}))
    tools = await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    assert [t["name"] for t in tools] == ["a_1", "a_2"]
    assert calls[1]["body"]["params"]["cursor"] == "c2"


# ── status mapping + SSRF pin ────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_gateway_auth_refusal_maps_to_auth(gateway, status):
    _, script = gateway
    script.append(lambda req: HttpFetchResult(status, b"authentication failure",
                                              content_type="text/plain"))
    with pytest.raises(McpCallError) as err:
        await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    assert err.value.reason == "auth"


# ── the gateway's stated refusal reason (#1806) ─────────────────────────────

_JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ1c2VyLTEyMyJ9.c2lnbmF0dXJlLXZhbHVl"


async def _refusal(gateway, result: HttpFetchResult, *, token: str = "t") -> McpCallError:
    _, script = gateway
    script.append(lambda req: result)
    with pytest.raises(McpCallError) as err:
        await mcp_wire.list_tools(GW, token=token, timeout_s=5)
    return err.value


@pytest.mark.asyncio
async def test_403_header_reason_reaches_the_message(gateway):
    exc = await _refusal(gateway, HttpFetchResult(
        403, b'{"error":"forbidden","reason":"ignored, header wins"}',
        content_type="application/json",
        headers={"X-Authz-Reason": "UC-LC-001 not allowed on tools ict-order-read"}))
    assert str(exc) == ("Cổng MCP từ chối thông tin đăng nhập (HTTP 403). Lý do từ cổng: "
                        "UC-LC-001 not allowed on tools ict-order-read")
    assert (exc.reason, exc.code) == ("auth", mcp_wire.GATEWAY_FORBIDDEN)
    assert exc.gateway_reason == "UC-LC-001 not allowed on tools ict-order-read"


@pytest.mark.asyncio
async def test_403_json_body_reason_without_header(gateway):
    body = (b'{"error":"forbidden","reason":"token has no use_case and client agentos-web'
            b' is not registered in a use case"}')
    exc = await _refusal(gateway, HttpFetchResult(403, body, content_type="application/json"))
    assert str(exc).endswith("Lý do từ cổng: token has no use_case and client agentos-web "
                             "is not registered in a use case")
    assert exc.reason == "auth"


@pytest.mark.asyncio
async def test_json_body_error_is_the_fallback_when_no_reason(gateway):
    exc = await _refusal(gateway, HttpFetchResult(
        403, b'{"error":"token exchange failed"}', content_type="application/json"))
    assert exc.gateway_reason == "token exchange failed"


@pytest.mark.asyncio
async def test_401_jwt_plugin_text_body(gateway):
    exc = await _refusal(gateway, HttpFetchResult(
        401, b"Jwt is missing\n", content_type="text/plain",
        headers={"www-authenticate": 'Bearer realm="https://gw"'}))
    assert str(exc) == ("Cổng MCP từ chối thông tin đăng nhập (HTTP 401). "
                        "Lý do từ cổng: Jwt is missing")
    assert (exc.reason, exc.code) == ("auth", mcp_wire.GATEWAY_UNAUTHENTICATED)


@pytest.mark.asyncio
async def test_reason_with_a_jwt_or_the_callers_token_is_masked(gateway):
    token = "caller-opaque-token-value-1234567890"
    exc = await _refusal(gateway, HttpFetchResult(
        403, b"", headers={"x-authz-reason": f"bad bearer {_JWT} for {token}\r\nx: y"}),
        token=token)
    assert _JWT not in str(exc) and token not in str(exc) and "eyJ" not in str(exc)
    assert exc.gateway_reason == "bad bearer [đã ẩn] for [đã ẩn] x: y"


@pytest.mark.asyncio
async def test_very_long_reason_is_capped_to_one_line(gateway):
    from services.runtime.tools.mcp_gateway_deny import REASON_MAX_CHARS
    exc = await _refusal(gateway, HttpFetchResult(
        403, b"", headers={"x-authz-reason": "x" * 5000 + "\n" + "y" * 50}))
    assert len(exc.gateway_reason) == REASON_MAX_CHARS
    assert exc.gateway_reason.endswith("…") and "\n" not in str(exc)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,body,ctype", [
    (403, b"", None),
    (403, b"<html>forbidden</html>", "text/html"),   # only a 401 reads a text body
    (401, b"x" * 2000, "text/plain"),                # not a one-line reason
    (401, b'{"other": 1}', "application/json"),
])
async def test_no_reason_keeps_the_old_message_byte_for_byte(gateway, status, body, ctype):
    exc = await _refusal(gateway, HttpFetchResult(status, body, content_type=ctype))
    assert str(exc) == f"Cổng MCP từ chối thông tin đăng nhập (HTTP {status})."
    assert exc.reason == "auth" and exc.gateway_reason == ""


@pytest.mark.asyncio
async def test_other_4xx_carries_the_reason_but_stays_http(gateway):
    exc = await _refusal(gateway, HttpFetchResult(
        429, b'{"reason":"rate limited for UC-LC-001"}', content_type="application/json"))
    assert str(exc) == "Cổng MCP trả mã lỗi 429. Lý do từ cổng: rate limited for UC-LC-001"
    assert exc.reason == "http"


@pytest.mark.asyncio
async def test_5xx_message_is_unchanged(gateway):
    exc = await _refusal(gateway, HttpFetchResult(
        500, b'{"reason":"internal detail"}', content_type="application/json"))
    assert str(exc) == "Cổng MCP trả mã lỗi 500." and exc.gateway_reason == ""


@pytest.mark.asyncio
async def test_egress_is_pinned_to_the_gateway_host(gateway):
    calls, script = gateway
    script.append(_ok({"tools": []}))
    await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    policy = calls[0]["policy"]
    host = "agentos-mcp-gateway.agentos.svc.cluster.local"
    assert policy.redirect == "reject"
    assert policy.allowed_hosts == frozenset({host}) == policy.trusted_hosts


# ── retry: repeatable only, transport faults / 5xx only ──────────────────────


def _transport_fault(req):
    raise ApiFetchError("connect failed") from httpx.ConnectError("boom")


@pytest.mark.asyncio
async def test_repeatable_request_retries_transport_fault_then_succeeds(gateway):
    calls, script = gateway
    script.extend([_transport_fault, _ok({"tools": []})])
    assert await mcp_wire.list_tools(GW, token="t", timeout_s=5) == []
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_write_tool_call_is_never_retried(gateway):
    calls, script = gateway
    script.extend([_transport_fault, _ok({"structuredContent": {"ok": True}})])
    with pytest.raises(McpCallError):
        await mcp_wire.call_tool(GW, "ssc_ticket_create", {}, token="t", timeout_s=5,
                                 repeatable=False)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_503_is_retried_but_bounded(gateway):
    calls, script = gateway
    script.extend([lambda r: HttpFetchResult(503, b"")] * (mcp_wire.MAX_RETRIES + 1))
    with pytest.raises(McpCallError) as err:
        await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    assert err.value.reason == "http"
    assert len(calls) == mcp_wire.MAX_RETRIES + 1


@pytest.mark.asyncio
async def test_oversize_answer_is_not_retried(gateway):
    calls, script = gateway

    def _oversize(req):
        raise ApiFetchError("too big", reason="oversize")

    script.extend([_oversize, _ok({"tools": []})])
    with pytest.raises(McpCallError):
        await mcp_wire.list_tools(GW, token="t", timeout_s=5)
    assert len(calls) == 1


# ── tools/call result → output object ────────────────────────────────────────


def test_structured_content_is_preferred():
    out = mcp_wire.tool_output(
        {"content": [{"type": "text", "text": '{"x": 1}'}], "structuredContent": {"x": 2}},
        qualified="a_b")
    assert out == {"x": 2}


def test_text_json_is_the_fallback():
    assert mcp_wire.tool_output({"content": [{"type": "text", "text": '{"x": 1}'}]},
                                qualified="a_b") == {"x": 1}


def test_is_error_result_fails_loud_with_the_tool_text():
    with pytest.raises(McpCallError) as err:
        mcp_wire.tool_output({"isError": True, "content": [{"type": "text", "text": "nope"}]},
                             qualified="a_b")
    assert err.value.reason == "http" and "nope" in str(err.value)


def test_gateway_names_round_trip():
    assert mcp_wire.gateway_tool_name("inside", "leave_balance") == "inside_leave_balance"
    assert mcp_wire.split_gateway_name("inside_leave_balance") == ("inside", "leave_balance")
    assert mcp_wire.split_gateway_name("noprefix") is None


# ── contract-shaped tool errors (TD-0647) ────────────────────────────────────


def _tool_error(code: str, retryable: bool | None) -> dict:
    meta: dict = {"code": code}
    if retryable is not None:
        meta["retryable"] = retryable
    return {"isError": True, "content": [{"type": "text", "text": "upstream said no"}],
            "_meta": {mcp_wire.ERROR_META_KEY: meta}}


def test_upstream_unauthorized_code_maps_to_auth():
    with pytest.raises(McpCallError) as err:
        mcp_wire.tool_output(_tool_error("upstream_unauthorized", False), qualified="a_b")
    assert err.value.reason == "auth" and err.value.retryable is False


def test_every_sdk_error_code_maps_into_the_bounded_reasons():
    from services.runtime.tools.mcp_client_hub import CALL_REASONS

    assert len(mcp_wire.TOOL_ERROR_REASONS) == 10
    assert set(mcp_wire.TOOL_ERROR_REASONS.values()) <= set(CALL_REASONS)
    with pytest.raises(McpCallError) as err:
        mcp_wire.tool_output(_tool_error("upstream_timeout", True), qualified="a_b")
    assert err.value.reason == "timeout" and err.value.retryable is True


def test_unknown_code_or_garbled_retryable_never_retries():
    with pytest.raises(McpCallError) as err:
        mcp_wire.tool_output(_tool_error("made_up", "yes"), qualified="a_b")  # type: ignore[arg-type]
    assert err.value.reason == "http" and err.value.retryable is False


def _policy(effects: str):
    from services.runtime.tools.mcp_policy import McpToolPolicy

    return McpToolPolicy(
        tenant_id="t", server_key="inside", tool_name="leave_balance", base_url="http://x",
        token_strategy="user", timeout_s=5, input_schema={"type": "object"},
        output_schema={}, effects=effects, delegation_level="L0",
        tool_delegation_level="L0", idempotency="none", policy_revision="r")


def _dial(gateway, monkeypatch, effects: str, results: list[dict]):
    import asyncio

    from services.runtime.tools import mcp_client_hub

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    calls, script = gateway
    script.extend(_ok(r) for r in results)
    coro = mcp_client_hub._dial(_policy(effects), {}, token="usertok", idempotency_key=None)
    return calls, asyncio.run(coro)


def test_hub_does_not_retry_a_tool_error_marked_not_retryable(gateway, monkeypatch):
    with pytest.raises(McpCallError) as err:
        _dial(gateway, monkeypatch, "read",
              [_tool_error("not_found", False), {"structuredContent": {"x": 1}}])
    assert err.value.reason == "http"
    assert len(gateway[0]) == 1  # exactly one tools/call on the wire


def test_hub_retries_a_read_tool_error_marked_retryable(gateway, monkeypatch):
    calls, (out, status) = _dial(gateway, monkeypatch, "read",
                                 [_tool_error("upstream_unavailable", True),
                                  {"structuredContent": {"x": 1}}])
    assert out == {"x": 1} and status == 200 and len(calls) == 2


def test_hub_never_retries_a_write_even_when_retryable(gateway, monkeypatch):
    with pytest.raises(McpCallError):
        _dial(gateway, monkeypatch, "write",
              [_tool_error("upstream_unavailable", True), {"structuredContent": {"x": 1}}])
    assert len(gateway[0]) == 1
