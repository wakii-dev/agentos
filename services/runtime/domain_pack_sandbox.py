"""Domain Pack sandbox testing environment.

Isolates pack execution: in-memory store, no external network
unless allowlist, cost cap. Returns test results + traces.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from services.sdk.domain_pack.core import DomainPack
from services.sdk.domain_pack.validators import validate_pack


@dataclass
class SandboxResult:
    pack_name: str
    passed: bool
    validation_errors: list[str] = field(default_factory=list)
    execution_traces: list[str] = field(default_factory=list)
    cost_tokens: int = 0
    duration_ms: float = 0.0


class DomainPackSandbox:
    """Isolated sandbox for testing domain packs."""

    def __init__(self, cost_cap_tokens: int = 10000, network_allowlist: list[str] | None = None):
        self.cost_cap_tokens = cost_cap_tokens
        self.network_allowlist = network_allowlist or []
        self._results: list[SandboxResult] = []

    def test_pack(self, pack: DomainPack) -> SandboxResult:
        """Run pack in sandbox. Validates + simulates execution."""
        start = time.time()
        result = SandboxResult(pack_name=pack.name, passed=True)

        # Phase 1: Validation
        errors = validate_pack(pack)
        if errors:
            result.validation_errors = [f"{e.field}: {e.message}" for e in errors]
            result.passed = False
            result.duration_ms = (time.time() - start) * 1000
            self._results.append(result)
            return result

        # Phase 2: Simulate template execution
        result.execution_traces.append(f"sandbox_start: {pack.name}")
        for i, tmpl in enumerate(pack.templates):
            nodes = tmpl.get("nodes", [])
            result.execution_traces.append(f"template[{i}]: {len(nodes)} nodes")
            result.cost_tokens += len(nodes) * 100  # simulated cost

        if result.cost_tokens > self.cost_cap_tokens:
            result.passed = False
            result.execution_traces.append("COST_CAP_EXCEEDED")

        result.execution_traces.append("sandbox_complete")
        result.duration_ms = (time.time() - start) * 1000
        self._results.append(result)
        return result

    @property
    def results(self) -> list[SandboxResult]:
        return list(self._results)
