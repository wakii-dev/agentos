"""R-09 (teams-unified-flow Lane F1) — BARRIER-EDGE COHERENCE at activate time.

``build_workflow_definition`` must REJECT a graph where a barrier step (a
governance_gate / approval node, or a risky_action-marked step) is NOT a
``depends_on``-ancestor of a step it governs — i.e. a step the (topo-sorted) array
places AFTER the barrier but which declares no ``depends_on`` path back to it.

WHY this is a P0 must-fix before parallel: the frontier scheduler
(``workflow._run_frontier``) serializes a barrier ONLY against steps that reach it
via ``depends_on``. The legacy linear loop accidentally protected a barrier against
EVERY step listed after it. A graph that drops the gate→step edge would therefore
run the "protected" step un-gated (in the same parallel batch as / before the gate).
The assertion restates the legacy guarantee as an explicit edge requirement and
fails loud (ValueError → activate maps to GRAPH_INVALID) rather than ship the gap.

Contract under test:
  1. A gate listed before a downstream step WITH the gate→step edge  → OK.
  2. The SAME graph with the gate→step edge REMOVED                  → ValueError.
  3. A risky_action-marked step missing the edge to a later step     → ValueError.
  4. A genuinely parallel sibling placed BEFORE the gate (not after)  → OK.
  5. A graph with no barriers is never rejected by this check.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.spec_workflow import build_workflow_definition


def _spec(skill_id: str, *, outputs=None) -> dict:
    """A minimal schema-valid skill_spec (mirrors test_spec_workflow_topo_sort)."""
    return {
        "skill_id": skill_id,
        "name": skill_id.replace("_", " ").title(),
        "skill_type": "transform",
        "inputs": [],
        "outputs": outputs if outputs is not None else [{"name": f"{skill_id}_out", "type": "table"}],
        "operations": [],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
        "version": 1,
        "code_hash": "sha256:" + "0" * 64,
    }


def test_gate_with_edge_to_downstream_step_is_coherent():
    # producer -> gate -> consumer : the gate IS an ancestor of consumer. OK.
    graph = {
        "nodes": [
            {"id": "producer"},
            {"id": "gate", "type": "governance_gate", "data": {"policy": "p", "action": "a"}},
            {"id": "consumer"},
        ],
        "edges": [
            {"source": "producer", "target": "gate"},
            {"source": "gate", "target": "consumer"},
        ],
    }
    specs = [_spec("producer"), _spec("consumer")]  # gate carries no spec
    defn = build_workflow_definition(graph, specs, workflow_id="wf_gate_ok", name="W")
    gate = next(s for s in defn["steps"] if s["id"] == "gate")
    assert gate["type"] == "governance_gate"


def test_gate_missing_edge_to_downstream_step_is_graph_invalid():
    # SAME shape but the gate->consumer edge is GONE: consumer is ordered after the
    # gate (producer -> gate, producer -> consumer puts both after producer; the topo
    # tiebreak keeps array order so consumer follows gate) yet is NOT reachable from
    # the gate → the frontier would run it un-gated. REJECT.
    graph = {
        "nodes": [
            {"id": "producer"},
            {"id": "gate", "type": "governance_gate", "data": {"policy": "p", "action": "a"}},
            {"id": "consumer"},
        ],
        "edges": [
            {"source": "producer", "target": "gate"},
            {"source": "producer", "target": "consumer"},
        ],
    }
    specs = [_spec("producer"), _spec("consumer")]
    with pytest.raises(ValueError) as ei:
        build_workflow_definition(graph, specs, workflow_id="wf_gate_gap", name="W")
    msg = str(ei.value)
    assert "gate" in msg and "consumer" in msg
    assert "depends_on" in msg  # actionable: tells the author to add the edge


def test_approval_missing_edge_is_graph_invalid():
    # An approval barrier with a later, unreachable step → REJECT.
    graph = {
        "nodes": [
            {"id": "approve", "type": "approval", "data": {"role": "finance.lead"}},
            {"id": "do_it"},
        ],
        "edges": [],  # no edge at all → do_it runs in the same batch as the approval
    }
    specs = [_spec("do_it")]
    with pytest.raises(ValueError) as ei:
        build_workflow_definition(graph, specs, workflow_id="wf_appr_gap", name="W")
    assert "approve" in str(ei.value)


def test_parallel_sibling_before_gate_is_not_governed():
    # An independent branch (free_branch) that the topo order places BEFORE the gate
    # is NOT governed by it — only steps AFTER the gate are. free_branch feeds the
    # final consumer (so it is connected, not an orphan) but has NO edge to the gate;
    # because it is ordered before the gate it is coherent.
    graph = {
        "nodes": [
            {"id": "free_branch"},
            {"id": "producer"},
            {"id": "gate", "type": "governance_gate", "data": {"policy": "p", "action": "a"}},
            {"id": "consumer"},
        ],
        "edges": [
            {"source": "producer", "target": "gate"},
            {"source": "gate", "target": "consumer"},
            {"source": "free_branch", "target": "consumer"},
        ],
    }
    specs = [_spec("free_branch"), _spec("producer"), _spec("consumer")]
    defn = build_workflow_definition(graph, specs, workflow_id="wf_free_ok", name="W")
    ids = [s["id"] for s in defn["steps"]]
    # free_branch (indegree-0, listed first) keeps its early position → before gate.
    assert ids.index("free_branch") < ids.index("gate")


def test_no_barrier_graph_is_never_rejected_by_this_check():
    # A pure data pipeline (no gate/approval/risky_action) builds fine.
    graph = {
        "nodes": [{"id": "a"}, {"id": "b"}],
        "edges": [{"source": "a", "target": "b"}],
    }
    specs = [_spec("a"), _spec("b")]
    defn = build_workflow_definition(graph, specs, workflow_id="wf_nobarrier", name="W")
    assert [s["id"] for s in defn["steps"]] == ["a", "b"]
