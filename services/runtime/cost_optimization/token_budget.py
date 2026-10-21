"""Token budget enforcement — hard/soft limits per worker/user/tenant.

Cascade: worker < user < tenant. If any level exceeds hard limit, request blocked.
Soft limit triggers warning but allows through.
Periods: hourly, daily, monthly.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

logger = logging.getLogger("agentos.cost_optimization.token_budget")


class BudgetPeriod(str, Enum):
    HOURLY = "hourly"
    DAILY = "daily"
    MONTHLY = "monthly"


class BudgetLevel(str, Enum):
    WORKER = "worker"
    USER = "user"
    TENANT = "tenant"


class BudgetExceededError(Exception):
    """Raised when hard token budget limit is exceeded."""

    def __init__(self, level: str, entity_id: str, period: str, used: int, limit: int):
        self.level = level
        self.entity_id = entity_id
        self.period = period
        self.used = used
        self.limit = limit
        super().__init__(
            f"Token budget HARD limit exceeded: {level}/{entity_id} "
            f"period={period} used={used} limit={limit}"
        )


@dataclass
class BudgetConfig:
    """Budget configuration for a single entity."""
    entity_id: str
    level: BudgetLevel
    period: BudgetPeriod
    soft_limit: int
    hard_limit: int


@dataclass
class BudgetUsage:
    """Current usage tracking for a budget."""
    entity_id: str
    level: BudgetLevel
    period: BudgetPeriod
    tokens_used: int = 0
    period_start: float = 0.0

    def is_period_expired(self, now: float | None = None) -> bool:
        """Check if current period has rolled over."""
        now = now or time.time()
        elapsed = now - self.period_start
        if self.period == BudgetPeriod.HOURLY:
            return elapsed >= 3600
        if self.period == BudgetPeriod.DAILY:
            return elapsed >= 86400
        return elapsed >= 2592000  # ~30 days


class TokenBudgetManager:
    """Manages token budgets with cascade enforcement.

    State is IN-MEMORY, per process — that is the real runtime behaviour, not a
    test double. There is no ``worker_token_budget`` table: the v2 migration for it
    was never registered in v3 and was deleted (TD-0385/TD-0431). Budgets therefore
    reset on pod restart and are not shared between replicas; a durable store would
    be new feature work (a migration in ``migrations/`` + a registry step).
    """

    def __init__(self) -> None:
        self._configs: dict[str, BudgetConfig] = {}  # key: level:entity_id:period
        self._usage: dict[str, BudgetUsage] = {}

    @staticmethod
    def _key(level: BudgetLevel | str, entity_id: str, period: BudgetPeriod | str) -> str:
        return f"{level}:{entity_id}:{period}"

    def set_budget(
        self,
        entity_id: str,
        level: BudgetLevel | str,
        period: BudgetPeriod | str,
        soft_limit: int,
        hard_limit: int,
    ) -> None:
        """Configure budget for an entity."""
        level = BudgetLevel(level)
        period = BudgetPeriod(period)
        key = self._key(level, entity_id, period)
        self._configs[key] = BudgetConfig(
            entity_id=entity_id, level=level, period=period,
            soft_limit=soft_limit, hard_limit=hard_limit,
        )

    def check_budget(
        self,
        worker_id: str,
        user_id: str,
        tenant_id: str,
        tokens_requested: int,
        period: BudgetPeriod | str = BudgetPeriod.DAILY,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Check all cascade levels. Raises BudgetExceededError on hard limit.

        Returns dict with warnings if soft limit exceeded.
        """
        period = BudgetPeriod(period)
        now = now or time.time()
        warnings: list[str] = []

        # Check cascade: worker → user → tenant
        checks = [
            (BudgetLevel.WORKER, worker_id),
            (BudgetLevel.USER, user_id),
            (BudgetLevel.TENANT, tenant_id),
        ]

        for level, entity_id in checks:
            key = self._key(level, entity_id, period)
            config = self._configs.get(key)
            if config is None:
                continue

            usage = self._get_or_create_usage(key, level, entity_id, period, now)
            projected = usage.tokens_used + tokens_requested

            if projected > config.hard_limit:
                raise BudgetExceededError(
                    level=level.value, entity_id=entity_id,
                    period=period.value, used=usage.tokens_used,
                    limit=config.hard_limit,
                )

            if projected > config.soft_limit:
                warnings.append(
                    f"{level.value}/{entity_id}: soft limit approaching "
                    f"({projected}/{config.soft_limit})"
                )

        return {"allowed": True, "warnings": warnings}

    def record_usage(
        self,
        worker_id: str,
        user_id: str,
        tenant_id: str,
        tokens_used: int,
        period: BudgetPeriod | str = BudgetPeriod.DAILY,
        now: float | None = None,
    ) -> None:
        """Record token usage across all cascade levels."""
        period = BudgetPeriod(period)
        now = now or time.time()

        for level, entity_id in [
            (BudgetLevel.WORKER, worker_id),
            (BudgetLevel.USER, user_id),
            (BudgetLevel.TENANT, tenant_id),
        ]:
            key = self._key(level, entity_id, period)
            usage = self._get_or_create_usage(key, level, entity_id, period, now)
            usage.tokens_used += tokens_used

    def get_usage(
        self, level: BudgetLevel | str, entity_id: str, period: BudgetPeriod | str
    ) -> int:
        """Get current token usage for an entity."""
        key = self._key(BudgetLevel(level), entity_id, BudgetPeriod(period))
        usage = self._usage.get(key)
        return usage.tokens_used if usage else 0

    def _get_or_create_usage(
        self, key: str, level: BudgetLevel, entity_id: str,
        period: BudgetPeriod, now: float,
    ) -> BudgetUsage:
        """Get or create usage, rolling over if period expired."""
        usage = self._usage.get(key)
        if usage is None or usage.is_period_expired(now):
            usage = BudgetUsage(
                entity_id=entity_id, level=level, period=period,
                tokens_used=0, period_start=now,
            )
            self._usage[key] = usage
        return usage
