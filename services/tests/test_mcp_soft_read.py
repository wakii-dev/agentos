"""A read op may declare that its failure degrades instead of failing the run (spec
ams-log-trace-worker R-22, #1879; ``tools/mcp_soft_read``).

Pinned (red when the property is broken):
  * the compiler carries ``on_tool_error`` to the step, for a read only, one value only;
  * the activity ends such a step with ``tool_error`` after writing the failure to the ledger and
    the audit; without the declaration, and for a write, the same failure still raises;
  * the readiness doors (publish, run) do not wait on a credential of such a usage, the status
    view still lists it.
No database: the activity's own doors are replaced, the hub answers with a failure.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest

from services.runtime.activities import mcp_call as activity
from services.runtime.ai.mcp_step import McpStepError, compile_mcp_step
from services.runtime.tools import mcp_credentials_resolve as resolve
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_client_hub import _resolve_token as REAL_RESOLVE_TOKEN
from services.runtime.tools.mcp_client_hub import call_tool as REAL_CALL_TOOL
from services.runtime.tools.mcp_soft_read import (TOOL_ERROR_FIELD, degrade_now, degraded_output,
                                                  degrades)


def _step(params: dict, kind: str = "fetch", skill_type: str = "fetch") -> dict:
    op = {"id": "call", "kind": kind, "params": {"server": "s", "tool": "t", **params}}
    return {"id": "s1", "type": "ai_generated", "config": {"skill_spec": {
        "skill_id": "k", "skill_type": skill_type, "operations": [op], "outputs": []}}}


def test_the_compiler_carries_the_declaration_of_a_read():
    step = compile_mcp_step(_step({"source": "mcp", "on_tool_error": "degrade"}))
    assert step["inputs"]["on_tool_error"] == "degrade" and degrades(step["inputs"])
    assert "on_tool_error" not in compile_mcp_step(_step({"source": "mcp"}))["inputs"]


def test_the_compiler_refuses_a_write_or_another_value():
    with pytest.raises(McpStepError, match="READ"):
        compile_mcp_step(_step({"on_tool_error": "degrade"}, "tool_call", "action"))
    with pytest.raises(McpStepError, match="on_tool_error"):
        compile_mcp_step(_step({"source": "mcp", "on_tool_error": "ignore"}))


def test_a_failure_of_a_write_never_degrades():
    assert not degrades({"on_tool_error": "degrade", "compiled_effects": "write"})
    assert not degrades({"compiled_effects": "read"})
    assert degraded_output("") == {TOOL_ERROR_FIELD: "unknown", "degraded": True}


@pytest.fixture
def failing_call(monkeypatch):
    """The activity with a hub that answers a failure; returns what it wrote."""
    from services.runtime import session_runner_gate
    from services.runtime.tools import (mcp_approval_audit, mcp_client_hub, mcp_credential_gate,
                                        mcp_external_call, mcp_person_pat, mcp_user_token)

    written: dict = {"finish": [], "audit": []}

    async def hub(*_a, **_k):
        raise McpCallError("công cụ báo lỗi", reason="http")

    async def no_wait(*_a, **_k):
        return None

    class Conn:
        def commit(self):
            written["committed"] = True

    @contextmanager
    def connection(_ctx, _store):
        yield Conn()

    monkeypatch.setattr(mcp_client_hub, "call_tool", hub)
    monkeypatch.setattr(mcp_person_pat, "park_if_person_wait", no_wait)
    monkeypatch.setattr(mcp_external_call, "zone_lookup", lambda *_a, **_k: lambda _k2: "internal")
    monkeypatch.setattr(mcp_approval_audit, "gating_approval", lambda *_a, **_k: None)
    monkeypatch.setattr(mcp_approval_audit, "approval_audit_fields", lambda *_a, **_k: {})
    monkeypatch.setattr(mcp_credential_gate, "acting_identity",
                        lambda *_a, **_k: {"acting_as": None, "token_strategy": "x"})
    monkeypatch.setattr(mcp_user_token, "load_user_token", lambda *_a, **_k: None)
    monkeypatch.setattr(session_runner_gate, "resolve_run_actor", lambda _c: "u")
    monkeypatch.setattr(activity, "activity_connection", connection)
    monkeypatch.setattr(activity, "_claim_or_reuse", lambda *_a, **_k: None)
    monkeypatch.setattr(activity, "_finish", lambda *_a, **k: written["finish"].append(k))
    monkeypatch.setattr(activity, "activity_audit", lambda *_a, **k: written["audit"].append(k))

    def run(**inputs):
        ctx = {"store": object(), "vault": object(), "run_id": "r1", "vars": {"chain": "t1"}}
        call = {"server": "s", "tool": "t", "step_id": "s1", "idempotency": "none",
                "arguments": {}, **inputs}
        return asyncio.run(activity.mcp_call(ctx, **call))

    run.written = written
    return run


def test_a_declared_read_ends_with_the_reason_and_stays_audited_as_failed(failing_call):
    result = failing_call(compiled_effects="read", on_tool_error="degrade")
    assert result[TOOL_ERROR_FIELD] == "http" and result["server"] == "s"
    assert "hits" not in result  # never an empty answer that could pass for "nothing found"
    assert [f["status"] for f in failing_call.written["finish"]] == ["failed"]
    assert [a["event_type"] for a in failing_call.written["audit"]] == ["tool.call.failed"]


def test_an_undeclared_read_still_fails_the_step(failing_call):
    with pytest.raises(activity.McpCallActivityError):
        failing_call(compiled_effects="read")


def _token(**claims) -> str:
    import jwt

    return jwt.encode({"sub": "u", **claims}, "test-only-signing-key-0123456789abcdef",
                      algorithm="HS256")


def _aegis_user_policy():
    from types import SimpleNamespace

    return SimpleNamespace(zone="internal", token_strategy="user", transport="aegis",
                           server_key="ict-order-read", tool_name="getOrderCheckSnapshot",
                           tenant_id="t1")


def test_a_sso_required_refusal_ends_a_declared_read_degraded_and_marked(failing_call,
                                                                          monkeypatch):
    """#2094 (b), the ACTIVITY's shape only: ``_resolve_token`` stands in for ``call_tool``, so
    this proves what the activity does with the hub's ``sso_required`` refusal (ledger
    ``failed``, audit marked ``degraded``, result ``tool_error``), NOT that nothing is sent.
    "Never dials for a password sign-in" is pinned through the real hub and wire by
    ``test_mcp_aegis_transport.py::test_aegis_password_sign_in_is_sso_required_and_never_dials``."""
    from prometheus_client import REGISTRY

    def degraded_count() -> float:
        return REGISTRY.get_sample_value("agentos_mcp_degraded_total",
                                         {"reason": "sso_required"}) or 0.0

    before = degraded_count()
    from services.runtime.tools import mcp_client_hub

    async def hub(*_a, **_k):
        return await mcp_client_hub._resolve_token(
            _aegis_user_policy(), principal_token=_token(), vault=None, worker_id=None)

    monkeypatch.setattr(mcp_client_hub, "call_tool", hub)
    result = failing_call(compiled_effects="read", on_tool_error="degrade")
    assert result[TOOL_ERROR_FIELD] == "sso_required"
    assert [(a["payload"]["reason"], a["payload"]["degraded"])
            for a in failing_call.written["audit"]] == [("sso_required", True)]
    assert [f["status"] for f in failing_call.written["finish"]] == ["failed"]
    assert result["degraded"] is True
    assert degraded_count() == before + 1
    with pytest.raises(activity.McpCallActivityError) as exc:  # undeclared: the step fails
        failing_call(compiled_effects="read")
    assert exc.value.non_retryable  # only a new sign-in helps: Temporal must not repeat it
    assert failing_call.written["audit"][-1]["payload"]["degraded"] is False


def test_a_company_sign_in_forwards_the_bearer_of_a_declared_read():
    """#2094 (c): the declaration changes nothing when the requester signed in by SSO."""
    token = _token(identity_provider="frt-identity")
    ident = asyncio.run(REAL_RESOLVE_TOKEN(_aegis_user_policy(), principal_token=token,
                                           vault=None, worker_id=None, principal_sub="u"))
    assert (ident.kind, ident.token) == ("user", token)


