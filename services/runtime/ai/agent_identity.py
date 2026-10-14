"""Canonical agent identity and executable/governance classification.

Proposal/graph IDs may be raw while validated specs use a slug.  Membership
checks must therefore compare canonical IDs, never raw strings.  Governance
nodes are topology-only and deliberately have no executable agent spec.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.ids import slug_agent_id

NON_OP_ARCHETYPES: frozenset[str] = frozenset(
    {"human", "approval", "notify", "orchestrate", "governance_gate"}
)


def canonical_agent_id(value: Any) -> str:
    raw = str(value or "").strip()
    return slug_agent_id(raw, "agent") if raw else ""


def is_non_op_archetype(value: Any) -> bool:
    return str(value or "").strip().lower() in NON_OP_ARCHETYPES


def is_non_op_node(node: dict[str, Any]) -> bool:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    return bool(data.get("needs_spec")) or is_non_op_archetype(
        node.get("type") or data.get("stepType")
    )


__all__ = [
    "NON_OP_ARCHETYPES", "canonical_agent_id", "is_non_op_archetype", "is_non_op_node",
]
