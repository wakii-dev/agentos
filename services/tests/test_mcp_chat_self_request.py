"""A self-request write confirmed by its requester (spec leave-request-aegis T-5, ADR-0096).

RED when reverted:

* ``mcp_chat_plan.tool_graph`` — the approval step is added only when ``mcp_gate``'s rule
  (``McpToolView.needs_approval`` → ``mcp_policy.requires_approval``) demands it: an L2
  non-destructive write has none, an L3 or a destructive L2 write keeps it;
* ``mcp_gate.govern_mcp_writes(tool_lookup=…)`` / ``build_workflow_definition`` — with the
  tenant's resolved views the L2 write builds; with no lookup the gate stays strict;
* ``mcp_tool_choice.tenant_mcp_tools`` — the view carries ``destructive`` (from the policy)
  and the catalog ``output_schema``;
* ``mcp_chat_plan.compile_tool_plan`` — the output schema's titles ride on the tool step
  and reach the reply;
* ``intent/gate.policy_gate`` — an L2 MCP WRITE still parks behind the confirmation card
  (``ask``), never ``allow``.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import mcp_chat_plan
from services.runtime.ai.mcp_tool_choice import McpToolView, tenant_mcp_tools, views_tool_lookup
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.tools import mcp_gate

TENANT = "tenant_self_request"
_INPUT = {"type": "object", "required": ["from_date"],
          "properties": {"from_date": {"type": "string"},
                         "employee": {"type": "string", "x-agentos-bind": "initiator"}}}
_OUTPUT = {"type": "object", "properties": {
    "request_id": {"type": "string", "title": "Mã đơn"},
    "status": {"type": "string", "title": "Trạng thái ${secret}"},
    "lines": {"type": "array", "title": "Chi tiết",
              "items": {"properties": {"day": {"title": "Ngày"}}}}}}


def _view(level="L2", *, destructive=False, output_schema=None):
    return McpToolView("mcp:inside.create_request", "inside", "create_request",
                       "Tạo đơn của chính người gửi.", "write", level, _INPUT,
                       destructive=destructive, output_schema=output_schema or {})


def _build(view, *, lookup=True):
    graph, specs = mcp_chat_plan.tool_graph(view, ("from_date",))
    kwargs = {"tool_lookup": views_tool_lookup({view.name: view})} if lookup else {}
    return graph, build_workflow_definition(graph, specs, workflow_id="wf_s", name="s", **kwargs)


# ── one rule: approval only at an effective L3+ ──────────────────────────────

def test_l2_non_destructive_write_has_no_approval_and_builds():
    graph, definition = _build(_view("L2"))
    assert [n["type"] for n in graph["nodes"]] == ["action"]
    (step,) = definition["steps"]
    assert (step["id"], step["activity"]) == (mcp_chat_plan.STEP_WRITE, "mcp_call")
    assert step["inputs"]["compiled_effects"] == "write"
    assert step.get("depends_on", []) == []


@pytest.mark.parametrize("level,destructive", [("L3", False), ("L2", True), ("L3", True)])
def test_l3_or_destructive_write_keeps_the_approval(level, destructive):
    graph, definition = _build(_view(level, destructive=destructive))
    steps = {s["id"]: s for s in definition["steps"]}
    assert steps[mcp_chat_plan.STEP_WRITE]["depends_on"] == [mcp_chat_plan.STEP_APPROVAL]
    assert steps[mcp_chat_plan.STEP_APPROVAL]["guard"] == mcp_gate.ENFORCED_APPROVAL_GUARD


def test_without_a_lookup_the_build_gate_stays_strict():
    """The graph for an L2 view has no approval; built WITHOUT the tenant's views the
    gate resolves the write at L3 and refuses (other callers are unchanged)."""
    with pytest.raises(ValueError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        _build(_view("L2"), lookup=False)


def test_a_lookup_cannot_relax_a_destructive_write():
    """A destructive L2 graph stripped of its approval is refused even with the lookup."""
    view = _view("L2", destructive=True)
    graph, specs = mcp_chat_plan.tool_graph(view, ("from_date",))
    bare = {"nodes": [n for n in graph["nodes"] if n["type"] != "approval"], "edges": []}
    with pytest.raises(ValueError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        build_workflow_definition(bare, specs, workflow_id="wf_d", name="d",
                                  tool_lookup=views_tool_lookup({view.name: view}))


def test_a_tool_outside_the_views_resolves_strictly():
    lookup = views_tool_lookup({"mcp:inside.create_request": _view("L2")})
    assert lookup("inside", "create_request") == {
        "effects": "write", "delegation_level": "L2", "destructive": False}
    assert lookup("inside", "other") is None


def test_the_view_rule_is_the_gates_rule():
    """``needs_approval`` agrees with ``mcp_gate.mcp_step_levels`` on the same facts."""
    from services.runtime.tools.mcp_policy import requires_approval

    # L4+ writes exceed the ``action`` skill (L3) and are refused by the binding check.
    for level in ("L0", "L1", "L2", "L3"):
        for destructive in (False, True):
            view = _view(level, destructive=destructive)
            graph, specs = mcp_chat_plan.tool_graph(view, ("from_date",))
            definition = build_workflow_definition(
                graph, specs, workflow_id="wf_r", name="r",
                tool_lookup=views_tool_lookup({view.name: view}))
            levels = mcp_gate.mcp_step_levels(
                definition, tool_lookup=views_tool_lookup({view.name: view}))
            assert view.needs_approval == requires_approval(levels[mcp_chat_plan.STEP_WRITE])


# ── the view carries destructive + output_schema from the ONE catalog read ───

def test_tenant_views_carry_destructive_and_output_schema():
    catalog = [{"name": "mcp:inside.create_request", "description": "d",
                "input_schema": _INPUT, "output_schema": _OUTPUT},
               {"name": "mcp:inside.delete_all", "description": "d", "input_schema": _INPUT}]
    policies = {"create_request": SimpleNamespace(effects="write", delegation_level="L2",
                                                  destructive=False),
                "delete_all": SimpleNamespace(effects="write", delegation_level="L3")}
    views = tenant_mcp_tools(None, TENANT, catalog=catalog,
                             resolve=lambda server, tool: policies[tool])
    create, delete = views["mcp:inside.create_request"], views["mcp:inside.delete_all"]
    assert (create.destructive, create.output_schema, create.needs_approval) == (
        False, _OUTPUT, False)
    assert (delete.destructive, delete.output_schema, delete.needs_approval) == (True, {}, True)
    assert "người gửi xác nhận" in create.usage() and "cần duyệt" in delete.usage()


# ── the chat gate still asks: L2 never auto-runs ─────────────────────────────

def test_an_l2_mcp_write_plan_is_parked_behind_confirmation(monkeypatch):
    from services.runtime.intent.gate import effect_and_level, policy_gate
    from services.runtime.intent.plan import GATE_ASK, JobPlan
    from services.runtime.tools.mcp_catalog_sync import registry_descriptors
    from services.runtime.tools.registry import ToolRegistry

    row = {"server_key": "inside", "tool_name": "create_request", "description": "d",
           "input_schema": _INPUT, "output_schema": _OUTPUT, "effects": "write",
           "delegation_level": "L2"}
    cursor = SimpleNamespace(execute=lambda *a, **k: None, fetchall=lambda: [row])
    conn = SimpleNamespace(cursor=lambda: _Ctx(cursor))
    (descriptor,) = registry_descriptors(conn)   # the ONE projection into the registry
    reg = ToolRegistry()
    reg._latest = {descriptor.name: descriptor.version}
    reg._tools = {(descriptor.name, descriptor.version): descriptor}
    monkeypatch.setattr(ToolRegistry, "get_instance", classmethod(lambda cls: reg))

    target = "action:mcp:inside.create_request"
    effects, level = effect_and_level(target, kind="action")
    plan = JobPlan(plan_id="p", turn_id="t", kind="action", target=target,
                   label_source="router", confidence=1.0, params={"from_date": "x"},
                   effects=effects, delegation_level=level)
    decision = policy_gate(plan, allowed={target})
    # The registry projects every MCP write as risk "high" ⇒ the chat gate treats it as
    # irreversible: the card ALWAYS asks; the approval STEP is decided by mcp_gate.
    assert decision.gate == GATE_ASK and decision.reason == "irreversible_effect"


class _Ctx:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *exc):
        return False


# ── the reply labels come from the catalog output schema ────────────────────

def test_compiled_tool_step_carries_output_titles_and_the_reply_uses_them(monkeypatch):
    from services.runtime.intent import dispatch

    saved = {}
    monkeypatch.setattr(dispatch, "insert_ephemeral_workflow",
                        lambda conn, **kw: saved.update(kw) or kw["workflow_id"])
    view = _view("L2", output_schema=_OUTPUT)
    plan = SimpleNamespace(kind="action", target=f"action:{view.name}",
                           params={"from_date": "2026-11-02"})
    principal = SimpleNamespace(username="hr.staff", tenant_id=TENANT, domain="hr")
    ctx = mcp_chat_plan.compile_tool_plan(None, plan=plan, principal=principal,
                                          tenant_id=TENANT, allowed={view.name: view})
    (step,) = ctx["definition"]["steps"]
    carried = step["inputs"][mcp_chat_plan.REPLY_SCHEMA_KEY]
    assert carried == {"properties": {
        "request_id": {"title": "Mã đơn"},
        "lines": {"title": "Chi tiết", "items": {"properties": {"day": {"title": "Ngày"}}}}}}
    assert "${" not in str(carried)                 # never a template the engine resolves
    assert saved["definition"] is ctx["definition"]
    assert ctx["definition"]["inputs"] and all(
        i.get("name") != mcp_chat_plan.REPLY_SCHEMA_KEY for i in ctx["definition"]["inputs"])

    row = {"step_id": mcp_chat_plan.STEP_WRITE, "status": "succeeded",
           "inputs": step["inputs"],
           "outputs": {"output": {"request_id": "LR-1", "status": "pending",
                                  "lines": [{"day": "2026-11-02"}]}}}
    text = mcp_chat_plan.tool_reply([row], run={}, guard=lambda t: None)
    assert "• Mã đơn: LR-1" in text
    assert "• status: pending" in text              # a templated title is dropped
    assert "• Chi tiết:\n  Ngày: 2026-11-02" in text


def test_mcp_call_does_not_forward_the_reply_schema_to_the_tool():
    """``mcp_call`` builds the tool's arguments from ``inputs['arguments']`` only."""
    import inspect

    from services.runtime.activities import mcp_call

    source = inspect.getsource(mcp_call.mcp_call)
    assert "output_schema" not in source and 'inputs.get("arguments")' in source
