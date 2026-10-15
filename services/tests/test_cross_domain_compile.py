"""Tests for the cross-domain compiler (MR-P / D2).

``compile_cross_domain_to_workflow`` turns a v2 cross-domain workflow into a standard
runnable ``WorkflowDefinition`` so the EXISTING single-domain engine (RunWorkflow +
run_skill_spec + the governed-approval activity) executes it — no parallel engine, no
fabricated rows. Proves:

  (a) a 2-domain (tax × bank) workflow compiles to a definition whose steps are
      skill_spec / approval / noop with the correct depends_on, an injected
      governed-approval at the boundary, and ONLY EXECUTABLE_STEP_TYPES;
  (c) a functional capability that resolves NO skill → typed refusal (no fabricated
      success);
  + the synthesized skill_spec is a REAL, validatable executable spec (not theater).
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.workers.bootstrap_enterprise import bootstrap_enterprise_registry
from services.runtime.cross_domain.compile import (
    CrossDomainCompileError,
    compile_cross_domain_to_workflow,
)
from services.runtime.domain_registry import registry as domain_registry
from services.runtime.specs.step_vocab import EXECUTABLE_STEP_TYPES


@pytest.fixture(autouse=True)
def _register_domains():
    """Register the tax/bank domains so the boundary gate can resolve the to-domain's
    approver role."""
    for did, owner in (("tax_reconciliation", "finance.tax_lead"),
                       ("bank_reconciliation", "finance.bank_ops")):
        domain_registry.register(
            did, name=did, owner_role=owner,
            default_approver_role="finance.director", template_ids=[])


@pytest.fixture
def registry():
    return bootstrap_enterprise_registry()


def _tax_bank_workflow() -> dict:
    return {
        "metadata": {"id": "cross_domain.tax_bank.v1", "name": "Tax × Bank"},
        "domains": [
            {"id": "tax_reconciliation"},
            {"id": "bank_reconciliation"},
        ],
        "nodes": [
            {"id": "tax_step", "type": "reconcile",
             "data": {"label": "Tax", "stepType": "reconcile",
                      "domain": "tax_reconciliation", "capability": "reconcile.bi_cqt"}},
            {"id": "bank_step", "type": "reconcile",
             "data": {"label": "Bank", "stepType": "reconcile",
                      "domain": "bank_reconciliation", "capability": "reconcile.bank_txn"}},
            {"id": "aggregate_step", "type": "cross_domain_aggregate",
             "data": {"label": "Aggregate", "stepType": "cross_domain_aggregate",
                      "sources": ["tax_step", "bank_step"]}},
        ],
        "edges": [
            {"id": "e1", "source": "tax_step", "target": "bank_step"},
            {"id": "e2", "source": "tax_step", "target": "aggregate_step"},
            {"id": "e3", "source": "bank_step", "target": "aggregate_step"},
        ],
    }


# ── (a) compile mapping + boundary gate + executable types ───────────────────

def test_compile_maps_nodes_to_executable_steps(registry):
    defn = compile_cross_domain_to_workflow(_tax_bank_workflow(), registry=registry)
    steps = {s["id"]: s for s in defn["steps"]}

    # Every emitted step is an EXECUTABLE type (the engines dispatch on these).
    assert all(s["type"] in EXECUTABLE_STEP_TYPES for s in defn["steps"]), \
        {s["id"]: s["type"] for s in defn["steps"]}

    # The two functional nodes compiled to ai_generated (carrying a real skill_spec)
    # under their resolved persona ids; the aggregate to a noop.
    tax_id = "reconcile_bi_cqt_v1"   # An Hoa (finance tax persona)
    bank_id = "reconcile_bank_txn_v1"  # An Binh (bank persona)
    assert steps[tax_id]["type"] == "ai_generated"
    assert steps[bank_id]["type"] == "ai_generated"
    assert steps[tax_id]["config"]["skill_spec"]["operations"], "carries a runnable spec"
    assert steps["aggregate_step"]["type"] == "noop"

    # A governed-approval gate was INJECTED on the domain boundary tax → bank, with
    # the to-domain's (bank) default approver role.
    gate_ids = [sid for sid, s in steps.items()
                if s["type"] == "approval" and sid.startswith("xdgate__")]
    assert len(gate_ids) == 1, gate_ids
    gate = steps[gate_ids[0]]
    assert gate["approver_role"] == "finance.director"
    # The gate must carry a guard so the workflow body does NOT auto-skip it — a
    # guardless approval auto-approves by 'system' WITHOUT evaluating the governance
    # policy, which would make the boundary "gate" theater.
    assert gate.get("guard"), "boundary gate must carry a guard (no auto-skip bypass)"

    # depends_on wiring: gate depends on tax; bank depends on the gate (the hop is
    # gated BEFORE the bank step runs); aggregate fans in from both functional steps.
    assert gate["depends_on"] == [tax_id]
    assert steps[bank_id]["depends_on"] == [gate_ids[0]]
    assert set(steps["aggregate_step"]["depends_on"]) == {tax_id, bank_id}


def test_boundary_gate_is_genuinely_governed_not_auto_skipped(registry):
    """The injected boundary gate's guard makes ``RunWorkflow`` route it through the
    GOVERNED approval path (``record_governed_approval_step`` → policy evaluate),
    NOT the auto-skip branch.

    ``RunWorkflow._execute_step`` computes ``auto_skip = not guard(guard_expr, vars_)``;
    a guardless approval → ``auto_skip=True`` → auto-approve by 'system' without ANY
    policy evaluation. We assert the SAME evaluator the workflow body uses
    (``specs.guard.eval_guard``, default=False as the body passes) returns True for the
    gate's guard → ``auto_skip=False`` → the platform approval policy is evaluated."""
    from services.runtime.specs.guard import eval_guard

    defn = compile_cross_domain_to_workflow(_tax_bank_workflow(), registry=registry)
    gate = next(s for s in defn["steps"]
                if s["type"] == "approval" and s["id"].startswith("xdgate__"))
    guard_expr = gate.get("guard")
    assert guard_expr, "gate carries a guard"
    # The workflow body: auto_skip = not guard(...); a True guard → auto_skip=False →
    # the governed path runs (evaluate the platform policy / quorum), not auto-skip.
    assert eval_guard(guard_expr, {}, default=False) is True
    auto_skip = not eval_guard(guard_expr, {}, default=False)
    assert auto_skip is False, "boundary gate must NOT auto-skip (would bypass governance)"


