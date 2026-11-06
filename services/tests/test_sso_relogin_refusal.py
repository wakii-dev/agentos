"""#1877 — a company sign-in the gateway could not use tells the person how to resolve it.

aegis answers 403 ``token exchange failed`` when it cannot read or use the company token
Keycloak stored at login (run_8ca3dffeb0af48e7). On a ``token_strategy="user"`` server the
step must end with the sign-in sentence, not the gateway's text, and must not be retried.
Every other refusal keeps its own reading.

Offline (no PG): the real hub + wire over a scripted ``http_gateway.fetch``; a scripted
connection stands in for ``mcp_servers``. Red when ``stale_sign_in_refusal`` leaves the hub.
"""
from __future__ import annotations

import base64
import json
from contextlib import contextmanager

import pytest

from services.runtime.intent.slot_derive_spec import READ_ACCOUNT, failure_kind
from services.runtime.intent.slot_options import load_failure_reason
from services.runtime.tools import http_gateway, mcp_client_hub, mcp_requester_identity as rid
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_policy import McpToolPolicy

_CLAIMS = {"sub": "u-1", "identity_provider": "frt-identity"}
_BEARER = ".".join(base64.urlsafe_b64encode(p).decode().rstrip("=") for p in (
    b'{"alg":"none"}', json.dumps(_CLAIMS).encode(), b"bearer-signature-value"))
_BARE = {"error": "forbidden", "reason": "token exchange failed"}


class _Cursor:
    def execute(self, _sql: str, _params: tuple) -> None:
        pass

    def fetchall(self) -> list[dict]:
        return [{"server_key": "ict-order-read", "name": "ICT — tra cứu đơn"}]


class _Conn:
    @contextmanager
    def cursor(self, **_kw):
        yield _Cursor()


def _policy(**over) -> McpToolPolicy:
    fields = {
        "tenant_id": "fpt_shop", "server_key": "ict-order-read", "tool_name": "getOrder",
        "base_url": "https://aegis.test/mcp/ict-order-read", "token_strategy": "user",
        "timeout_s": 5, "input_schema": {"type": "object"}, "output_schema": {},
        "effects": "read", "delegation_level": "L1", "tool_delegation_level": "L1",
        "idempotency": "none", "policy_revision": "r1", "transport": "aegis",
    }
    return McpToolPolicy(**{**fields, **over})


@pytest.fixture
def hub(monkeypatch):
    """``call(policy, status, body)`` — one real hub call answered by that gateway refusal."""
    monkeypatch.setattr(rid, "_provider_labels", lambda _t: ["FRT ID - FPTShop",
                                                             "FRT ID - Long Châu"])
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    sent: list[str] = []

    async def call(policy: McpToolPolicy, status: int, body: dict) -> McpCallError:
        async def _fetch(_client, _method, _url, **kw):
            sent.append(kw["headers"]["Authorization"])
            return HttpFetchResult(status, json.dumps(body).encode(),
                                   content_type="application/json")

        monkeypatch.setattr(http_gateway, "fetch", _fetch)
        monkeypatch.setattr(mcp_client_hub, "resolve_tool_policy", lambda *_a, **_k: policy)
        monkeypatch.setattr(mcp_client_hub, "with_usage_strategy", lambda _c, p, **_k: p)
        with pytest.raises(McpCallError) as err:
            await mcp_client_hub.call_tool(
                _Conn(), tenant_id=policy.tenant_id, server_key=policy.server_key,
                tool_name=policy.tool_name, arguments={}, principal_token=_BEARER,
                principal_sub="u-1")
        return err.value

    call.sent = sent
    return call


@pytest.mark.asyncio
async def test_bare_exchange_refusal_tells_the_person_how_to_resolve_it(hub) -> None:
    exc = await hub(_policy(), 403, _BARE)
    assert exc.reason == rid.REASON_SSO_RELOGIN
    assert getattr(exc, "final", False) is True  # the activity must not retry it
    text = str(exc)
    assert text.startswith("ICT — tra cứu đơn chưa nhận được phiên đăng nhập công ty")
    assert "anh chị đăng xuất rồi đăng nhập lại" in text.lower()
    assert "«FRT ID - FPTShop» hoặc «FRT ID - Long Châu»" in text
    assert "chạy lại" in text
    assert "báo quản trị" in text  # a sign-in does not fix every cause of this refusal


