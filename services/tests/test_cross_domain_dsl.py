"""Tests for cross-domain DSL v2 schema — validates parsing, v1 compat, malformed rejection."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "templates" / "_schema"
TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"


@pytest.fixture
def v2_schema() -> dict:
    return json.loads((SCHEMA_DIR / "workflow-dsl.v2.json").read_text())


@pytest.fixture
def v1_schema() -> dict:
    return json.loads((SCHEMA_DIR / "workflow-dsl.v1.json").read_text())


@pytest.fixture
def demo_workflow() -> dict:
    return json.loads((TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json").read_text())


class TestDSLv2Schema:
    """v2 schema parsing and validation."""

    def test_v2_schema_is_valid_json_schema(self, v2_schema: dict) -> None:
        jsonschema.Draft202012Validator.check_schema(v2_schema)

    def test_demo_workflow_validates_against_v2(self, v2_schema: dict, demo_workflow: dict) -> None:
        jsonschema.validate(demo_workflow, v2_schema)

    def test_v2_has_domains_array(self, v2_schema: dict) -> None:
        assert "domains" in v2_schema["properties"]

    def test_v2_has_cross_domain_aggregate_step_kind(self, v2_schema: dict) -> None:
        step_kinds = v2_schema["$defs"]["stepKind"]["enum"]
        assert "cross_domain_aggregate" in step_kinds

    def test_v2_has_entity_hint_def(self, v2_schema: dict) -> None:
        assert "entityHint" in v2_schema["$defs"]

    def test_v2_version_field_accepts_1_and_2(self, v2_schema: dict) -> None:
        version_enum = v2_schema["properties"]["version"]["enum"]
        assert 1 in version_enum
        assert 2 in version_enum


class TestV1BackwardsCompatibility:
    """v1 workflows still parse under v2 schema."""

    def test_v1_workflow_validates_against_v2(self, v2_schema: dict) -> None:
        """A minimal v1 workflow (no domains, no version field) should validate."""
        v1_workflow = {
            "nodes": [{"id": "step1", "type": "transform", "data": {"label": "Test"}}],
            "edges": [],
        }
        jsonschema.validate(v1_workflow, v2_schema)

    def test_v1_workflow_with_version_1(self, v2_schema: dict) -> None:
        v1_workflow = {
            "version": 1,
            "nodes": [{"id": "step1"}],
            "edges": [],
        }
        jsonschema.validate(v1_workflow, v2_schema)

    def test_v1_step_kinds_still_valid(self, v2_schema: dict) -> None:
        """All v1 step kinds remain valid in v2."""
        v1_kinds = ["transform", "fetch", "approval", "notify", "mapping", "reconcile", "rules", "report", "action"]
        v2_kinds = v2_schema["$defs"]["stepKind"]["enum"]
        for kind in v1_kinds:
            assert kind in v2_kinds


class TestMalformedRejection:
    """Malformed cross-domain references are rejected."""

    def test_invalid_version_rejected(self, v2_schema: dict) -> None:
        bad = {"version": 3, "nodes": [], "edges": []}
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)

    def test_domain_without_id_rejected(self, v2_schema: dict) -> None:
        bad = {
            "version": 2,
            "domains": [{"version": "1.0.0"}],
            "nodes": [],
            "edges": [],
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)

    def test_domain_without_version_rejected(self, v2_schema: dict) -> None:
        bad = {
            "version": 2,
            "domains": [{"id": "tax"}],
            "nodes": [],
            "edges": [],
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)

    def test_empty_domain_id_rejected(self, v2_schema: dict) -> None:
        bad = {
            "version": 2,
            "domains": [{"id": "", "version": "1.0.0"}],
            "nodes": [],
            "edges": [],
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)

    def test_node_with_invalid_step_type_rejected(self, v2_schema: dict) -> None:
        bad = {
            "version": 2,
            "nodes": [{"id": "s1", "type": "invalid_type"}],
            "edges": [],
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)

    def test_edge_without_source_rejected(self, v2_schema: dict) -> None:
        bad = {
            "version": 2,
            "nodes": [{"id": "s1"}],
            "edges": [{"target": "s1"}],
        }
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, v2_schema)
