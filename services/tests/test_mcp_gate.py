"""MCP skills → ``mcp_call`` steps (R-1) and the ONE activation gate on every path (R-5).

Spec ``docs/specs/mcp-enablement.html``. Each group below is RED when the matching
piece is reverted:

* compiler (``ai/mcp_step``)    — a fetch(source=mcp)/tool_call skill runs as ``mcp_call``;
* build (``spec_workflow``)     — a write with no approval ancestor never builds;
* resolver (``tools/mcp_gate``) — catalog effects/levels, read-on-write mismatch;
* activate (``activate_flow``)  — the tenant catalog is consulted before persisting;
* publish (``publish_version``) — the one ``workflow_versions`` writer refuses too;
* ad-hoc (``intent/dispatch``)  — a one-skill write plan is refused, not run.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.ai._skill_factory import op_to_skill
from services.runtime.ai.mcp_step import McpStepError, compile_mcp_step
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.tools import mcp_gate
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "tenant_mcp_gate"


def _read_skill(skill_id="read_rows", **params):
    op = {"id": "op_read", "kind": "fetch",
          "params": {"source": "mcp", "server": "hr", "tool": "list_people", **params}}
    return op_to_skill(skill_id, op, skill_type="fetch", op_label="fetch", mission="m",
                       node_desc="d", input_refs=[], out_name="people", node_type="fetch")


def _write_skill(skill_id="write_rows", tool="update_status"):
    op = {"id": "op_write", "kind": "tool_call",
          "params": {"server": "hr", "tool": tool,
                     "arguments": {"ids": "${read_rows.people}"}}}
    return op_to_skill(skill_id, op, skill_type="action", op_label="tool_call",
                       mission="m", node_desc="d", input_refs=[], out_name="result",
                       node_type="action")


_APPROVAL = {"id": "ok", "type": "approval",
             "data": {"label": "Duyệt", "approverRole": "finance.approver"}}


def _graph(*, approval: bool) -> tuple[dict, list[dict]]:
    (r, rn), (w, wn) = _read_skill(), _write_skill()
    if approval:
        return ({"nodes": [rn, _APPROVAL, wn],
                 "edges": [{"source": "read_rows", "target": "ok"},
                           {"source": "ok", "target": "write_rows"}]}, [r, w])
    return ({"nodes": [rn, wn], "edges": [{"source": "read_rows", "target": "write_rows"}]},
            [r, w])


# ── compiler ─────────────────────────────────────────────────────────────────


def test_a_read_and_a_write_skill_compile_to_mcp_call_under_their_own_ids():
    graph, specs = _graph(approval=True)
    steps = {s["id"]: s for s in
             build_workflow_definition(graph, specs, workflow_id="wf_t", name="t")["steps"]}
    read, write = steps["read_rows"], steps["write_rows"]
    assert (read["type"], read["activity"]) == ("activity", "mcp_call")
    assert (read["inputs"]["server"], read["inputs"]["tool"]) == ("hr", "list_people")
    assert read["inputs"]["idempotency"] == "none"          # a read is ledgered per call
    assert write["inputs"]["idempotency"] == "run_step"     # a write is de-duplicated
    assert write["inputs"]["arguments"] == {"ids": "${read_rows.people}"}
    assert write["mcp_for"]["op_kind"] == "tool_call"
    assert "config" not in write and "run_id" not in write["inputs"]


def test_runtime_placeholders_bind_to_the_run_input_of_the_same_name():
    """``{{runtime.X}}`` (the recording spelling) → ``${X}``, and X becomes a run input."""
    spec, node = _read_skill(arguments={"since": "{{runtime.from_date}}", "n": 5})
    definition = build_workflow_definition(
        {"nodes": [node], "edges": []}, [spec], workflow_id="wf_r", name="r")
    step = definition["steps"][0]
    assert step["inputs"]["arguments"] == {"since": "${from_date}", "n": 5}
    assert [i["name"] for i in definition["inputs"]] == ["from_date"]


def test_an_mcp_op_must_be_its_skills_only_op():
    spec, _ = _read_skill()
    spec["operations"].append({"id": "t1", "kind": "transform", "params": {"rules": []}})
    with pytest.raises(McpStepError, match="only operation"):
        compile_mcp_step({"id": "s", "type": "ai_generated", "config": {"skill_spec": spec}})


def test_a_tool_call_in_a_fetch_skill_is_refused():
    spec, _ = _write_skill()
    spec["skill_type"] = "fetch"
    with pytest.raises(McpStepError, match="belongs to skill_type 'action'"):
        compile_mcp_step({"id": "s", "type": "ai_generated", "config": {"skill_spec": spec}})


def test_a_skill_input_cannot_smuggle_the_tenant_or_token_into_the_call():
    spec, _ = _read_skill()
    step = {"id": "s", "type": "ai_generated", "config": {"skill_spec": spec},
            "inputs": {"tenant_id": "${tenant_id}"}}
    with pytest.raises(McpStepError, match="reserved"):
        compile_mcp_step(step)


def test_a_non_mcp_skill_step_is_left_untouched():
    step = {"id": "s", "type": "ai_generated",
            "config": {"skill_spec": {"operations": [{"id": "o", "kind": "transform"}]}}}
    assert compile_mcp_step(step) is step


# ── build: the static half of the gate ──────────────────────────────────────


def test_a_write_without_an_approval_ancestor_never_builds():
    graph, specs = _graph(approval=False)
    with pytest.raises(ValueError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        build_workflow_definition(graph, specs, workflow_id="wf_n", name="n")


def test_the_approval_gating_a_write_is_built_enforced_not_auto_approved():
    """The engine AUTO-APPROVES a guardless approval (``workflow.py`` ``auto_skip``), so
    a taught "Duyệt" upstream of a write must compile with the always-true guard, or
    the write runs un-approved (lane mcp_onboarding R-1 on kind, 2026-10-21)."""
    graph, specs = _graph(approval=True)
    definition = build_workflow_definition(graph, specs, workflow_id="wf_g", name="g")
    gate = next(s for s in definition["steps"] if s["type"] == "approval")
    assert gate["guard"] == mcp_gate.ENFORCED_APPROVAL_GUARD


def test_an_author_guard_the_write_does_not_share_never_gates_it():
    """Senior review 2026-10-25 (P0): a guard that is cleanly false auto-approves the
    barrier (``specs.guard.barrier_skip``) while an unguarded write still runs — a
    conditional approval is no human in front of the write."""
    graph, specs = _graph(approval=True)
    graph = copy.deepcopy(graph)
    graph["nodes"][1]["data"]["guard"] = "read_rows.people != None"
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        build_workflow_definition(graph, specs, workflow_id="wf_k", name="k")


def _with_gate(**approval) -> dict:
    definition = copy.deepcopy(_built())
    for step in definition["steps"]:
        if step["type"] == "approval":
            step.update(approval)
    return definition


def test_an_author_guard_shared_by_the_write_is_kept_and_gates_it():
    definition = _with_gate(guard="read_rows.people != None")
    next(s for s in definition["steps"] if s["id"] == "write_rows")["guard"] = (
        "read_rows.people != None")
    mcp_gate.assert_mcp_gate(definition)  # the write is skipped exactly when the gate is


def _gated_write(approval_guard: str, write_guard: str) -> dict:
    definition = _with_gate(guard=approval_guard)
    next(s for s in definition["steps"] if s["id"] == "write_rows")["guard"] = write_guard
    return definition


@pytest.mark.parametrize("write_guard", [
    "live and read_rows.people != None",
    "(read_rows.people != None) and live",
    "live and (other and read_rows.people != None)",  # nested ``and`` flattens
])
def test_a_write_whose_guard_implies_the_approval_guard_is_gated(write_guard):
    """mcp-aegis-jira-confluence R-5: ``write = X and G`` behind approval ``G`` — a skipped
    approval (G false) makes the write's guard false, so the write cannot run un-approved."""
    mcp_gate.assert_mcp_gate(_gated_write("read_rows.people != None", write_guard))


