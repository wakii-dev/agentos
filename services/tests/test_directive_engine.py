"""Tests for directive_engine.py — pure graph manipulation."""
from __future__ import annotations

import copy

import pytest

from services.runtime.ai.directive_engine import (
    _prune_orphan_nodes,
    apply_operations,
    compute_preview,
    decompose_node,
    validate_graph,
)


def _nn(node_id: str) -> dict:
    return {"id": node_id, "type": "fetch", "position": {"x": 0, "y": 0},
            "data": {"label": node_id, "stepType": "fetch", "title": node_id, "config": {}}}


@pytest.fixture
def linear_graph():
    """A -> B -> C linear graph."""
    return {
        "nodes": [
            {"id": "a", "type": "fetch", "position": {"x": 0, "y": 0}, "data": {"label": "A", "stepType": "fetch", "title": "A", "config": {}}},
            {"id": "b", "type": "transform", "position": {"x": 0, "y": 120}, "data": {"label": "B", "stepType": "transform", "title": "B", "config": {}}},
            {"id": "c", "type": "report", "position": {"x": 0, "y": 240}, "data": {"label": "C", "stepType": "report", "title": "C", "config": {}}},
        ],
        "edges": [
            {"id": "e_a_b", "source": "a", "target": "b"},
            {"id": "e_b_c", "source": "b", "target": "c"},
        ],
        "parallel_groups": [],
    }


class TestApplyAddSkill:
    def test_add_skill_after_first(self, linear_graph):
        ops = [{"type": "add_skill", "skill": {"name": "An Validate", "skill_type": "transform", "mission": "Validate", "config": {}}, "insert_after": "a"}]
        new_graph, changes = apply_operations(linear_graph, ops)

        node_ids = {n["id"] for n in new_graph["nodes"]}
        assert "an_validate" in node_ids
        assert len(new_graph["nodes"]) == 4

        # Check edges: a -> an_validate -> b -> c
        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        assert ("a", "an_validate") in edge_pairs
        assert ("an_validate", "b") in edge_pairs
        assert ("b", "c") in edge_pairs
        # Original a->b should be removed
        assert ("a", "b") not in edge_pairs

        # Changes should include node_add and edge operations
        change_types = [c["type"] for c in changes]
        assert "node_add" in change_types
        assert "edge_add" in change_types


class TestAddSkillWiringGuard:
    """RC-2 (R-02/R-03): an add_skill with NO insert_after must default to the
    current last node so the new skill is never edge-less (an orphan)."""

    def test_add_skill_without_insert_after_wires_to_last_node(self, linear_graph):
        ops = [{"type": "add_skill", "skill": {"name": "An Tail", "skill_type": "transform"}}]
        new_graph, _ = apply_operations(linear_graph, ops)
        node_ids = {n["id"] for n in new_graph["nodes"]}
        assert "an_tail" in node_ids  # the node survived (not pruned as an orphan)
        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        # Wired after the prior last node (c): c -> an_tail.
        assert ("c", "an_tail") in edge_pairs
        # And the result is a valid graph — no orphan.
        assert validate_graph(new_graph) == []

    def test_add_skill_to_empty_graph_stays_single_node(self):
        # No prior node to wire after → the new node legitimately stands alone
        # (single-node graph, not flagged as an orphan).
        empty = {"nodes": [], "edges": [], "parallel_groups": []}
        ops = [{"type": "add_skill", "skill": {"name": "An First", "skill_type": "fetch"}}]
        new_graph, _ = apply_operations(empty, ops)
        assert {n["id"] for n in new_graph["nodes"]} == {"an_first"}
        assert new_graph["edges"] == []
        assert validate_graph(new_graph) == []

    def test_explicit_insert_after_still_honored(self, linear_graph):
        ops = [{"type": "add_skill", "skill": {"name": "An Mid", "skill_type": "transform"}, "insert_after": "a"}]
        new_graph, _ = apply_operations(linear_graph, ops)
        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        assert ("a", "an_mid") in edge_pairs and ("an_mid", "b") in edge_pairs


