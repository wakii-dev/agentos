"""Tests for onboarding workflow draft generator."""
import pytest

from services.runtime.onboarding.workflow_draft_generator import generate_workflow_draft, WorkflowDraft


class TestGenerateWorkflowDraft:
    def _skeleton(self, **overrides):
        base = {
            "name": "test_pack",
            "version": "1.0.0",
            "vertical": "finance",
            "description": "Test pack",
            "templates": [
                {
                    "id": "finance.data_ingestion",
                    "name": "Data Ingestion",
                    "steps": ["fetch", "validate", "transform", "store"],
                }
            ],
            "detectors": [],
            "transformers": [],
            "rbac_roles": ["finance.admin"],
        }
        base.update(overrides)
        return base

    def test_basic_generation(self):
        result = generate_workflow_draft(self._skeleton())
        assert result.valid is True
        assert result.workflow_dsl.get("version") == 2

    def test_has_nodes(self):
        result = generate_workflow_draft(self._skeleton())
        nodes = result.workflow_dsl.get("nodes", [])
        assert len(nodes) == 4  # fetch, validate, transform, store

    def test_has_edges(self):
        result = generate_workflow_draft(self._skeleton())
        edges = result.workflow_dsl.get("edges", [])
        assert len(edges) == 3  # 4 nodes → 3 sequential edges

    def test_has_metadata(self):
        result = generate_workflow_draft(self._skeleton())
        meta = result.workflow_dsl.get("metadata", {})
        assert "name" in meta
        assert meta.get("vertical") == "finance"

    def test_has_domains(self):
        result = generate_workflow_draft(self._skeleton())
        domains = result.workflow_dsl.get("domains", [])
        assert len(domains) == 1
        assert domains[0]["id"] == "finance"

    def test_empty_templates(self):
        result = generate_workflow_draft(self._skeleton(templates=[]))
        assert result.valid is False
        assert len(result.errors) > 0

    def test_to_dict(self):
        result = generate_workflow_draft(self._skeleton())
        d = result.to_dict()
        assert "workflow_dsl" in d
        assert d["valid"] is True

    def test_summary(self):
        result = generate_workflow_draft(self._skeleton())
        assert "4 steps" in result.summary

    def test_with_profile(self):
        profile = {"columns": [{"name": "amount", "dtype": "float"}], "row_count": 50}
        result = generate_workflow_draft(self._skeleton(), profile_dict=profile)
        assert result.valid is True
