"""MR-N / P2-2 — canonical DSL vocabulary: ``step_vocab.map_designer_kind`` is a
TOTAL, SAFE map from every designer kind to an executable step type, and
``build_workflow_definition`` emits ONLY executable step types.

Contracts under test:
  1. TOTALITY — every ``builder_dsl.STEP_KINDS`` member (plus the extra designer
     kinds) maps to a member of ``EXECUTABLE_STEP_TYPES``.
  2. SAFETY — a gate kind (``rules`` / ``governance_gate``) and an approval kind
     (``approval`` / ``human``) NEVER map to ``ai_generated``, even when a spec is
     present (a spec must not let a gate/approval skip enforcement).
  3. build_workflow_definition emits only EXECUTABLE_STEP_TYPES for the 15 shipped
     templates + the 5 usecase seeds.
  4. parallel_groups coherence — an incoherent group raises ValueError (→ activate
     maps to GRAPH_INVALID); a coherent group is accepted.

Deterministic: NO LLM, NO Temporal, NO network.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.builder_dsl import STEP_KINDS
from services.runtime.specs.step_vocab import (
    EXECUTABLE_STEP_TYPES,
    map_designer_kind,
)
from services.runtime.ai.spec_workflow import build_workflow_definition


# The extra designer kinds the builder/composer uses that are NOT in the
# data-flow STEP_KINDS enum but MUST still map (governance/approval/noop).
_EXTRA_DESIGNER_KINDS = ("governance_gate", "human", "noop")

_GATE_KINDS = ("rules", "governance_gate")
_APPROVAL_KINDS = ("approval", "human")


class TestTotality:
    def test_every_step_kind_maps_to_executable_type(self):
        """Every DSL ``STEP_KINDS`` member maps to a valid executable type, with
        and without a spec — the map is total and never raises."""
        for kind in STEP_KINDS:
            for has_spec in (True, False):
                result = map_designer_kind(kind, has_spec=has_spec)
                assert result in EXECUTABLE_STEP_TYPES, (
                    f"kind {kind!r} (has_spec={has_spec}) → {result!r} not in "
                    f"{sorted(EXECUTABLE_STEP_TYPES)}"
                )

    def test_extra_designer_kinds_map(self):
        for kind in _EXTRA_DESIGNER_KINDS:
            for has_spec in (True, False):
                assert map_designer_kind(kind, has_spec=has_spec) in EXECUTABLE_STEP_TYPES

    def test_unknown_kind_falls_back_to_spec_presence_default(self):
        # An unrecognised future kind degrades to "run the spec or noop" — never a
        # silently-skipped gate.
        assert map_designer_kind("totally_new_kind", has_spec=True) == "ai_generated"
        assert map_designer_kind("totally_new_kind", has_spec=False) == "noop"
        assert map_designer_kind(None, has_spec=True) == "ai_generated"
        assert map_designer_kind(None, has_spec=False) == "noop"
        assert map_designer_kind("", has_spec=False) == "noop"


class TestSafetyNeverMisroutesGateOrApproval:
    def test_gate_kinds_never_become_ai_generated(self):
        for kind in _GATE_KINDS:
            for has_spec in (True, False):
                got = map_designer_kind(kind, has_spec=has_spec)
                assert got == "governance_gate", (
                    f"GATE kind {kind!r} (has_spec={has_spec}) must route to "
                    f"governance_gate, got {got!r}"
                )
                assert got != "ai_generated"

    def test_approval_kinds_never_become_ai_generated(self):
        for kind in _APPROVAL_KINDS:
            for has_spec in (True, False):
                got = map_designer_kind(kind, has_spec=has_spec)
                assert got == "approval", (
                    f"APPROVAL kind {kind!r} (has_spec={has_spec}) must route to "
                    f"approval, got {got!r}"
                )
                assert got != "ai_generated"

    def test_spec_backed_kinds_route_by_spec_presence(self):
        for kind in ("fetch", "transform", "reconcile", "mapping", "detect",
                     "report", "narrative", "action", "sentinel",
                     "evaluator"):
            assert map_designer_kind(kind, has_spec=True) == "ai_generated"
            assert map_designer_kind(kind, has_spec=False) == "noop"

    def test_notify_is_an_activity_with_or_without_spec(self):
        # teach-recorded-workflow-e2e D-12 / TD-0662: notify SENDS (notify_send), so
        # it is activity-backed — a spec-less notify used to compile to noop.
        for has_spec in (True, False):
            assert map_designer_kind("notify", has_spec=has_spec) == "activity"


def _spec(skill_id: str, *, inputs=None, outputs=None) -> dict:
    return {
        "skill_id": skill_id,
        "name": skill_id.replace("_", " ").title(),
        "skill_type": "transform",
        "inputs": inputs if inputs is not None else [],
        "outputs": outputs if outputs is not None else [
            {"name": f"{skill_id}_out", "type": "table"}],
        "operations": [],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "t", "confidence": 0.5},
        "version": 1,
        "code_hash": "sha256:" + "0" * 64,
    }


class TestTypedNodeRouting:
    def test_typed_approval_node_compiles_to_approval_not_ai_generated(self):
        # A node typed ``approval`` that ALSO happens to carry a spec must compile to
        # an ``approval`` step (carrying the role), NOT ``ai_generated``.
        graph = {
            "nodes": [
                {"id": "fetch_x", "data": {"label": "Fetch"}},
                {"id": "gate_approve", "type": "approval",
                 "data": {"label": "Approve", "approverRole": "finance.lead"}},
            ],
            "edges": [{"source": "fetch_x", "target": "gate_approve"}],
        }
        # Provide a spec for BOTH nodes (the approval would have been misrouted to
        # ai_generated by the old spec-presence-only rule).
        specs = [_spec("fetch_x"), _spec("gate_approve")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_a", name="W")
        by_id = {s["id"]: s for s in defn["steps"]}
        assert by_id["gate_approve"]["type"] == "approval", by_id["gate_approve"]
        assert by_id["gate_approve"].get("approver_role") == "finance.lead"
        assert by_id["fetch_x"]["type"] == "ai_generated"

    def test_typed_governance_gate_node_compiles_to_gate(self):
        graph = {
            "nodes": [
                {"id": "src", "data": {"label": "Src"}},
                {"id": "gate", "type": "governance_gate",
                 "data": {"label": "Gate", "policy": "finance.payment.v1",
                          "action": "approve.payment"}},
            ],
            "edges": [{"source": "src", "target": "gate"}],
        }
        specs = [_spec("src"), _spec("gate")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_g", name="W")
        by_id = {s["id"]: s for s in defn["steps"]}
        assert by_id["gate"]["type"] == "governance_gate", by_id["gate"]
        assert by_id["gate"].get("policy") == "finance.payment.v1"
        assert by_id["gate"].get("action") == "approve.payment"

    def test_untyped_node_keeps_spec_presence_default(self):
        # Back-compat: an UNTYPED node with a spec → ai_generated; without → noop.
        graph = {
            "nodes": [{"id": "a", "data": {}}, {"id": "b", "data": {}}],
            "edges": [{"source": "a", "target": "b"}],
        }
        specs = [_spec("a")]  # only a has a spec
        defn = build_workflow_definition(graph, specs, workflow_id="wf_u", name="W")
        by_id = {s["id"]: s for s in defn["steps"]}
        assert by_id["a"]["type"] == "ai_generated"
        assert by_id["b"]["type"] == "noop"


class TestEmittedStepsAreExecutable:
    def _all_template_files(self) -> list[Path]:
        tpl_dir = Path(__file__).resolve().parents[2] / "templates"
        return sorted(p for p in tpl_dir.glob("*.json"))

    def test_shipped_templates_only_use_executable_step_types(self):
        # The 15 shipped templates persist a runnable WorkflowDefinition directly
        # (they are not graph-shaped through build_workflow_definition), so assert
        # their step types are already members of the executable set the engines
        # branch on — i.e. no template ships an undispatchable type.
        engine_types = EXECUTABLE_STEP_TYPES | {
            # The shipped hand-written templates also use these generic DSL step
            # types, which the engines' generic ("activity") branch dispatches.
            "transform", "fetch", "notify", "mapping", "reconcile", "rules",
            "report", "action", "detect", "narrative", "sentinel", "evaluator",
        }
        files = self._all_template_files()
        assert files, "no shipped templates found"
        for p in files:
            data = json.loads(p.read_text(encoding="utf-8"))
            steps = data.get("steps")
            if not isinstance(steps, list):
                continue  # not a runnable-definition template (e.g. a schema)
            for step in steps:
                st = step.get("type")
                assert st in engine_types, (
                    f"template {p.name} step {step.get('id')!r} has type {st!r} "
                    f"the engines don't dispatch"
                )

    def test_usecase_seeds_emit_only_executable_step_types(self):
        # The usecase seeds flow THROUGH build_workflow_definition (via
        # build_team_definition), so every emitted step type must be in
        # EXECUTABLE_STEP_TYPES.
        from services.runtime.ai import builtin_usecase_teams as but

        teams = but._USECASE_TEAMS
        assert teams, "no usecase teams registered"
        for team in teams:
            defn = but.build_team_definition(
                team["graph"], team["skill_specs"],
                workflow_id=team["workflow_id"], name=team["name"],
                domain=team["domain"], fetch_snapshots=team.get("fetch_snapshots") or {},
            )
            for step in defn["steps"]:
                assert step["type"] in EXECUTABLE_STEP_TYPES, (
                    f"usecase {team['workflow_id']!r} emitted step {step['id']!r} "
                    f"type {step['type']!r} not in {sorted(EXECUTABLE_STEP_TYPES)}"
                )


class TestParallelGroupCoherence:
    def test_incoherent_group_raises_graph_invalid(self):
        # left depends on root; right has NO deps → they are NOT co-ready, so a
        # parallel group {left, right} is incoherent.
        graph = {
            "nodes": [{"id": "root"}, {"id": "left"}, {"id": "right"}],
            "edges": [{"source": "root", "target": "left"}],
            "parallel_groups": [["left", "right"]],
        }
        specs = [_spec("root"), _spec("left"), _spec("right")]
        with pytest.raises(ValueError, match="INCOHERENT"):
            build_workflow_definition(graph, specs, workflow_id="wf_pg", name="W")

    def test_coherent_group_accepted(self):
        # left and right BOTH depend only on root → co-ready → coherent.
        graph = {
            "nodes": [{"id": "root"}, {"id": "left"}, {"id": "right"}],
            "edges": [
                {"source": "root", "target": "left"},
                {"source": "root", "target": "right"},
            ],
            "parallel_groups": [["left", "right"]],
        }
        specs = [_spec("root"), _spec("left"), _spec("right")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_pg_ok", name="W")
        assert {s["id"] for s in defn["steps"]} == {"root", "left", "right"}

    def test_independent_roots_group_is_coherent(self):
        # Two no-dep roots share the empty frontier → coherent.
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [],
            "parallel_groups": [["a", "b"]],
        }
        specs = [_spec("a"), _spec("b")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_roots", name="W")
        assert {s["id"] for s in defn["steps"]} == {"a", "b"}

    def test_group_with_unknown_member_is_ignored_for_coherence(self):
        # A member not present as a real node is skipped (node/edge validation owns
        # that); the remaining single real member is trivially coherent.
        graph = {
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"source": "a", "target": "b"}],
            "parallel_groups": [["a", "ghost"]],
        }
        specs = [_spec("a"), _spec("b")]
        defn = build_workflow_definition(graph, specs, workflow_id="wf_ghost", name="W")
        assert {s["id"] for s in defn["steps"]} == {"a", "b"}
