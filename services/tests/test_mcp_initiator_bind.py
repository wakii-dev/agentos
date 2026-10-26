"""IR-2 (spec mcp-enablement R-7 × R-9): ``"x-agentos-bind": "initiator"`` on the REAL
tool contract — the S1-B mock fixtures and the ``hr-leave-request`` pack, in lockstep.

"xem số ngày phép còn lại" must answer for the asking user: the chat plan asks for no
``employee_id`` (and drops one typed in the turn), and the compiled step binds it to
``${initiator}``. RED when the annotation is removed from the fixture or the pack.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai import mcp_chat_plan
from services.runtime.ai.mcp_tool_choice import McpToolView, principal_bound
from services.runtime.ai.mcp_tool_examples import tool_example_texts
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.tests._legacy_leave_pack import LEGACY_LEAVE_PACK_PATH
from tools import mcp_mock

ROOT = Path(__file__).resolve().parents[2]
PACK = LEGACY_LEAVE_PACK_PATH
BOUND = {"inside.leave_balance": ("employee_id",), "inside.manager_of": ("employee_id",),
         "ssc.ticket_create": ("requester",)}


def _mock_tool(server: str, tool: str) -> dict:
    return next(d for d in mcp_mock.tool_descriptors(server) if d["name"] == tool)


def _pack_tools() -> dict[str, dict]:
    """Every tool descriptor in the pack, keyed ``<server>.<tool>`` (wherever it sits)."""
    found: dict[str, dict] = {}

    def walk(node):
        if isinstance(node, dict):
            if "input_schema" in node and isinstance(node.get("name"), str):
                found[node["name"].removeprefix("mcp:")] = node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(PACK.read_text(encoding="utf-8")))
    return found


@pytest.mark.parametrize("key", sorted(BOUND))
def test_mock_and_pack_bind_the_requester_argument_to_the_initiator(key):
    server, tool = key.split(".")
    assert principal_bound(_mock_tool(server, tool)["input_schema"]) == BOUND[key]
    pack = _pack_tools()
    pack_key = next(k for k in pack if k.endswith(tool))
    assert principal_bound(pack[pack_key]["input_schema"]) == BOUND[key]


@pytest.fixture
def leave_balance(monkeypatch) -> McpToolView:
    """The mock's real ``leave_balance`` as the ONE registry serves it."""
    from services.runtime.tools.registry import ToolDescriptor, ToolRegistry

    d = _mock_tool("inside", "leave_balance")
    name = "mcp:inside.leave_balance"
    reg = ToolRegistry()
    reg._latest = {name: "1.0.0"}
    reg._tools = {(name, "1.0.0"): ToolDescriptor(
        name, d["description"], "1.0.0", d["input_schema"], d["output_schema"], "low", "L0")}
    monkeypatch.setattr(ToolRegistry, "get_instance", classmethod(lambda cls: reg))
    return McpToolView(name, "inside", "leave_balance", d["description"], "read", "L0",
                       d["input_schema"])


def test_xem_so_ngay_phep_con_lai_resolves_employee_id_from_the_initiator(leave_balance):
    from services.runtime.intent.plan import compile_plan, target_schema

    # Routing: the tool's own description yields the turn as an intent example.
    assert any(t.startswith("xem số ngày phép còn lại") for t in tool_example_texts(leave_balance))

    label = "action:" + leave_balance.name
    schema = target_schema(None, label, tenant_id="fptshop")
    assert "employee_id" not in schema.required + schema.optional
    plan = compile_plan(label=label, turn_id="t1", label_source="knn", confidence=0.9,
                        schema=schema, inputs={})
    assert plan.missing == ()                       # no clarify card: nothing to ask
    # Another person's id typed in the turn cannot be smuggled in.
    other = compile_plan(label=label, turn_id="t2", label_source="knn", confidence=0.9,
                         schema=schema, inputs={"employee_id": "someone.else"})
    assert other.params == {} and other.missing == ()

    graph, specs = mcp_chat_plan.tool_graph(leave_balance, plan.params)
    definition = build_workflow_definition(graph, specs, workflow_id="wf_bal", name="bal")
    (step,) = definition["steps"]
    assert step["inputs"]["arguments"] == {"employee_id": "${initiator}"}
    assert definition["inputs"] == []               # the run form asks for nothing
