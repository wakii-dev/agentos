"""Tests for onboarding skeleton generator."""
import pytest

from services.runtime.onboarding.skeleton_generator import generate_skeleton, SkeletonResult


class TestGenerateSkeleton:
    def _profile(self, **overrides):
        base = {
            "columns": [
                {"name": "id", "dtype": "integer", "pii_type": None},
                {"name": "amount", "dtype": "float", "pii_type": None},
                {"name": "date", "dtype": "date", "pii_type": None},
                {"name": "email", "dtype": "string", "pii_type": "email"},
            ],
            "row_count": 100,
            "entity_hints": ["invoice"],
            "pii_candidates": [{"column": "email", "pii_type": "email"}],
            "fk_candidates": [{"column": "id", "dtype": "integer"}],
        }
        base.update(overrides)
        return base

    def test_basic_generation(self):
        result = generate_skeleton(self._profile(), vertical="finance", intent="tax reconciliation")
        assert result.success is True
        assert result.pack is not None
        assert result.pack.vertical == "finance"
        assert result.pack.version == "1.0.0"

    def test_has_templates(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.pack is not None
        assert len(result.pack.templates) >= 1

    def test_has_rbac_roles(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.pack is not None
        assert "finance.admin" in result.pack.rbac_roles

    def test_has_detectors(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.pack is not None
        assert len(result.pack.detectors) >= 1

    def test_has_transformers(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.pack is not None
        assert len(result.pack.transformers) >= 1

    def test_custom_pack_name(self):
        result = generate_skeleton(self._profile(), vertical="hr", pack_name="my_hr_pack")
        assert result.pack is not None
        assert result.pack.name == "my_hr_pack"

    def test_hr_vertical_roles(self):
        result = generate_skeleton(self._profile(entity_hints=["employee"]), vertical="hr")
        assert result.pack is not None
        assert "hr.hr_manager" in result.pack.rbac_roles

    def test_invoice_template(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.pack is not None
        template_ids = [t["id"] for t in result.pack.templates]
        assert any("invoice" in tid for tid in template_ids)

    def test_to_dict(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        d = result.to_dict()
        assert d["success"] is True
        assert d["pack"] is not None
        assert "name" in d["pack"]

    def test_metadata_auto_generated(self):
        result = generate_skeleton(self._profile(), vertical="retail")
        assert result.pack is not None
        assert result.pack.metadata.get("auto_generated") is True

    def test_cycles_used(self):
        result = generate_skeleton(self._profile(), vertical="finance")
        assert result.cycles_used >= 1
