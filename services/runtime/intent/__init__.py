"""Intent Gateway — the single front door for every conversational surface.

R-14 / T-15, designed in ``docs/design/v3-digital-workforce-sdd.html`` ch.3 and
decided in ADR-0063 (decision tier) + ADR-0064 (kNN router on pgvector, policy
gate, HITL as a Temporal approval).

Harness placement (rules.md §0): this package is **Context** (ground the turn in
the user's real workflows/skills/tools), **Validation** (deterministic
thresholds, typed plan, schema check), **Governance** (the deny → ask → allow
gate) and **Orchestration** (one dispatch path). Reliability comes from those
layers, not from a better prompt: the model only ever picks a label out of a set
the harness built, and a model that is unsure makes the gateway ASK.

    from services.runtime.intent import gateway_turn

    outcome = gateway_turn(conn, principal=p, surface="cowork",
                           text="đối soát MBBank hôm nay", tenant_id="fptshop")
    outcome.outcome  # "plan" | "clarify" | "blocked"
"""
from __future__ import annotations

import importlib
from typing import Any

#: Public name → submodule. Resolved LAZILY (PEP 562): importing any submodule — notably
#: the sandbox-pure ``coverage_workflow``, which Temporal's workflow sandbox re-imports —
#: must not run the gateway / router / metrics chain (``prometheus_client`` touches
#: ``urllib``, restricted in the sandbox; the worker crash-looped on it in E2E-2, pinned
#: by ``test_worker_workflows_sandbox``).
_EXPORTS = {
    "AllowedLabels": "context", "allowed_labels": "context",
    "GateDecision": "gate", "effect_and_level": "gate", "policy_gate": "gate",
    "INTENT_SURFACES": "gateway", "OUTCOME_BLOCKED": "gateway", "OUTCOME_CLARIFY": "gateway",
    "OUTCOME_PLAN": "gateway", "GatewayOutcome": "gateway", "SurfaceError": "gateway",
    "gateway_turn": "gateway", "new_turn_id": "gateway",
    "KINDS": "labels", "is_valid_label": "labels", "kind_of": "labels", "split": "labels",
    "JobPlan": "plan", "PlanError": "plan", "compile_plan": "plan", "plan_hash": "plan",
    "target_schema": "plan",
    "Candidate": "router", "RouterDecision": "router", "decide": "router", "embed": "router",
    "knn": "router",
}


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value


__all__ = [
    "INTENT_SURFACES", "KINDS", "OUTCOME_BLOCKED", "OUTCOME_CLARIFY",
    "OUTCOME_PLAN", "AllowedLabels", "Candidate", "GateDecision",
    "GatewayOutcome", "JobPlan", "PlanError", "RouterDecision", "SurfaceError",
    "allowed_labels", "compile_plan", "decide", "effect_and_level", "embed",
    "gateway_turn", "is_valid_label", "kind_of", "knn", "new_turn_id",
    "plan_hash", "policy_gate", "split", "target_schema",
]
