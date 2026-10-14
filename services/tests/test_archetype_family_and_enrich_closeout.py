"""T-6 (archetype→family derivation) + T-7 (close #19 — enrich removed) closeout.

T-6: ``agent.family`` telemetry now derives from the archetype (the SoT), AgentKind
kept as a back-compat field. T-7: the ``enrich`` verb / ``agentic_enrich`` archetype
mapping is removed — the op no longer claims a false archetype, and I-op rejects any
stray instance (spec persona-inherits-archetype).
"""
from __future__ import annotations

from services.runtime.agents import AgentFamily, archetype_to_family


# ── T-6: archetype → family derivation ──────────────────────────────────────

def test_archetype_to_family_derivation():
    assert archetype_to_family("narrative") == AgentFamily.AI
    assert archetype_to_family("mapping") == AgentFamily.AI
    assert archetype_to_family("evaluator") == AgentFamily.AI
    assert archetype_to_family("fetch") == AgentFamily.SYSTEM
    assert archetype_to_family("transform") == AgentFamily.SYSTEM
    assert archetype_to_family("reconcile") == AgentFamily.SYSTEM
    assert archetype_to_family("approval") == AgentFamily.GOVERNANCE


def test_archetype_to_family_unknown_falls_back_to_none():
    # "" / unknown → None (the infra coordinator agents carry "").
    assert archetype_to_family("") is None
    assert archetype_to_family(None) is None
    assert archetype_to_family("not_an_archetype") is None


def test_agentfamily_is_the_only_family_vocab():
    # AgentKind is fully REMOVED; AgentFamily (4) is the sole family taxonomy, derived
    # from the archetype.
    assert {f.value for f in AgentFamily} == {"human", "ai", "system", "governance"}


# ── T-7: enrich / agentic_enrich removed from the honest mappings ───────────

def test_enrich_verb_removed_from_intake_vocabulary():
    from services.runtime.ai.intake_schema import TRANSFORM_OPS, TRANSFORM_OP_TO_PRIMITIVE
    assert "enrich" not in TRANSFORM_OPS
    assert "enrich" not in TRANSFORM_OP_TO_PRIMITIVE


def test_agentic_enrich_not_a_build_archetype():
    import services.runtime.ai.intake_builder  # noqa: F401 - proper init order (avoids circular import)
    from services.runtime.ai._intake_build_transforms import _OP_KIND_TO_AGENT_TYPE
    assert "agentic_enrich" not in _OP_KIND_TO_AGENT_TYPE


def test_build_map_now_consistent_with_canonical():
    # The build map is now a clean SUBSET of the canonical intake_mapper map (no more
    # agentic_enrich→fetch divergence — the ":27 mirrors" comment is finally true).
    import services.runtime.ai.intake_builder  # noqa: F401 - proper init order
    from services.runtime.ai._intake_build_transforms import _OP_KIND_TO_AGENT_TYPE as build_map
    from services.runtime.ai.intake_mapper import _OP_KIND_TO_AGENT_TYPE as canonical
    for op_kind, archetype in build_map.items():
        assert canonical.get(op_kind) == archetype, op_kind


def test_iop_still_rejects_agentic_enrich_orphan():
    # The op is quarantined (registered + tested) but unreachable + I-op rejects it.
    from services.runtime.specs.validator import _op_family_errors
    errs = _op_family_errors({"archetype": "fetch", "operations": [{"kind": "agentic_enrich"}]})
    assert len(errs) == 1 and errs[0].code == "op_family"
