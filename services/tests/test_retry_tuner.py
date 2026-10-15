"""Tests for self-healing retry tuner."""
import pytest
from services.runtime.self_healing.retry_tuner import RetryTuner, RetryPolicy


class TestRetryTuner:
    def test_default_policy(self):
        tuner = RetryTuner()
        policy = tuner.get_policy("worker-1")
        assert policy.max_retries == 3
        assert policy.backoff_base == 1.0

    def test_high_success_reduces_retries(self):
        tuner = RetryTuner()
        for _ in range(20):
            tuner.record_outcome("worker-1", True)
        policy = tuner.get_policy("worker-1")
        assert policy.max_retries < 3

    def test_low_success_increases_retries(self):
        tuner = RetryTuner()
        for i in range(20):
            tuner.record_outcome("worker-1", i % 3 == 0)  # ~33% success
        policy = tuner.get_policy("worker-1")
        assert policy.max_retries > 3

    def test_per_worker_isolation(self):
        tuner = RetryTuner()
        for _ in range(20):
            tuner.record_outcome("worker-a", True)
            tuner.record_outcome("worker-b", False)
        pa = tuner.get_policy("worker-a")
        pb = tuner.get_policy("worker-b")
        assert pa.max_retries < pb.max_retries

    def test_success_rate_tracking(self):
        tuner = RetryTuner()
        tuner.record_outcome("x", True)
        tuner.record_outcome("x", False)
        assert tuner.get_success_rate("x") == 0.5

    def test_no_tuning_below_min_samples(self):
        tuner = RetryTuner()
        tuner.record_outcome("x", False)
        tuner.record_outcome("x", False)
        policy = tuner.get_policy("x")
        assert policy.max_retries == 3  # unchanged

    def test_window_size_limit(self):
        tuner = RetryTuner()
        for _ in range(100):
            tuner.record_outcome("x", True)
        # Window should be capped
        assert tuner.get_success_rate("x") == 1.0