@pytest.mark.asyncio
async def test_nothing_of_the_token_or_the_gateway_reaches_the_sentence(hub) -> None:
    exc = await hub(_policy(), 403, _BARE)
    text = str(exc)
    assert hub.sent == [f"Bearer {_BEARER}"]  # the call really presented the bearer
    for part in _BEARER.split("."):
        assert part not in text
    assert "token exchange" not in text and "HTTP 403" not in text
    assert "ict-order-read" not in text  # the machine key either (#1711)
    assert exc.gateway_reason == "token exchange failed"  # kept for the log line


@pytest.mark.asyncio
async def test_gateway_header_form_is_classified_too(hub, monkeypatch) -> None:
    """authz-svc states it in ``x-authz-reason`` as well; the header is read first (#1806)."""
    policy = _policy()

    async def _fetch(_client, _method, _url, **_kw):
        return HttpFetchResult(403, b"", content_type="text/plain",
                               headers={"X-Authz-Reason": "Token Exchange Failed "})

    monkeypatch.setattr(http_gateway, "fetch", _fetch)
    monkeypatch.setattr(mcp_client_hub, "resolve_tool_policy", lambda *_a, **_k: policy)
    monkeypatch.setattr(mcp_client_hub, "with_usage_strategy", lambda _c, p, **_k: p)
    with pytest.raises(McpCallError) as err:
        await mcp_client_hub.call_tool(
            _Conn(), tenant_id="fpt_shop", server_key=policy.server_key,
            tool_name=policy.tool_name, arguments={}, principal_token=_BEARER)
    assert err.value.reason == rid.REASON_SSO_RELOGIN


@pytest.mark.parametrize("status, body", [
    # a missing PAT: the gateway named the cause, and signing in again cannot fix it
    (403, {"error": "forbidden",
           "reason": "token exchange failed: client_pat_missing: x-jira-token"}),
    (403, {"error": "forbidden", "reason": "UC-LC-001 not allowed on tools ict-order-read"}),
    (403, {"error": "forbidden"}),
    (401, {"error": "token exchange failed"}),  # 401 = the bearer, never this refusal
], ids=["client-pat", "use-case", "no-reason", "401"])
@pytest.mark.asyncio
async def test_every_other_refusal_keeps_its_own_reading(hub, status, body) -> None:
    exc = await hub(_policy(), status, body)
    assert exc.reason == "auth"
    assert str(exc).startswith(f"Cổng MCP từ chối thông tin đăng nhập (HTTP {status}).")
    assert not getattr(exc, "final", False)


def _gateway_403() -> McpCallError:
    return McpCallError("Cổng MCP từ chối thông tin đăng nhập (HTTP 403).", reason="auth",
                        code="forbidden", gateway_reason="token exchange failed")


@pytest.mark.parametrize("over", [
    {"transport": None},  # not the company gateway: its words mean nothing here
    {"zone": "external"},
    {"token_strategy": "runner_pat"},  # the bearer is not what this server authorises
    {"token_strategy": "skill_owner_secret"},
], ids=["no-aegis", "external", "runner-pat", "owner-secret"])
def test_only_a_user_call_on_the_company_gateway_is_classified(over) -> None:
    exc = _gateway_403()
    assert rid.stale_sign_in_refusal(exc, _Conn(), _policy(**over)) is exc


def test_classification_is_generic_across_user_servers(monkeypatch) -> None:
    """No server is named in the rule: the sentence follows the server's display name."""
    monkeypatch.setattr(rid, "_provider_labels", lambda _t: [])
    got = rid.stale_sign_in_refusal(_gateway_403(), None, _policy(server_key="ict-payment-read"))
    assert got.reason == rid.REASON_SSO_RELOGIN
    assert str(got).startswith("Hệ thống công ty chưa nhận được")  # no name ⇒ never the key
    assert "bằng tài khoản công ty" in str(got)


@pytest.mark.parametrize("reason", sorted(rid.SIGN_IN_REASONS))
def test_every_read_door_keeps_the_sign_in_sentence(reason) -> None:
    exc = McpCallError("Câu đăng nhập lại.", reason=reason)
    assert load_failure_reason(exc, "Loại phép") == "Câu đăng nhập lại."
    assert failure_kind(exc) == READ_ACCOUNT


def test_reasons_are_in_the_hubs_bounded_vocabulary() -> None:
    assert rid.SIGN_IN_REASONS <= set(mcp_client_hub.CALL_REASONS)