class TestPruneOrphanNodes:
    """_prune_orphan_nodes (parallel to _prune_orphan_edges) drops 0-in/0-out nodes
    and records reason:'orphan'. Skips a single-node graph."""

    def test_prunes_isolated_node_records_change(self, linear_graph):
        linear_graph["nodes"].append(_nn("stray"))  # no edges
        changes: list[dict] = []
        _prune_orphan_nodes(linear_graph, changes)
        assert "stray" not in {n["id"] for n in linear_graph["nodes"]}
        assert any(c.get("type") == "node_remove" and c.get("reason") == "orphan"
                   and c["before"]["id"] == "stray" for c in changes)

    def test_keeps_connected_nodes(self, linear_graph):
        changes: list[dict] = []
        _prune_orphan_nodes(linear_graph, changes)
        assert {n["id"] for n in linear_graph["nodes"]} == {"a", "b", "c"}
        assert changes == []

    def test_skips_single_node_graph(self):
        graph = {"nodes": [_nn("solo")], "edges": [], "parallel_groups": []}
        changes: list[dict] = []
        _prune_orphan_nodes(graph, changes)
        # The lone node is NOT pruned (legitimate single-skill flow).
        assert {n["id"] for n in graph["nodes"]} == {"solo"}
        assert changes == []

    def test_apply_operations_severing_edge_prunes_now_isolated_node(self, linear_graph):
        # Removing the only edge into-and-out-of an interior path can strand a node.
        # Remove e_a_b: a becomes 0-in/0-out → pruned; result stays valid.
        new_graph, changes = apply_operations(linear_graph, [{"type": "remove_edge", "id": "e_a_b"}])
        assert validate_graph(new_graph) == []
        assert "a" not in {n["id"] for n in new_graph["nodes"]}
        assert any(c.get("type") == "node_remove" and c.get("reason") == "orphan" for c in changes)

    def test_total_wipe_guard_refuses_pruning_all_nodes(self):
        # remove_edge on the ONLY edge of a 2-node team strands BOTH endpoints.
        # Pruning would silently delete the WHOLE team (and the empty graph is
        # vacuously valid) — the guard must refuse, keep both nodes, and let
        # validate_graph fail-close so the caller rejects the op with the stored
        # graph UNCHANGED.
        g = {"nodes": [_nn("a"), _nn("b")],
             "edges": [{"id": "e_a_b", "source": "a", "target": "b"}],
             "parallel_groups": []}
        new_graph, changes = apply_operations(g, [{"type": "remove_edge", "id": "e_a_b"}])
        assert {n["id"] for n in new_graph["nodes"]} == {"a", "b"}  # nothing deleted
        assert not any(c.get("type") == "node_remove" for c in changes)
        errors = validate_graph(new_graph)
        assert "Node a is orphaned" in errors and "Node b is orphaned" in errors

    def test_prune_orphan_nodes_skips_total_wipe(self):
        # Direct unit check of the guard: an all-orphan multi-node graph is returned
        # untouched (no prune, no changes) instead of being emptied.
        g = {"nodes": [_nn("x"), _nn("y")], "edges": [], "parallel_groups": []}
        changes: list[dict] = []
        _prune_orphan_nodes(g, changes)
        assert {n["id"] for n in g["nodes"]} == {"x", "y"}
        assert changes == []


class TestApplyRemoveSkill:
    def test_remove_with_reconnect(self, linear_graph):
        ops = [{"type": "remove_skill", "skill_id": "b", "reconnect": True}]
        new_graph, changes = apply_operations(linear_graph, ops)

        node_ids = {n["id"] for n in new_graph["nodes"]}
        assert "b" not in node_ids
        assert len(new_graph["nodes"]) == 2

        # a should connect directly to c
        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        assert ("a", "c") in edge_pairs

    def test_remove_without_reconnect(self, linear_graph):
        ops = [{"type": "remove_skill", "skill_id": "b", "reconnect": False}]
        new_graph, changes = apply_operations(linear_graph, ops)

        node_ids = {n["id"] for n in new_graph["nodes"]}
        assert "b" not in node_ids
        # No bridge edge
        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        assert ("a", "c") not in edge_pairs


