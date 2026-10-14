"""Auto-tune retry policies based on per-agent error patterns.

Tracks recent errors per agent; adjusts max_retries, backoff_base,
and jitter_range automatically using exponential moving average of
success rates.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger("agentops.self_healing.retry_tuner")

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
class AgentErrorRecord:
    outcomes: list[bool] = field(default_factory=list)  # True=success
    last_updated: float = field(default_factory=time.time)


class RetryTuner:
    """Per-agent adaptive retry policy tuner."""

    def __init__(self) -> None:
        self._records: dict[str, AgentErrorRecord] = {}
        self._policies: dict[str, RetryPolicy] = {}

    def record_outcome(self, agent_id: str, success: bool) -> None:
        """Record an invocation outcome for an agent."""
        rec = self._records.setdefault(agent_id, AgentErrorRecord())
        rec.outcomes.append(success)
        if len(rec.outcomes) > _WINDOW_SIZE:
            rec.outcomes = rec.outcomes[-_WINDOW_SIZE:]
        rec.last_updated = time.time()
        self._tune(agent_id)

    def get_policy(self, agent_id: str) -> RetryPolicy:
        """Get current retry policy for an agent."""
        return self._policies.get(agent_id, RetryPolicy())

    def _tune(self, agent_id: str) -> None:
        rec = self._records[agent_id]
        if len(rec.outcomes) < 5:
            return
        rate = sum(rec.outcomes) / len(rec.outcomes)
        policy = self._policies.setdefault(agent_id, RetryPolicy())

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
            agent_id, rate, policy.max_retries, policy.backoff_base,
        )

    def get_success_rate(self, agent_id: str) -> float | None:
        rec = self._records.get(agent_id)
        if not rec or not rec.outcomes:
            return None
        return sum(rec.outcomes) / len(rec.outcomes)
