"""PolicyRegistry — in-memory registry of compiled policies.

Extracted from policy_dsl.py to keep files under 500 LOC.
"""
from __future__ import annotations

from typing import Any, Mapping

from .policy_dsl import CompiledPolicy, PolicyDecision, compile_policy, evaluate


class PolicyRegistry:
    """Process-local registry of CompiledPolicy objects.

    Phase 4C ships an in-memory registry seeded at import time with the 2
    starter policies (high_value_approval_v1, risky_worker_human_review_v1).
    """

    def __init__(self) -> None:
        self._compiled: dict[str, CompiledPolicy] = {}
        self._raw: dict[str, dict[str, Any]] = {}

    def register(self, dsl: Mapping[str, Any]) -> CompiledPolicy:
        compiled = compile_policy(dsl)
        self._compiled[compiled.name] = compiled
        self._raw[compiled.name] = dict(dsl)
        return compiled

    def unregister(self, name: str) -> None:
        self._compiled.pop(name, None)
        self._raw.pop(name, None)

    def get(self, name: str) -> CompiledPolicy | None:
        return self._compiled.get(name)

    def list_active(self) -> list[CompiledPolicy]:
        """Return all policies, sorted by priority (ascending) then name."""
        return sorted(self._compiled.values(), key=lambda p: (p.priority, p.name))

    def raw(self, name: str) -> dict[str, Any] | None:
        body = self._raw.get(name)
        return dict(body) if body is not None else None

    def list_raw(self) -> list[dict[str, Any]]:
        """Return the original DSL dicts (for `GET /api/policies`)."""
        return [dict(self._raw[p.name]) for p in self.list_active()]

    def evaluate_all(self, context: Mapping[str, Any] | None) -> list[PolicyDecision]:
        """Evaluate every registered policy against ``context``."""
        return [evaluate(p, context) for p in self.list_active()]

    def first_non_allow(self, context: Mapping[str, Any] | None) -> PolicyDecision | None:
        """Return the first decision with matched=True whose effect is not allow."""
        for policy in self.list_active():
            decision = evaluate(policy, context)
            if decision.matched and decision.effect != "allow":
                return decision
        return None

    def clear(self) -> None:
        self._compiled.clear()
        self._raw.clear()


STARTER_POLICIES: tuple[dict[str, Any], ...] = (
    {
        "name": "high_value_approval_v1",
        "version": "1.0.0",
        "description": (
            "Hóa đơn / khoản chi vượt ngưỡng 100,000,000 VND không được "
            "auto-approve — luôn cần Người duyệt (finance.tax_lead)."
        ),
        "when": {
            "all_of": [
                {"path": "invocation.input.amount", "op": "gt", "value": 100000000}
            ]
        },
        "effect": "deny",
        "accountable_role": "finance.tax_lead",
        "requires_review": True,
        "priority": 10,
        "tags": ["finance", "high-value"],
    },
    {
        "name": "risky_worker_human_review_v1",
        "version": "1.0.0",
        "description": (
            "Worker có risk_level = 'high' (hoặc 'risky_action') bắt buộc "
            "qua human review trước khi thực thi."
        ),
        "when": {
            "any_of": [
                {"path": "worker.risk_level", "op": "eq", "value": "high"},
                {"path": "worker.risk_level", "op": "eq", "value": "risky_action"}
            ]
        },
        "effect": "require_human",
        "accountable_role": "platform.governance",
        "requires_review": True,
        "priority": 50,
        "tags": ["governance", "risk"],
    },
)


_REGISTRY = PolicyRegistry()


def _bootstrap_registry() -> None:
    for body in STARTER_POLICIES:
        _REGISTRY.register(body)


_bootstrap_registry()


def default_registry() -> PolicyRegistry:
    """Return the process-local registry (seeded with 2 starter policies)."""
    return _REGISTRY
