"""A/B traffic-split router for fine-tuned model evaluation.

Extends Phase 2 model_router with:
- Configurable traffic split (default 90% baseline / 10% fine-tuned)
- Per-tenant override
- Cost tracking per arm
- Hard kill-switch flag
"""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.finetuning.ab_router")


@dataclass(frozen=True)
class ABConfig:
    """A/B test configuration."""
    use_case: str
    baseline_model: str = "sonnet"
    finetuned_model: str = "llama-3.1-8b-ft"
    baseline_weight: float = 0.9
    finetuned_weight: float = 0.1
    kill_switch: bool = False  # If True, 100% baseline
    tenant_overrides: dict[str, float] = field(default_factory=dict)
    # tenant_overrides: {tenant_id: finetuned_weight} e.g. {"longchau": 0.5}


@dataclass
class ABResult:
    """Result of a single A/B routed call."""
    arm: str  # "baseline" or "finetuned"
    model: str
    use_case: str
    tenant_id: str
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    timestamp: float = 0.0


# Cost per 1K tokens (approximate, USD)
_MODEL_COSTS: dict[str, dict[str, float]] = {
    "sonnet": {"input": 0.003, "output": 0.015},
    "opus": {"input": 0.015, "output": 0.075},
    "haiku": {"input": 0.00025, "output": 0.00125},
    "llama-3.1-8b-ft": {"input": 0.0005, "output": 0.002},
    "llama-3.1-70b-ft": {"input": 0.001, "output": 0.004},
}


class ABRouter:
    """Routes requests between baseline and fine-tuned models."""

    def __init__(self, config: ABConfig, seed: int | None = None) -> None:
        self.config = config
        self._rng = random.Random(seed)
        self._results: list[ABResult] = []

    def select_arm(self, tenant_id: str = "default") -> str:
        """Select which arm to route to.

        Returns "baseline" or "finetuned".
        Kill-switch forces 100% baseline.
        """
        if self.config.kill_switch:
            return "baseline"

        ft_weight = self.config.tenant_overrides.get(
            tenant_id, self.config.finetuned_weight
        )
        if self._rng.random() < ft_weight:
            return "finetuned"
        return "baseline"

    def get_model(self, arm: str) -> str:
        """Get model name for the selected arm."""
        if arm == "finetuned":
            return self.config.finetuned_model
        return self.config.baseline_model

    def record_result(
        self,
        arm: str,
        tenant_id: str = "default",
        latency_ms: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> ABResult:
        """Record a completed A/B call with cost calculation."""
        model = self.get_model(arm)
        costs = _MODEL_COSTS.get(model, _MODEL_COSTS["sonnet"])
        cost = (input_tokens / 1000) * costs["input"] + (output_tokens / 1000) * costs["output"]

        result = ABResult(
            arm=arm,
            model=model,
            use_case=self.config.use_case,
            tenant_id=tenant_id,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            timestamp=time.time(),
        )
        self._results.append(result)
        return result

    def get_stats(self) -> dict[str, Any]:
        """Get aggregated stats per arm."""
        stats: dict[str, dict[str, Any]] = {"baseline": {}, "finetuned": {}}
        for arm_name in ("baseline", "finetuned"):
            arm_results = [r for r in self._results if r.arm == arm_name]
            count = len(arm_results)
            if count == 0:
                stats[arm_name] = {"count": 0, "total_cost_usd": 0.0, "avg_latency_ms": 0.0}
                continue
            total_cost = sum(r.cost_usd for r in arm_results)
            avg_latency = sum(r.latency_ms for r in arm_results) / count
            stats[arm_name] = {
                "count": count,
                "total_cost_usd": round(total_cost, 6),
                "avg_latency_ms": round(avg_latency, 1),
                "total_input_tokens": sum(r.input_tokens for r in arm_results),
                "total_output_tokens": sum(r.output_tokens for r in arm_results),
            }
        return {
            "use_case": self.config.use_case,
            "kill_switch": self.config.kill_switch,
            "config_weights": {
                "baseline": self.config.baseline_weight,
                "finetuned": self.config.finetuned_weight,
            },
            "arms": stats,
        }
