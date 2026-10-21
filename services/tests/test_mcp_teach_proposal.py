"""Dạy việc proposes MCP steps from the ONE catalog (spec mcp-enablement R-4).

Each claim is RED when its piece is reverted:

* composition (``ai/_mcp_compose`` + ``team_compose``) — "lấy danh sách nhân sự mới rồi
  cập nhật trạng thái onboarding" becomes fetch(mcp) → approval → action(tool_call), and
  the definition builds (the R-5 gate proves the approval);
* validation (``ai/mcp_tool_choice.check_tool_choice``) — a tool outside the tenant's
  allowed set, or on the wrong side, REFUSES the proposal (never silently dropped);
* governance — a write with no human gate in the analysis still gets an approval;
* context — the tenant's allowed set is the catalog ∩ ``mcp_policy`` (PG), and the
  analysis tools can express the choice (``tool`` / ``system_actions``).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import _mcp_compose, mcp_tool_choice
from services.runtime.ai.mcp_tool_choice import (
    INITIATOR_REF, McpToolView, ToolChoiceError, bind_arguments, check_tool_choice,
)
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.ai.team_compose import compose_team_from_analysis

NEW_HIRES = McpToolView(
    "mcp:inside.new_hires", "inside", "new_hires", "Danh sách nhân sự mới", "read", "L0",
    {"type": "object", "required": ["from_date"],
     "properties": {"from_date": {"type": "string"}, "to_date": {"type": "string"}}})
ONBOARD = McpToolView(
    "mcp:inside.onboarding_update", "inside", "onboarding_update",
    "Cập nhật trạng thái onboarding", "write", "L3",
    {"type": "object", "required": ["employee_id", "status"],
     "properties": {"employee_id": {"type": "string"}, "status": {"type": "string"},
                    "updated_by": {"type": "string", "x-agentos-bind": "initiator"}}})
ALLOWED = {NEW_HIRES.name: NEW_HIRES, ONBOARD.name: ONBOARD}


def _analysis(*, read=NEW_HIRES.name, write=ONBOARD.name, gates=()):
    return {
        "summary": "Lấy danh sách nhân sự mới rồi cập nhật trạng thái onboarding",
        "data_sources": [{"name": "Nhân sự mới", "type": "api", "access_method": "mcp",
                          "tool": read, "role": "input",
                          "description": "lấy danh sách nhân sự mới"}],
        "system_actions": [{"tool": write, "description": "Cập nhật trạng thái onboarding",
                            "arguments": {"status": "done", "employee_id": "${tenant_id}"}}],
        "human_gates": list(gates), "business_rules": [], "decision_points": [],
        "detailed_operations": [],
    }


@pytest.fixture
def allowed(monkeypatch):
    """The tenant's allowed set without a database (the PG test below covers the read)."""
    calls: list[str] = []

    def loader(tenant_id: str):
        calls.append(tenant_id)
        return ALLOWED

    monkeypatch.setattr(_mcp_compose, "load_tenant_mcp_tools", loader)
    return calls


def _build(data: dict) -> dict:
    graph = data["current_graph"]
    return build_workflow_definition({"nodes": graph["nodes"], "edges": graph["edges"]},
                                     data["skill_specs"], workflow_id="wf_t", name="t")


# ── composition ──────────────────────────────────────────────────────────────


def test_onboarding_proposes_fetch_mcp_then_approval_then_action_tool_call(allowed):
    result = compose_team_from_analysis(_analysis(), tenant_id="t1")
    assert result["ok"], result.get("issues")
    cards = result["data"]["skills"]
    assert [c["skill_type"] for c in cards] == ["fetch", "approval", "action", "notify"]
    read_op = cards[0]["skill_spec"]["operations"][0]
    assert read_op["kind"] == "fetch" and read_op["params"]["source"] == "mcp"
    assert (read_op["params"]["server"], read_op["params"]["tool"]) == ("inside", "new_hires")
    write_op = cards[2]["skill_spec"]["operations"][0]
    assert write_op["kind"] == "tool_call"
    # business fields on the card — what the person sees, not an op editor
    assert cards[0]["config_draft"] == {"tool": NEW_HIRES.name, "tool_effects": "read"}
    assert cards[2]["config_draft"] == {"tool": ONBOARD.name, "tool_effects": "write"}
    steps = {s["id"]: s for s in _build(result["data"])["steps"]}
    write = steps[cards[2]["id"]]
    assert write["activity"] == "mcp_call" and write["depends_on"] == ["gate_0_approval"]
    assert steps["gate_0_approval"]["depends_on"] == [cards[0]["id"]]
    assert allowed == ["t1"]


def test_arguments_keep_only_schema_literals_and_ask_for_the_rest():
    args = bind_arguments(ONBOARD, {"status": "done", "employee_id": "${tenant_id}",
                                    "unknown": "x", "updated_by": "someone"})
    assert args == {"updated_by": INITIATOR_REF, "status": "done",
                    "employee_id": "{{runtime.employee_id}}"}


def test_a_write_without_a_human_gate_still_gets_an_approval(allowed):
    result = compose_team_from_analysis(_analysis(gates=()), tenant_id="t1")
    graph = result["data"]["current_graph"]
    assert any(n["type"] == "approval" for n in graph["nodes"])
    _build(result["data"])   # builds ⇔ the write has an approval ancestor (R-5 gate)