class TestApplyReorder:
    def test_reorder_without_cycle(self, linear_graph):
        # Move c to be after a (before b): a -> c -> b
        ops = [{"type": "reorder", "skill_id": "c", "new_position_after": "a"}]
        new_graph, changes = apply_operations(linear_graph, ops)

        edge_pairs = [(e["source"], e["target"]) for e in new_graph["edges"]]
        assert ("a", "c") in edge_pairs
        assert ("c", "b") in edge_pairs

        # Validate no cycle
        errors = validate_graph(new_graph)
        assert errors == []


class TestValidateGraph:
    def test_catches_cycle(self):
        graph = {
            "nodes": [
                {"id": "a", "type": "fetch", "position": {}, "data": {}},
                {"id": "b", "type": "transform", "position": {}, "data": {}},
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b"},
                {"id": "e2", "source": "b", "target": "a"},
            ],
        }
        errors = validate_graph(graph)
        assert any("cycle" in e.lower() for e in errors)

    def test_catches_missing_node(self):
        graph = {
            "nodes": [{"id": "a", "type": "fetch", "position": {}, "data": {}}],
            "edges": [{"id": "e1", "source": "a", "target": "nonexistent"}],
        }
        errors = validate_graph(graph)
        assert any("missing" in e.lower() for e in errors)

    def test_valid_graph_no_errors(self, linear_graph):
        errors = validate_graph(linear_graph)
        assert errors == []

    def test_catches_orphan_node(self, linear_graph):
        # R-03: a node with 0 incoming AND 0 outgoing edges is an orphan.
        linear_graph["nodes"].append(_nn("lonely"))  # no edges touch it
        errors = validate_graph(linear_graph)
        assert "Node lonely is orphaned" in errors

    def test_single_node_graph_not_orphaned(self):
        # A legitimate single-skill flow (source-and-sink) is NOT an orphan.
        graph = {"nodes": [_nn("only")], "edges": [], "parallel_groups": []}
        assert validate_graph(graph) == []

    def test_node_with_only_incoming_not_orphaned(self, linear_graph):
        # c has an incoming edge (b->c) but no outgoing — a legitimate terminal node.
        errors = validate_graph(linear_graph)
        assert not any("orphan" in e.lower() for e in errors)

    def test_orphan_not_double_counted_with_missing_endpoint(self):
        # A dangling-edge error must not ALSO surface a spurious orphan (the orphan
        # check only runs when there are no endpoint errors).
        graph = {
            "nodes": [_nn("a"), _nn("b")],
            "edges": [{"id": "e1", "source": "a", "target": "ghost"}],
        }
        errors = validate_graph(graph)
        assert any("missing" in e.lower() for e in errors)
        assert not any("orphan" in e.lower() for e in errors)


class TestComputePreview:
    def test_does_not_mutate_input(self, linear_graph):
        original = copy.deepcopy(linear_graph)
        ops = [{"type": "add_skill", "skill": {"name": "An New", "skill_type": "transform", "mission": "x", "config": {}}, "insert_after": "a"}]
        result = compute_preview(linear_graph, ops)

        # Original unchanged
        assert linear_graph == original
        # Preview has new node
        assert len(result["preview_graph"]["nodes"]) == 4
        assert result["validation_errors"] == []

    def test_returns_validation_errors_for_bad_ops(self):
        # Graph where adding a branch creates a cycle
        graph = {
            "nodes": [
                {"id": "a", "type": "fetch", "position": {}, "data": {}},
                {"id": "b", "type": "transform", "position": {}, "data": {}},
            ],
            "edges": [{"id": "e1", "source": "a", "target": "b"}],
            "parallel_groups": [],
        }
        # Add branch from b back to a (creates cycle)
        ops = [{"type": "add_branch", "from_skill_id": "b", "condition": "x", "true_target": "a", "false_target": "a"}]
        result = compute_preview(graph, ops)
        assert len(result["validation_errors"]) > 0


