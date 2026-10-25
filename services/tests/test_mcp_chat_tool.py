"""A chat command calls an MCP tool through the confirmation card (spec mcp-enablement R-7).

RED when reverted:

* ``chat_confirm.is_startable`` — a catalog MCP tool plan is confirmable (other tools
  stay preview-only, so a built-in tool never starts from chat);
* ``mcp_chat_plan.tool_graph`` — a read is one fetch(mcp) step; a write gets an approval
  step in front and only then builds (the R-5 gate);
* ``mcp_chat_plan.compile_tool_plan`` + ``surface_cowork.park_confirmation`` — the
  ephemeral workflow is compiled at preview and bound to the confirmation; a tool the
  tenant may not use parks NOTHING;
* ``intent/plan._tool_schema`` — an argument the tool binds to the requester is never
  asked for ("xem số ngày phép còn lại" needs no employee id);
* ``api/_chat_dispatch.run_context`` — a confirmed tool plan starts THAT workflow;
* ``mcp_chat_plan.tool_reply`` — the reply quotes the system's number, after the guard;
* ``mcp_tool_examples`` — the router has examples for the tenant's tools.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import chat_confirm, mcp_chat_plan
from services.runtime.ai.mcp_tool_choice import McpToolView, ToolChoiceError
from services.runtime.ai.spec_workflow import build_workflow_definition

TENANT = "fptshop_r7"
BALANCE = McpToolView(
    "mcp:inside.leave_balance", "inside", "leave_balance",
    "Số ngày phép còn lại của một nhân viên.", "read", "L0",
    {"type": "object", "required": ["employee_id"],
     "properties": {"employee_id": {"type": "string", "x-agentos-bind": "initiator"}}})
TICKET = McpToolView(
    "mcp:ssc.ticket_create", "ssc", "ticket_create", "Tạo phiếu yêu cầu trong SSC.",
    "write", "L3",
    {"type": "object", "required": ["days"], "properties": {"days": {"type": "integer"}}})
ALLOWED = {BALANCE.name: BALANCE, TICKET.name: TICKET}
PRINCIPAL = SimpleNamespace(username="finance.lead", tenant_id=TENANT, domain="hr",
                            roles=["runs.trigger"], is_admin=False)


def _plan(target, params=None):
    from services.runtime.intent.plan import plan_hash

    params = dict(params or {})
    return SimpleNamespace(kind="action", target=target, params=params, turn_id="turn_r7",
                           plan_hash=plan_hash("action", target, params), effects="read",
                           delegation_level=0, gate="allow", missing=())


# ── which plans start ────────────────────────────────────────────────────────


def test_only_catalog_mcp_tools_are_confirmable_from_chat():
    assert chat_confirm.is_startable("action", "action:mcp:inside.leave_balance")
    assert not chat_confirm.is_startable("action", "action:http_fetch")
    assert chat_confirm.is_startable("run_workflow", "workflow:wf_x")
    assert mcp_chat_plan.tool_ref("action", "action:mcp:ssc.ticket_create") == TICKET.name


# ── compile ──────────────────────────────────────────────────────────────────


def test_a_read_is_one_fetch_mcp_step_bound_to_the_requester():
    graph, specs = mcp_chat_plan.tool_graph(BALANCE, ())
    definition = build_workflow_definition(graph, specs, workflow_id="wf_r", name="r")
    (step,) = definition["steps"]
    assert (step["activity"], step["inputs"]["tool"]) == ("mcp_call", "leave_balance")
    assert step["inputs"]["arguments"] == {"employee_id": "${initiator}"}
    assert definition["inputs"] == []          # nothing to type: the requester is bound


def test_a_write_runs_behind_an_approval_and_its_params_are_run_inputs():
    graph, specs = mcp_chat_plan.tool_graph(TICKET, ("days",))
    steps = {s["id"]: s for s in build_workflow_definition(
        graph, specs, workflow_id="wf_w", name="w")["steps"]}
    write = steps[mcp_chat_plan.STEP_WRITE]
    assert write["depends_on"] == [mcp_chat_plan.STEP_APPROVAL]
    assert steps[mcp_chat_plan.STEP_APPROVAL]["type"] == "approval"
    assert write["inputs"]["arguments"] == {"days": "${days}"}
    no_gate = {"nodes": [n for n in graph["nodes"] if n["type"] != "approval"], "edges": []}
    with pytest.raises(ValueError, match="ERR_MCP_APPROVAL_REQUIRED"):
        build_workflow_definition(no_gate, specs, workflow_id="wf_w2", name="w")


def test_a_requester_bound_argument_is_never_asked_for(monkeypatch):
    from services.runtime.intent import plan as plan_mod
    from services.runtime.tools.registry import ToolDescriptor, ToolRegistry

    reg = ToolRegistry()
    reg._latest = {BALANCE.name: "1.0.0"}
    reg._tools = {(BALANCE.name, "1.0.0"): ToolDescriptor(
        BALANCE.name, BALANCE.description, "1.0.0", BALANCE.input_schema, {}, "low", "L0")}
    monkeypatch.setattr(ToolRegistry, "get_instance", classmethod(lambda cls: reg))
    schema = plan_mod._tool_schema(BALANCE.name)
    assert schema.required == () and "employee_id" not in schema.optional


@pytest.fixture
def db(pg_conn):
    from services.runtime.tools.mcp_schema_ddl import apply_to

    apply_to(pg_conn)
    return pg_conn


def test_park_compiles_the_tool_workflow_and_binds_it_to_the_confirmation(db, monkeypatch):
    from services.runtime.ai import surface_cowork

    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant: ALLOWED)
    plan = _plan("action:" + BALANCE.name)
    task_id, card = surface_cowork.park_confirmation(
        db, plan=plan, principal=PRINCIPAL, tenant_id=TENANT)
    assert task_id and card["card"] == "confirm" and card["plan_hash"] == plan.plan_hash
    stored = chat_confirm.peek_confirmation(db, tenant_id=TENANT, turn_id="turn_r7",
                                            principal_sub="finance.lead")
    with db.cursor() as cur:
        cur.execute("SELECT ephemeral, owner_sub, definition_json FROM workflows "
                    "WHERE id = %s AND tenant_id = %s", (stored["workflow_id"], TENANT))
        row = cur.fetchone()
    assert row["ephemeral"] is True and row["owner_sub"] == "finance.lead"
    steps = row["definition_json"]["steps"]
    assert [s["inputs"]["tool"] for s in steps] == ["leave_balance"]

    from services.api._chat_dispatch import run_context

    ctx = run_context(db, plan, "turn_r7", TENANT, stored["workflow_id"])
    assert ctx["workflow_id"] == stored["workflow_id"] and ctx["steps_total"] == 1


def test_a_tool_the_tenant_may_not_use_parks_nothing(db, monkeypatch):
    from services.runtime.ai import surface_cowork

    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant: {})
    task_id, card = surface_cowork.park_confirmation(
        db, plan=_plan("action:" + BALANCE.name), principal=PRINCIPAL, tenant_id=TENANT)
    assert task_id is None and card["card"] == "held"
    assert chat_confirm.peek_confirmation(db, tenant_id=TENANT, turn_id="turn_r7",
                                          principal_sub="finance.lead") is None
    with pytest.raises(ToolChoiceError):
        mcp_chat_plan.compile_tool_plan(db, plan=_plan("action:" + BALANCE.name),
                                        principal=PRINCIPAL, tenant_id=TENANT, allowed={})


# ── the reply ────────────────────────────────────────────────────────────────

_STEPS = [{"step_id": mcp_chat_plan.STEP_READ, "status": "succeeded",
           "inputs": {"server": "inside", "tool": "leave_balance"},
           "outputs_json": json.dumps({"balance_days": 7, "ok": True, "reused": False,
                                       "output": {"balance_days": 7, "as_of": "2026-10-16"}})}]


def test_the_reply_quotes_the_systems_number_after_the_guard():
    seen: list[str] = []
    text = mcp_chat_plan.tool_reply(_STEPS, run={"status": "succeeded"},
                                    guard=lambda t: seen.append(t))
    assert "balance_days: 7" in text and "inside.leave_balance" in text
    assert "ok:" not in text and seen == [text]
    held = mcp_chat_plan.tool_reply(_STEPS, run={}, guard=lambda t: "giữ lại")
    assert held == "giữ lại"


def test_no_reply_is_invented_for_a_run_that_did_not_succeed():
    failed = [{**_STEPS[0], "status": "failed"}]
    assert mcp_chat_plan.tool_reply(failed, run={}, guard=lambda t: None) is None
    parked = asyncio.run(mcp_chat_plan.await_tool_reply(
        read_run=lambda: {"status": "awaiting_approval"}, read_steps=lambda: [],
        guard=lambda t: None, max_seconds=0))
    assert parked is None


def test_await_returns_the_reply_once_the_run_finishes():
    states = iter([{"status": "running"}, {"status": "succeeded"}])
    text = asyncio.run(mcp_chat_plan.await_tool_reply(
        read_run=lambda: next(states), read_steps=lambda: _STEPS,
        guard=lambda t: None, max_seconds=5, poll_seconds=0))
    assert "balance_days: 7" in text


# ── routing examples ─────────────────────────────────────────────────────────


def test_tool_examples_come_from_the_description_per_side():
    from services.runtime.ai.mcp_tool_examples import tool_example_texts

    texts = tool_example_texts(BALANCE)
    assert "xem số ngày phép còn lại của một nhân viên" in texts
    assert tool_example_texts(McpToolView("mcp:a.b", "a", "b", "", "read", "L0")) == ()


def test_tool_examples_are_written_per_tool_and_replaced(pg_conn):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.ai.mcp_tool_examples import refresh_tool_examples
    from services.runtime.intent.schema_ddl import apply_to

    dim = get_embedding_dim()
    apply_to(pg_conn, dim)

    def embed(_t):
        return [0.1] * dim

    first = refresh_tool_examples(pg_conn, tenant_id=TENANT, tools=ALLOWED, embed=embed)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT DISTINCT label FROM intent_example WHERE tenant_id = %s",
                    (TENANT,))
        labels = {r["label"] for r in cur.fetchall()}
    assert labels == {"action:mcp:inside.leave_balance", "action:mcp:ssc.ticket_create"}
    again = refresh_tool_examples(pg_conn, tenant_id=TENANT,
                                  tools={BALANCE.name: BALANCE}, embed=embed)
    # E2E-4: only the difference is rewritten — the dropped tool's rows go, the kept
    # tool's unchanged rows (and embeddings) stay
    from services.runtime.ai.mcp_tool_examples import tool_example_texts
    kept = len(tool_example_texts(BALANCE))
    assert again == {"removed": first["written"] - kept, "written": 0}
    with pg_conn.cursor() as cur:
        cur.execute("SELECT DISTINCT label FROM intent_example WHERE tenant_id = %s",
                    (TENANT,))
        assert {r["label"] for r in cur.fetchall()} == {"action:mcp:inside.leave_balance"}
