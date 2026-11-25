"""#2082 — a lookup failure must not read as a business conclusion (generic runtime tier).

CI E2E 2026-11-15 (SR-22.3): an ``item_actor_sso`` read failed (aegis 504 / the gateway could
not use the Monitor's stale company sign-in / the system's own 403) and the pack concluded
"order not found", because a for_each item failure carried only TEXT, and the stale sign-in
read as a final "Monitor … không có quyền". PG-free (``--noconftest`` safe). Red when reverted:

* R1 ``report[].reason`` + ``report[].code`` (bounded, from the typed failure; replay-safe)
    → ``test_fields_*``, ``test_call_codes_*``, ``test_activity_error_carries_*``,
      ``test_temporal_adapter_*``, ``test_dev_executor_reports_the_reason``
* the final refusal keeps WHO refused (``code``) → ``test_upstream_403_*``, ``…_r4_sentence``
* R2 gateway 403 "token exchange failed" on ``item_actor_sso`` ⇒ the person's session wait
    → ``test_unusable_sign_in_parks_for_that_person``, ``…_case_and_space``
* R2 the system's own 403 ⇒ neutral final sentence → ``test_upstream_403_is_neutral_and_final``
* one reason list for ``user`` too → ``test_user_strategy_still_reads_sso_relogin``
"""
from __future__ import annotations

import asyncio
import dataclasses
from types import SimpleNamespace

import pytest
from temporalio.api.failure.v1 import Failure
from temporalio.converter import DataConverter
from temporalio.exceptions import ActivityError, ApplicationError

from services.runtime import step_for_each as fe
from services.runtime.activities.mcp_call import OUTCOME_UNKNOWN, McpCallActivityError
from services.runtime.tools import mcp_person_pat
from services.runtime.tools.mcp_external_call import EGRESS_BLOCKED
from services.runtime.tools.mcp_client_hub import CALL_REASONS, CallIdentity, McpCallError
from services.runtime.tools.mcp_gateway_deny import (
    GATEWAY_FORBIDDEN,
    GATEWAY_UNAUTHENTICATED,
    gateway_cannot_use_sign_in,
    gateway_refusal,
)
from services.runtime.tools.mcp_item_actor_sso import ITEM_ACTOR_SSO, refused_for_item_actor
from services.runtime.tools.mcp_person_pat import PAT_MISSING_CODE
from services.runtime.tools.mcp_person_session import SESSION_EXPIRED_CODE, PersonSessionExpired
from services.runtime.tools.mcp_requester_identity import (
    REASON_SSO_RELOGIN,
    stale_sign_in_refusal,
)
from services.runtime.tools.mcp_wire import TOOL_ERROR_REASONS
from services.runtime.workflow_resolve import _resolve
from services.runtime.workflow_step_policy import (
    MCP_CALL_CODES,
    MCP_CALL_REASONS,
    item_error_fields,
)

MONITOR = "monitor.sub"
SYSTEM = "Hệ thống đơn hàng"
STEP = {"id": "s01", "type": "ai_generated", "for_each": {
    "over": "${s00.codes}", "as": "order", "on_item_error": "continue"}}
VARS = {"s00": {"codes": ["A1", "A2", "A3"]}}


# ── R1: report[].reason + report[].code ───────────────────────────────────────

def _wrapped(reason: str | None, code: str = "") -> ActivityError:
    """What ``workflow.execute_activity`` raises after the activity raised
    McpCallActivityError (details decoded by the failure converter)."""
    err = ActivityError("Activity task failed", scheduled_event_id=5, started_event_id=6,
                        identity="w", activity_type="mcp_call", activity_id="1",
                        retry_state=None)
    details = () if reason is None else ({"reason": reason, "code": code},)
    err.__cause__ = ApplicationError("Cổng MCP trả mã lỗi 504.", *details,
                                     type="McpCallActivityError", non_retryable=True)
    return err


def test_call_reasons_mirror_the_hub():  # named, not imported (workflow sandbox)
    assert MCP_CALL_REASONS == CALL_REASONS


