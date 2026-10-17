"""S4 plan compilation + ``plan_hash`` + S5 gate (SDD ch.3.4 / 3.5).

The gate tests are the red-when-removed set for the authorisation invariants:
a target outside the allowed set is refused even with perfect confidence, and a
write never comes out of the gate as ``allow``.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import gate as intent_gate
from services.runtime.intent import plan as intent_plan
from services.runtime.intent.labels import LabelError

EMPTY = intent_plan.TargetSchema()


def _plan(label="kb:hr", *, schema=EMPTY, inputs=None, effects="read", level=0,
          missing_override=None):
    built = intent_plan.compile_plan(
        label=label, turn_id="turn_1", label_source="t0", confidence=0.9,
        schema=schema, inputs=inputs, effects=effects, delegation_level=level)
    if missing_override is not None:
        built = intent_plan.JobPlan(**{**built.__dict__,
                                       "missing": tuple(missing_override)})
    return built


# ── plan_hash ────────────────────────────────────────────────────────────────

def test_plan_hash_is_canonical_over_parameter_order():
    """Two spellings of the same work MUST hash the same — the hash is the
    idempotency key of the dispatched effect (ch.7 B-P0-4)."""
    left = intent_plan.plan_hash("run_workflow", "workflow:w", {"a": 1, "b": 2})
    right = intent_plan.plan_hash("run_workflow", "workflow:w", {"b": 2, "a": 1})
    assert left == right
    assert left.startswith("sha256:")


def test_plan_hash_changes_with_kind_target_and_params():
    base = intent_plan.plan_hash("run_workflow", "workflow:w", {"a": 1})
    assert base != intent_plan.plan_hash("run_skill", "workflow:w", {"a": 1})
    assert base != intent_plan.plan_hash("run_workflow", "workflow:x", {"a": 1})
    assert base != intent_plan.plan_hash("run_workflow", "workflow:w", {"a": 2})


def test_vietnamese_parameters_do_not_change_the_hash_shape():
    value = intent_plan.plan_hash("action", "action:t", {"ghi_chú": "đối soát"})
    assert len(value) == len("sha256:") + 64


# ── compile_plan ─────────────────────────────────────────────────────────────

def test_kind_and_target_come_from_the_label():
    built = _plan("workflow:wf_a")
    assert (built.kind, built.target) == ("run_workflow", "workflow:wf_a")


def test_an_unknown_required_input_becomes_missing_not_a_guess():
    schema = intent_plan.TargetSchema(required=("ct_file", "mb_statement"))
    built = _plan("workflow:wf_a", schema=schema, inputs={"ct_file": "s3://x"})
    assert built.missing == ("mb_statement",)


def test_an_unknown_parameter_key_is_dropped_not_forwarded():
    """A chat surface must not be able to smuggle a field into a workflow."""
    schema = intent_plan.TargetSchema(required=("period",))
    built = _plan("workflow:wf_a", schema=schema,
                  inputs={"period": "2026-10-13", "admin_override": True})
    assert built.params == {"period": "2026-10-13"}


def test_a_none_value_does_not_satisfy_a_required_field():
    schema = intent_plan.TargetSchema(required=("period",))
    assert _plan("workflow:wf_a", schema=schema,
                 inputs={"period": None}).missing == ("period",)


def test_an_invalid_label_fails_loud():
    with pytest.raises(LabelError):
        _plan("hoi-dap")


def test_the_gate_starts_unresolved_and_plans_are_immutable():
    built = _plan()
    assert built.gate == intent_plan.GATE_ASK
    gated = intent_plan.with_gate(built, intent_plan.GATE_ALLOW)
    assert gated.gate == intent_plan.GATE_ALLOW
    assert built.gate == intent_plan.GATE_ASK  # original untouched
    assert gated.plan_hash == built.plan_hash


def test_there_is_no_agentic_kind():
    """B dropped the free-running loop design (OQ-5): no branch may hand an
    uncompilable turn to a free-running loop (spec fact-fix #14)."""
    assert "agentic" not in intent_plan.__dict__.get("KINDS", ())
    from services.runtime.intent.labels import KINDS

    assert "agentic" not in KINDS


# ── target_schema from the REAL contracts ────────────────────────────────────

def test_workflow_schema_reads_definition_json_inputs(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, owner_sub, status, "
            "definition_json) VALUES ('wf_t1', 'fptshop', 'Đối soát', 'me', "
            "'published', %s::jsonb)",
            ['{"inputs": [{"name": "ct_file"}, {"name": "note", '
             '"required": false}]}'])
    pg_conn.commit()
    schema = intent_plan.target_schema(pg_conn, "workflow:wf_t1",
                                       tenant_id="fptshop")
    assert schema.required == ("ct_file",)
    assert schema.optional == ("note",)
    assert schema.source == "workflow"


def test_a_workflow_in_another_tenant_is_not_visible(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, owner_sub, status) "
            "VALUES ('wf_t2', 'long_chau', 'X', 'me', 'published')")
    pg_conn.commit()
    with pytest.raises(intent_plan.PlanError):
        intent_plan.target_schema(pg_conn, "workflow:wf_t2",
                                  tenant_id="fptshop")


