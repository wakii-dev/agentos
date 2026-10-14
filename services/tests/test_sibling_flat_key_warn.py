"""R-10 (teams-unified-flow Lane G1) — AUTHORING WARN: two parallel siblings emit
the same flat ``${key}``.

The frontier flattens each step's outputs into the shared ``vars_`` by NAME via
``setdefault`` (first-writer-wins, deterministic array-index order). Two co-ready
siblings (same ``depends_on`` predecessor set) that each declare an output with the
SAME name therefore silently shadow each other: a downstream bare ``${key}`` ref
resolves to whichever sibling has the lower array index. That is determinism-safe
but AMBIGUOUS — surface it (non-blocking) so the author disambiguates with a
namespaced ``${step.key}`` ref.

Contract under test:
  1. Two siblings emitting the SAME flat output → exactly one warn (not a block).
  2. Siblings emitting DISTINCT outputs → no warn.
  3. Non-siblings (different predecessor sets) emitting the same name → no warn.
  4. The build still SUCCEEDS (the warn does not raise / GRAPH_INVALID).
"""
from __future__ import annotations

import logging

from services.runtime.ai.spec_workflow import (
    _warn_sibling_flat_key_collisions,
    build_workflow_definition,
)


def _spec(agent_id: str, output_names: list[str]) -> dict:
    return {
        "agent_id": agent_id,
        "name": agent_id.title(),
        "archetype": "transform",
        "inputs": [],
        "outputs": [{"name": n, "type": "table"} for n in output_names],
        "operations": [],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
        "version": 1,
        "code_hash": "sha256:" + "0" * 64,
    }


# ── unit (the detector function directly) ─────────────────────────────────────

def test_sibling_collision_detected():
    steps = [
        {"id": "root"},
        {"id": "sibA", "depends_on": ["root"]},
        {"id": "sibB", "depends_on": ["root"]},
        {"id": "sink", "depends_on": ["sibA", "sibB"]},
    ]
    node_spec = {
        "root": _spec("root", ["root_out"]),
        "sibA": _spec("sibA", ["shared", "a_only"]),
        "sibB": _spec("sibB", ["shared", "b_only"]),
        "sink": _spec("sink", ["sink_out"]),
    }
    deps = {"sibA": ["root"], "sibB": ["root"], "sink": ["sibA", "sibB"]}
    warns = _warn_sibling_flat_key_collisions(steps, node_spec, deps, "wf_x")
    assert len(warns) == 1
    assert "shared" in warns[0] and "sibA" in warns[0] and "sibB" in warns[0]
    assert "${step.shared}" in warns[0]  # actionable remedy


def test_distinct_outputs_no_warn():
    steps = [
        {"id": "root"},
        {"id": "sibA", "depends_on": ["root"]},
        {"id": "sibB", "depends_on": ["root"]},
    ]
    node_spec = {
        "root": _spec("root", ["root_out"]),
        "sibA": _spec("sibA", ["a_only"]),
        "sibB": _spec("sibB", ["b_only"]),
    }
    deps = {"sibA": ["root"], "sibB": ["root"]}
    assert _warn_sibling_flat_key_collisions(steps, node_spec, deps, "wf_y") == []


def test_non_siblings_same_name_no_warn():
    # Different predecessor sets → not co-ready siblings → not a fan-in race.
    steps = [
        {"id": "p1"},
        {"id": "p2"},
        {"id": "c1", "depends_on": ["p1"]},
        {"id": "c2", "depends_on": ["p2"]},
    ]
    node_spec = {
        "p1": _spec("p1", []),
        "p2": _spec("p2", []),
        "c1": _spec("c1", ["dup"]),
        "c2": _spec("c2", ["dup"]),
    }
    deps = {"c1": ["p1"], "c2": ["p2"]}
    assert _warn_sibling_flat_key_collisions(steps, node_spec, deps, "wf_z") == []


# ── integration (through build_workflow_definition; warn, not block) ──────────

def test_build_warns_but_does_not_block_on_sibling_collision(caplog):
    graph = {
        "nodes": [{"id": "root"}, {"id": "sibA"}, {"id": "sibB"}, {"id": "sink"}],
        "edges": [
            {"source": "root", "target": "sibA"},
            {"source": "root", "target": "sibB"},
            {"source": "sibA", "target": "sink"},
            {"source": "sibB", "target": "sink"},
        ],
    }
    specs = [
        _spec("root", ["root_out"]),
        _spec("sibA", ["shared"]),
        _spec("sibB", ["shared"]),
        _spec("sink", ["sink_out"]),
    ]
    with caplog.at_level(logging.WARNING, logger="agentops.ai.spec_workflow"):
        defn = build_workflow_definition(graph, specs, workflow_id="wf_sib", name="W")
    # Build SUCCEEDED (warn is non-blocking).
    assert len(defn["steps"]) == 4
    assert any(
        "parallel siblings" in r.getMessage() and "shared" in r.getMessage()
        for r in caplog.records
    ), [r.getMessage() for r in caplog.records]