@pytest.mark.parametrize("write_guard", [
    "live or read_rows.people != None",           # ``X or G`` does not imply G
    "live and read_rows.people == None",          # another condition
    "live and not (read_rows.people != None)",
    "live",
])
def test_a_write_whose_guard_does_not_imply_the_approval_guard_is_refused(write_guard):
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(_gated_write("read_rows.people != None", write_guard))


def test_an_approval_guard_on_a_step_decided_after_it_never_gates():
    """The approval decides on what it can see: a guard reading a step that runs AFTER
    the approval would be false then and true at the write — refused."""
    definition = _gated_write("write_rows.result", "live and write_rows.result")
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(definition)


def test_the_same_guard_reading_a_step_after_the_approval_never_gates():
    """Final review Pass 2: approval and write share the guard ``later.ok``, but ``later``
    runs AFTER the approval — unset at the barrier (cleanly false ⇒ skipped, no human),
    set at the write. Sharing the text proves nothing then; refused like the implied rule."""
    definition = _gated_write("later.ok", "later.ok")
    write = next(s for s in definition["steps"] if s["id"] == "write_rows")
    definition["steps"].insert(definition["steps"].index(write), {
        "id": "later", "type": "activity", "activity": "noop", "depends_on": ["ok"],
        "inputs": {}})
    write["depends_on"] = ["later"]
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(definition)


