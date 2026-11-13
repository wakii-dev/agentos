"""Tests for token budget enforcement — WS 3.5 Deliverable 2."""
from __future__ import annotations

import time

import pytest

from services.runtime.cost_optimization.token_budget import (
    BudgetExceededError,
    BudgetLevel,
    BudgetPeriod,
    TokenBudgetManager,
)


class TestTokenBudgetHardLimit:
    """Hard limit blocks the request."""

    def setup_method(self):
        self.mgr = TokenBudgetManager()
        self.mgr.set_budget("worker-1", "worker", "daily", soft_limit=800, hard_limit=1000)

    def test_hard_limit_blocks_request(self):
        """Core requirement: hard limit blocks."""
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 900, "daily", now)
        with pytest.raises(BudgetExceededError) as exc_info:
            self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", now)
        assert exc_info.value.level == "worker"
        assert exc_info.value.used == 900
        assert exc_info.value.limit == 1000

    def test_within_hard_limit_allowed(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 500, "daily", now)
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", now)
        assert result["allowed"] is True

    def test_exactly_at_hard_limit_allowed(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 800, "daily", now)
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", now)
        assert result["allowed"] is True  # 800 + 200 = 1000 exactly


class TestTokenBudgetSoftLimit:
    """Soft limit warns but allows."""

    def setup_method(self):
        self.mgr = TokenBudgetManager()
        self.mgr.set_budget("worker-1", "worker", "daily", soft_limit=800, hard_limit=1000)

    def test_soft_limit_warns(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 700, "daily", now)
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", now)
        assert result["allowed"] is True
        assert len(result["warnings"]) == 1
        assert "soft limit" in result["warnings"][0]

    def test_below_soft_limit_no_warning(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 100, "daily", now)
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", now)
        assert result["warnings"] == []


class TestTokenBudgetCascade:
    """Multi-level cascade: worker < user < tenant."""

    def setup_method(self):
        self.mgr = TokenBudgetManager()
        self.mgr.set_budget("worker-1", "worker", "daily", soft_limit=500, hard_limit=600)
        self.mgr.set_budget("user-1", "user", "daily", soft_limit=2000, hard_limit=3000)
        self.mgr.set_budget("tenant-1", "tenant", "daily", soft_limit=10000, hard_limit=15000)

    def test_worker_limit_blocks_before_user(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 550, "daily", now)
        with pytest.raises(BudgetExceededError) as exc_info:
            self.mgr.check_budget("worker-1", "user-1", "tenant-1", 100, "daily", now)
        assert exc_info.value.level == "worker"

    def test_user_limit_blocks_when_worker_ok(self):
        now = time.time()
        # Worker is fine but user is over
        self.mgr.set_budget("worker-2", "worker", "daily", soft_limit=5000, hard_limit=10000)
        self.mgr.record_usage("worker-2", "user-1", "tenant-1", 2900, "daily", now)
        with pytest.raises(BudgetExceededError) as exc_info:
            self.mgr.check_budget("worker-2", "user-1", "tenant-1", 200, "daily", now)
        assert exc_info.value.level == "user"

    def test_tenant_limit_blocks_last(self):
        now = time.time()
        self.mgr.set_budget("worker-3", "worker", "daily", soft_limit=50000, hard_limit=100000)
        self.mgr.set_budget("user-2", "user", "daily", soft_limit=50000, hard_limit=100000)
        self.mgr.record_usage("worker-3", "user-2", "tenant-1", 14900, "daily", now)
        with pytest.raises(BudgetExceededError) as exc_info:
            self.mgr.check_budget("worker-3", "user-2", "tenant-1", 200, "daily", now)
        assert exc_info.value.level == "tenant"


class TestTokenBudgetPeriodRollover:
    """Period rollover resets usage."""

    def setup_method(self):
        self.mgr = TokenBudgetManager()
        self.mgr.set_budget("worker-1", "worker", "hourly", soft_limit=500, hard_limit=1000)

    def test_hourly_rollover_resets(self):
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 900, "hourly", now)
        # After 1 hour, usage resets
        future = now + 3601
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "hourly", future)
        assert result["allowed"] is True
        assert result["warnings"] == []

    def test_daily_rollover(self):
        self.mgr.set_budget("worker-1", "worker", "daily", soft_limit=500, hard_limit=1000)
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 900, "daily", now)
        future = now + 86401
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "daily", future)
        assert result["allowed"] is True

    def test_monthly_rollover(self):
        self.mgr.set_budget("worker-1", "worker", "monthly", soft_limit=5000, hard_limit=10000)
        now = time.time()
        self.mgr.record_usage("worker-1", "user-1", "tenant-1", 9500, "monthly", now)
        future = now + 2592001
        result = self.mgr.check_budget("worker-1", "user-1", "tenant-1", 200, "monthly", future)
        assert result["allowed"] is True


class TestTokenBudgetUsageTracking:
    """Usage recording and retrieval."""

    def test_get_usage(self):
        mgr = TokenBudgetManager()
        mgr.set_budget("a1", "worker", "daily", 100, 200)
        now = time.time()
        mgr.record_usage("a1", "u1", "t1", 50, "daily", now)
        mgr.record_usage("a1", "u1", "t1", 30, "daily", now)
        assert mgr.get_usage("worker", "a1", "daily") == 80

    def test_no_config_allows_through(self):
        """If no budget configured, request is allowed."""
        mgr = TokenBudgetManager()
        result = mgr.check_budget("worker-x", "user-x", "tenant-x", 99999)
        assert result["allowed"] is True
