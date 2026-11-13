"""Tests for AI Orchestration Designer (G4) — mock mode."""
from __future__ import annotations

import pytest

from services.runtime.ai.orchestration_designer import design_orchestration
from services.runtime.builder_dsl import validate_dsl


@pytest.fixture(autouse=True)
def _llm_mock(monkeypatch):
    """Mock mode per test (``config.llm_mock_enabled`` reads LLM_MOCK at call time);
    monkeypatch restores the env so it never leaks into other modules' tests."""
    monkeypatch.setenv("LLM_MOCK", "1")


def _linear_team(n: int = 3) -> dict:
    """Linear chain: A → B → C."""
    skills = [
        {"id": "skill_a", "name": "Fetcher", "skill_type": "fetch"},
        {"id": "skill_b", "name": "Transformer", "skill_type": "transform"},
        {"id": "skill_c", "name": "Reporter", "skill_type": "report"},
    ][:n]
    ids = [a["id"] for a in skills]
    edges = [{"from": ids[i], "to": ids[i + 1]} for i in range(len(ids) - 1)]
    return {"skills": skills, "orchestration": {"edges": edges}}


def _branching_team() -> dict:
    """Fan-out: A → B, A → C, B → D, C → D, D → E (diamond with extra)."""
    skills = [
        {"id": "a", "name": "Ingest", "skill_type": "fetch"},
        {"id": "b", "name": "Transform1", "skill_type": "transform"},
        {"id": "c", "name": "Transform2", "skill_type": "reconcile"},
        {"id": "d", "name": "Merge", "skill_type": "mapping"},
        {"id": "e", "name": "Output", "skill_type": "report"},
    ]
    edges = [
        {"from": "a", "to": "b"},
        {"from": "a", "to": "c"},
        {"from": "b", "to": "d"},
        {"from": "c", "to": "d"},
        {"from": "d", "to": "e"},
    ]
    return {"skills": skills, "orchestration": {"edges": edges}}


def _diamond_team() -> dict:
    """Diamond: A → B, A → C, B → D, C → D."""
    skills = [
        {"id": "src", "name": "Source", "skill_type": "fetch"},
        {"id": "left", "name": "Left", "skill_type": "transform"},
        {"id": "right", "name": "Right", "skill_type": "reconcile"},
        {"id": "sink", "name": "Sink", "skill_type": "report"},
    ]
    edges = [
        {"from": "src", "to": "left"},
        {"from": "src", "to": "right"},
        {"from": "left", "to": "sink"},
        {"from": "right", "to": "sink"},
    ]
    return {"skills": skills, "orchestration": {"edges": edges}}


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
            "skills": [
                {"id": "x", "name": "X", "skill_type": "transform"},
                {"id": "y", "name": "Y", "skill_type": "transform"},
                {"id": "z", "name": "Z", "skill_type": "transform"},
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
        result = design_orchestration({"skills": []}, mock=True)
        assert result["ok"] is False
        assert result["error"] == "EMPTY_TEAM"

    def test_missing_skills_key(self):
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
    def test_known_skill_types_map_correctly(self):
        team = {
            "skills": [
                {"id": "a", "name": "A", "skill_type": "fetch"},
                {"id": "b", "name": "B", "skill_type": "notify"},
            ],
            "orchestration": {"edges": [{"from": "a", "to": "b"}]},
        }
        result = design_orchestration(team, mock=True)
        assert result["ok"] is True
        nodes = result["data"]["dsl"]["nodes"]
        assert nodes[0]["type"] == "fetch"
        assert nodes[1]["type"] == "notify"

    def test_unknown_skill_type_falls_back_to_transform_with_warning(self):
        team = {
            "skills": [
                {"id": "a", "name": "A", "skill_type": "unknown_thing"},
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


class TestLlmDesignPinsActivityKinds:
    """Teach E2E 2026-10-18: the LLM designer labelled an uploaded-file skill
    ``dataset_source`` ⇒ the trial ran ``dataset_read`` with no period ⇒ HTTP 500. The
    activity kinds are the COMPOSER's decision; red when ``_pin_activity_kinds`` is gone."""

    def _design(self, monkeypatch, steps):
        from types import SimpleNamespace

        from services.runtime.ai import orchestration_designer as od

        class _LLM:
            def complete_with_tool(self, **_kw):
                return SimpleNamespace(tool_input={
                    "steps": steps,
                    "edges": [{"source": "up", "target": "rec"}],
                    "parallel_groups": [],
                })

        team = {"skills": [
            {"id": "up", "name": "An Nạp", "skill_type": "form_upload"},
            {"id": "rec", "name": "An Khớp", "skill_type": "reconcile"},
            {"id": "src", "name": "An Kho", "skill_type": "dataset_source"},
        ]}
        return od._llm_design(team, None, _LLM(), "fptshop", "ts_x")

    def test_designer_activity_kind_on_a_non_activity_skill_is_dropped(self, monkeypatch):
        out = self._design(monkeypatch, [
            {"id": "up", "type": "dataset_source", "label": "Đọc sao kê"},
            {"id": "rec", "type": "reconcile", "label": "Khớp"},
            {"id": "src", "type": "transform", "label": "Kho"},
        ])
        kinds = {n["id"]: n["type"] for n in out["data"]["graph"]["nodes"]}
        assert kinds["up"] == "transform"  # form_upload's own step kind, not an I/O read
        assert kinds["rec"] == "reconcile"  # a non-activity choice is left alone
        assert kinds["src"] == "dataset_source"  # a real activity skill keeps its kind
        assert {n["id"]: n["data"]["stepType"] for n in out["data"]["graph"]["nodes"]}["up"] == "transform"

    def test_legacy_skill_shape_type_and_name_is_still_pinned(self):
        """A proposal may spell the kind ``type`` and carry no ``id`` — the deterministic
        path (``_rule_design``) reads both spellings, so this one must too. Red when the
        accessor is narrowed back to ``skill_type``/``id`` only: the dataset_source skill
        then looks type-less and keeps the designer's ``transform`` guess."""
        from types import SimpleNamespace

        from services.runtime.ai import orchestration_designer as od

        class _LLM:
            def complete_with_tool(self, **_kw):
                return SimpleNamespace(tool_input={
                    "steps": [{"id": "An Kho", "type": "transform", "label": "Kho"},
                              {"id": "An Khớp", "type": "reconcile", "label": "Khớp"}],
                    "edges": [{"source": "An Kho", "target": "An Khớp"}],
                    "parallel_groups": [],
                })

        team = {"skills": [{"name": "An Kho", "type": "dataset_source"},
                           {"name": "An Khớp", "type": "reconcile"}]}
        out = od._llm_design(team, None, _LLM(), "fptshop", "ts_x")
        kinds = {n["id"]: n["type"] for n in out["data"]["graph"]["nodes"]}
        assert kinds["An Kho"] == "dataset_source"
        assert kinds["An Khớp"] == "reconcile"