class TestApplyUpdateConfig:
    """update_config accepts both a dot-path set and a bulk-merge (the shape the
    LLM directive parser emits for 'make this skill do X')."""

    def test_path_set(self, linear_graph):
        ops = [{"type": "update_config", "skill_id": "a", "path": "schedule", "value": "monthly"}]
        new_graph, changes = apply_operations(linear_graph, ops)
        node = next(n for n in new_graph["nodes"] if n["id"] == "a")
        assert node["data"]["config"]["schedule"] == "monthly"
        assert len(changes) == 1 and changes[0]["type"] == "config_update"

    def test_bulk_merge_without_path(self, linear_graph):
        # Regression: the LLM emits {skill_id, value:{...config...}} with NO path.
        # Previously KeyError('path') silently skipped this → directive no-op.
        ops = [{"type": "update_config", "skill_id": "a", "value": {
            "loop_mode": True, "entity_tokens": ["t1", "t2", "t3"], "files_per_token": 2,
        }}]
        new_graph, changes = apply_operations(linear_graph, ops)
        cfg = next(n for n in new_graph["nodes"] if n["id"] == "a")["data"]["config"]
        assert cfg["loop_mode"] is True
        assert cfg["entity_tokens"] == ["t1", "t2", "t3"]
        assert cfg["files_per_token"] == 2
        assert len(changes) == 1 and changes[0]["type"] == "config_update"

    def test_bulk_merge_preserves_existing_keys(self, linear_graph):
        linear_graph["nodes"][0]["data"]["config"] = {"source": "CQT Portal", "schedule": "monthly"}
        ops = [{"type": "update_config", "skill_id": "a", "value": {"loop_mode": True}}]
        new_graph, _ = apply_operations(linear_graph, ops)
        cfg = next(n for n in new_graph["nodes"] if n["id"] == "a")["data"]["config"]
        assert cfg == {"source": "CQT Portal", "schedule": "monthly", "loop_mode": True}

    def test_noop_when_nothing_actionable(self, linear_graph):
        # No path and a non-dict value → no change, no crash.
        ops = [{"type": "update_config", "skill_id": "a", "value": "scalar"}]
        _, changes = apply_operations(linear_graph, ops)
        assert changes == []

    def test_missing_skill_is_skipped(self, linear_graph):
        ops = [{"type": "update_config", "skill_id": "nope", "value": {"x": 1}}]
        _, changes = apply_operations(linear_graph, ops)
        assert changes == []


class TestOrphanEdgePruning:
    """apply_operations must never emit edges pointing at non-existent nodes —
    those make validate_graph fail (GRAPH_INVALID) and block approve."""

    def test_prunes_edge_to_hallucinated_node(self, linear_graph):
        # An operation that (via the LLM) adds an edge to a node that doesn't exist.
        # Simulate by injecting an orphan edge through a malformed graph + reorder.
        linear_graph["edges"].append({"id": "e_a_ghost", "source": "a", "target": "ghost"})
        # A no-op-ish update_config triggers apply_operations → pruning runs.
        new_graph, changes = apply_operations(linear_graph, [{"type": "update_config", "skill_id": "a", "value": {"x": 1}}])
        assert validate_graph(new_graph) == []  # orphan gone → valid
        assert all(not (e["target"] == "ghost") for e in new_graph["edges"])
        assert any(c.get("reason") == "orphan" for c in changes)

    def test_remove_skill_leaves_no_orphans(self, linear_graph):
        new_graph, _ = apply_operations(linear_graph, [{"type": "remove_skill", "skill_id": "b", "reconnect": True}])
        assert validate_graph(new_graph) == []
        ids = {n["id"] for n in new_graph["nodes"]}
        for e in new_graph["edges"]:
            assert e["source"] in ids and e["target"] in ids

    def test_valid_graph_unaffected(self, linear_graph):
        new_graph, _ = apply_operations(linear_graph, [{"type": "update_config", "skill_id": "a", "path": "k", "value": "v"}])
        assert len(new_graph["edges"]) == 2  # both original edges kept
        assert validate_graph(new_graph) == []


