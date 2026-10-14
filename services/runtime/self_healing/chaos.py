"""Chaos engineering automation — fault injection scenarios.

Scenarios: model-API-timeout, KB-down, store-down, redactor-fail,
multi-tenant-context-loss. Each has probability, duration, blast-radius
limit (single-tenant scope). --dry-run default.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("agentops.self_healing.chaos")


class FaultType(str, Enum):
    MODEL_API_TIMEOUT = "model_api_timeout"
    KB_DOWN = "kb_down"
    STORE_DOWN = "store_down"
    REDACTOR_FAIL = "redactor_fail"
    MULTI_TENANT_CONTEXT_LOSS = "multi_tenant_context_loss"


@dataclass
class FaultScenario:
    fault_type: FaultType
    probability: float = 0.1
    duration_seconds: int = 60
    blast_radius: str = "single_tenant"
    tenant_id: str = "chaos-test-tenant"
    description: str = ""


@dataclass
class ChaosResult:
    scenario: FaultScenario
    injected: bool
    dry_run: bool
    recovery_detected: bool = False
    recovery_time_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)


# Default scenarios
DEFAULT_SCENARIOS: list[FaultScenario] = [
    FaultScenario(FaultType.MODEL_API_TIMEOUT, 0.1, 30, description="Simulate Claude 503 for 30s"),
    FaultScenario(FaultType.KB_DOWN, 0.1, 60, description="Knowledge base unavailable"),
    FaultScenario(FaultType.STORE_DOWN, 0.05, 45, description="Postgres connection refused"),
    FaultScenario(FaultType.REDACTOR_FAIL, 0.1, 30, description="PII redactor throws exception"),
    FaultScenario(FaultType.MULTI_TENANT_CONTEXT_LOSS, 0.05, 20, description="Tenant context header missing"),
]


class ChaosRunner:
    """Runs chaos experiments. Default is --dry-run (no actual injection)."""

    def __init__(self, scenarios: list[FaultScenario] | None = None) -> None:
        self.scenarios = scenarios or DEFAULT_SCENARIOS
        self._results: list[ChaosResult] = []

    def run(self, dry_run: bool = True) -> list[ChaosResult]:
        """Execute all scenarios. dry_run=True means no actual fault injection."""
        results = []
        for scenario in self.scenarios:
            if dry_run:
                result = ChaosResult(scenario=scenario, injected=False, dry_run=True)
                logger.info("[DRY-RUN] Would inject: %s (%s)", scenario.fault_type.value, scenario.description)
            else:
                result = self._inject(scenario)
            results.append(result)
            self._results.append(result)
        return results

    def _inject(self, scenario: FaultScenario) -> ChaosResult:
        """Actually inject fault. [DEFERRED-INFRA] for real injection hooks."""
        logger.warning("Injecting fault: %s tenant=%s duration=%ds",
                       scenario.fault_type.value, scenario.tenant_id, scenario.duration_seconds)
        # Real injection would hook into service mesh / proxy layer
        # For now, record the intent
        return ChaosResult(scenario=scenario, injected=True, dry_run=False)

    @property
    def results(self) -> list[ChaosResult]:
        return list(self._results)

    def summary(self) -> dict:
        """Return summary of chaos run."""
        return {
            "total_scenarios": len(self._results),
            "injected": sum(1 for r in self._results if r.injected),
            "dry_run": sum(1 for r in self._results if r.dry_run),
            "recovered": sum(1 for r in self._results if r.recovery_detected),
        }
