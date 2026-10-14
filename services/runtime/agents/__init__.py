"""Runtime agents used by Phase 3 guardrail workflows.

Agent taxonomy (spec persona-inherits-archetype): the **archetype** (the 13-type
registry in ``services/runtime/agent_types``) is the SOLE taxonomy. The legacy
``AgentKind`` enum (8 operational kinds) has been REMOVED — every agent declares an
``archetype`` string; the coarse user-facing **family** (4 values) is DERIVED from the
archetype via :func:`archetype_to_family`.

* :class:`AgentFamily` — the 4 user-facing families surfaced in telemetry
  (``agent.family`` span attr) + stakeholder communication.
* :func:`archetype_to_family` — archetype (13) → family (4).
"""
from __future__ import annotations

from enum import Enum
from typing import Protocol, runtime_checkable


class AgentFamily(str, Enum):
    """User-facing agent families (4)."""

    HUMAN = "human"
    AI = "ai"
    SYSTEM = "system"
    GOVERNANCE = "governance"


# archetype (agent_types registry, 13) → user-facing family. The ``agent.family``
# telemetry derives from the archetype (the SoT). Keyed by archetype string (type_id)
# so this module needs no import of agent_types (a leaf dep direction).
_ARCHETYPE_TO_FAMILY: dict[str, AgentFamily] = {
    # AI / reasoning archetypes (LLM-backed).
    "narrative": AgentFamily.AI,
    "mapping": AgentFamily.AI,
    "evaluator": AgentFamily.AI,
    # deterministic processing / IO archetypes.
    "fetch": AgentFamily.SYSTEM,
    "transform": AgentFamily.SYSTEM,
    "reconcile": AgentFamily.SYSTEM,
    "detect": AgentFamily.SYSTEM,
    "report": AgentFamily.SYSTEM,
    "action": AgentFamily.SYSTEM,
    "notify": AgentFamily.SYSTEM,
    "form_upload": AgentFamily.SYSTEM,
    "sentinel": AgentFamily.SYSTEM,
    # governance gate.
    "approval": AgentFamily.GOVERNANCE,
}


def archetype_to_family(archetype: str | None) -> AgentFamily | None:
    """Derive the user-facing family from an agent-type archetype, or None when the
    archetype is empty/unknown (the infra coordinator agents carry ``""``)."""
    if not archetype:
        return None
    return _ARCHETYPE_TO_FAMILY.get(archetype)


@runtime_checkable
class Agent(Protocol):
    """Minimal protocol every runtime agent should satisfy.

    Concrete agents declare their taxonomy via class-level ``archetype`` so audit
    records and policy checks can route on it without importing the class.
    """

    archetype: str


__all__ = [
    "Agent",
    "AgentFamily",
    "archetype_to_family",
]