class TestDecomposeNode:
    """Wave 3: decompose_node replaces one node with N, fanning the original's
    edges, and must NEVER produce a cycle or a desync from a valid input."""

    def test_replaces_node_and_fans_edges(self, linear_graph):
        # A -> B -> C, decompose B into b_hcm, b_hni.
        g = decompose_node(linear_graph, "b", [_nn("b_hcm"), _nn("b_hni")])
        ids = {n["id"] for n in g["nodes"]}
        assert "b" not in ids and {"b_hcm", "b_hni"} <= ids
        # Each copy inherits B's predecessor (A) and successor (C).
        pairs = {(e["source"], e["target"]) for e in g["edges"]}
        assert {("a", "b_hcm"), ("a", "b_hni"), ("b_hcm", "c"), ("b_hni", "c")} == pairs
        assert validate_graph(g) == []  # still a valid DAG

    def test_isolated_node_decomposes_without_edges(self, linear_graph):
        linear_graph["nodes"].append(_nn("iso"))  # no edges
        g = decompose_node(linear_graph, "iso", [_nn("iso_x"), _nn("iso_y")])
        ids = {n["id"] for n in g["nodes"]}
        assert "iso" not in ids and {"iso_x", "iso_y"} <= ids
        # R-02/R-03 anti-orphan: an ISOLATED original has no in/out edges to fan, so
        # the copies would otherwise be stranded orphans. decompose_node now anchors
        # them after the current terminal node (here: c) — exactly as a no-anchor
        # add_skill appends to the tail — so the result is a WIRED, valid graph.
        edge_pairs = {(e["source"], e["target"]) for e in g["edges"]}
        assert ("c", "iso_x") in edge_pairs and ("c", "iso_y") in edge_pairs
        errors = validate_graph(g)
        assert errors == []  # no orphan, no cycle

    def test_diamond_predecessor_and_successor_no_cycle(self):
        # P -> X, X -> S, and P -> S (diamond, valid DAG). Decomposing X must keep
        # it acyclic even though P is "above" S.
        g = {
            "nodes": [_nn("p"), _nn("x"), _nn("s")],
            "edges": [{"id": "e_p_x", "source": "p", "target": "x"},
                      {"id": "e_x_s", "source": "x", "target": "s"},
                      {"id": "e_p_s", "source": "p", "target": "s"}],
            "parallel_groups": [],
        }
        out = decompose_node(g, "x", [_nn("x1"), _nn("x2")])
        assert validate_graph(out) == []  # no cycle introduced
        pairs = {(e["source"], e["target"]) for e in out["edges"]}
        assert {("p", "x1"), ("p", "x2"), ("x1", "s"), ("x2", "s"), ("p", "s")} == pairs

    def test_absent_node_adds_copy_wired_to_tail(self, linear_graph):
        # old_id not in graph (spec/graph drift) → the copy is still added AND, to
        # avoid stranding it as an orphan (R-02/R-03), wired after the current last
        # node (c). No crash, no orphan, no cycle.
        g = decompose_node(linear_graph, "ghost", [_nn("ghost_a")])
        assert "ghost_a" in {n["id"] for n in g["nodes"]}
        edge_pairs = {(e["source"], e["target"]) for e in g["edges"]}
        assert ("c", "ghost_a") in edge_pairs
        assert validate_graph(g) == []

    def test_decompose_whole_graph_chains_copies(self):
        # old_id IS the entire graph (single node) → no surviving node to anchor to;
        # the copies are CHAINED so none is a 0-in/0-out orphan in a >1-node graph.
        g0 = {"nodes": [_nn("solo")], "edges": [], "parallel_groups": []}
        g = decompose_node(g0, "solo", [_nn("s1"), _nn("s2"), _nn("s3")])
        ids = {n["id"] for n in g["nodes"]}
        assert ids == {"s1", "s2", "s3"}
        edge_pairs = {(e["source"], e["target"]) for e in g["edges"]}
        assert ("s1", "s2") in edge_pairs and ("s2", "s3") in edge_pairs
        assert validate_graph(g) == []

    def test_duplicate_copy_ids_deduped(self, linear_graph):
        # Two new nodes share an id → only one node added (no duplicate node).
        g = decompose_node(linear_graph, "b", [_nn("b_dup"), _nn("b_dup")])
        b_dups = [n for n in g["nodes"] if n["id"] == "b_dup"]
        assert len(b_dups) == 1
        # And the fanned edges are deduped by id too (no duplicate e_a_b_dup).
        eids = [e["id"] for e in g["edges"]]
        assert len(eids) == len(set(eids))
        assert validate_graph(g) == []

    def test_does_not_mutate_input(self, linear_graph):
        before = copy.deepcopy(linear_graph)
        decompose_node(linear_graph, "b", [_nn("b1")])
        assert linear_graph == before


