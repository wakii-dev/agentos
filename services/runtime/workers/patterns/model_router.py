"""Model router — cost-optimized model selection per worker role.

Default routing:
- critic/judge → haiku (cheap, fast)
- planner/executor → sonnet (capable)
- escalate to opus only on risk_level=high

Tracks cost in run audit log.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentos.patterns.model_router")

# Cost per 1K tokens (approximate, USD)
MODEL_COSTS = {
    "haiku": {"input": 0.00025, "output": 0.00125},
    "sonnet": {"input": 0.003, "output": 0.015},
    "opus": {"input": 0.015, "output": 0.075},
}

ROLE_MODEL_MAP = {
    "critic": "haiku",
    "judge": "haiku",
    "planner": "sonnet",
    "executor": "sonnet",
    "debater_pro": "sonnet",
    "debater_con": "sonnet",
}


@dataclass
class CostEntry:
    role: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    timestamp: float = 0.0


@dataclass
class CostLedger:
    """Accumulated cost tracking for a multi-worker run."""
    entries: list[CostEntry] = field(default_factory=list)

    @property
    def total_cost(self) -> float:
        return sum(e.cost_usd for e in self.entries)

    @property
    def total_input_tokens(self) -> int:
        return sum(e.input_tokens for e in self.entries)

    @property
    def total_output_tokens(self) -> int:
        return sum(e.output_tokens for e in self.entries)

    def summary(self) -> dict[str, Any]:
        by_model: dict[str, float] = {}
        for e in self.entries:
            by_model[e.model] = by_model.get(e.model, 0.0) + e.cost_usd
        return {
            "total_cost_usd": round(self.total_cost, 6),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "cost_by_model": {k: round(v, 6) for k, v in by_model.items()},
            "num_calls": len(self.entries),
        }


class ModelRouter:
    """Routes worker roles to appropriate models with cost tracking."""

    def __init__(self, risk_level: str = "normal") -> None:
        self.risk_level = risk_level
        self.ledger = CostLedger()

    def select_model(self, role: str) -> str:
        """Select model for a given worker role."""
        if self.risk_level == "high":
            # Escalate all roles to opus for high-risk
            return "opus"
        return ROLE_MODEL_MAP.get(role, "sonnet")

    def record_call(
        self, role: str, model: str,
        input_tokens: int = 0, output_tokens: int = 0,
        latency_ms: float = 0.0,
    ) -> CostEntry:
        """Record a model call and compute cost."""
        costs = MODEL_COSTS.get(model, MODEL_COSTS["sonnet"])
        cost = (input_tokens / 1000) * costs["input"] + (output_tokens / 1000) * costs["output"]
        entry = CostEntry(
            role=role, model=model,
            input_tokens=input_tokens, output_tokens=output_tokens,
            cost_usd=cost, latency_ms=latency_ms, timestamp=time.time(),
        )
        self.ledger.entries.append(entry)
        return entry

    def get_audit_log(self) -> dict[str, Any]:
        """Return full audit log for the run."""
        return {
            "risk_level": self.risk_level,
            "summary": self.ledger.summary(),
            "entries": [
                {
                    "role": e.role, "model": e.model,
                    "input_tokens": e.input_tokens, "output_tokens": e.output_tokens,
                    "cost_usd": round(e.cost_usd, 6), "latency_ms": round(e.latency_ms, 1),
                }
                for e in self.ledger.entries
            ],
        }