def test_two_index_paths_are_never_the_same_conjunct():
    from services.runtime.specs.guard_algebra import implied_by

    assert implied_by("read_rows.people.0.id", "live and read_rows.people.0.id")
    assert not implied_by("read_rows.people.1.id", "live and read_rows.people.0.id")
    assert not implied_by("a || b", "live and a || c")
    assert implied_by("a || b", "live and a||b")


@pytest.mark.parametrize("approval_guard, write_guard", [
    ("read_rows.kind == 'a || b'", "read_rows.kind == 'a||b'"),
    ('read_rows.kind == "a ||b"', 'read_rows.kind == "a|| b"'),
])
def test_a_string_literal_is_never_rewritten_into_another(approval_guard, write_guard):
    """Final review Pass 2 (P1): a ``||`` or index path INSIDE a quoted string is text.
    Rewriting it made two different literals one conjunct, so an approval whose guard is
    FALSE (skipped, no human) "gated" a write whose guard is TRUE for the same input."""
    from services.runtime.specs.guard import eval_guard

    literal = write_guard.split("== ", 1)[1][1:-1]
    values = {"read_rows": {"kind": literal}}  # the evaluator reads two different values
    assert eval_guard(approval_guard, values, default=None) is False
    assert eval_guard(write_guard, values, default=None) is True
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(_gated_write(approval_guard, write_guard))


def test_a_false_guard_on_the_only_gating_approval_is_refused():
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(_with_gate(guard="False"))


def test_an_approval_the_policy_may_auto_approve_does_not_gate_a_write():
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(_with_gate(amount_expr="${read_rows.total}"))


@pytest.mark.parametrize("branch", ["on_approve", "on_reject"])
def test_a_governed_call_hidden_in_an_approval_branch_is_refused(branch):
    definition = _with_gate(**{branch: {"activity": "mcp_call",
                                        "inputs": {"server": "hr", "tool": "update_status"}}})
    with pytest.raises(mcp_gate.McpGateError, match="governed call must be its own step"):
        mcp_gate.assert_mcp_gate(definition)


@pytest.mark.parametrize("key", sorted(mcp_gate.RESERVED_CALL_INPUTS))
def test_an_authored_platform_key_on_a_governed_step_is_refused(key):
    definition = _with_gate()
    next(s for s in definition["steps"] if s["id"] == "write_rows")["inputs"][key] = "other"
    with pytest.raises(mcp_gate.McpGateError, match="stamped by the platform"):
        mcp_gate.assert_mcp_gate(definition)


def test_a_definition_whose_only_gating_approval_is_guardless_is_refused():
    """Publish / activate re-check a stored definition: a guardless approval proves
    nothing (it auto-approves), so the write is refused, not run."""
    definition = copy.deepcopy(_built())
    for step in definition["steps"]:
        if step["type"] == "approval":
            step.pop("guard", None)
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(definition)


def test_a_read_alone_needs_no_approval():
    spec, node = _read_skill()
    definition = build_workflow_definition(
        {"nodes": [node], "edges": []}, [spec], workflow_id="wf_o", name="o")
    assert definition["steps"][0]["activity"] == "mcp_call"


# ── resolver ─────────────────────────────────────────────────────────────────


def _built(approval: bool = True) -> dict:
    graph, specs = _graph(approval=approval)
    return build_workflow_definition(graph, specs, workflow_id="wf_l", name="l")


def test_static_levels_follow_the_op_kind():
    assert mcp_gate.mcp_step_levels(_built()) == {"read_rows": "L0", "write_rows": "L3"}


def test_catalog_levels_win_and_a_write_is_floored_at_l3():
    catalog = {("hr", "list_people"): {"effects": "read", "delegation_level": "L1"},
               ("hr", "update_status"): {"effects": "write", "delegation_level": "L1"}}
    levels = mcp_gate.mcp_step_levels(_built(), tool_lookup=lambda s, t: catalog.get((s, t)))
    assert levels == {"read_rows": "L1", "write_rows": "L3"}