class TestSetPosition:
    """set_position moves a node WITHOUT touching edges or failing validation
    (interactive editor drag-to-reposition)."""

    def test_sets_position_and_emits_position_update(self, linear_graph):
        edges_before = copy.deepcopy(linear_graph["edges"])
        ops = [{"type": "set_position", "skill_id": "b", "x": 321, "y": 654}]
        new_graph, changes = apply_operations(linear_graph, ops)

        node_b = next(n for n in new_graph["nodes"] if n["id"] == "b")
        assert node_b["position"] == {"x": 321.0, "y": 654.0}
        # Edges untouched.
        assert new_graph["edges"] == edges_before
        # Emits exactly one position_update change with before/after.
        pos_changes = [c for c in changes if c["type"] == "position_update"]
        assert len(pos_changes) == 1
        assert pos_changes[0]["after"] == {"skill_id": "b", "position": {"x": 321.0, "y": 654.0}}
        # validate_graph always passes (no structural change).
        assert validate_graph(new_graph) == []

    def test_noop_on_missing_node(self, linear_graph):
        ops = [{"type": "set_position", "skill_id": "ghost", "x": 1, "y": 2}]
        new_graph, changes = apply_operations(linear_graph, ops)
        assert changes == []
        # Nothing moved.
        assert new_graph["nodes"] == linear_graph["nodes"]

    def test_noop_on_malformed_position(self, linear_graph):
        ops = [{"type": "set_position", "skill_id": "b", "x": "left", "y": None}]
        _, changes = apply_operations(linear_graph, ops)
        assert changes == []


