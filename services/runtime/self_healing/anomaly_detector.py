"""Anomaly detection on AI invocations.

Detectors: cost spike (z-score on hourly cost), latency increase,
quality drop (citation-rate + eval-score). Emits Grafana-friendly events.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("agentops.self_healing.anomaly_detector")


class AnomalyType(str, Enum):
    COST_SPIKE = "cost_spike"
    LATENCY_INCREASE = "latency_increase"
    QUALITY_DROP = "quality_drop"


@dataclass
class AnomalyEvent:
    anomaly_type: AnomalyType
    severity: str  # "warning" | "critical"
    value: float
    threshold: float
    z_score: float
    timestamp: float = field(default_factory=time.time)
    details: str = ""


class AnomalyDetector:
    """Detects anomalies in AI invocation metrics using z-score."""

    def __init__(
        self,
        z_threshold_warning: float = 2.0,
        z_threshold_critical: float = 3.0,
        min_samples: int = 10,
    ) -> None:
        self.z_threshold_warning = z_threshold_warning
        self.z_threshold_critical = z_threshold_critical
        self.min_samples = min_samples
        self._cost_history: list[float] = []
        self._latency_history: list[float] = []
        self._quality_history: list[float] = []
        self._events: list[AnomalyEvent] = []

    def record_cost(self, cost_usd: float) -> AnomalyEvent | None:
        """Record hourly cost and check for spike."""
        self._cost_history.append(cost_usd)
        return self._check(self._cost_history, cost_usd, AnomalyType.COST_SPIKE)

    def record_latency(self, latency_ms: float) -> AnomalyEvent | None:
        """Record invocation latency and check for increase."""
        self._latency_history.append(latency_ms)
        return self._check(self._latency_history, latency_ms, AnomalyType.LATENCY_INCREASE)

    def record_quality(self, score: float) -> AnomalyEvent | None:
        """Record quality score and check for drop (inverted z-score)."""
        self._quality_history.append(score)
        if len(self._quality_history) < self.min_samples:
            return None
        mean = sum(self._quality_history[:-1]) / (len(self._quality_history) - 1)
        std = self._std(self._quality_history[:-1])
        if std == 0:
            return None
        # Quality drop = negative z-score (lower is worse)
        z = (mean - score) / std
        return self._emit_if_anomaly(z, score, mean, AnomalyType.QUALITY_DROP)

    def _check(self, history: list[float], value: float, atype: AnomalyType) -> AnomalyEvent | None:
        if len(history) < self.min_samples:
            return None
        mean = sum(history[:-1]) / (len(history) - 1)
        std = self._std(history[:-1])
        if std == 0:
            return None
        z = (value - mean) / std
        return self._emit_if_anomaly(z, value, mean, atype)

    def _emit_if_anomaly(self, z: float, value: float, threshold: float, atype: AnomalyType) -> AnomalyEvent | None:
        if z >= self.z_threshold_critical:
            severity = "critical"
        elif z >= self.z_threshold_warning:
            severity = "warning"
        else:
            return None
        event = AnomalyEvent(
            anomaly_type=atype, severity=severity,
            value=value, threshold=threshold, z_score=z,
        )
        self._events.append(event)
        logger.warning("Anomaly detected: %s severity=%s z=%.2f", atype.value, severity, z)
        return event

    @staticmethod
    def _std(values: list[float]) -> float:
        if len(values) < 2:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return math.sqrt(variance)

    @property
    def events(self) -> list[AnomalyEvent]:
        return list(self._events)
