"""aegis names WHY it could not use a person's company sign-in (#3296): every strategy that
forwards that person's bearer asks them to sign in again, exactly when a sign-in helps.

| Test | Red when… |
|---|---|
| `test_a_sign_in_code_asks_the_person_to_sign_in` | a code reads as "this person has no right" |
| `test_a_code_a_sign_in_does_not_fix_stays_a_refusal` | a wait nobody can clear is opened |
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.tools import mcp_approver_sso, mcp_person_pat, mcp_requester_identity
from services.runtime.tools.mcp_gateway_deny import GATEWAY_FORBIDDEN, gateway_refusal
from services.runtime.tools.mcp_item_actor_sso import refused_for_item_actor
from services.runtime.tools.mcp_person_session import PersonSessionExpired

POLICY = {"tenant_id": "long_chau", "server_key": "kho", "tool_name": "ghi", "zone": "internal",
          "transport": "aegis", "is_write": True}
WHO = SimpleNamespace(sub="nguoi.duyet", token="x", kind="user")

SIGN_IN_HELPS = ["lc_sso_expired", "lc_sso_cross_tenant_expired", "lc_sso_no_token",
                 "lc_sso_not_jwt", "lc_sso_not_available", "lc_sso_wrong_tenant"]
SIGN_IN_DOES_NOT = ["lc_sso_wrong_issuer", "lc_sso_broker_failed", "lc_sso_forbidden",
                    "lc_sso_expired_soon", "client_pat_missing: x-jira-token"]


def _refused(strategy: str, code: str, *, header: bool):
    """The gateway's real answer (authz-svc ``app.ts``), read by that strategy."""
    said = f"token exchange failed: {code}"
    body = b'{"error":"forbidden","reason":"%s"}' % said.encode()
    exc = gateway_refusal(SimpleNamespace(
        status_code=403, content_type="application/json", body=b"" if header else body,
        headers={"x-authz-reason": said} if header else {}))
    assert (exc.code, exc.gateway_reason) == (GATEWAY_FORBIDDEN, said)
    policy = SimpleNamespace(**POLICY, token_strategy=strategy)
    if strategy == "item_actor_sso":
        return refused_for_item_actor(exc, None, policy, WHO)
    if strategy == "approver_sso":
        return mcp_approver_sso.refused_for_approver_sso(
            exc, None, policy, WHO, {"run_id": "r", "usage_id": "gui"})
    return mcp_requester_identity.stale_sign_in_refusal(exc, None, policy)


@pytest.fixture(autouse=True)
def _names(monkeypatch):
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **_: "kho")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **_: "Kho hồ sơ")
    monkeypatch.setattr(mcp_approver_sso, "_gate", lambda conn, usage: {
        "approval_id": "apr_1", "decided_by": WHO.sub, "auto": False})
    monkeypatch.setattr(mcp_requester_identity, "server_display_names",
                        lambda conn, **_: ["Kho hồ sơ"])
    monkeypatch.setattr(mcp_requester_identity, "sso_relogin_message",
                        lambda conn, names: "đăng nhập lại")


def _asks_to_sign_in(out) -> bool:
    return (isinstance(out, PersonSessionExpired)
            or out.reason == mcp_requester_identity.REASON_SSO_RELOGIN)


@pytest.mark.parametrize("header", [True, False], ids=["header", "body"])
@pytest.mark.parametrize("strategy", ["user", "item_actor_sso", "approver_sso"])
@pytest.mark.parametrize("code", SIGN_IN_HELPS)
def test_a_sign_in_code_asks_the_person_to_sign_in(strategy, code, header):
    assert _asks_to_sign_in(_refused(strategy, code, header=header))


@pytest.mark.parametrize("strategy", ["user", "item_actor_sso", "approver_sso"])
@pytest.mark.parametrize("code", SIGN_IN_DOES_NOT)
def test_a_code_a_sign_in_does_not_fix_stays_a_refusal(strategy, code):
    assert not _asks_to_sign_in(_refused(strategy, code, header=True))