class TestAddEdge:
    """Raw add_edge for the editor's direct connect (onConnect)."""

    def test_appends_well_formed_edge(self, linear_graph):
        # a -> c is not present; both nodes exist; not a cycle (c has no path to a).
        ops = [{"type": "add_edge", "source": "a", "target": "c"}]
        new_graph, changes = apply_operations(linear_graph, ops)
        new_edge = next((e for e in new_graph["edges"] if e["id"] == "e_a_c"), None)
        assert new_edge == {"id": "e_a_c", "source": "a", "target": "c"}
        assert any(c["type"] == "edge_add" and c["after"]["id"] == "e_a_c" for c in changes)
        assert validate_graph(new_graph) == []

    def test_refuses_duplicate_edge(self, linear_graph):
        ops = [{"type": "add_edge", "source": "a", "target": "b"}]  # already exists
        new_graph, changes = apply_operations(linear_graph, ops)
        assert [c for c in changes if c["type"] == "edge_add"] == []
        assert len([e for e in new_graph["edges"] if e["source"] == "a" and e["target"] == "b"]) == 1

    def test_refuses_edge_to_missing_node(self, linear_graph):
        ops = [{"type": "add_edge", "source": "a", "target": "ghost"}]
        new_graph, changes = apply_operations(linear_graph, ops)
        assert [c for c in changes if c["type"] == "edge_add"] == []
        assert all(e["target"] != "ghost" for e in new_graph["edges"])

    def test_refuses_self_loop(self, linear_graph):
        ops = [{"type": "add_edge", "source": "a", "target": "a"}]
        _, changes = apply_operations(linear_graph, ops)
        assert [c for c in changes if c["type"] == "edge_add"] == []

    def test_cycle_closing_edge_yields_validate_errors(self, linear_graph):
        # c -> a closes the cycle a->b->c->a. The edge IS appended (both nodes
        # exist, not a duplicate) but validate_graph must then flag a cycle so the
        # route returns 422 and refuses to persist.
        ops = [{"type": "add_edge", "source": "c", "target": "a"}]
        new_graph, _ = apply_operations(linear_graph, ops)
        assert any(e["source"] == "c" and e["target"] == "a" for e in new_graph["edges"])
        errors = validate_graph(new_graph)
        assert any("cycle" in e.lower() for e in errors)


class TestRemoveEdge:
    """remove_edge by id and by (source, target)."""

    def test_remove_by_id(self, linear_graph):
        ops = [{"type": "remove_edge", "id": "e_a_b"}]
        new_graph, changes = apply_operations(linear_graph, ops)
        assert all(e["id"] != "e_a_b" for e in new_graph["edges"])
        assert any(c["type"] == "edge_remove" for c in changes)
        # b is now orphaned only as a node with no incoming edge — still valid.
        assert validate_graph(new_graph) == []

    def test_remove_by_source_target(self, linear_graph):
        ops = [{"type": "remove_edge", "source": "b", "target": "c"}]
        new_graph, _ = apply_operations(linear_graph, ops)
        assert all(not (e["source"] == "b" and e["target"] == "c") for e in new_graph["edges"])


class TestAddSkillWithPosition:
    def test_add_skill_honours_position(self, linear_graph):
        ops = [{"type": "add_skill",
                "skill": {"name": "An Drop", "skill_type": "transform", "position": {"x": 480, "y": 96}}}]
        new_graph, _ = apply_operations(linear_graph, ops)
        node = next(n for n in new_graph["nodes"] if n["id"] == "an_drop")
        assert node["position"] == {"x": 480.0, "y": 96.0}

    def test_add_skill_defaults_position_when_absent(self, linear_graph):
        ops = [{"type": "add_skill", "skill": {"name": "An NoPos", "skill_type": "transform"}}]
        new_graph, _ = apply_operations(linear_graph, ops)
        node = next(n for n in new_graph["nodes"] if n["id"] == "an_nopos")
        assert node["position"] == {"x": 100, "y": 100}

    def test_add_skill_needs_spec_flag(self, linear_graph):
        ops = [{"type": "add_skill", "skill": {"name": "An Editor", "skill_type": "transform", "needs_spec": True}}]
        new_graph, _ = apply_operations(linear_graph, ops)
        node = next(n for n in new_graph["nodes"] if n["id"] == "an_editor")
        assert node["data"].get("needs_spec") is True


class TestEditorRoundTrip:
    """design_orchestration → apply set_position/add_edge → validate clean."""

    def test_round_trip_clean(self, linear_graph):
        ops = [
            {"type": "set_position", "skill_id": "a", "x": 0, "y": 0},
            {"type": "set_position", "skill_id": "b", "x": 0, "y": 120},
            {"type": "add_edge", "source": "a", "target": "c"},  # a fan-out, no cycle
        ]
        new_graph, changes = apply_operations(linear_graph, ops)
        assert validate_graph(new_graph) == []
        assert next(n for n in new_graph["nodes"] if n["id"] == "a")["position"] == {"x": 0.0, "y": 0.0}
        assert any(e["id"] == "e_a_c" for e in new_graph["edges"])
