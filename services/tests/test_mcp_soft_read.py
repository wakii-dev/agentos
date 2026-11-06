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
from services.runtime.tools.mcp_soft_read import TOOL_ERROR_FIELD, degraded_output, degrades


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
    assert degraded_output("") == {TOOL_ERROR_FIELD: "unknown"}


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
    monkeypatch.setattr(mcp_approval_audit, "approval_audit_fields", lambda _g: {})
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


def test_the_hub_masks_declared_item_fields_before_the_answer_leaves_it(monkeypatch):
    """``redact_items`` (``tools/mcp_redact_items``): the REAL ``call_tool``, its doors replaced."""
    from types import SimpleNamespace

    from services.runtime.tools import mcp_client_hub as hub

    raw = "Đơn đã xong bởi Nguyễn Văn An"
    policy = SimpleNamespace(server_key="s", tool_name="t", is_write=False, tenant_id="t1",
                             input_schema={"type": "object"}, output_schema=None, zone="internal",
                             token_strategy="x", delegation_level="L0")

    async def token(*_a, **_k):
        return SimpleNamespace(token="k", headers={})

    async def dial(*_a, **_k):
        return {"hits": [{"id": "a", "message": raw}]}, 200

    monkeypatch.setattr(hub, "resolve_tool_policy", lambda *_a, **_k: policy)
    monkeypatch.setattr(hub, "with_usage_strategy", lambda _c, p, **_k: p)
    monkeypatch.setattr(hub, "_resolve_token", token)
    monkeypatch.setattr(hub, "resolve_file_inputs", lambda _c, _p, args, **_k: args)
    monkeypatch.setattr(hub, "_dial", dial)
    call = dict(conn=None, tenant_id="t1", server_key="s", tool_name="t", arguments={})

    masked = asyncio.run(hub.call_tool(
        **call, redact_items={"field": "hits", "keys": ["message"]})).output["hits"][0]["message"]
    assert masked == "Đơn đã xong bởi «NAME_1»"
    assert asyncio.run(hub.call_tool(**call)).output["hits"][0]["message"] == raw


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
