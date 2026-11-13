"""Runtime workers used by Phase 3 guardrail workflows.

Worker taxonomy (spec persona-inherits-skill_type): the **skill_type** (the 13-type
registry in ``services/runtime/skill_types``) is the SOLE taxonomy. The legacy
``AgentKind`` enum (8 operational kinds) has been REMOVED — every worker declares an
``skill_type`` string; the coarse user-facing **family** (4 values) is DERIVED from the
skill_type via :func:`skill_type_to_family`.

* :class:`SkillFamily` — the 4 user-facing families surfaced in telemetry
  (``worker.family`` span attr) + stakeholder communication.
* :func:`skill_type_to_family` — skill_type (13) → family (4).
"""
from __future__ import annotations

from enum import Enum
from typing import Protocol, runtime_checkable


class SkillFamily(str, Enum):
    """User-facing worker families (4)."""

    HUMAN = "human"
    AI = "ai"
    SYSTEM = "system"
    GOVERNANCE = "governance"


# skill_type (skill_types registry, 13) → user-facing family. The ``worker.family``
# telemetry derives from the skill_type (the SoT). Keyed by skill_type string (type_id)
# so this module needs no import of skill_types (a leaf dep direction).
_SKILL_TYPE_TO_FAMILY: dict[str, SkillFamily] = {
    # AI / reasoning skill_types (LLM-backed).
    "narrative": SkillFamily.AI,
    "mapping": SkillFamily.AI,
    "evaluator": SkillFamily.AI,
    # deterministic processing / IO skill_types.
    "fetch": SkillFamily.SYSTEM,
    "transform": SkillFamily.SYSTEM,
    "reconcile": SkillFamily.SYSTEM,
    "detect": SkillFamily.SYSTEM,
    "report": SkillFamily.SYSTEM,
    "action": SkillFamily.SYSTEM,
    "notify": SkillFamily.SYSTEM,
    "form_upload": SkillFamily.SYSTEM,
    "sentinel": SkillFamily.SYSTEM,
    # governance gate.
    "approval": SkillFamily.GOVERNANCE,
}


def skill_type_to_family(skill_type: str | None) -> SkillFamily | None:
    """Derive the user-facing family from a worker-type skill_type, or None when the
    skill_type is empty/unknown (the infra coordinator workers carry ``""``)."""
    if not skill_type:
        return None
    return _SKILL_TYPE_TO_FAMILY.get(skill_type)


@runtime_checkable
class Worker(Protocol):
    """Minimal protocol every runtime worker should satisfy.

    Concrete workers declare their taxonomy via class-level ``skill_type`` so audit
    records and policy checks can route on it without importing the class.
    """

    skill_type: str


__all__ = [
    "Worker",
    "SkillFamily",
    "skill_type_to_family",
]