def test_call_codes_mirror_every_code_the_hub_sets():
    assert set(MCP_CALL_CODES) == set(TOOL_ERROR_REASONS) | {
        GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED, SESSION_EXPIRED_CODE, PAT_MISSING_CODE,
        EGRESS_BLOCKED, OUTCOME_UNKNOWN}
    assert len(MCP_CALL_CODES) == len(set(MCP_CALL_CODES))


def test_fields_are_read_from_the_typed_failure_only():
    f = item_error_fields
    assert f(_wrapped("timeout")) == {"reason": "timeout"}  # no code: absent
    assert f(_wrapped("not_permitted", "upstream_forbidden")) == {
        "reason": "not_permitted", "code": "upstream_forbidden"}
    assert f(_wrapped("not_permitted", "forbidden")) == {"reason": "not_permitted",
                                                          "code": "forbidden"}
    assert f(_wrapped(None)) == {}  # older activity: no details
    assert f(_wrapped("made-up", "made-up")) == {}  # unbounded values: never surfaced
    assert f(_wrapped("http", "vendor_said_so")) == {"reason": "http"}  # unknown code dropped
    assert f(KeyError("timeout")) == {}  # not an MCP failure
    assert f(McpCallError("x", reason="http", code="upstream_unavailable")) == {
        "reason": "http", "code": "upstream_unavailable"}  # dev executor
    assert f(ApplicationError("x", {"reason": "http"}, type="SomethingElse")) == {}


def test_activity_error_carries_reason_and_code_across_temporal():
    """Red when ``McpCallActivityError`` stops putting them in the details: the attributes
    alone do not survive the failure converter."""
    conv = DataConverter.default
    failure = Failure()
    conv.failure_converter.to_failure(
        McpCallActivityError("x", reason="not_permitted", code="upstream_forbidden"),
        conv.payload_converter, failure)
    back = conv.failure_converter.from_failure(failure, conv.payload_converter)
    assert type(back) is ApplicationError and back.type == "McpCallActivityError"
    assert item_error_fields(back) == {"reason": "not_permitted", "code": "upstream_forbidden"}


def _children(*causes):
    it = iter(causes)

    async def child(c, scope):
        cause = next(it)
        if cause is None:
            return {"ok": True}, None
        raise cause
    return child


def test_fields_ride_beside_error_on_failed_rows_only():
    child = _children(_wrapped("not_permitted", "upstream_forbidden"), None, KeyError("k"))
    out, _ = asyncio.run(fe.run_items(STEP, dict(VARS), _resolve, child,
                                      reason_of=item_error_fields))
    rows = out["report"]
    assert rows[0]["status"] == "failed" and rows[0]["error"].startswith("McpCallActivityError")
    assert (rows[0]["reason"], rows[0]["code"]) == ("not_permitted", "upstream_forbidden")
    assert rows[1] == {"index": 1, "status": "succeeded"}
    assert rows[2]["status"] == "failed" and not {"reason", "code"} & set(rows[2])  # non-MCP


class _Host:
    async def _execute_step(self, step, vars_, outputs, **kw):
        raise _wrapped("http", "upstream_unavailable")


@pytest.fixture()
def patches(monkeypatch):
    from temporalio import workflow

    state = {"on": {fe.ITEM_CAUSE_PATCH, fe.ITEM_REASON_PATCH}}

    async def execute_activity(name, *, args, **kw):
        return None

    monkeypatch.setattr(workflow, "patched", lambda pid: pid in state["on"])
    monkeypatch.setattr(workflow, "execute_activity", execute_activity)
    return state


def _temporal_rows() -> list[dict]:
    outputs: dict = {}
    asyncio.run(fe.run_on_temporal(_Host(), STEP, dict(VARS), outputs, resolve=_resolve,
                                   run_id="r1"))
    return outputs["s01"]["report"]


def test_temporal_adapter_reports_the_fields_on_a_new_run(patches):
    assert [(r.get("reason"), r.get("code")) for r in _temporal_rows()] == [
        ("http", "upstream_unavailable")] * 3


def test_temporal_adapter_replays_an_older_run_without_it(patches):
    patches["on"] = {fe.ITEM_CAUSE_PATCH}  # history recorded before #2082
    assert all(not {"reason", "code"} & set(r) for r in _temporal_rows())


