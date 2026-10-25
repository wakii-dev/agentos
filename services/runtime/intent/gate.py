"""S5 — the policy gate: ``deny`` → ``ask`` → ``allow``, first match (ADR-0064).

This is the only place a plan can become executable, and it is deterministic.
Three layers are consulted IN ORDER, and the first one that answers wins:

  1. **RBAC + policy DSL** — a target outside the caller's allowed label set, or
     a compiled policy whose effect is ``deny``, ends the turn. The classifier
     can never overturn a deny (SDD 3.5 invariant 3).
  2. **Capability metadata** — ``effects``/``risk_level``/``delegation_level``
     from the tool registry and the skill-type registry. A write, a high-risk
     tool, or anything at L3+ needs a human (``requires_human_approval``, which
     already defaults an UNKNOWN type to "needs approval").
  3. **Default** — read-only work at L0–L2 is allowed.

There is no fourth layer in this slice. SDD 3.5 mentions a classifier
(``Noul``) as the LAST resort when the first two are silent; with layers 1–2
answering every ``kind`` in the dispatch table, a model-sourced gate would add a
non-deterministic path to an authorisation decision for no coverage gain. That
omission is recorded as handoff OQ-I2 rather than implemented speculatively.

The gate is NOT the work-mode ceiling (R-34). A mode may only ever make the
verdict stricter; that resolution belongs to T-34 (handoff IR-8).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .labels import ref_of
from .plan import (
    EFFECT_IRREVERSIBLE, EFFECT_READ, EFFECT_WRITE, GATE_ALLOW, GATE_ASK,
    GATE_DENY, JobPlan,
)

#: ``risk_level`` values that are never auto-allowed even when read-only.
_RISKY = ("high", "critical")

#: Delegation level at and above which a human must approve (mirrors
#: ``workers.delegation_hint.requires_human_approval``; kept as a named constant
#: so the threshold is visible at the gate, not buried in an import).
HUMAN_APPROVAL_LEVEL = 3


@dataclass(frozen=True)
class GateDecision:
    """Why the gate said what it said — audited verbatim."""

    gate: str
    layer: int
    reason: str

    @property
    def denied(self) -> bool:
        return self.gate == GATE_DENY


def effect_and_level(label: str, *, kind: str) -> tuple[str, int]:
    """``(effects, delegation_level)`` for a target, from the REGISTRIES.

    Never from the model and never from the user turn: the blast radius of a
    capability is a property of the capability.
    """
    if kind == "action":
        return _tool_effect(ref_of(label))
    if kind == "run_skill":
        return EFFECT_WRITE, _skill_level(ref_of(label))
    if kind == "run_workflow":
        # A workflow is a DAG of skills; its blast radius is at least a write
        # (it persists a run and its steps). The per-step levels are enforced
        # inside the run by the existing governance path.
        return EFFECT_WRITE, 2
    if kind == "sheet_page_read":
        # Activates a personal process and starts a run that reads pages on the
        # person's own browser and writes a COPY of their sheet (spec
        # cowork-sheet-row-enrich): a write at L2, like a workflow run — the page
        # reads themselves are gated per origin by the Q1 site grant (H9).
        return EFFECT_WRITE, 2
    # kb_answer / teach / brain only read.
    return EFFECT_READ, 0


def _tool_effect(tool_name: str) -> tuple[str, int]:
    from services.runtime.tools.registry import ToolRegistry

    descriptor = ToolRegistry.get_instance().lookup(tool_name)
    if descriptor is None:
        # Unknown capability ⇒ treat as the most dangerous thing it could be.
        return EFFECT_IRREVERSIBLE, 5
    level = _as_level(descriptor.delegation_level)
    risk = str(descriptor.risk_level or "").lower()
    if risk in _RISKY:
        return EFFECT_IRREVERSIBLE, max(level, HUMAN_APPROVAL_LEVEL)
    if risk == "low":
        return EFFECT_READ, level
    return EFFECT_WRITE, level


def _skill_level(type_id: str) -> int:
    from services.runtime.skill_types import get_delegation_level

    try:
        return int(get_delegation_level(type_id))
    except (KeyError, TypeError, ValueError):
        return HUMAN_APPROVAL_LEVEL  # unknown type ⇒ needs a human (fail-safe)


def _as_level(raw: Any) -> int:
    """``'L3'`` / ``3`` / ``'3'`` → ``3``; anything unreadable ⇒ needs a human."""
    text = str(raw or "").strip().upper().lstrip("L")
    try:
        return max(0, min(5, int(text)))
    except (TypeError, ValueError):
        return HUMAN_APPROVAL_LEVEL


def policy_gate(
    plan: JobPlan, *, allowed: Sequence[str] | Any,
    policy_decision: Mapping[str, Any] | None = None,
) -> GateDecision:
    """Decide ``deny`` / ``ask`` / ``allow`` for ``plan``.

    ``allowed`` is the S1 label set (anything that supports ``in``).
    ``policy_decision`` is an already-evaluated ``policy_dsl.PolicyDecision``
    serialised with ``to_dict()`` — passed in rather than evaluated here so the
    gate stays free of policy-store I/O and testable as a pure function. A
    MISSING policy decision is not treated as permission: layers 2–3 still run.
    """
    # Layer 1a — RBAC. A target the caller may not even see cannot be run, no
    # matter how confident the router was (red-when-removed test (d)).
    if plan.target not in allowed:
        return GateDecision(GATE_DENY, 1, "target_not_allowed")

    # Layer 1b — the policy DSL. `deny` is final; `requires_review` escalates.
    if policy_decision:
        effect = str(policy_decision.get("effect") or "").lower()
        if effect == "deny":
            return GateDecision(GATE_DENY, 1, "policy_deny")
        if policy_decision.get("requires_review"):
            return GateDecision(GATE_ASK, 1, "policy_requires_review")

    # Layer 2 — capability metadata.
    if plan.effects == EFFECT_IRREVERSIBLE:
        return GateDecision(GATE_ASK, 2, "irreversible_effect")
    if plan.delegation_level >= HUMAN_APPROVAL_LEVEL:
        return GateDecision(GATE_ASK, 2, "delegation_level")
    if plan.effects == EFFECT_WRITE:
        return GateDecision(GATE_ASK, 2, "write_effect")
    if plan.missing:
        # Nothing to authorise yet: the plan is incomplete, so the turn elicits.
        return GateDecision(GATE_ASK, 2, "missing_params")

    # Layer 3 — read-only, low delegation.
    return GateDecision(GATE_ALLOW, 3, "read_only")


__all__ = [
    "HUMAN_APPROVAL_LEVEL", "GateDecision", "effect_and_level", "policy_gate",
]
