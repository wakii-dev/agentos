"""Op-family forward table (spec persona-inherits-skill_type R-6 / T-2).

``SKILL_TYPE_OP_FAMILY`` is the authoritative ``skill_type → {op_kinds}`` view that
I-op (T-5) enforces. The cardinal test pins it to the INVERSE of the canonical
``intake_mapper._OP_KIND_TO_SKILL_TYPE`` map, so the forward and inverse views can
NEVER drift — that drift (``_intake_build_transforms`` had ``fetch→{agentic_enrich}``)
is exactly the bug class that birthed the agentic_enrich debt (task #19).
"""
from __future__ import annotations

import services.runtime.skill_types as at
from services.runtime.ai.intake_mapper import _OP_KIND_TO_SKILL_TYPE


def _inverse(op_to_arch: dict[str, str]) -> dict[str, frozenset[str]]:
    out: dict[str, set] = {}
    for op_kind, skill_type in op_to_arch.items():
        out.setdefault(skill_type, set()).add(op_kind)
    return {a: frozenset(ops) for a, ops in out.items()}


def test_op_family_matches_inverse_of_canonical_map():
    """The forward op-family table == inverse of intake_mapper's canonical op→skill_type."""
    expected = _inverse(_OP_KIND_TO_SKILL_TYPE)
    assert at.SKILL_TYPE_OP_FAMILY == expected, (
        f"op-family drift!\n forward: {at.SKILL_TYPE_OP_FAMILY}\n inverse: {expected}")


def test_op_family_lookup():
    assert at.op_family("transform") == frozenset(
        {"merge", "aggregate", "transform", "derive_column", "pivot", "unpivot",
         "interval_continuity", "comment_staleness", "requester_version", "actor_readiness", "path_template_lookup",
         "plan_time_slices", "target_readiness", "file_protection", "clock_now"})  # S2b date-interval + WF-W1-03 stale-comment + actor PAT readiness
    # + T-2b path template + ams-log-trace-multi-chain T-9 time slices + #2763 file password check
    # + #3343 clock_now (system time when the step runs)
    assert at.skill_type_for_op("clock_now") == "transform"
    assert at.op_family("reconcile") == frozenset({"reconcile"})
    # a non-op skill_type (human gate) has an EMPTY family.
    assert at.op_family("approval") == frozenset()
    assert at.op_family("form_upload") == frozenset()


def test_action_owns_exactly_the_mcp_write_op():
    """DELIBERATE invariant change (spec mcp-enablement R-1 / OQ-5, ADR-0073): ``action``
    was op-less; it now owns ONE op kind, ``tool_call`` (the MCP write side), and the
    mapping stays 1:1 — the read side is NOT a second op kind but ``fetch`` with
    ``params.source="mcp"``. RED if ``tool_call`` is dropped from either view, moved to
    another skill_type, or if a second MCP op kind is invented."""
    assert at.op_family("action") == frozenset({"tool_call", "workflow_call"})  # ADR-0093
    assert at.skill_type_for_op("tool_call") == "action"
    assert _OP_KIND_TO_SKILL_TYPE["tool_call"] == "action"
    # the MCP read side stays fetch; ``read_ref`` (factory S2b) reads only the PLATFORM's
    # own object store (a ref a tool returned) — not an MCP op, never a second MCP kind.
    assert at.op_family("fetch") == frozenset({"fetch", "read_ref", "write_ref"})  # + #2830
    owners = [st for st, fam in at.SKILL_TYPE_OP_FAMILY.items() if "tool_call" in fam]
    assert owners == ["action"]


def test_skill_type_for_op_inverse():
    assert at.skill_type_for_op("merge") == "transform"
    assert at.skill_type_for_op("derive_column") == "transform"
    assert at.skill_type_for_op("reconcile") == "reconcile"
    assert at.skill_type_for_op("llm_generate") == "narrative"


def test_agentic_enrich_has_no_faithful_skill_type():
    """The structural statement of task #19: agentic_enrich belongs to NO op-family.

    It claims skill_type 'fetch' (in _intake_build_transforms) but is not in fetch's
    family {fetch}, nor any other — so I-op rejects it. This is the I-op acceptance
    test for closing the debt (T-7).
    """
    assert at.skill_type_for_op("agentic_enrich") is None
    assert "agentic_enrich" not in at.op_family("fetch")
