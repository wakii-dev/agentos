"""Tests for D2.0 — Graph↔Runtime DSL bridge."""
from __future__ import annotations

import pytest

from services.runtime.ai.dsl_bridge import (
    BridgeError,
    graph_to_runtime,
    runtime_to_graph,
    validate_graph_with_configs,
    validate_node_config,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_runtime_dsl():
    return {
        "steps": [
            {"id": "s1", "type": "transform", "title": "Chuẩn hoá", "config": {"filters": [], "group_columns": ["MA_KH"]}, "depends_on": []},
            {"id": "s2", "type": "reconcile", "title": "Đối soát", "config": {"join_key": "MAP", "tolerance": {"CL_DT": 100}}, "depends_on": ["s1"]},
            {"id": "s3", "type": "report", "title": "Báo cáo", "config": {"output_files": ["result.xlsx"]}, "depends_on": ["s2"]},
        ]
    }


@pytest.fixture
def sample_graph_dsl():
    return {
        "nodes": [
            {"id": "n1", "type": "transform", "position": {"x": 0, "y": 0}, "data": {"label": "Chuẩn hoá", "stepType": "transform", "filters": [], "group_columns": ["MA_KH"]}},
            {"id": "n2", "type": "reconcile", "position": {"x": 200, "y": 0}, "data": {"label": "Đối soát", "stepType": "reconcile", "join_key": "MAP", "tolerance": {"CL_DT": 100}}},
        ],
        "edges": [{"source": "n1", "target": "n2"}],
    }


# ── 1. Round-trip: runtime → graph → runtime ────────────────────────────────

def test_round_trip_runtime_to_graph_to_runtime(sample_runtime_dsl):
    graph = runtime_to_graph(sample_runtime_dsl)
    back = graph_to_runtime(graph)

    assert len(back["steps"]) == 3
    for orig, rt in zip(sample_runtime_dsl["steps"], back["steps"]):
        assert rt["id"] == orig["id"]
        assert rt["type"] == orig["type"]
        assert rt["config"] == orig["config"]
    # depends_on preserved
    assert back["steps"][1]["depends_on"] == ["s1"]
    assert back["steps"][2]["depends_on"] == ["s2"]


# ── 2. Round-trip reverse: graph → runtime → graph ──────────────────────────

def test_round_trip_graph_to_runtime_to_graph(sample_graph_dsl):
    runtime = graph_to_runtime(sample_graph_dsl)
    graph = runtime_to_graph(runtime)

    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1
    assert graph["edges"][0]["source"] == "n1"
    assert graph["edges"][0]["target"] == "n2"
    # Types preserved
    for orig, rt in zip(sample_graph_dsl["nodes"], graph["nodes"]):
        assert rt["id"] == orig["id"]
        assert rt["type"] == orig["type"]


# ── 3. Topological layout ───────────────────────────────────────────────────

def test_runtime_to_graph_topological_positions(sample_runtime_dsl):
    graph = runtime_to_graph(sample_runtime_dsl)
    pos = {n["id"]: n["position"] for n in graph["nodes"]}
    # s1 has no deps → depth 0, s2 depends on s1 → depth 1, s3 depends on s2 → depth 2
    assert pos["s1"]["x"] < pos["s2"]["x"]
    assert pos["s2"]["x"] < pos["s3"]["x"]


# ── 4. graph_to_runtime depends_on from edges ───────────────────────────────

def test_graph_to_runtime_depends_on(sample_graph_dsl):
    runtime = graph_to_runtime(sample_graph_dsl)
    step_map = {s["id"]: s for s in runtime["steps"]}
    assert step_map["n2"]["depends_on"] == ["n1"]
    assert "depends_on" not in step_map["n1"]


# ── 5. validate_node_config valid ───────────────────────────────────────────

def test_validate_node_config_valid():
    node = {"id": "t1", "type": "transform", "data": {"label": "X", "stepType": "transform", "filters": [], "group_columns": ["A"]}}
    errors = validate_node_config(node)
    assert errors == []


# ── 6. validate_node_config invalid ─────────────────────────────────────────

def test_validate_node_config_invalid_type():
    node = {"id": "r1", "type": "reconcile", "data": {"label": "X", "stepType": "reconcile", "tolerance": "string_not_object"}}
    errors = validate_node_config(node)
    assert len(errors) >= 1
    assert any("tolerance" in e["path"] for e in errors)
    assert all(e["kind"] == "config_schema" for e in errors)


# ── 7. validate_node_config unknown type ────────────────────────────────────

def test_validate_node_config_unknown_type():
    node = {"id": "x1", "type": "nonexistent_type", "data": {"label": "X", "stepType": "nonexistent_type"}}
    errors = validate_node_config(node)
    assert len(errors) == 1
    assert "unknown agent type" in errors[0]["message"]


# ── 8. validate_graph_with_configs mixed ────────────────────────────────────

def test_validate_graph_with_configs_mixed():
    graph = {
        "nodes": [
            {"id": "ok", "type": "transform", "data": {"label": "OK", "stepType": "transform", "filters": []}},
            {"id": "bad", "type": "reconcile", "data": {"label": "Bad", "stepType": "reconcile", "tolerance": "wrong"}},
        ],
        "edges": [],
    }
    errors = validate_graph_with_configs(graph)
    assert len(errors) >= 1
    assert any("bad" in e["path"] for e in errors)
    assert not any("ok" in e["path"] for e in errors)


# ── 9. Empty config — no errors if schema has no required fields ────────────

def test_validate_node_config_empty_data():
    node = {"id": "e1", "type": "transform", "data": {"label": "Empty", "stepType": "transform"}}
    errors = validate_node_config(node)
    assert errors == []
