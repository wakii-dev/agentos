"""Tests for fine-tuning dataset builder."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.finetuning.dataset_builder import (
    DatasetConfig,
    DatasetStats,
    build_dataset,
    _deduplicate,
    _generate_synthetic_uc1,
    _generate_synthetic_uc2,
    _hash_sample,
    _redact_sample,
    USE_CASES,
)


class TestDeduplication:
    def test_removes_exact_duplicates(self):
        samples = [
            {"input": {"text": "a"}, "output": {"val": 1}},
            {"input": {"text": "a"}, "output": {"val": 1}},
            {"input": {"text": "b"}, "output": {"val": 2}},
        ]
        result = _deduplicate(samples)
        assert len(result) == 2

    def test_preserves_unique(self):
        samples = [
            {"input": {"text": "a"}, "output": {"val": 1}},
            {"input": {"text": "b"}, "output": {"val": 2}},
        ]
        result = _deduplicate(samples)
        assert len(result) == 2

    def test_empty_list(self):
        assert _deduplicate([]) == []

    def test_hash_deterministic(self):
        s = {"input": {"text": "hello"}, "output": {"val": 42}}
        assert _hash_sample(s) == _hash_sample(s)


class TestSyntheticGeneration:
    def test_uc1_generates_correct_count(self):
        samples = _generate_synthetic_uc1(50)
        assert len(samples) == 50

    def test_uc1_has_correct_schema(self):
        samples = _generate_synthetic_uc1(5)
        for s in samples:
            assert "input" in s
            assert "output" in s
            assert "document_text" in s["input"]
            assert "document_type" in s["input"]
            out = s["output"]
            assert "ngay" in out
            assert "so_hd" in out
            assert "ky_hieu_hd" in out
            assert "tien_truoc_vat" in out
            assert "tien_vat" in out
            assert "mst" in out

    def test_uc2_generates_correct_count(self):
        samples = _generate_synthetic_uc2(75)
        assert len(samples) == 75

    def test_uc2_has_correct_schema(self):
        samples = _generate_synthetic_uc2(5)
        for s in samples:
            assert "input" in s
            assert "output" in s
            inp = s["input"]
            assert "transaction" in inp
            assert "context" in inp
            out = s["output"]
            assert out["category"] in ("matched", "gap_cqt_only", "gap_bi_only", "logic_error", "unissued")
            assert 0 <= out["confidence"] <= 1

    def test_deterministic_with_seed(self):
        a = _generate_synthetic_uc1(10, seed=123)
        b = _generate_synthetic_uc1(10, seed=123)
        assert a == b


class TestRedaction:
    def test_redacts_identity_in_uc1(self):
        sample = {
            "input": {"document_text": "MST: 0123456789 Nguyen Van An"},
            "output": {"mst": "0123456789"},
        }
        redacted = _redact_sample(sample, "uc1_tax_invoice")
        # Identity should be masked
        assert "0123456789" not in json.dumps(redacted)

    def test_redacts_identity_in_uc2(self):
        sample = {
            "input": {
                "transaction": {"description": "Cty TNHH Nguyen Van Binh thanh toan"},
                "context": {"chain": "fptshop", "bi_records": []},
            },
            "output": {"category": "matched"},
        }
        redacted = _redact_sample(sample, "uc2_bank_categorization")
        # Name should be masked
        assert "Nguyen Van Binh" not in json.dumps(redacted)


class TestBuildDataset:
    def test_builds_uc1_with_synthetic_fallback(self, tmp_path: Path):
        config = DatasetConfig(
            use_case="uc1_tax_invoice",
            output_dir=tmp_path,
            min_samples=20,
        )
        stats = build_dataset(config)
        assert stats.synthetic is True
        assert stats.train_count + stats.val_count + stats.test_count >= 20
        # Verify files exist
        uc_dir = tmp_path / "uc1_tax_invoice"
        assert (uc_dir / "train.jsonl").exists()
        assert (uc_dir / "val.jsonl").exists()
        assert (uc_dir / "test.jsonl").exists()

    def test_builds_uc2_with_synthetic_fallback(self, tmp_path: Path):
        config = DatasetConfig(
            use_case="uc2_bank_categorization",
            output_dir=tmp_path,
            min_samples=30,
        )
        stats = build_dataset(config)
        assert stats.synthetic is True
        assert stats.train_count > 0
        assert stats.val_count > 0
        assert stats.test_count > 0

    def test_split_ratios(self, tmp_path: Path):
        config = DatasetConfig(
            use_case="uc1_tax_invoice",
            output_dir=tmp_path,
            min_samples=100,
        )
        stats = build_dataset(config)
        total = stats.train_count + stats.val_count + stats.test_count
        assert abs(stats.train_count / total - 0.8) < 0.05
        assert abs(stats.val_count / total - 0.1) < 0.05
        assert abs(stats.test_count / total - 0.1) < 0.05

    def test_jsonl_format_valid(self, tmp_path: Path):
        config = DatasetConfig(use_case="uc1_tax_invoice", output_dir=tmp_path, min_samples=10)
        build_dataset(config)
        train_path = tmp_path / "uc1_tax_invoice" / "train.jsonl"
        with open(train_path, encoding="utf-8") as f:
            for line in f:
                data = json.loads(line)
                assert "input" in data
                assert "output" in data

    def test_invalid_use_case_raises(self, tmp_path: Path):
        config = DatasetConfig(use_case="invalid_uc", output_dir=tmp_path)
        with pytest.raises(ValueError, match="Unknown use case"):
            build_dataset(config)
