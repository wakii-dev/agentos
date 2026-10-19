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

from .context import AllowedLabels, allowed_labels
from .gate import GateDecision, effect_and_level, policy_gate
from .gateway import (
    INTENT_SURFACES, OUTCOME_BLOCKED, OUTCOME_CLARIFY, OUTCOME_PLAN,
    GatewayOutcome, SurfaceError, gateway_turn, new_turn_id,
)
from .labels import KINDS, is_valid_label, kind_of, split
from .plan import JobPlan, PlanError, compile_plan, plan_hash, target_schema
from .router import Candidate, RouterDecision, decide, embed, knn

__all__ = [
    "INTENT_SURFACES", "KINDS", "OUTCOME_BLOCKED", "OUTCOME_CLARIFY",
    "OUTCOME_PLAN", "AllowedLabels", "Candidate", "GateDecision",
    "GatewayOutcome", "JobPlan", "PlanError", "RouterDecision", "SurfaceError",
    "allowed_labels", "compile_plan", "decide", "effect_and_level", "embed",
    "gateway_turn", "is_valid_label", "kind_of", "knn", "new_turn_id",
    "plan_hash", "policy_gate", "split", "target_schema",
]
