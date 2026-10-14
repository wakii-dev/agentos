"""Tests for onboarding eval set generator."""
import pytest

from services.runtime.onboarding.eval_set_generator import generate_eval_set, EvalSet


class TestGenerateEvalSet:
    def _profile(self):
        return {
            "columns": [
                {"name": "amount", "dtype": "float", "null_count": 0},
                {"name": "date", "dtype": "date", "null_count": 0},
                {"name": "email", "dtype": "string", "pii_type": "email", "null_count": 5},
                {"name": "count", "dtype": "integer", "null_count": 0},
            ],
        }

    def _skeleton(self):
        return {
            "transformers": [
                {"column": "date", "type": "date_normalizer", "target_format": "ISO8601"},
                {"column": "email", "type": "pii_redactor", "pii_type": "email"},
            ],
            "detectors": [
                {"column": "amount", "type": "statistical_outlier"},
            ],
        }

    def test_basic_generation(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        assert len(result.pairs) > 0

    def test_transform_pairs(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        transform_pairs = [p for p in result.pairs if p.test_type == "transform"]
        assert len(transform_pairs) >= 2  # date + email

    def test_detection_pairs(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        detect_pairs = [p for p in result.pairs if p.test_type == "detect"]
        assert len(detect_pairs) >= 2  # normal + outlier

    def test_validation_pairs(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        validate_pairs = [p for p in result.pairs if p.test_type == "validate"]
        assert len(validate_pairs) >= 1

    def test_to_dict(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        d = result.to_dict()
        assert "pairs" in d
        assert "count" in d
        assert d["count"] == len(result.pairs)

    def test_summary(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        assert "transform" in result.summary
        assert "detect" in result.summary

    def test_empty_skeleton(self):
        result = generate_eval_set(self._profile(), {"transformers": [], "detectors": []})
        # Should still generate validation pairs
        validate_pairs = [p for p in result.pairs if p.test_type == "validate"]
        assert len(validate_pairs) >= 1

    def test_metadata(self):
        result = generate_eval_set(self._profile(), self._skeleton())
        d = result.to_dict()
        assert d["metadata"]["transformers_count"] == 2
        assert d["metadata"]["detectors_count"] == 1
