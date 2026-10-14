"""Auto-rollback on quality degradation.

Watches eval-score moving average; if drop > threshold for N consecutive
runs, auto-reverts to last-known-good model/template version.
Reads eval scores from services/runtime/ai/eval/.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger("agentops.self_healing.quality_rollback")


@dataclass
class QualitySnapshot:
    score: float
    model_version: str
    template_version: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class RollbackEvent:
    from_model: str
    to_model: str
    from_template: str
    to_template: str
    score_drop: float
    timestamp: float = field(default_factory=time.time)


class QualityRollbackMonitor:
    """Monitors eval scores and triggers rollback on sustained degradation."""

    def __init__(
        self,
        threshold_drop: float = 0.15,
        consecutive_runs: int = 3,
        window_size: int = 20,
    ) -> None:
        self.threshold_drop = threshold_drop
        self.consecutive_runs = consecutive_runs
        self.window_size = window_size
        self._history: list[QualitySnapshot] = []
        self._last_known_good: QualitySnapshot | None = None
        self._rollback_events: list[RollbackEvent] = []

    def record_score(self, score: float, model_version: str, template_version: str) -> RollbackEvent | None:
        """Record an eval score. Returns RollbackEvent if rollback triggered."""
        snap = QualitySnapshot(score=score, model_version=model_version, template_version=template_version)
        self._history.append(snap)
        if len(self._history) > self.window_size:
            self._history = self._history[-self.window_size:]

        # Establish baseline from first good score
        if self._last_known_good is None:
            self._last_known_good = snap
            return None

        # Check for sustained drop
        if len(self._history) < self.consecutive_runs:
            return None

        recent = self._history[-self.consecutive_runs:]
        avg_recent = sum(s.score for s in recent) / len(recent)
        baseline = self._last_known_good.score

        if baseline - avg_recent > self.threshold_drop:
            event = RollbackEvent(
                from_model=model_version,
                to_model=self._last_known_good.model_version,
                from_template=template_version,
                to_template=self._last_known_good.template_version,
                score_drop=baseline - avg_recent,
            )
            self._rollback_events.append(event)
            logger.warning(
                "Quality rollback triggered: score drop %.3f > threshold %.3f. "
                "Reverting %s→%s",
                baseline - avg_recent, self.threshold_drop,
                model_version, self._last_known_good.model_version,
            )
            return event

        # Update last-known-good if score is stable/improving
        if score >= baseline:
            self._last_known_good = snap
        return None

    @property
    def rollback_events(self) -> list[RollbackEvent]:
        return list(self._rollback_events)

    @property
    def last_known_good(self) -> QualitySnapshot | None:
        return self._last_known_good