def _definition() -> dict:
    return {"steps": [compile_mcp_step(_step({"source": "mcp"})),
                      {**compile_mcp_step(_step({"source": "mcp", "on_tool_error": "degrade"})),
                       "id": "s2", "inputs": {**compile_mcp_step(_step(
                           {"source": "mcp", "on_tool_error": "degrade"}))["inputs"],
                           "step_id": "s2"}}]}


def test_definition_usages_marks_the_degrading_usage_optional():
    usages = {u["usage_id"]: u for u in resolve.definition_usages(_definition())}
    assert usages["s2"]["optional"] is True and "optional" not in usages["s1"]


@pytest.mark.parametrize(("scope", "expected"), [(resolve.SCOPE_WORKFLOW, ["s1"]),
                                                 (resolve.SCOPE_ALL, ["s1", "s2"])])
def test_the_doors_do_not_wait_on_it_and_the_status_view_lists_it(monkeypatch, scope, expected):
    monkeypatch.setattr(resolve, "usage_strategies", lambda *_a, **_k: {"s": resolve.STRATEGY})
    monkeypatch.setattr(resolve, "_usage_state", lambda *_a, **_k: ("missing", None))
    monkeypatch.setattr(resolve, "_message", lambda *_a, **_k: "thiếu")
    missing = resolve.missing_credentials(object(), tenant_id="t", workflow_id="w",
                                          definition=_definition(), scope=scope)
    assert [m["usage_id"] for m in missing] == expected


