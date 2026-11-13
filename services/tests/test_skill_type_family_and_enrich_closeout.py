"""T-6 (skill_type→family derivation) + T-7 (close #19 — enrich removed) closeout.

T-6: ``skill.family`` telemetry now derives from the skill_type (the SoT), AgentKind
kept as a back-compat field. T-7: the ``enrich`` verb / ``agentic_enrich`` skill_type
mapping is removed — the op no longer claims a false skill_type, and I-op rejects any
stray instance (spec persona-inherits-skill_type).
"""
from __future__ import annotations

from services.runtime.workers import SkillFamily, skill_type_to_family


# ── T-6: skill_type → family derivation ──────────────────────────────────────

def test_skill_type_to_family_derivation():
    assert skill_type_to_family("narrative") == SkillFamily.AI
    assert skill_type_to_family("mapping") == SkillFamily.AI
    assert skill_type_to_family("evaluator") == SkillFamily.AI
    assert skill_type_to_family("fetch") == SkillFamily.SYSTEM
    assert skill_type_to_family("transform") == SkillFamily.SYSTEM
    assert skill_type_to_family("reconcile") == SkillFamily.SYSTEM
    assert skill_type_to_family("approval") == SkillFamily.GOVERNANCE


def test_skill_type_to_family_unknown_falls_back_to_none():
    # "" / unknown → None (the infra coordinator skills carry "").
    assert skill_type_to_family("") is None
    assert skill_type_to_family(None) is None
    assert skill_type_to_family("not_an_skill_type") is None


def test_agentfamily_is_the_only_family_vocab():
    # AgentKind is fully REMOVED; SkillFamily (4) is the sole family taxonomy, derived
    # from the skill_type.
    assert {f.value for f in SkillFamily} == {"human", "ai", "system", "governance"}


# ── T-7: enrich / agentic_enrich removed from the honest mappings ───────────

def test_enrich_verb_removed_from_intake_vocabulary():
    from services.runtime.ai.intake_schema import TRANSFORM_OPS, TRANSFORM_OP_TO_PRIMITIVE
    assert "enrich" not in TRANSFORM_OPS
    assert "enrich" not in TRANSFORM_OP_TO_PRIMITIVE


def test_agentic_enrich_not_a_build_skill_type():
    import services.runtime.ai.intake_builder  # noqa: F401 - proper init order (avoids circular import)
    from services.runtime.ai._intake_build_transforms import _OP_KIND_TO_SKILL_TYPE
    assert "agentic_enrich" not in _OP_KIND_TO_SKILL_TYPE


def test_build_map_now_consistent_with_canonical():
    # The build map is now a clean SUBSET of the canonical intake_mapper map (no more
    # agentic_enrich→fetch divergence — the ":27 mirrors" comment is finally true).
    import services.runtime.ai.intake_builder  # noqa: F401 - proper init order
    from services.runtime.ai._intake_build_transforms import _OP_KIND_TO_SKILL_TYPE as build_map
    from services.runtime.ai.intake_mapper import _OP_KIND_TO_SKILL_TYPE as canonical
    for op_kind, skill_type in build_map.items():
        assert canonical.get(op_kind) == skill_type, op_kind


def test_iop_still_rejects_agentic_enrich_orphan():
    # The op is quarantined (registered + tested) but unreachable + I-op rejects it.
    from services.runtime.specs.validator import _op_family_errors
    errs = _op_family_errors({"skill_type": "fetch", "operations": [{"kind": "agentic_enrich"}]})
    assert len(errs) == 1 and errs[0].code == "op_family"
