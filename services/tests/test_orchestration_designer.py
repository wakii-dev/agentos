"""Tests for AI Orchestration Designer (G4) — mock mode."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("LLM_MOCK", "1")

from services.runtime.ai.orchestration_designer import design_orchestration
from services.runtime.builder_dsl import validate_dsl


def _linear_team(n: int = 3) -> dict:
    """Linear chain: A → B → C."""
    agents = [
        {"id": "agent_a", "name": "Fetcher", "archetype": "fetch"},
        {"id": "agent_b", "name": "Transformer", "archetype": "transform"},
        {"id": "agent_c", "name": "Reporter", "archetype": "report"},
    ][:n]
    ids = [a["id"] for a in agents]
    edges = [{"from": ids[i], "to": ids[i + 1]} for i in range(len(ids) - 1)]
    return {"agents": agents, "orchestration": {"edges": edges}}


def _branching_team() -> dict:
    """Fan-out: A → B, A → C, B → D, C → D, D → E (diamond with extra)."""
    agents = [
        {"id": "a", "name": "Ingest", "archetype": "fetch"},
        {"id": "b", "name": "Transform1", "archetype": "transform"},
        {"id": "c", "name": "Transform2", "archetype": "reconcile"},
        {"id": "d", "name": "Merge", "archetype": "mapping"},
        {"id": "e", "name": "Output", "archetype": "report"},
    ]
    edges = [
        {"from": "a", "to": "b"},
        {"from": "a", "to": "c"},
        {"from": "b", "to": "d"},
        {"from": "c", "to": "d"},
        {"from": "d", "to": "e"},
    ]
    return {"agents": agents, "orchestration": {"edges": edges}}


def _diamond_team() -> dict:
    """Diamond: A → B, A → C, B → D, C → D."""
    agents = [
        {"id": "src", "name": "Source", "archetype": "fetch"},
        {"id": "left", "name": "Left", "archetype": "transform"},
        {"id": "right", "name": "Right", "archetype": "reconcile"},
        {"id": "sink", "name": "Sink", "archetype": "report"},
    ]
    edges = [
        {"from": "src", "to": "left"},
        {"from": "src", "to": "right"},
        {"from": "left", "to": "sink"},
        {"from": "right", "to": "sink"},
    ]
    return {"agents": agents, "orchestration": {"edges": edges}}


class TestLinearTeam:
    def test_produces_valid_dsl_with_3_steps(self):
        result = design_orchestration(_linear_team(3), mock=True)
        assert result["ok"] is True
        dsl = result["data"]["dsl"]
        assert len(dsl["nodes"]) == 3
        assert len(dsl["edges"]) == 2
        # Validate via builder_dsl
        vr = validate_dsl(dsl)
        assert vr.ok, f"validate_dsl failed: {vr.errors}"

    def test_no_parallel_groups_in_linear(self):
        result = design_orchestration(_linear_team(3), mock=True)
        assert result["ok"] is True
        groups = result["data"]["graph"]["parallel_groups"]
        assert groups == []

    def test_no_cycles(self):
        result = design_orchestration(_linear_team(3), mock=True)
        assert result["ok"] is True
        dsl = result["data"]["dsl"]
        vr = validate_dsl(dsl)
        assert vr.ok


class TestBranchingTeam:
    def test_parallel_groups_populated(self):
        result = design_orchestration(_branching_team(), mock=True)
        assert result["ok"] is True
        groups = result["data"]["graph"]["parallel_groups"]
        # b and c share same predecessor (a) → parallel group
        assert len(groups) >= 1
        flat = [item for g in groups for item in g]
        assert "b" in flat and "c" in flat

    def test_valid_dsl(self):
        result = design_orchestration(_branching_team(), mock=True)
        assert result["ok"] is True
        vr = validate_dsl(result["data"]["dsl"])
        assert vr.ok, f"validate_dsl failed: {vr.errors}"


class TestCycleDetection:
    def test_cycle_returns_error(self):
        team = {
            "agents": [
                {"id": "x", "name": "X", "archetype": "transform"},
                {"id": "y", "name": "Y", "archetype": "transform"},
                {"id": "z", "name": "Z", "archetype": "transform"},
            ],
            "orchestration": {
                "edges": [
                    {"from": "x", "to": "y"},
                    {"from": "y", "to": "z"},
                    {"from": "z", "to": "x"},  # cycle
                ]
            },
        }
        result = design_orchestration(team, mock=True)
        assert result["ok"] is False
        assert result["error"] == "CYCLE_DETECTED"


class TestEmptyTeam:
    def test_empty_returns_error(self):
        result = design_orchestration({"agents": []}, mock=True)
        assert result["ok"] is False
        assert result["error"] == "EMPTY_TEAM"

    def test_missing_agents_key(self):
        result = design_orchestration({}, mock=True)
        assert result["ok"] is False
        assert result["error"] == "EMPTY_TEAM"


class TestDiamondTeam:
    def test_valid_dsl(self):
        result = design_orchestration(_diamond_team(), mock=True)
        assert result["ok"] is True
        vr = validate_dsl(result["data"]["dsl"])
        assert vr.ok, f"validate_dsl failed: {vr.errors}"

    def test_parallel_groups(self):
        result = design_orchestration(_diamond_team(), mock=True)
        assert result["ok"] is True
        groups = result["data"]["graph"]["parallel_groups"]
        assert len(groups) >= 1
        flat = [item for g in groups for item in g]
        assert "left" in flat and "right" in flat


class TestStepKindMapping:
    def test_known_archetypes_map_correctly(self):
        team = {
            "agents": [
                {"id": "a", "name": "A", "archetype": "fetch"},
                {"id": "b", "name": "B", "archetype": "notify"},
            ],
            "orchestration": {"edges": [{"from": "a", "to": "b"}]},
        }
        result = design_orchestration(team, mock=True)
        assert result["ok"] is True
        nodes = result["data"]["dsl"]["nodes"]
        assert nodes[0]["type"] == "fetch"
        assert nodes[1]["type"] == "notify"

    def test_unknown_archetype_falls_back_to_transform_with_warning(self):
        team = {
            "agents": [
                {"id": "a", "name": "A", "archetype": "unknown_thing"},
            ],
            "orchestration": {"edges": []},
        }
        result = design_orchestration(team, mock=True)
        assert result["ok"] is True
        nodes = result["data"]["dsl"]["nodes"]
        assert nodes[0]["type"] == "transform"
        warnings = result["data"]["validation"]["warnings"]
        assert any("unknown_thing" in w for w in warnings)


class TestOutputStructure:
    def test_output_has_required_keys(self):
        result = design_orchestration(_linear_team(3), mock=True)
        assert result["ok"] is True
        data = result["data"]
        assert "dsl" in data
        assert "graph" in data
        assert "validation" in data
        assert "nodes" in data["graph"]
        assert "edges" in data["graph"]
        assert "parallel_groups" in data["graph"]
        assert "ok" in data["validation"]
        assert "errors" in data["validation"]
        assert "warnings" in data["validation"]

    def test_dsl_has_required_schema_fields(self):
        result = design_orchestration(_linear_team(3), mock=True)
        dsl = result["data"]["dsl"]
        assert "nodes" in dsl
        assert "edges" in dsl
        # Each node has id and type
        for node in dsl["nodes"]:
            assert "id" in node
            assert "type" in node


class TestThreeShapesValidateDsl:
    """3 different test team shapes all generate valid DSL passing validate_dsl()."""

    @pytest.mark.parametrize("team_fn", [_linear_team, _branching_team, _diamond_team])
    def test_all_shapes_pass_validate_dsl(self, team_fn):
        team = team_fn() if team_fn != _linear_team else team_fn(3)
        result = design_orchestration(team, mock=True)
        assert result["ok"] is True
        vr = validate_dsl(result["data"]["dsl"])
        assert vr.ok, f"Shape {team_fn.__name__} failed validate_dsl: {vr.errors}"
