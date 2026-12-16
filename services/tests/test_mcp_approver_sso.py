"""ADR-0111 / spec ams-sr-05-1-go-live R-2 — ``approver_sso``: a step behind a human
approval calls the system with the APPROVER's live SSO bearer; a read with no gate acts as
the requester (``user``); a write with no human gate, or an auto-approved gate, is refused;
an absent/expired approver session is a wait for THAT approver, never another identity.

Pure unit tests (no PostgreSQL): the DB / vault readers are replaced at their module seam
(``approver_of``, ``actor_access_token``, ``load_approver_token``, ``guard_session``). The
DB-backed park/refill path is the one ``approver_pat`` already uses (``refill_waits``,
``test_mcp_person_session``) and is exercised on EKS (spec T-10).
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass

import pytest

from services.runtime.tools import (
    mcp_actor_token_refresh, mcp_person_pat, mcp_person_pat_home, mcp_user_token,
)
from services.runtime.tools.mcp_approver_sso import (
    APPROVER_SSO, approver_sso_identity, refused_for_approver_sso,
)
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_gateway_deny import GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED
from services.runtime.tools.mcp_person_session import PersonSessionExpired, wait_source
from services.runtime.tools.mcp_schema_ddl import TOKEN_STRATEGIES

RUN, STEP, APPROVAL = "run_ap1", "s04c_update_dsms_shop", "ap_1"
USAGE = {"run_id": RUN, "usage_id": STEP, "workflow_id": "wf_x"}


@dataclass(frozen=True)
class Policy:
    """The fields of ``McpToolPolicy`` the strategy reads (a dataclass: ``replace`` works)."""
    token_strategy: str = APPROVER_SSO
    server_key: str = "dsms-shop-write"
    tool_name: str = "updateDsmsShop"
    tenant_id: str = "long_chau"
    transport: str = "aegis"
    zone: str = "internal"
    write: bool = True

    @property
    def is_write(self) -> bool:
        return self.write


def _jwt(*, exp_in: int = 600, idp: str | None = "frt-identity-lc", sub: str = "x") -> str:
    def enc(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    claims = {"exp": int(time.time()) + exp_in, "sub": sub}
    if idp:
        claims["identity_provider"] = idp
    return f"{enc({'alg': 'none'})}.{enc(claims)}.sig"


@pytest.fixture
def seams(monkeypatch):
    """Replace every reader; ``state`` tells what each returns."""
    state = {"gate": {"approval_id": APPROVAL, "decided_by": "ams.approver", "auto": False},
             "minted": _jwt(sub="ams.approver"), "slot": None, "mint_error": None,
             "minted_for": [], "slot_for": []}

    def approver_of(conn, *, run_id, step_id):
        assert (run_id, step_id) == (RUN, STEP)
        return state["gate"]

    def mint(vault, *, tenant_id, person):
        state["minted_for"].append(person)
        if state["mint_error"]:
            raise state["mint_error"]
        return state["minted"]

    def slot(vault, *, tenant_id, run_id, approval_id, worker_id=None):
        state["slot_for"].append((run_id, approval_id))
        return state["slot"]

    monkeypatch.setattr(mcp_person_pat, "approver_of", approver_of)
    monkeypatch.setattr(mcp_actor_token_refresh, "actor_access_token", mint)
    monkeypatch.setattr(mcp_user_token, "load_approver_token", slot)
    monkeypatch.setattr(mcp_person_pat_home, "guard_session", lambda *a, **k: None)
    return state


def _call(policy=None, *, principal="requester.jwt", usage=None):
    return approver_sso_identity(policy or Policy(), principal_token=principal,
                                 principal_sub="requester", vault=object(), conn=object(),
                                 usage=usage if usage is not None else dict(USAGE))


def test_the_strategy_is_in_the_one_vocabulary():
    assert APPROVER_SSO in TOKEN_STRATEGIES


def test_a_gated_write_presents_the_approvers_own_minted_bearer(seams):
    identity = _call()
    assert identity == CallIdentity(kind="user", sub="ams.approver", token=seams["minted"])
    assert seams["minted_for"] == ["ams.approver"]  # never the requester's
    assert identity.token != "requester.jwt"


def test_no_refresh_token_falls_back_to_the_decide_time_slot_of_that_approval(seams):
    seams["minted"], seams["slot"] = None, _jwt(sub="ams.approver")
    assert _call().token == seams["slot"]
    assert seams["slot_for"] == [(RUN, APPROVAL)]


@pytest.mark.parametrize("minted,slot", [(None, None), (_jwt(exp_in=-60), None),
                                         (None, _jwt(exp_in=-60))])
def test_absent_or_expired_approver_session_waits_for_that_approver(seams, minted, slot):
    seams["minted"], seams["slot"] = minted, slot
    with pytest.raises(PersonSessionExpired) as caught:
        _call()
    assert caught.value.person == "ams.approver" and caught.value.approval_id == APPROVAL
    assert caught.value.source == wait_source(APPROVAL)  # the approver slot, not the runner's


def test_an_idp_outage_with_no_live_slot_is_retryable_not_a_sign_in_wait(seams):
    seams["mint_error"] = McpCallError("Keycloak down", reason="timeout", retryable=True)
    with pytest.raises(McpCallError) as caught:
        _call()
    assert not isinstance(caught.value, PersonSessionExpired) and caught.value.retryable


def test_an_idp_outage_with_a_live_slot_still_serves(seams):
    seams["mint_error"] = McpCallError("Keycloak down", reason="timeout", retryable=True)
    seams["slot"] = _jwt(sub="ams.approver")
    assert _call().token == seams["slot"]


def test_a_write_with_no_human_gate_is_refused_before_the_network(seams):
    seams["gate"] = None
    with pytest.raises(McpCallError) as caught:
        _call()
    assert caught.value.reason == "not_permitted" and getattr(caught.value, "final", False)
    assert seams["minted_for"] == []


def test_an_auto_approved_gate_is_refused_never_a_platform_identity(seams):
    seams["gate"] = {"approval_id": APPROVAL, "decided_by": "rule.owner", "auto": True}
    with pytest.raises(McpCallError) as caught:
        _call()
    assert caught.value.reason == "not_permitted" and seams["minted_for"] == []


def test_a_read_with_no_gate_acts_as_the_requester_like_user(seams):
    seams["gate"] = None
    token = _jwt(sub="requester")
    identity = _call(Policy(server_key="dsms-shop-read", tool_name="findDsmsShop", write=False),
                     principal=token)
    assert identity == CallIdentity(kind="user", sub="requester", token=token)


def test_a_read_with_no_gate_keeps_the_company_sign_in_rule_of_user(seams, monkeypatch):
    from services.runtime.tools import mcp_requester_identity as req

    seams["gate"] = None
    monkeypatch.setattr(req, "server_display_names", lambda *a, **k: ["DSMS"])
    monkeypatch.setattr(req, "sso_required_message", lambda *a, **k: "đăng nhập SSO")
    with pytest.raises(McpCallError) as caught:
        _call(Policy(write=False), principal=_jwt(idp=None))
    assert caught.value.reason == req.REASON_SSO_REQUIRED


# ── refusal mapping ──────────────────────────────────────────────────────────

@pytest.fixture
def labels(monkeypatch):
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda *a, **k: "dsms")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda *a, **k: "DSMS")


APPROVER = CallIdentity(kind="user", sub="ams.approver", token="t")


def test_gateway_401_is_a_wait_for_the_approver(seams, labels):
    out = refused_for_approver_sso(
        McpCallError("401", reason="auth", code=GATEWAY_UNAUTHENTICATED), object(), Policy(),
        APPROVER, dict(USAGE))
    assert isinstance(out, PersonSessionExpired) and out.approval_id == APPROVAL
    assert (out.cause, out.wait_cause) == ("bearer", None)  # #3070: any live bearer clears it


def test_token_exchange_failed_is_a_relogin_wait_for_the_approver(seams, labels):
    exc = McpCallError("403", reason="not_permitted", code=GATEWAY_FORBIDDEN,
                       gateway_reason="token exchange failed")
    out = refused_for_approver_sso(exc, object(), Policy(), APPROVER, dict(USAGE))
    assert isinstance(out, PersonSessionExpired) and out.person == "ams.approver"
    assert "SSO" in str(out) and out.source == wait_source(APPROVAL)
    # #3070: same root as item_actor_sso — only a new company sign-in resumes this wait
    assert (out.cause, out.wait_cause) == ("broker_token", "broker_token")


def test_the_systems_own_403_is_final_naming_the_approver(seams, labels):
    exc = McpCallError("403", reason="not_permitted", code="upstream_forbidden")
    out = refused_for_approver_sso(exc, object(), Policy(), APPROVER, dict(USAGE))
    assert not isinstance(out, PersonSessionExpired) and getattr(out, "final", False)
    assert "ams.approver" in str(out) and out.code == "upstream_forbidden"


def test_the_systems_own_code_and_words_stay_beside_our_sentence(seams, labels):
    """Red when a caller that shows them (``folder_transfer``) can no longer read them."""
    exc = McpCallError(
        'kho.ghi báo lỗi: call failed, status: 403, response: {"errorCode":"FORBIDDEN",'
        '"message":"file đã tồn tại"}', reason="not_permitted", code="upstream_forbidden",
        upstream_code="403:FORBIDDEN")
    out = refused_for_approver_sso(exc, object(), Policy(), APPROVER, dict(USAGE))
    assert (out.upstream_code, out.system_words) == ("403:FORBIDDEN", "file đã tồn tại")
    assert "file đã tồn tại" not in str(out)


def test_other_strategies_and_reasons_pass_through_unchanged(seams, labels):
    exc = McpCallError("x", reason="auth", code=GATEWAY_UNAUTHENTICATED)
    assert refused_for_approver_sso(exc, object(), Policy(token_strategy="user"), APPROVER,
                                    dict(USAGE)) is exc
    timeout = McpCallError("t", reason="timeout")
    assert refused_for_approver_sso(timeout, object(), Policy(), APPROVER, dict(USAGE)) is timeout


def test_the_requesters_read_keeps_the_user_reading(seams, labels, monkeypatch):
    from services.runtime.tools import mcp_requester_identity as req

    seams["gate"] = None
    seen = []
    monkeypatch.setattr(req, "stale_sign_in_refusal",
                        lambda exc, conn, policy: seen.append(policy.token_strategy) or exc)
    exc = McpCallError("403", reason="not_permitted", code=GATEWAY_FORBIDDEN)
    assert refused_for_approver_sso(exc, object(), Policy(write=False), APPROVER,
                                    dict(USAGE)) is exc
    assert seen == ["user"]


def test_the_decide_door_vaults_the_approver_bearer_for_an_approver_sso_step(monkeypatch):
    """``gates_approver_step`` (the decide side) treats approver_sso like approver_pat."""
    from services.runtime.tools import mcp_credentials_resolve, mcp_external_call, mcp_gate

    monkeypatch.setattr(mcp_person_pat, "_one", lambda *a, **k: {
        "tenant_id": "long_chau", "workflow_id": "wf_x", "worker_id": "wk", "step_id": "s02"})
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategies",
                        lambda *a, **k: {"dsms-shop-write": APPROVER_SSO})
    monkeypatch.setattr(mcp_credentials_resolve, "definition_usages",
                        lambda d: [{"usage_id": STEP, "server_key": "dsms-shop-write"}])
    monkeypatch.setattr(mcp_external_call, "run_definition", lambda *a, **k: ({"steps": []}, None))
    monkeypatch.setattr(mcp_gate, "_gating_approvals", lambda steps, sid: [{"id": "s02"}])
    assert mcp_person_pat.gates_approver_step(object(), run_id=RUN, approval_id=APPROVAL)
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategies",
                        lambda *a, **k: {"dsms-shop-write": "user"})
    assert mcp_person_pat.gates_approver_step(object(), run_id=RUN, approval_id=APPROVAL) is None


def test_the_hub_dispatches_approver_sso_to_the_approver_identity(seams):
    """``mcp_client_hub._resolve_token`` routes the strategy here (not a 'policy' refusal)."""
    import asyncio

    from services.runtime.tools.mcp_client_hub import _resolve_token

    identity = asyncio.run(_resolve_token(Policy(), principal_token="requester.jwt",
                                          vault=object(), worker_id="wk", conn=object(),
                                          principal_sub="requester", usage=dict(USAGE)))
    assert identity.sub == "ams.approver" and identity.token == seams["minted"]


def test_the_user_strategy_still_presents_the_requester(seams):
    import asyncio

    from services.runtime.tools.mcp_client_hub import _resolve_token

    token = _jwt(sub="requester")
    identity = asyncio.run(_resolve_token(Policy(token_strategy="user"), principal_token=token,
                                          vault=None, worker_id=None, conn=object(),
                                          principal_sub="requester", usage=dict(USAGE)))
    assert identity == CallIdentity(kind="user", sub="requester", token=token)


def test_a_late_approval_waits_for_the_approver_and_resumes_with_their_new_sign_in(seams, monkeypatch):
    """R-2 / T-8 (golden "duyệt sau nhiều giờ, token hết hạn"), the whole park → sign-in → resume
    chain with the REAL refill (``mcp_person_session._refill_one``): the approver decided hours ago,
    their decide-time bearer has expired and no refresh token mints one ⇒ the write parks on THAT
    approval's wait; another person signing in refills nothing; the approver signing in refills the
    approver slot and the very same call then carries the approver's new bearer."""
    from services.runtime.tools import mcp_person_session

    slots: dict = {(RUN, APPROVAL): _jwt(exp_in=-6 * 3600, sub="ams.approver")}  # decided 6 h ago
    seams["minted"] = None  # no stored refresh token for the approver
    monkeypatch.setattr(mcp_user_token, "load_approver_token",
                        lambda vault, *, tenant_id, run_id, approval_id, worker_id=None:
                        slots.get((run_id, approval_id)))
    monkeypatch.setattr(mcp_user_token, "store_approver_token",
                        lambda vault, *, tenant_id, run_id, approval_id, token, actor, worker_id=None:
                        slots.__setitem__((run_id, approval_id), token))

    with pytest.raises(PersonSessionExpired) as parked:
        _call()
    assert parked.value.person == "ams.approver" and parked.value.source == wait_source(APPROVAL)
    wait = {"run_id": RUN, "step_id": STEP, "source_system": parked.value.source,
            "assignee": "ams.approver", "worker_id": None}

    fresh = _jwt(sub="ams.approver")
    assert not mcp_person_session._refill_one(object(), object(), wait, tenant_id="long_chau",
                                              person="requester", token=_jwt(sub="requester"))
    assert bearer_is_expired(slots[(RUN, APPROVAL)])  # nobody else's sign-in lands in the slot
    assert mcp_person_session._refill_one(object(), object(), wait, tenant_id="long_chau",
                                          person="ams.approver", token=fresh)
    identity = _call()
    assert identity == CallIdentity(kind="user", sub="ams.approver", token=fresh)


