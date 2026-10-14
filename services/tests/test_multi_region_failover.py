"""Tests for multi-region failover decision logic and dry-run validation.

WS 4.1 — Multi-region deployment.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
REGIONS = ("vn", "jp", "eu", "us")


# ---------------------------------------------------------------------------
# Failover decision logic (mock implementation for testing)
# ---------------------------------------------------------------------------


class FailoverDecision:
    """Encapsulates failover decision logic."""

    VALID_REGIONS = REGIONS
    # Preferred failover targets per region (nearest first)
    FAILOVER_MAP = {
        "vn": ["jp", "eu", "us"],
        "jp": ["vn", "us", "eu"],
        "eu": ["us", "jp", "vn"],
        "us": ["eu", "jp", "vn"],
    }

    def __init__(self, from_region: str, to_region: str):
        self.from_region = from_region
        self.to_region = to_region
        self.errors: list[str] = []

    def validate(self) -> bool:
        """Validate failover parameters. Returns True if valid."""
        self.errors = []
        if self.from_region not in self.VALID_REGIONS:
            self.errors.append(f"Invalid source region: {self.from_region}")
        if self.to_region not in self.VALID_REGIONS:
            self.errors.append(f"Invalid target region: {self.to_region}")
        if self.from_region == self.to_region:
            self.errors.append("Source and target must differ")
        return len(self.errors) == 0

    def preferred_target(self) -> str | None:
        """Return the preferred failover target for the source region."""
        targets = self.FAILOVER_MAP.get(self.from_region, [])
        return targets[0] if targets else None

    def is_cross_continent(self) -> bool:
        """Check if failover crosses continents (requires VP approval)."""
        asia = {"vn", "jp"}
        if self.from_region in asia and self.to_region not in asia:
            return True
        if self.from_region not in asia and self.to_region in asia:
            return True
        return False

    def estimate_rto_seconds(self) -> int:
        """Estimate RTO based on failover type."""
        if not self.is_cross_continent():
            return 300  # 5 min intra-continent
        return 900  # 15 min cross-continent


class ReplicationLagChecker:
    """Mock replication lag checker."""

    def __init__(self, lag_seconds: float = 0.5):
        self._lag = lag_seconds

    def get_lag(self, region: str) -> float:
        return self._lag

    def is_safe_to_failover(self, region: str, threshold: float = 60.0) -> bool:
        return self.get_lag(region) < threshold


# ---------------------------------------------------------------------------
# Tests: Failover validation
# ---------------------------------------------------------------------------


class TestFailoverValidation:
    def test_valid_failover(self):
        d = FailoverDecision("vn", "jp")
        assert d.validate() is True
        assert d.errors == []

    def test_invalid_source_region(self):
        d = FailoverDecision("xx", "jp")
        assert d.validate() is False
        assert "Invalid source region" in d.errors[0]

    def test_invalid_target_region(self):
        d = FailoverDecision("vn", "xx")
        assert d.validate() is False
        assert "Invalid target region" in d.errors[0]

    def test_same_region_fails(self):
        d = FailoverDecision("vn", "vn")
        assert d.validate() is False
        assert "must differ" in d.errors[0]

    @pytest.mark.parametrize("from_r,to_r", [("vn", "jp"), ("eu", "us"), ("jp", "vn")])
    def test_all_valid_pairs(self, from_r, to_r):
        d = FailoverDecision(from_r, to_r)
        assert d.validate() is True


# ---------------------------------------------------------------------------
# Tests: Failover decision logic
# ---------------------------------------------------------------------------


class TestFailoverDecisionLogic:
    def test_preferred_target_vn_is_jp(self):
        d = FailoverDecision("vn", "jp")
        assert d.preferred_target() == "jp"

    def test_preferred_target_eu_is_us(self):
        d = FailoverDecision("eu", "us")
        assert d.preferred_target() == "us"

    def test_cross_continent_vn_to_eu(self):
        d = FailoverDecision("vn", "eu")
        assert d.is_cross_continent() is True

    def test_intra_continent_vn_to_jp(self):
        d = FailoverDecision("vn", "jp")
        assert d.is_cross_continent() is False

    def test_rto_intra_continent(self):
        d = FailoverDecision("vn", "jp")
        assert d.estimate_rto_seconds() == 300

    def test_rto_cross_continent(self):
        d = FailoverDecision("vn", "eu")
        assert d.estimate_rto_seconds() == 900


# ---------------------------------------------------------------------------
# Tests: Replication lag
# ---------------------------------------------------------------------------


class TestReplicationLag:
    def test_safe_to_failover_low_lag(self):
        checker = ReplicationLagChecker(lag_seconds=0.5)
        assert checker.is_safe_to_failover("jp") is True

    def test_unsafe_to_failover_high_lag(self):
        checker = ReplicationLagChecker(lag_seconds=120.0)
        assert checker.is_safe_to_failover("jp") is False

    def test_threshold_boundary(self):
        checker = ReplicationLagChecker(lag_seconds=60.0)
        assert checker.is_safe_to_failover("jp", threshold=60.0) is False
        assert checker.is_safe_to_failover("jp", threshold=61.0) is True


# ---------------------------------------------------------------------------
# Tests: Failover script dry-run
# ---------------------------------------------------------------------------


class TestFailoverScript:
    def test_failover_test_script_exists(self):
        script = REPO_ROOT / "scripts" / "failover-test.sh"
        assert script.exists()

    def test_failover_test_dry_run(self):
        """Run the actual failover-test.sh script in dry-run mode."""
        script = REPO_ROOT / "scripts" / "failover-test.sh"
        result = subprocess.run(
            ["bash", str(script), "--from", "vn", "--to", "jp", "--dry-run"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0
        assert "PASS" in result.stdout

    def test_failover_test_same_region_fails(self):
        script = REPO_ROOT / "scripts" / "failover-test.sh"
        result = subprocess.run(
            ["bash", str(script), "--from", "vn", "--to", "vn", "--dry-run"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# Tests: Infra YAML parsing (failover-related)
# ---------------------------------------------------------------------------


class TestInfraYamlParsing:
    def test_postgres_replication_parses(self):
        path = REPO_ROOT / "infra" / "postgres" / "streaming-replication.yaml"
        with open(path) as f:
            data = yaml.safe_load(f)
        assert data["replication"]["primary"]["region"] == "vn"
        assert len(data["replication"]["standbys"]) == 3

    def test_temporal_namespace_parses(self):
        path = REPO_ROOT / "infra" / "temporal" / "global-namespace.yaml"
        with open(path) as f:
            data = yaml.safe_load(f)
        assert len(data["namespaces"]) == 4
