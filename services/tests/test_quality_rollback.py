"""Tests for self-healing quality rollback."""
import pytest
from services.runtime.self_healing.quality_rollback import QualityRollbackMonitor


class TestQualityRollback:
    def test_no_rollback_on_stable_scores(self):
        monitor = QualityRollbackMonitor(threshold_drop=0.15, consecutive_runs=3)
        for _ in range(5):
            event = monitor.record_score(0.9, "v1", "t1")
        assert event is None

    def test_rollback_on_sustained_drop(self):
        monitor = QualityRollbackMonitor(threshold_drop=0.15, consecutive_runs=3)
        monitor.record_score(0.9, "v1", "t1")  # baseline
        event = None
        for _ in range(3):
            event = monitor.record_score(0.7, "v2", "t2")
        assert event is not None
        assert event.to_model == "v1"
        assert event.score_drop > 0.15

    def test_no_rollback_below_consecutive_threshold(self):
        monitor = QualityRollbackMonitor(threshold_drop=0.15, consecutive_runs=3)
        monitor.record_score(0.9, "v1", "t1")
        monitor.record_score(0.7, "v2", "t2")
        event = monitor.record_score(0.9, "v2", "t2")  # recovery
        assert event is None

    def test_last_known_good_updates(self):
        monitor = QualityRollbackMonitor(consecutive_runs=2)
        monitor.record_score(0.8, "v1", "t1")
        monitor.record_score(0.85, "v2", "t2")
        monitor.record_score(0.95, "v3", "t3")  # higher → updates last_known_good
        assert monitor.last_known_good.score == 0.95

    def test_rollback_events_tracked(self):
        monitor = QualityRollbackMonitor(threshold_drop=0.1, consecutive_runs=3)
        monitor.record_score(0.9, "v1", "t1")
        for _ in range(3):
            monitor.record_score(0.7, "v2", "t2")
        assert len(monitor.rollback_events) >= 1

    def test_configurable_threshold(self):
        monitor = QualityRollbackMonitor(threshold_drop=0.5, consecutive_runs=3)
        monitor.record_score(0.9, "v1", "t1")
        for _ in range(3):
            event = monitor.record_score(0.7, "v2", "t2")
        # 0.2 drop < 0.5 threshold → no rollback
        assert event is None