def test_a_fetch_skill_cannot_call_a_write_tool():
    catalog = {("hr", "list_people"): {"effects": "write", "delegation_level": "L3"}}
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_BINDING):
        mcp_gate.mcp_step_levels(_built(), tool_lookup=lambda s, t: catalog.get((s, t)))


def test_a_read_the_catalog_rates_l3_needs_an_approval_too():
    spec, node = _read_skill()
    definition = build_workflow_definition(
        {"nodes": [node], "edges": []}, [spec], workflow_id="wf_p", name="p")
    catalog = {("hr", "list_people"): {"effects": "read", "delegation_level": "L3"}}
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(definition, tool_lookup=lambda s, t: catalog.get((s, t)))


def test_a_hand_written_step_of_unknown_effect_is_treated_as_a_write():
    definition = {"steps": [{"id": "x", "type": "activity", "activity": "mcp_call",
                             "inputs": {"server": "a", "tool": "b"}}]}
    with pytest.raises(mcp_gate.McpGateError, match=mcp_gate.ERR_APPROVAL_REQUIRED):
        mcp_gate.assert_mcp_gate(definition)


# ── the tenant catalog (DB) ──────────────────────────────────────────────────


@pytest.fixture
def catalog_store(pg_store):
    """``hr.list_people`` registered as a READ rated L3 for TENANT — a definition the
    static (op-kind) half lets through and only the catalog-aware gate blocks."""
    with pg_store._conn() as conn:
        apply_to(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                " token_strategy, delegation_level, timeout_s) VALUES "
                "('mcps_g', %s, 'hr', 'http://hr.svc:8000', 'user', 'L3', 30)", (TENANT,))
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                " input_schema, output_schema, effects, delegation_level, idempotency) "
                "VALUES ('mcpt_g', %s, 'hr', 'list_people', '{\"type\":\"object\"}', "
                " '{\"type\":\"object\"}', 'read', 'L3', 'none')", (TENANT,))
        conn.commit()
    return pg_store


def _read_only_definition() -> dict:
    spec, node = _read_skill()
    return build_workflow_definition(
        {"nodes": [node], "edges": []}, [spec], workflow_id="wf_db", name="db")


def test_activation_block_reason_reads_the_tenant_catalog(catalog_store):
    reason = mcp_gate.activation_block_reason(
        _read_only_definition(), tenant_id=TENANT, store=catalog_store)
    assert reason and reason.startswith(mcp_gate.ERR_APPROVAL_REQUIRED)
    # another tenant has no such row → the static resolution (read, L0) → runnable
    assert mcp_gate.activation_block_reason(
        _read_only_definition(), tenant_id="other", store=catalog_store) is None


def test_activate_workflow_refuses_before_persisting(catalog_store, monkeypatch):
    """RED when ``activate_flow`` stops calling ``activation_block_reason``: the
    static build lets this read through, only the tenant catalog says L3."""
    from services.runtime.ai import activate_flow

    spec, node = _read_skill()

    class _Sessions:
        def get(self, sid):
            return {"analysis": {}, "skill_specs": [copy.deepcopy(spec)]}

    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _Sessions())
    monkeypatch.setattr(activate_flow, "_create_temporal_schedule", lambda *a, **k: None)
    result = activate_flow.activate_workflow(
        "s1", {"nodes": [node], "edges": []}, "", [], [], "user1", tenant_id=TENANT,
        workflow_name="wf", schedule_mode="manual", store=catalog_store)
    assert result["ok"] is False
    assert result["error"].startswith(f"GRAPH_INVALID: {mcp_gate.ERR_APPROVAL_REQUIRED}")
    with catalog_store._conn() as conn:
        row = catalog_store._fetchone(
            conn, "SELECT COUNT(*) AS n FROM workflows WHERE tenant_id = ?", (TENANT,))
    assert int(row["n"]) == 0


def test_publish_version_refuses_an_ungated_write(catalog_store):
    """RED when ``publish_version`` drops its gate (routes_workflows publish and the
    lifecycle new-version route go through it)."""
    from services.runtime.workflow_versions import PublishRefused, publish_version

    with catalog_store._conn() as conn, conn.cursor() as cur:
        with pytest.raises(PublishRefused) as exc:
            publish_version(cur, "wf_db", _read_only_definition(), tenant_id=TENANT)
    assert exc.value.reason == "approval_required"
    assert mcp_gate.ERR_APPROVAL_REQUIRED in str(exc.value)