def bearer_is_expired(token: str) -> bool:
    from services.runtime.tools.mcp_person_session import bearer_expired

    return bearer_expired(token)


def test_an_approval_gating_an_approver_sso_write_is_never_decided_unattended(monkeypatch):
    """Review P2-7: an ``auto`` step policy on a card that gates an ``approver_sso`` write must
    leave the card to a person (an automatic decision has no sign-in to write with) — never
    auto-approve it and let the write be refused afterwards. Other cards keep auto-approving."""
    from services.runtime import approval_auto_rules as shared
    from services.runtime import approval_step_policy as sp

    definition = {"steps": [{"id": "s02", "type": "approval"}]}
    policy = {"id": 7, "mode": sp.AUTO, "flow_key": "wf_x", "set_by": "admin.ams",
              "step_fingerprint": sp.step_fingerprint(definition, "s02")}
    run = {"run_id": RUN, "tenant_id": "long_chau", "workflow_id": "wf_x"}
    gated: dict = {}
    monkeypatch.setattr(shared, "step_refusal", lambda d, s: None)
    monkeypatch.setattr(shared, "gated_strategy_servers",
                        lambda conn, *, strategy, **k: gated.get(strategy, []))
    monkeypatch.setattr(shared, "_approver_pat_servers", lambda conn, **k: [])
    monkeypatch.setattr(shared, "item_actor_refusal", lambda conn, **k: None)

    gated[APPROVER_SSO] = ["dsms-shop-write"]
    rule, outcome, audits = sp._decide(object(), object(), run=run, definition=definition,
                                       policy=policy, step_id="s02", planned_actions=[])
    assert (rule, outcome) == (None, "human_required")
    assert audits[0][1]["reason"] == APPROVER_SSO

    gated.clear()  # the same card without an approver_sso write still auto-approves
    rule, outcome, _ = sp._decide(object(), object(), run=run, definition=definition,
                                  policy=policy, step_id="s02", planned_actions=[])
    assert outcome == "auto_approved" and rule["enabled_by"] == "admin.ams"


def test_the_card_and_the_audit_name_the_approver_for_an_approver_sso_write(monkeypatch):
    """Review P2-8: the card row says the write acts as the approver, and a failed call is
    audited as acting as the approver (gated) or the requester (no gate)."""
    from contextlib import nullcontext

    from services.runtime.tools import approval_preview, mcp_credential_gate, mcp_credentials_resolve

    assert approval_preview._ACTOR_BY_STRATEGY[APPROVER_SSO] == "approver"

    class Conn:
        def cursor(self):
            return nullcontext(object())

    gate = {"approval_id": APPROVAL, "decided_by": "ams.approver", "auto": False}
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategy", lambda *a, **k: APPROVER_SSO)
    monkeypatch.setattr(mcp_person_pat, "approver_of", lambda conn, *, run_id, step_id: gate)

    def acting():
        return mcp_credential_gate.acting_identity(Conn(), tenant_id="long_chau",
                                                   server_key="dsms-shop-write", run_id=RUN,
                                                   requester="requester", step_id=STEP)

    assert acting() == {"token_strategy": APPROVER_SSO, "acting_as": "ams.approver"}
    gate = None  # a read before any approval acts as the requester (ADR-0111)
    assert acting()["acting_as"] == "requester"
