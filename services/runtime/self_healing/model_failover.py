"""Auto-failover model on provider outage.

Detects provider outage (5xx rate > threshold); fails over to
fine-tuned-domain or alternate provider. Warm-pool kept ready.
Integrates with adaptive_router from Stage 1b.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("agentops.self_healing.model_failover")


class ProviderStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DOWN = "down"


@dataclass
class ProviderHealth:
    provider: str
    status: ProviderStatus = ProviderStatus.HEALTHY
    error_count: int = 0
    total_count: int = 0
    last_check: float = field(default_factory=time.time)
    last_error: str = ""


@dataclass
class FailoverEvent:
    from_provider: str
    to_provider: str
    reason: str
    timestamp: float = field(default_factory=time.time)


# Default failover chain
_DEFAULT_FAILOVER_CHAIN: dict[str, list[str]] = {
    "anthropic": ["fpt-finetuned", "openai"],
    "openai": ["anthropic", "fpt-finetuned"],
    "fpt-finetuned": ["anthropic", "openai"],
}


class ModelFailover:
    """Detects provider outages and triggers failover."""

    def __init__(
        self,
        error_rate_threshold: float = 0.5,
        window_size: int = 10,
        failover_chain: dict[str, list[str]] | None = None,
    ) -> None:
        self.error_rate_threshold = error_rate_threshold
        self.window_size = window_size
        self.failover_chain = failover_chain or _DEFAULT_FAILOVER_CHAIN
        self._health: dict[str, ProviderHealth] = {}
        self._events: list[FailoverEvent] = []
        self._active_provider: str = "anthropic"
        self._recent_results: dict[str, list[bool]] = {}  # True=success

    def record_result(self, provider: str, success: bool, error_msg: str = "") -> FailoverEvent | None:
        """Record a provider call result. Returns FailoverEvent if failover triggered."""
        results = self._recent_results.setdefault(provider, [])
        results.append(success)
        if len(results) > self.window_size:
            self._recent_results[provider] = results[-self.window_size:]

        health = self._health.setdefault(provider, ProviderHealth(provider=provider))
        health.total_count += 1
        if not success:
            health.error_count += 1
            health.last_error = error_msg
        health.last_check = time.time()

        # Evaluate health
        recent = self._recent_results[provider]
        if len(recent) >= self.window_size:
            error_rate = 1.0 - (sum(recent) / len(recent))
            if error_rate >= self.error_rate_threshold:
                health.status = ProviderStatus.DOWN
                if provider == self._active_provider:
                    return self._trigger_failover(provider, f"error_rate={error_rate:.2f}")
            elif error_rate > self.error_rate_threshold / 2:
                health.status = ProviderStatus.DEGRADED
            else:
                health.status = ProviderStatus.HEALTHY
        return None

    def _trigger_failover(self, from_provider: str, reason: str) -> FailoverEvent | None:
        chain = self.failover_chain.get(from_provider, [])
        for candidate in chain:
            candidate_health = self._health.get(candidate)
            if candidate_health is None or candidate_health.status != ProviderStatus.DOWN:
                self._active_provider = candidate
                event = FailoverEvent(from_provider=from_provider, to_provider=candidate, reason=reason)
                self._events.append(event)
                logger.warning("Failover: %s → %s (%s)", from_provider, candidate, reason)
                return event
        logger.error("No healthy failover target for %s", from_provider)
        return None

    @property
    def active_provider(self) -> str:
        return self._active_provider

    @property
    def events(self) -> list[FailoverEvent]:
        return list(self._events)

    def get_health(self, provider: str) -> ProviderHealth | None:
        return self._health.get(provider)