RAW_NAME = "Nguyễn Văn An"
CONTRACT = {"type": "object", "properties": {"hits": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "string"}, "message": {}}}}}}


def _hub_with_answer(monkeypatch, answer: dict, output_schema: dict | None):
    """The REAL ``call_tool`` with a non-empty contract when given, its doors replaced."""
    from types import SimpleNamespace

    from services.runtime.tools import mcp_client_hub as hub

    policy = SimpleNamespace(server_key="s", tool_name="t", is_write=False, tenant_id="t1",
                             input_schema={"type": "object"}, output_schema=output_schema,
                             zone="internal", token_strategy="x", delegation_level="L0",
                             policy_revision=1, effects="read")

    async def token(*_a, **_k):
        return SimpleNamespace(token="k", headers={}, kind="service", sub="x", credential_id=None,
                               skill_id=None, grant_id=None)

    async def dial(*_a, **_k):
        return answer, 200

    async def no_files(_c, _p, output, **_k):
        return output

    monkeypatch.setattr(hub, "resolve_tool_policy", lambda *_a, **_k: policy)
    monkeypatch.setattr(hub, "with_usage_strategy", lambda _c, p, **_k: p)
    monkeypatch.setattr(hub, "_resolve_token", token)
    monkeypatch.setattr(hub, "resolve_file_inputs", lambda _c, _p, args, **_k: args)
    monkeypatch.setattr(hub, "_dial", dial)
    monkeypatch.setattr(hub, "ingest_file_refs", no_files)
    monkeypatch.setattr(hub, "hub_fetch", lambda *_a, **_k: None)
    return hub


@pytest.mark.parametrize("schema", [None, CONTRACT])
def test_the_hub_masks_declared_item_fields_before_the_answer_leaves_it(monkeypatch, schema):
    raw = f"Đơn đã xong bởi {RAW_NAME}"
    hub = _hub_with_answer(monkeypatch, {"hits": [{"id": "a", "message": raw}]}, schema)
    call = dict(conn=None, tenant_id="t1", server_key="s", tool_name="t", arguments={})
    masked = asyncio.run(hub.call_tool(
        **call, redact_items={"field": "hits", "keys": ["message"]})).output["hits"][0]["message"]
    assert masked == "Đơn đã xong bởi «NAME_1»"
    assert asyncio.run(hub.call_tool(**call)).output["hits"][0]["message"] == raw


