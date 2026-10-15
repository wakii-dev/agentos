"""Auto-tune retry policies based on per-worker error patterns.

Tracks recent errors per worker; adjusts max_retries, backoff_base,
and jitter_range automatically using exponential moving average of
success rates.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger("agentos.self_healing.retry_tuner")

_DEFAULT_MAX_RETRIES = 3
_DEFAULT_BACKOFF_BASE = 1.0
_DEFAULT_JITTER = 0.5
_WINDOW_SIZE = 50  # recent invocations to consider
_SUCCESS_THRESHOLD_HIGH = 0.95  # reduce retries
_SUCCESS_THRESHOLD_LOW = 0.60  # increase retries


@dataclass
class RetryPolicy:
    max_retries: int = _DEFAULT_MAX_RETRIES
    backoff_base: float = _DEFAULT_BACKOFF_BASE
    jitter_range: float = _DEFAULT_JITTER


@dataclass
class WorkerErrorRecord:
    outcomes: list[bool] = field(default_factory=list)  # True=success
    last_updated: float = field(default_factory=time.time)


class RetryTuner:
    """Per-worker adaptive retry policy tuner."""

    def __init__(self) -> None:
        self._records: dict[str, WorkerErrorRecord] = {}
        self._policies: dict[str, RetryPolicy] = {}

    def record_outcome(self, worker_id: str, success: bool) -> None:
        """Record an invocation outcome for a worker."""
        rec = self._records.setdefault(worker_id, WorkerErrorRecord())
        rec.outcomes.append(success)
        if len(rec.outcomes) > _WINDOW_SIZE:
            rec.outcomes = rec.outcomes[-_WINDOW_SIZE:]
        rec.last_updated = time.time()
        self._tune(worker_id)

    def get_policy(self, worker_id: str) -> RetryPolicy:
        """Get current retry policy for a worker."""
        return self._policies.get(worker_id, RetryPolicy())

    def _tune(self, worker_id: str) -> None:
        rec = self._records[worker_id]
        if len(rec.outcomes) < 5:
            return
        rate = sum(rec.outcomes) / len(rec.outcomes)
        policy = self._policies.setdefault(worker_id, RetryPolicy())

        if rate >= _SUCCESS_THRESHOLD_HIGH:
            # High success → reduce retries, lower backoff
            policy.max_retries = max(1, policy.max_retries - 1)
            policy.backoff_base = max(0.5, policy.backoff_base * 0.8)
        elif rate <= _SUCCESS_THRESHOLD_LOW:
            # Low success → increase retries, raise backoff
            policy.max_retries = min(10, policy.max_retries + 1)
            policy.backoff_base = min(30.0, policy.backoff_base * 1.5)
            policy.jitter_range = min(5.0, policy.jitter_range * 1.2)

        logger.info(
            "Tuned retry for %s: rate=%.2f retries=%d backoff=%.1f",
            worker_id, rate, policy.max_retries, policy.backoff_base,
        )

    def get_success_rate(self, worker_id: str) -> float | None:
        rec = self._records.get(worker_id)
        if not rec or not rec.outcomes:
            return None
        return sum(rec.outcomes) / len(rec.outcomes)