def test_compile_no_boundary_gate_when_no_cross_domain_edge(registry):
    """A single-domain pair of steps gets NO injected gate (the gate is reserved for
    the cross-domain hop)."""
    wf = _tax_bank_workflow()
    # Make both functional steps the SAME domain → the tax→bank edge is no longer a
    # boundary, so no gate is injected.
    wf["nodes"][1]["data"]["domain"] = "tax_reconciliation"
    # bank_txn capability still resolves a (bank) persona — distinct id, valid compile.
    defn = compile_cross_domain_to_workflow(wf, registry=registry)
    assert not any(s["type"] == "approval" and s["id"].startswith("xdgate__")
                   for s in defn["steps"])


def test_synth_skill_spec_is_real_and_executes(registry):
    """The synthesized executable spec is a REAL skill-fidelity spec that runs through
    the interpreter and produces a real output — not a fabricated success."""
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.validator import validate_skill_spec
    from services.runtime.specs.run_skill_spec_exec import records_to_frame

    defn = compile_cross_domain_to_workflow(_tax_bank_workflow(), registry=registry)
    seeds = defn["_cross_domain_seed_inputs"]
    spec = next(s["config"]["skill_spec"] for s in defn["steps"]
                if s["id"] == "reconcile_bank_txn_v1")
    assert validate_skill_spec(spec).ok, "synth spec must validate"

    # Feed the per-step const seed (as the interpreter would after table coercion).
    input_name = spec["inputs"][0]["name"]
    seed_records = seeds[input_name]
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {input_name: records_to_frame(seed_records)}))
    frame = result.outputs["cross_domain_result"]
    assert len(frame) == 1
    rec = frame.to_dict("records")[0]
    assert rec["domain"] == "bank_reconciliation"
    assert rec["capability"] == "reconcile.bank_txn"
    # The const-context seed carries the PERSONA (roster identity) alongside the
    # domain + capability — ``cross_domain/compile._seed_const_input`` emits
    # ``worker_id``; the node id lives in ``skill_id`` on the spec, not in the frame.
    assert rec["worker_id"] == "reconcile_bank_txn_v1"
    assert rec["executed"] is True  # the op genuinely ran


# ── (c) typed refusal: a capability with no skill ────────────────────────────

def test_capability_with_no_skill_refuses(registry):
    wf = _tax_bank_workflow()
    wf["nodes"][0]["data"]["capability"] = "reconcile.no_such_capability"
    with pytest.raises(CrossDomainCompileError) as ei:
        compile_cross_domain_to_workflow(wf, registry=registry)
    assert "reconcile.no_such_capability" in str(ei.value)


def test_two_nodes_sharing_one_persona_refuses(registry):
    """Two functional nodes that resolve the SAME persona collide on the spec id —
    refused as a TYPED compile error (not a raw 500), since each node must map to its
    own skill."""
    wf = _tax_bank_workflow()
    # Both functional nodes now declare the SAME capability → same persona.
    wf["nodes"][1]["data"]["capability"] = "reconcile.bi_cqt"
    with pytest.raises(CrossDomainCompileError) as ei:
        compile_cross_domain_to_workflow(wf, registry=registry)
    assert "persona" in str(ei.value).lower()


def test_seed_inputs_keyed_by_step_input_name(registry):
    """Each functional step's const seed is keyed by ITS OWN unique input name so the
    flat run-input seeding can't collide across steps."""
    defn = compile_cross_domain_to_workflow(_tax_bank_workflow(), registry=registry)
    seeds = defn["_cross_domain_seed_inputs"]
    assert set(seeds) == {
        "cross_domain_context__reconcile_bi_cqt_v1",
        "cross_domain_context__reconcile_bank_txn_v1",
    }