def test_publish_version_refuses_a_read_skill_bound_to_a_write_tool(catalog_store):
    with catalog_store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_server_tools SET effects = 'write', "
                        "idempotency = 'run_step' WHERE tenant_id = %s", (TENANT,))
        from services.runtime.workflow_versions import PublishRefused, publish_version

        with conn.cursor() as cur, pytest.raises(PublishRefused) as exc:
            publish_version(cur, "wf_db", _read_only_definition(), tenant_id=TENANT)
    assert exc.value.reason == "mcp_binding"


def test_a_database_without_the_mcp_tables_degrades_to_the_static_gate(pg_conn, monkeypatch):
    """``to_regclass`` probe: no table ⇒ no lookup, no aborted transaction."""
    monkeypatch.setattr(mcp_gate, "TABLE_SERVER_TOOLS", "mcp_server_tools_absent")
    with pg_conn.cursor() as cur:
        lookup = mcp_gate.db_tool_lookup(cur, TENANT)
        assert lookup("hr", "list_people") is None
        assert mcp_gate.mcp_step_levels(_built(), tool_lookup=lookup)["write_rows"] == "L3"
        cur.execute("SELECT 1 AS ok")      # the transaction is still usable
        assert cur.fetchone()["ok"] == 1


# ── ad-hoc chat plans ────────────────────────────────────────────────────────


def test_an_ad_hoc_write_plan_is_refused_not_run(pg_conn):
    """A chat ``run_skill`` plan naming the MCP write op of ``action`` would compile —
    the build gate must refuse it (a lone skill has no approval step). ``action`` has two
    op kinds since ADR-0093 (``tool_call``, ``workflow_call``), so the plan names one;
    without it the plan is refused as ambiguous, never silently picked."""
    from services.runtime.intent import dispatch as intent_dispatch
    from services.runtime.intent import plan as intent_plan

    plan = intent_plan.compile_plan(
        label="skill:action", turn_id="t", label_source="t0", confidence=0.9,
        schema=intent_plan.TargetSchema(required=("server", "tool"), optional=("op_kind",)),
        inputs={"server": "hr", "tool": "update_status", "op_kind": "tool_call"})

    class _P:
        username, tenant_id, domain = "u1", TENANT, "hr"

    with pytest.raises(intent_dispatch.DispatchError, match="ERR_MCP_APPROVAL_REQUIRED"):
        intent_dispatch.compile_ephemeral(plan, principal=_P(), conn=pg_conn)
    ambiguous = intent_plan.compile_plan(
        label="skill:action", turn_id="t", label_source="t0", confidence=0.9,
        schema=intent_plan.TargetSchema(required=("server", "tool")),
        inputs={"server": "hr", "tool": "update_status"})
    with pytest.raises(intent_dispatch.DispatchError, match="op_kind"):
        intent_dispatch.compile_ephemeral(ambiguous, principal=_P(), conn=pg_conn)


# ── review Pass 2: every path that makes a definition runnable ──────────────


def test_a_draft_run_snapshot_refuses_an_ungated_write(catalog_store):
    """RED when ``_snapshot_pin`` drops the gate: POST/PUT /workflows store a draft
    without it and ``POST /runs`` snapshots the draft and runs it — the write (catalog
    L3) would run with no approval ancestor."""
    from services.runtime.workflow_versions import PublishRefused
    from services.runtime.workflow_versions.store import pin_for_request

    with catalog_store._conn() as conn:
        catalog_store._exec(
            conn, "INSERT INTO workflows (id, name, status, tenant_id, definition_json) "
            "VALUES (%s, %s, 'draft', %s, %s)",
            ("wf_draft_w", "draft", TENANT, catalog_store._json(_read_only_definition())))
        conn.commit()
        with conn.cursor() as cur, pytest.raises(PublishRefused) as exc:
            pin_for_request(cur, "wf_draft_w")
    assert exc.value.reason == "approval_required"


def test_a_form_submit_step_is_governed_by_its_shape_not_its_provenance():
    """RED when ``mcp_steps`` matches device writes by ``device_for`` only: a
    hand-written replay that reads a result back (a form submit) with no approval
    in front of it must not be runnable."""
    step = {"id": "submit_x", "activity": "edge_dispatch",
            "inputs": {"kind": "replay_web", "recording_id": "rec_1", "expect": "result"}}
    assert mcp_gate.mcp_step_levels({"steps": [step]}) == {"submit_x": "L3"}
    reason = mcp_gate.activation_block_reason({"steps": [step]}, tenant_id=TENANT, store=None)
    assert reason and reason.startswith(mcp_gate.ERR_APPROVAL_REQUIRED)
