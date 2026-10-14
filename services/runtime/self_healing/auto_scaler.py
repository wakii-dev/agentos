"""Auto-scale workers based on queue depth + cost budget.

Decisions respect token_budget soft-cap. Actual K8s HPA wiring is
[DEFERRED-INFRA] — this module emits scaling decisions as events;
HPA template at infra/k8s/hpa-template.yaml.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("agentops.self_healing.auto_scaler")


class ScaleDirection(str, Enum):
    UP = "up"
    DOWN = "down"
    HOLD = "hold"


@dataclass
class ScaleDecision:
    direction: ScaleDirection
    current_workers: int
    desired_workers: int
    queue_depth: int
    cost_budget_remaining_pct: float
    timestamp: float = field(default_factory=time.time)
    reason: str = ""


class AutoScaler:
    """Queue-depth + cost-aware worker scaler.

    [DEFERRED-INFRA] Actual K8s HPA integration — this emits decisions only.
    """

    def __init__(
        self,
        min_workers: int = 1,
        max_workers: int = 10,
        queue_depth_per_worker: int = 5,
        cost_cap_pct: float = 80.0,
    ) -> None:
        self.min_workers = min_workers
        self.max_workers = max_workers
        self.queue_depth_per_worker = queue_depth_per_worker
        self.cost_cap_pct = cost_cap_pct
        self._current_workers = min_workers
        self._decisions: list[ScaleDecision] = []

    def evaluate(
        self, queue_depth: int, cost_budget_remaining_pct: float
    ) -> ScaleDecision:
        """Evaluate scaling decision based on queue depth and cost budget."""
        desired = max(
            self.min_workers,
            min(self.max_workers, (queue_depth + self.queue_depth_per_worker - 1) // self.queue_depth_per_worker),
        )

        # Cost cap: don't scale up if budget nearly exhausted
        if cost_budget_remaining_pct < (100.0 - self.cost_cap_pct):
            desired = min(desired, self._current_workers)
            reason = "cost_cap_reached"
        elif desired > self._current_workers:
            reason = "queue_depth_high"
        elif desired < self._current_workers:
            reason = "queue_depth_low"
        else:
            reason = "stable"

        if desired > self._current_workers:
            direction = ScaleDirection.UP
        elif desired < self._current_workers:
            direction = ScaleDirection.DOWN
        else:
            direction = ScaleDirection.HOLD

        decision = ScaleDecision(
            direction=direction,
            current_workers=self._current_workers,
            desired_workers=desired,
            queue_depth=queue_depth,
            cost_budget_remaining_pct=cost_budget_remaining_pct,
            reason=reason,
        )
        self._current_workers = desired
        self._decisions.append(decision)
        logger.info("Scale decision: %s → %d workers (%s)", direction.value, desired, reason)
        return decision

    @property
    def current_workers(self) -> int:
        return self._current_workers

    @property
    def decisions(self) -> list[ScaleDecision]:
        return list(self._decisions)
