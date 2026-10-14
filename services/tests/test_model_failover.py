"""Tests for self-healing model failover."""
import pytest
from services.runtime.self_healing.model_failover import ModelFailover, ProviderStatus


class TestModelFailover:
    def test_healthy_provider_no_failover(self):
        mf = ModelFailover(window_size=5)
        for _ in range(5):
            event = mf.record_result("anthropic", True)
        assert event is None
        assert mf.active_provider == "anthropic"

    def test_failover_on_high_error_rate(self):
        mf = ModelFailover(error_rate_threshold=0.5, window_size=5)
        event = None
        for _ in range(5):
            event = mf.record_result("anthropic", False, "503 Service Unavailable")
        assert event is not None
        assert event.from_provider == "anthropic"
        assert mf.active_provider != "anthropic"

    def test_failover_chain_order(self):
        mf = ModelFailover(error_rate_threshold=0.5, window_size=5)
        for _ in range(5):
            mf.record_result("anthropic", False)
        assert mf.active_provider == "fpt-finetuned"

    def test_degraded_status(self):
        mf = ModelFailover(error_rate_threshold=0.5, window_size=10)
        for i in range(10):
            mf.record_result("anthropic", i % 3 != 0)  # ~33% error
        health = mf.get_health("anthropic")
        assert health.status == ProviderStatus.DEGRADED

    def test_events_tracked(self):
        mf = ModelFailover(error_rate_threshold=0.5, window_size=5)
        for _ in range(5):
            mf.record_result("anthropic", False)
        assert len(mf.events) == 1

    def test_no_failover_when_not_active(self):
        mf = ModelFailover(error_rate_threshold=0.5, window_size=5)
        # Fail a non-active provider
        for _ in range(5):
            event = mf.record_result("openai", False)
        # No failover since openai is not active
        assert event is None
        assert mf.active_provider == "anthropic"
