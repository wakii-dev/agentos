"""Canonical skill identity and executable/governance classification.

Proposal/graph IDs may be raw while validated specs use a slug.  Membership
checks must therefore compare canonical IDs, never raw strings.  Governance
nodes are topology-only and deliberately have no executable skill spec.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.ids import slug_skill_id

NON_OP_SKILL_TYPES: frozenset[str] = frozenset(
    # ``map`` (spec teach-recorded-workflow-e2e R-7, ADR map-step-fan-out) is DSL structure:
    # it wraps its body skill (which keeps its own spec) and never carries a spec itself.
    {"human", "approval", "notify", "orchestrate", "governance_gate", "map"}
)


def canonical_skill_id(value: Any) -> str:
    raw = str(value or "").strip()
    return slug_skill_id(raw, "skill") if raw else ""


def is_non_op_skill_type(value: Any) -> bool:
    return str(value or "").strip().lower() in NON_OP_SKILL_TYPES


def is_non_op_node(node: dict[str, Any]) -> bool:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return bool(data.get("needs_spec")) or is_non_op_skill_type(
        node.get("type") or data.get("stepType")
    )


__all__ = [
    "NON_OP_SKILL_TYPES", "canonical_skill_id", "is_non_op_skill_type", "is_non_op_node",
]