def test_an_analysis_without_tools_never_reads_the_catalog(allowed):
    analysis = _analysis()
    analysis["data_sources"] = [{"name": "Sao kê", "type": "file",
                                 "access_method": "upload", "description": "file"}]
    analysis["system_actions"] = []
    assert compose_team_from_analysis(analysis, tenant_id="t1")["ok"]
    assert allowed == []


# ── validation (deterministic allow-list) ────────────────────────────────────


def test_a_tool_outside_the_tenant_allow_list_refuses_the_proposal(allowed):
    result = compose_team_from_analysis(
        _analysis(write="mcp:ssc.ticket_create"), tenant_id="t1")
    assert result["ok"] is False
    assert any("mcp:ssc.ticket_create" in i and "ERR_MCP_TOOL_NOT_ALLOWED" in i
               for i in result["issues"])


def test_a_write_tool_cannot_be_a_read_source(allowed):
    result = compose_team_from_analysis(_analysis(read=ONBOARD.name), tenant_id="t1")
    assert result["ok"] is False and "ERR_MCP_TOOL_SIDE" in " ".join(result["issues"])


def test_check_tool_choice_sides():
    assert check_tool_choice(NEW_HIRES.name, ALLOWED, side="read") is NEW_HIRES
    with pytest.raises(ToolChoiceError) as exc:
        check_tool_choice(NEW_HIRES.name, ALLOWED, side="write")
    assert exc.value.code == mcp_tool_choice.ERR_TOOL_SIDE
    with pytest.raises(ToolChoiceError):
        check_tool_choice("http_fetch", ALLOWED)


def test_an_unreadable_catalog_refuses_instead_of_proposing(monkeypatch):
    def broken(_tenant):
        raise RuntimeError("db down")

    part = _mcp_compose.compose_mcp_part(_analysis(), tenant_id="t1", loader=broken)
    assert part.issues and not part.present


# ── context: the analysis can express the choice ─────────────────────────────


def test_both_analysis_writers_can_carry_tool_and_system_actions():
    from services.runtime.ai._job_analyzer_schema_parts import DATA_SOURCE_ITEM_SCHEMA
    from services.runtime.ai.analysis_refiner import _REFINE_TOOL
    from services.runtime.ai.job_analyzer import ANALYSIS_TOOL_SCHEMA

    assert "tool" in DATA_SOURCE_ITEM_SCHEMA["properties"]
    assert "system_actions" in ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"]
    refine = _REFINE_TOOL["input_schema"]["properties"]["analysis"]["properties"]
    assert "system_actions" in refine


# ── context: the tenant slice of the ONE catalog (real policy on PG) ─────────


TENANT = "fptshop_r4"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"


def _gw_tool(name, read):
    return {"name": name, "description": f"mô tả {name}",
            "inputSchema": {"type": "object", "required": ["employee_id"],
                            "properties": {"employee_id": {"type": "string"}}},
            "outputSchema": {"type": "object"},
            "annotations": {"readOnlyHint": read}}


def test_tenant_tools_are_the_catalog_intersected_with_the_allow_list(pg_conn):
    from services.runtime.tools import mcp_catalog_sync as sync
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to

    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    sync.apply_refresh(pg_conn, tenant_id=TENANT, endpoint=GW, actor="admin",
                       tools=[_gw_tool("inside_leave_balance", True),
                              _gw_tool("inside_manager_of", True)])
    catalog = [d.to_dict() for d in sync.registry_descriptors(pg_conn)]
    names = set(mcp_tool_choice.tenant_mcp_tools(pg_conn, TENANT, catalog=catalog))
    assert names == {"mcp:inside.leave_balance", "mcp:inside.manager_of"}
    sync.set_allow_tools(pg_conn, tenant_id=TENANT, server_key="inside",
                         tools=["leave_balance"], actor="admin")
    mcp_policy.invalidate_policy_cache()
    tools = mcp_tool_choice.tenant_mcp_tools(pg_conn, TENANT, catalog=catalog)
    assert set(tools) == {"mcp:inside.leave_balance"}
    assert tools["mcp:inside.leave_balance"].effects == "read"
    assert mcp_tool_choice.tenant_mcp_tools(pg_conn, "other_tenant", catalog=catalog) == {}


def test_grounding_catalog_shows_only_the_tenant_tools_with_their_usage(monkeypatch):
    from services.runtime.tools import binding

    monkeypatch.setattr(binding, "tool_catalog", lambda: [
        {"name": "http_fetch", "description": "x"},
        {"name": NEW_HIRES.name, "description": "d"},
        {"name": "mcp:ssc.ticket_create", "description": "d"}])
    monkeypatch.setattr(mcp_tool_choice, "load_tenant_mcp_tools", lambda _t: {
        NEW_HIRES.name: NEW_HIRES})
    tools = mcp_tool_choice.tool_catalog_for_tenant("t1")
    assert [t["name"] for t in tools] == ["http_fetch", NEW_HIRES.name]
    assert "đọc; tham số: from_date*, to_date" in tools[1]["display_name"]