def test_an_object_passing_an_open_contract_does_not_leave_the_hub(monkeypatch):
    hub = _hub_with_answer(monkeypatch, {"hits": [{"id": "a", "message": {"n": RAW_NAME}}]}, CONTRACT)
    out = asyncio.run(hub.call_tool(conn=None, tenant_id="t1", server_key="s", tool_name="t",
                                    arguments={}, redact_items={"field": "hits", "keys": ["message"]}))
    assert out.output == {"hits": [{"id": "a"}]}


def test_the_ledger_the_audit_and_the_result_hold_only_masked_text(failing_call, monkeypatch):
    """No PG: the activity's own writers are captured, not the tables (PG lane not run here)."""
    answer = {"hits": [{"id": "a", "message": f"Đơn đã xong bởi {RAW_NAME}"}]}
    hub = _hub_with_answer(monkeypatch, answer, CONTRACT)
    from services.runtime.tools import mcp_client_hub

    monkeypatch.setattr(mcp_client_hub, "call_tool", REAL_CALL_TOOL)
    result = failing_call(compiled_effects="read", on_tool_error="degrade",
                          redact_items={"field": "hits", "keys": ["message"]})
    assert hub is mcp_client_hub and result["hits"][0]["message"].endswith("«NAME_1»")
    written = repr(failing_call.written) + repr(result)
    assert RAW_NAME not in written and "NAME_1" in written


class _Info:
    def __init__(self, attempt: int) -> None:
        self.attempt = attempt


@pytest.mark.parametrize(("reason", "attempt", "now"), [
    ("http", 1, False), ("timeout", 2, False), ("http", 3, True),
    ("not_permitted", 1, True), ("schema", 1, True), ("auth", 1, True)])
def test_a_transient_failure_takes_the_retries_and_degrades_on_the_last(monkeypatch, reason, attempt,
                                                                        now):
    from temporalio import activity as temporal_activity

    monkeypatch.setattr(temporal_activity, "info", lambda: _Info(attempt))
    assert degrade_now({"on_tool_error": "degrade", "compiled_effects": "read"}, reason) is now


def test_a_missing_person_pat_does_not_park_a_degrading_read(failing_call, monkeypatch):
    from services.runtime.tools import mcp_person_pat

    async def parks(*_a, **_k):
        raise AssertionError("parked")

    monkeypatch.setattr(mcp_person_pat, "park_if_person_wait", parks)
    assert failing_call(compiled_effects="read", on_tool_error="degrade")[TOOL_ERROR_FIELD]


def test_the_activity_hands_the_declaration_to_the_hub(failing_call, monkeypatch):
    from services.runtime.tools import mcp_client_hub

    seen = {}

    async def hub(*_a, **kwargs):
        seen.update(kwargs)
        raise McpCallError("x", reason="http")

    monkeypatch.setattr(mcp_client_hub, "call_tool", hub)
    decl = {"field": "hits", "keys": ["message"]}
    failing_call(compiled_effects="read", on_tool_error="degrade", redact_items=decl)
    assert seen["redact_items"] == decl


def test_the_compiler_carries_redact_items_and_refuses_a_bad_one():
    decl = {"field": "hits", "keys": ["message"]}
    assert compile_mcp_step(_step({"source": "mcp", "redact_items": decl}))["inputs"][
        "redact_items"] == decl
    with pytest.raises(McpStepError, match="redact_items"):
        compile_mcp_step(_step({"source": "mcp", "redact_items": {"field": "hits"}}))
    with pytest.raises(McpStepError, match="READ"):
        compile_mcp_step(_step({"redact_items": decl}, "tool_call", "action"))
