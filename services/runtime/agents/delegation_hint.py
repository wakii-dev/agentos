"""CASAN WS 1.5 — Delegation-level policy hint.

If an agent type's delegation_level >= L3, the engine emits a hint that
human approval is required before autonomous execution.
"""
from __future__ import annotations

from services.runtime.agent_types import DelegationLevel, get_delegation_level


def requires_human_approval(type_id: str) -> bool:
    """Return True if the agent type's delegation level requires human approval."""
    try:
        level = get_delegation_level(type_id)
    except KeyError:
        return True  # Unknown types default to requiring approval
    return level >= DelegationLevel.L3
