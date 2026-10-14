"""Adaptive model routing — cost-optimized selection via decision matrix.

Extends Phase 2 model_router with multi-dimensional routing:
  task_complexity × risk_level × latency_budget → (model_tier, provider)

Tiers:
  cheap    — haiku / fine-tuned-domain
  balanced — sonnet / haiku-large
  premium  — opus (critical defaults here)

[DEFERRED-DATA] Real cost savings % requires production traffic baselines.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger("agentops.cost_optimization.adaptive_router")


class TaskComplexity(str, Enum):
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class LatencyBudget(str, Enum):
    TIGHT = "tight"      # < 2s
    NORMAL = "normal"    # < 10s
    RELAXED = "relaxed"  # > 10s OK


class ModelTier(str, Enum):
    CHEAP = "cheap"
    BALANCED = "balanced"
    PREMIUM = "premium"


# Cost per 1K tokens (USD) — extends Phase 2 MODEL_COSTS
TIER_MODELS: dict[ModelTier, list[str]] = {
    ModelTier.CHEAP: ["haiku", "llama-3.1-8b-ft"],
    ModelTier.BALANCED: ["sonnet", "llama-3.1-70b-ft"],
    ModelTier.PREMIUM: ["opus"],
}

MODEL_COSTS: dict[str, dict[str, float]] = {
    "haiku": {"input": 0.00025, "output": 0.00125},
    "sonnet": {"input": 0.003, "output": 0.015},
    "opus": {"input": 0.015, "output": 0.075},
    "llama-3.1-8b-ft": {"input": 0.0005, "output": 0.002},
    "llama-3.1-70b-ft": {"input": 0.001, "output": 0.004},
}

# Decision matrix: (complexity, risk, latency) → tier
_DECISION_MATRIX: dict[tuple[TaskComplexity, RiskLevel, LatencyBudget], ModelTier] = {
    # Simple tasks
    (TaskComplexity.SIMPLE, RiskLevel.LOW, LatencyBudget.TIGHT): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.LOW, LatencyBudget.NORMAL): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.LOW, LatencyBudget.RELAXED): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.MEDIUM, LatencyBudget.TIGHT): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.MEDIUM, LatencyBudget.NORMAL): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.MEDIUM, LatencyBudget.RELAXED): ModelTier.CHEAP,
    (TaskComplexity.SIMPLE, RiskLevel.HIGH, LatencyBudget.TIGHT): ModelTier.BALANCED,
    (TaskComplexity.SIMPLE, RiskLevel.HIGH, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.SIMPLE, RiskLevel.HIGH, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.SIMPLE, RiskLevel.CRITICAL, LatencyBudget.TIGHT): ModelTier.PREMIUM,
    (TaskComplexity.SIMPLE, RiskLevel.CRITICAL, LatencyBudget.NORMAL): ModelTier.PREMIUM,
    (TaskComplexity.SIMPLE, RiskLevel.CRITICAL, LatencyBudget.RELAXED): ModelTier.PREMIUM,
    # Moderate tasks
    (TaskComplexity.MODERATE, RiskLevel.LOW, LatencyBudget.TIGHT): ModelTier.CHEAP,
    (TaskComplexity.MODERATE, RiskLevel.LOW, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.LOW, LatencyBudget.RELAXED): ModelTier.CHEAP,
    (TaskComplexity.MODERATE, RiskLevel.MEDIUM, LatencyBudget.TIGHT): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.MEDIUM, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.MEDIUM, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.HIGH, LatencyBudget.TIGHT): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.HIGH, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.HIGH, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.MODERATE, RiskLevel.CRITICAL, LatencyBudget.TIGHT): ModelTier.PREMIUM,
    (TaskComplexity.MODERATE, RiskLevel.CRITICAL, LatencyBudget.NORMAL): ModelTier.PREMIUM,
    (TaskComplexity.MODERATE, RiskLevel.CRITICAL, LatencyBudget.RELAXED): ModelTier.PREMIUM,
    # Complex tasks
    (TaskComplexity.COMPLEX, RiskLevel.LOW, LatencyBudget.TIGHT): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.LOW, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.LOW, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.MEDIUM, LatencyBudget.TIGHT): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.MEDIUM, LatencyBudget.NORMAL): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.MEDIUM, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.HIGH, LatencyBudget.TIGHT): ModelTier.PREMIUM,
    (TaskComplexity.COMPLEX, RiskLevel.HIGH, LatencyBudget.NORMAL): ModelTier.PREMIUM,
    (TaskComplexity.COMPLEX, RiskLevel.HIGH, LatencyBudget.RELAXED): ModelTier.BALANCED,
    (TaskComplexity.COMPLEX, RiskLevel.CRITICAL, LatencyBudget.TIGHT): ModelTier.PREMIUM,
    (TaskComplexity.COMPLEX, RiskLevel.CRITICAL, LatencyBudget.NORMAL): ModelTier.PREMIUM,
    (TaskComplexity.COMPLEX, RiskLevel.CRITICAL, LatencyBudget.RELAXED): ModelTier.PREMIUM,
}


@dataclass
class RoutingDecision:
    """Result of adaptive routing decision."""
    tier: ModelTier
    model: str
    complexity: TaskComplexity
    risk: RiskLevel
    latency_budget: LatencyBudget
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    timestamp: float = field(default_factory=time.time)


class AdaptiveRouter:
    """Routes requests to optimal model tier based on decision matrix.

    Integrates with Phase 2 ModelRouter by extending selection logic.
    """

    def __init__(self, tenant_id: str = "default") -> None:
        self.tenant_id = tenant_id
        self._decisions: list[RoutingDecision] = []

    def route(
        self,
        complexity: TaskComplexity | str,
        risk: RiskLevel | str,
        latency_budget: LatencyBudget | str = LatencyBudget.NORMAL,
    ) -> RoutingDecision:
        """Select model tier via decision matrix lookup."""
        complexity = TaskComplexity(complexity)
        risk = RiskLevel(risk)
        latency_budget = LatencyBudget(latency_budget)

        # Critical risk always → premium regardless of matrix
        if risk == RiskLevel.CRITICAL:
            tier = ModelTier.PREMIUM
        else:
            tier = _DECISION_MATRIX.get(
                (complexity, risk, latency_budget), ModelTier.BALANCED
            )

        model = TIER_MODELS[tier][0]  # Primary model for tier
        decision = RoutingDecision(
            tier=tier, model=model,
            complexity=complexity, risk=risk, latency_budget=latency_budget,
        )
        self._decisions.append(decision)
        logger.info(
            "Adaptive route: %s/%s/%s → %s (%s) tenant=%s",
            complexity.value, risk.value, latency_budget.value,
            tier.value, model, self.tenant_id,
        )
        return decision

    def record_cost(
        self, decision: RoutingDecision, input_tokens: int, output_tokens: int
    ) -> float:
        """Record actual token usage and compute cost."""
        costs = MODEL_COSTS.get(decision.model, MODEL_COSTS["sonnet"])
        cost = (input_tokens / 1000) * costs["input"] + (output_tokens / 1000) * costs["output"]
        decision.cost_usd = cost
        decision.input_tokens = input_tokens
        decision.output_tokens = output_tokens
        return cost

    def get_stats(self) -> dict[str, Any]:
        """Aggregate routing statistics."""
        by_tier: dict[str, int] = {}
        total_cost = 0.0
        for d in self._decisions:
            by_tier[d.tier.value] = by_tier.get(d.tier.value, 0) + 1
            total_cost += d.cost_usd
        return {
            "tenant_id": self.tenant_id,
            "total_decisions": len(self._decisions),
            "by_tier": by_tier,
            "total_cost_usd": round(total_cost, 6),
        }
