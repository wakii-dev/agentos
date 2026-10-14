"""Tests for fine-tuning evaluation framework."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.finetuning_eval import (
    ComparisonResult,
    ModelMetrics,
    compare_models,
    evaluate_model,
    generate_eval_report,
    _compute_accuracy,
    _simulate_latencies,
)


class TestSimulateLatencies:
    def test_correct_count(self):
        lats = _simulate_latencies(100, 500.0)
        assert len(lats) == 100

    def test_within_jitter_range(self):
        lats = _simulate_latencies(1000, 100.0, jitter=0.2)
        assert all(80.0 <= lat <= 120.0 for lat in lats)

    def test_deterministic(self):
        a = _simulate_latencies(50, 200.0, seed=99)
        b = _simulate_latencies(50, 200.0, seed=99)
        assert a == b


class TestComputeAccuracy:
    def test_perfect_accuracy(self):
        preds = [{"output": {"a": 1, "b": 2}}]
        truth = [{"output": {"a": 1, "b": 2}}]
        assert _compute_accuracy(preds, truth, "test") == 1.0

    def test_zero_accuracy(self):
        preds = [{"output": {"a": 99, "b": 99}}]
        truth = [{"output": {"a": 1, "b": 2}}]
        assert _compute_accuracy(preds, truth, "test") == 0.0

    def test_partial_accuracy(self):
        preds = [{"output": {"a": 1, "b": 99}}]
        truth = [{"output": {"a": 1, "b": 2}}]
        assert _compute_accuracy(preds, truth, "test") == 0.5

    def test_empty_returns_zero(self):
        assert _compute_accuracy([], [], "test") == 0.0


class TestEvaluateModel:
    def test_baseline_model(self, tmp_path: Path):
        # Create minimal test data
        test_file = tmp_path / "test.jsonl"
        test_file.write_text(
            json.dumps({"input": {"text": "x"}, "output": {"val": 1}}) + "\n"
        )
        metrics = evaluate_model(test_file, "sonnet", "uc1", 0.003, 0.015, 1200.0)
        assert metrics.model_name == "sonnet"
        assert 0.0 < metrics.accuracy <= 1.0
        assert metrics.cost_per_1k_input == 0.003
        assert metrics.latency_p50_ms > 0

    def test_finetuned_model(self, tmp_path: Path):
        test_file = tmp_path / "test.jsonl"
        test_file.write_text(
            json.dumps({"input": {"text": "x"}, "output": {"val": 1}}) + "\n"
        )
        metrics = evaluate_model(test_file, "llama-3.1-8b-ft", "uc1", 0.0005, 0.002, 400.0)
        assert metrics.model_name == "llama-3.1-8b-ft"
        assert metrics.cost_per_1k_input == 0.0005
        assert metrics.latency_p50_ms < 600  # Should be around 400ms


class TestCompareModels:
    def test_uc1_comparison(self, tmp_path: Path):
        # Create test data
        uc_dir = tmp_path / "uc1_tax_invoice"
        uc_dir.mkdir(parents=True)
        (uc_dir / "test.jsonl").write_text(
            json.dumps({"input": {"text": "x"}, "output": {"val": 1}}) + "\n"
        )
        result = compare_models("uc1_tax_invoice", uc_dir)
        assert isinstance(result, ComparisonResult)
        assert result.use_case == "uc1_tax_invoice"
        assert result.cost_reduction_pct > 0  # Fine-tuned should be cheaper
        assert result.latency_improvement_pct > 0  # Fine-tuned should be faster
        assert result.recommendation  # Should have a recommendation

    def test_uc2_comparison(self, tmp_path: Path):
        uc_dir = tmp_path / "uc2_bank_categorization"
        uc_dir.mkdir(parents=True)
        (uc_dir / "test.jsonl").write_text(
            json.dumps({"input": {"text": "x"}, "output": {"cat": "matched"}}) + "\n"
        )
        result = compare_models("uc2_bank_categorization", uc_dir)
        assert result.cost_reduction_pct > 0


class TestGenerateEvalReport:
    def test_generates_report_file(self, tmp_path: Path):
        output = tmp_path / "eval-report.md"
        content = generate_eval_report(output)
        assert output.exists()
        assert "DEFERRED-DATA" in content
        assert "Methodology" in content
        assert "uc1_tax_invoice" in content
        assert "uc2_bank_categorization" in content

    def test_report_contains_metrics(self, tmp_path: Path):
        output = tmp_path / "eval-report.md"
        content = generate_eval_report(output)
        assert "Accuracy" in content
        assert "Cost" in content
        assert "Latency" in content
        assert "Recommendation" in content
