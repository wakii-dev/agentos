"""Tests for dataset gate — M1 synthetic-only enforcement."""
from __future__ import annotations

import pytest

from services.runtime.ai.dataset_gate import DatasetGateError, verify_synthetic_dataset


class TestDatasetGateM1:
    """AGENTOPS_AI_SYNTHETIC_ONLY=true (default M1 mode)."""

    def test_production_data_rejected(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "true")
        with pytest.raises(DatasetGateError):
            verify_synthetic_dataset({"dataset_kind": "production"})

    def test_synthetic_data_allowed(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "true")
        verify_synthetic_dataset({"dataset_kind": "synthetic"})  # no raise

    def test_demo_data_allowed(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "true")
        verify_synthetic_dataset({"dataset_kind": "demo"})  # no raise

    def test_missing_dataset_kind_rejected(self, monkeypatch):
        """Fail closed: missing dataset_kind under M1 → error."""
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "true")
        with pytest.raises(DatasetGateError):
            verify_synthetic_dataset({})

    def test_none_metadata_rejected(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "true")
        with pytest.raises(DatasetGateError):
            verify_synthetic_dataset(None)


class TestDatasetGateM2:
    """AGENTOPS_AI_SYNTHETIC_ONLY=false (M2 mode — no enforcement)."""

    def test_production_data_allowed(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")
        verify_synthetic_dataset({"dataset_kind": "production"})  # no raise

    def test_missing_kind_allowed(self, monkeypatch):
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")
        verify_synthetic_dataset(None)  # no raise