def test_tool_schema_comes_from_the_registry():
    from services.runtime.tools.builtin_tools import register_builtin_tools

    register_builtin_tools()
    schema = intent_plan.target_schema(None, "action:knowledge.search",
                                       tenant_id="fptshop")
    assert "query" in schema.required
    assert schema.source == "tool"


def test_an_unregistered_tool_fails_loud():
    with pytest.raises(intent_plan.PlanError):
        intent_plan.target_schema(None, "action:nope.not_a_tool",
                                  tenant_id="fptshop")


def test_skill_type_schema_comes_from_the_registry():
    schema = intent_plan.target_schema(None, "skill:report",
                                       tenant_id="fptshop")
    assert schema.source == "skill_type"


# ── S5 gate ──────────────────────────────────────────────────────────────────

def test_a_target_outside_the_allowed_set_is_denied_even_at_full_confidence():
    """RED when the RBAC layer leaves the gate (SDD 3.10 test (d))."""
    built = intent_plan.compile_plan(
        label="workflow:wf_secret", turn_id="t", label_source="t1",
        confidence=1.0, schema=EMPTY, effects="read", delegation_level=0)
    decision = intent_gate.policy_gate(built, allowed=["kb:hr"])
    assert (decision.gate, decision.layer) == ("deny", 1)


def test_a_policy_deny_beats_everything_below_it():
    built = _plan("kb:hr")
    decision = intent_gate.policy_gate(
        built, allowed=["kb:hr"], policy_decision={"effect": "deny"})
    assert decision.gate == "deny"


def test_policy_requires_review_escalates_to_ask():
    decision = intent_gate.policy_gate(
        _plan("kb:hr"), allowed=["kb:hr"],
        policy_decision={"effect": "allow", "requires_review": True})
    assert (decision.gate, decision.reason) == ("ask", "policy_requires_review")


def test_a_write_never_comes_out_as_allow():
    built = _plan("workflow:wf_a", effects="write")
    decision = intent_gate.policy_gate(built, allowed=["workflow:wf_a"])
    assert decision.gate == "ask"


def test_l3_needs_a_human_even_for_a_read():
    built = _plan("action:x", effects="read", level=3)
    decision = intent_gate.policy_gate(built, allowed=["action:x"])
    assert (decision.gate, decision.reason) == ("ask", "delegation_level")


def test_an_irreversible_effect_always_asks():
    built = _plan("action:x", effects=intent_plan.EFFECT_IRREVERSIBLE)
    assert intent_gate.policy_gate(built, allowed=["action:x"]).gate == "ask"


def test_a_read_only_low_level_plan_is_allowed():
    decision = intent_gate.policy_gate(_plan("kb:hr"), allowed=["kb:hr"])
    assert (decision.gate, decision.layer) == ("allow", 3)


def test_a_missing_parameter_asks_rather_than_allowing():
    built = _plan("kb:hr", missing_override=["period"])
    assert intent_gate.policy_gate(built, allowed=["kb:hr"]).gate == "ask"


# ── effects + delegation come from the registries, never the model ──────────

def test_an_unknown_tool_is_treated_as_the_most_dangerous_thing():
    effects, level = intent_gate.effect_and_level("action:nope", kind="action")
    assert effects == intent_plan.EFFECT_IRREVERSIBLE
    assert level == 5


def test_a_low_risk_tool_is_a_read():
    from services.runtime.tools.builtin_tools import register_builtin_tools

    register_builtin_tools()
    effects, level = intent_gate.effect_and_level("action:knowledge.search",
                                                  kind="action")
    assert effects == intent_plan.EFFECT_READ
    assert level <= 1


def test_a_medium_risk_tool_is_a_write():
    from services.runtime.tools.builtin_tools import register_builtin_tools

    register_builtin_tools()
    effects, _ = intent_gate.effect_and_level("action:http_fetch", kind="action")
    assert effects == intent_plan.EFFECT_WRITE


def test_a_workflow_is_at_least_a_write():
    effects, _ = intent_gate.effect_and_level("workflow:wf_a",
                                              kind="run_workflow")
    assert effects == intent_plan.EFFECT_WRITE


def test_kb_teach_and_brain_only_read():
    for label, kind in (("kb:hr", "kb_answer"), ("teach", "teach"),
                        ("brain", "brain")):
        effects, level = intent_gate.effect_and_level(label, kind=kind)
        assert (effects, level) == (intent_plan.EFFECT_READ, 0)


def test_an_unknown_skill_type_needs_a_human():
    _, level = intent_gate.effect_and_level("skill:not_a_type",
                                            kind="run_skill")
    assert level >= intent_gate.HUMAN_APPROVAL_LEVEL


@pytest.mark.parametrize("raw,expected", [
    ("L3", 3), (3, 3), ("3", 3), ("L9", 5), ("", 3), (None, 3), ("x", 3),
])
def test_delegation_level_parsing_is_fail_safe(raw, expected):
    assert intent_gate._as_level(raw) == expected
