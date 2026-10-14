"""Tests for self-healing anomaly detector."""
import pytest
from services.runtime.self_healing.anomaly_detector import AnomalyDetector, AnomalyType


class TestAnomalyDetector:
    def test_no_anomaly_below_min_samples(self):
        det = AnomalyDetector(min_samples=10)
        for i in range(5):
            event = det.record_cost(1.0)
        assert event is None

    def test_cost_spike_detected(self):
        det = AnomalyDetector(min_samples=10, z_threshold_warning=2.0)
        import random
        random.seed(42)
        for _ in range(15):
            det.record_cost(1.0 + random.uniform(-0.1, 0.1))
        event = det.record_cost(10.0)  # massive spike
        assert event is not None
        assert event.anomaly_type == AnomalyType.COST_SPIKE

    def test_latency_spike_detected(self):
        det = AnomalyDetector(min_samples=10, z_threshold_warning=2.0)
        import random
        random.seed(42)
        for _ in range(15):
            det.record_latency(100.0 + random.uniform(-5, 5))
        event = det.record_latency(500.0)
        assert event is not None
        assert event.anomaly_type == AnomalyType.LATENCY_INCREASE

    def test_quality_drop_detected(self):
        det = AnomalyDetector(min_samples=10, z_threshold_warning=2.0)
        import random
        random.seed(42)
        for _ in range(15):
            det.record_quality(0.9 + random.uniform(-0.02, 0.02))
        event = det.record_quality(0.2)  # big drop
        assert event is not None
        assert event.anomaly_type == AnomalyType.QUALITY_DROP

    def test_no_anomaly_on_stable_metrics(self):
        det = AnomalyDetector(min_samples=10)
        for _ in range(20):
            event = det.record_cost(1.0)
        assert event is None

    def test_critical_severity(self):
        det = AnomalyDetector(min_samples=10, z_threshold_critical=3.0)
        import random
        random.seed(42)
        for _ in range(15):
            det.record_cost(1.0 + random.uniform(-0.1, 0.1))
        event = det.record_cost(100.0)
        assert event is not None
        assert event.severity == "critical"

    def test_events_accumulated(self):
        det = AnomalyDetector(min_samples=10)
        for _ in range(15):
            det.record_cost(1.0)
        det.record_cost(50.0)
        det.record_cost(50.0)
        assert len(det.events) >= 1