def test_dev_executor_reports_the_reason():
    class _Executor:
        _resolve_value = staticmethod(_resolve)

        async def _run_step(self, wf, step, ctx):
            raise McpCallActivityError("x", reason="timeout", code="upstream_timeout")

    @dataclasses.dataclass
    class _Ctx:
        vars: dict

    step = SimpleNamespace(model_dump=lambda: dict(STEP))
    out = asyncio.run(fe.run_in_process(_Executor(), None, step, _Ctx(dict(VARS))))
    assert [(r.get("reason"), r.get("code")) for r in out["report"]] == [
        ("timeout", "upstream_timeout")] * 3


# ── R2: item_actor_sso refusals ────────────────────────────────────────────────

POLICY = SimpleNamespace(token_strategy=ITEM_ACTOR_SSO, tenant_id="t1", server_key="orders",
                         transport="aegis", zone="internal")
WHO = CallIdentity(kind="user", sub=MONITOR, token="")
R4 = (f"Monitor {MONITOR} không có quyền xem đơn trên {SYSTEM}. "
      "Nhờ cấp quyền hoặc đổi Monitor cho ticket.")


@pytest.fixture(autouse=True)
def _system(monkeypatch):
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **kw: "orders")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **kw: SYSTEM)


def _gateway_403(said: str) -> McpCallError:
    return McpCallError("x", reason="auth", code=GATEWAY_FORBIDDEN, gateway_reason=said)


def test_unusable_sign_in_parks_for_that_person():
    out = refused_for_item_actor(_gateway_403("token exchange failed"), None, POLICY, WHO)
    assert isinstance(out, PersonSessionExpired) and out.person == MONITOR
    assert out.source == f"mcp-session:actor:{MONITOR}" and not getattr(out, "final", False)
    # #2451: #2207 (cd6780d3) — no sign-out asked; a fresh company sign-in at /login
    assert "đăng nhập lại" in str(out) and "đăng xuất" not in str(out)
    assert SYSTEM in str(out) and "không có quyền" not in str(out)


def test_unusable_sign_in_is_read_whole_ignoring_case_and_space():
    out = refused_for_item_actor(_gateway_403("  Token Exchange FAILED "), None, POLICY, WHO)
    assert isinstance(out, PersonSessionExpired)


@pytest.mark.parametrize("said", [
    "token exchange failed: client_pat_missing: x-jira-token",  # not a sign-in matter
    "UC-LC-001 not allowed on tools lc-rsa-order-read",          # a real grant denial
    "",                                                           # gateway said nothing
])
def test_any_other_gateway_403_keeps_the_r4_sentence(said):
    out = refused_for_item_actor(_gateway_403(said), None, POLICY, WHO)
    assert getattr(out, "final", False) and out.reason == "not_permitted" and str(out) == R4
    assert out.code == GATEWAY_FORBIDDEN  # who refused stays readable (report[].code)


def test_upstream_403_is_neutral_and_final():
    exc = McpCallError("call failed, status: 403", reason="not_permitted",
                       code="upstream_forbidden")
    out = refused_for_item_actor(exc, None, POLICY, WHO)
    assert getattr(out, "final", False) and out.reason == "not_permitted"
    assert MONITOR not in str(out) and "Monitor" not in str(out)
    assert "không có quyền" not in str(out) and SYSTEM in str(out)
    assert out.code == "upstream_forbidden"  # stage 2 concludes only on this code


def test_the_parse_path_reaches_the_classifier():  # header → gateway_reason → class
    result = SimpleNamespace(status_code=403, body=b'{"error":"forbidden"}',
                             content_type="application/json",
                             headers={"X-Authz-Reason": "token exchange failed"})
    assert gateway_cannot_use_sign_in(gateway_refusal(result))


def test_user_strategy_still_reads_sso_relogin():  # the shared list serves #1877 too
    out = stale_sign_in_refusal(_gateway_403("token exchange failed"), None,
                                SimpleNamespace(**{**vars(POLICY), "token_strategy": "user"}))
    assert out.reason == REASON_SSO_RELOGIN and getattr(out, "final", False)
