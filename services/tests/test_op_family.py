"""Op-family forward table (spec persona-inherits-archetype R-6 / T-2).

``ARCHETYPE_OP_FAMILY`` is the authoritative ``archetype → {op_kinds}`` view that
I-op (T-5) enforces. The cardinal test pins it to the INVERSE of the canonical
``intake_mapper._OP_KIND_TO_AGENT_TYPE`` map, so the forward and inverse views can
NEVER drift — that drift (``_intake_build_transforms`` had ``fetch→{agentic_enrich}``)
is exactly the bug class that birthed the agentic_enrich debt (task #19).
"""
from __future__ import annotations

import services.runtime.agent_types as at
from services.runtime.ai.intake_mapper import _OP_KIND_TO_AGENT_TYPE


def _inverse(op_to_arch: dict[str, str]) -> dict[str, frozenset[str]]:
    out: dict[str, set] = {}
    for op_kind, archetype in op_to_arch.items():
        out.setdefault(archetype, set()).add(op_kind)
    return {a: frozenset(ops) for a, ops in out.items()}


def test_op_family_matches_inverse_of_canonical_map():
    """The forward op-family table == inverse of intake_mapper's canonical op→archetype."""
    expected = _inverse(_OP_KIND_TO_AGENT_TYPE)
    assert at.ARCHETYPE_OP_FAMILY == expected, (
        f"op-family drift!\n forward: {at.ARCHETYPE_OP_FAMILY}\n inverse: {expected}")


def test_op_family_lookup():
    assert at.op_family("transform") == frozenset(
        {"merge", "aggregate", "transform", "derive_column", "pivot", "unpivot"})
    assert at.op_family("reconcile") == frozenset({"reconcile"})
    # a non-op archetype (human gate) has an EMPTY family.
    assert at.op_family("approval") == frozenset()
    assert at.op_family("form_upload") == frozenset()


def test_archetype_for_op_inverse():
    assert at.archetype_for_op("merge") == "transform"
    assert at.archetype_for_op("derive_column") == "transform"
    assert at.archetype_for_op("reconcile") == "reconcile"
    assert at.archetype_for_op("llm_generate") == "narrative"


def test_agentic_enrich_has_no_faithful_archetype():
    """The structural statement of task #19: agentic_enrich belongs to NO op-family.

    It claims archetype 'fetch' (in _intake_build_transforms) but is not in fetch's
    family {fetch}, nor any other — so I-op rejects it. This is the I-op acceptance
    test for closing the debt (T-7).
    """
    assert at.archetype_for_op("agentic_enrich") is None
    assert "agentic_enrich" not in at.op_family("fetch")
