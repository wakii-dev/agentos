"""Tests for WS 2.10 service catalog templates — validate JSON parse and required fields."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

TEMPLATES_DIR = Path("templates")
NEW_TEMPLATES = [
    "loss_detection.s3.v1.json",
    "contract_review.s4.v1.json",
    "customer_support.s5.v1.json",
]

REQUIRED_FIELDS = ["$schema", "id", "name", "description", "version", "domain", "inputs", "steps", "outputs"]


class TestServiceCatalogTemplates:
    """Each new service template must be valid JSON with required DSL fields."""

    @pytest.mark.parametrize("template_name", NEW_TEMPLATES)
    def test_template_parses_as_json(self, template_name: str):
        path = TEMPLATES_DIR / template_name
        assert path.exists(), f"Template not found: {path}"
        with open(path) as f:
            data = json.load(f)
        assert isinstance(data, dict)

    @pytest.mark.parametrize("template_name", NEW_TEMPLATES)
    def test_template_has_required_fields(self, template_name: str):
        path = TEMPLATES_DIR / template_name
        with open(path) as f:
            data = json.load(f)
        for field in REQUIRED_FIELDS:
            assert field in data, f"Missing required field '{field}' in {template_name}"

    @pytest.mark.parametrize("template_name", NEW_TEMPLATES)
    def test_template_has_steps(self, template_name: str):
        path = TEMPLATES_DIR / template_name
        with open(path) as f:
            data = json.load(f)
        assert len(data["steps"]) >= 2, f"Template {template_name} should have ≥2 steps"

    @pytest.mark.parametrize("template_name", NEW_TEMPLATES)
    def test_template_steps_have_ids(self, template_name: str):
        path = TEMPLATES_DIR / template_name
        with open(path) as f:
            data = json.load(f)
        for step in data["steps"]:
            assert "id" in step, f"Step missing 'id' in {template_name}"
            assert "type" in step, f"Step missing 'type' in {template_name}"

    @pytest.mark.parametrize("template_name", NEW_TEMPLATES)
    def test_template_id_matches_filename(self, template_name: str):
        path = TEMPLATES_DIR / template_name
        with open(path) as f:
            data = json.load(f)
        expected_id = template_name.replace(".json", "")
        assert data["id"] == expected_id

    def test_all_new_templates_exist(self):
        for name in NEW_TEMPLATES:
            assert (TEMPLATES_DIR / name).exists(), f"Missing: {name}"
