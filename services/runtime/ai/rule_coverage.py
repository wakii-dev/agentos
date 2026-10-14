"""Deterministic business-intent coverage over executable operations."""
from __future__ import annotations

from typing import Any


def _attributed_rule_ids(analysis: dict[str, Any]) -> set[str]:
    """The business-rule ids the ANALYZER itself assigned to executable operations
    (``detailed_operations[].source_br``).

    This — NOT the full ``business_rules`` set — is the authoritative statement of
    which rules are *op-work*. Governance / decision / scheduling rules (e.g. "escalate
    to CFO", "if Monday fetch D-3..D-1") are implemented by ``human_gates`` /
    ``decision_points``, never by a data op; requiring an op to "cover" them would
    false-block every team. rules.md §0: engineer a deterministic DRIFT check over
    what the analyzer said ops implement — do NOT chase LLM completeness over all rules.
    """
    attributed: set[str] = set()
    for dop in analysis.get("detailed_operations") or []:
        if isinstance(dop, dict):
            attributed.update(str(b) for b in (dop.get("source_br") or []) if b)
    return attributed


def _covered_rule_ids(agent_specs: list[dict[str, Any]]) -> set[str]:
    """Rules the BUILT team actually traces — the union of every authoritative
    provenance carrier (spec-level ``provenance.source_br``, op-level ``source_br``,
    and ``acceptance_criteria[].source_br``). Different composer lanes populate
    different carriers, so reading only one would falsely mark a rule uncovered."""
    covered: set[str] = set()
    for spec in agent_specs:
        if not isinstance(spec, dict):
            continue
        covered.update(str(v) for v in (spec.get("provenance") or {}).get("source_br", []) if v)
        for op in spec.get("operations") or []:
            if isinstance(op, dict):
                covered.update(str(v) for v in op.get("source_br", []) if v)
        for ac in spec.get("acceptance_criteria") or []:
            if isinstance(ac, dict):
                covered.update(str(v) for v in ac.get("source_br", []) if v)
    return covered


def _definition_rule_ids(definition: dict[str, Any] | None) -> set[str]:
    """Rules traced by non-agent executable steps in the built workflow."""
    covered: set[str] = set()
    if not isinstance(definition, dict):
        return covered
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        provenance = step.get("provenance") or {}
        if isinstance(provenance, dict):
            covered.update(str(value) for value in provenance.get("source_br", []) if value)
    return covered


def evaluate_rule_coverage(
    analysis: dict[str, Any] | None, agent_specs: list[dict[str, Any]] | None,
    definition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic DRIFT gate: does the built team still implement every business
    rule the analyzer attributed to an executable operation?

    ``required`` = analyzer op-attribution ∩ well-formed rule ids. A rule the analyzer
    never tied to an op is out of scope here (it is governance/decision work). When
    there is no team yet (no ``agent_specs``) the check is N/A — activate's own
    NO_GRAPH / NEEDS_SPEC gates own that state — so it stays green.

    ``ambiguous`` flags a malformed rule (no stable id) ONLY when the analyzer tried to
    attribute it (an untraceable op-rule breaks the drift check); a malformed rule that
    is not op-attributed is governance noise and does not block.
    """
    analysis = analysis or {}
    specs = agent_specs or []

    attributed = _attributed_rule_ids(analysis)
    rule_ids: set[str] = set()
    ambiguous: list[str] = []
    for index, rule in enumerate(analysis.get("business_rules") or []):
        rid = str(rule.get("id") or rule.get("rule_id") or "").strip() if isinstance(rule, dict) else ""
        if rid:
            rule_ids.add(rid)
        else:
            ambiguous.append(f"business_rules[{index}]")

    # No executable team yet → nothing to drift-check. Activity-only workflows may
    # legitimately have no agent specs, so the built definition also establishes that
    # there is a team whose provenance must be checked.
    has_executable_team = bool(specs) or bool(
        isinstance(definition, dict) and (definition.get("steps") or [])
    )
    required = (attributed & rule_ids) if has_executable_team else set()
    covered = (_covered_rule_ids(specs) | _definition_rule_ids(definition)) if required else set()
    # Use the same compatibility attribution as the builder. This keeps persisted teams
    # authored by the pre-extract analyzer vocabulary evaluable without mutating them.
    if required:
        from .work_chain import source_br_for_op

        for spec in specs:
            if not isinstance(spec, dict):
                continue
            for op in spec.get("operations") or []:
                if isinstance(op, dict):
                    covered.update(source_br_for_op(op, analysis))
    uncovered = required - covered

    status = "ambiguous" if (ambiguous and required) else ("uncovered" if uncovered else "covered")
    return {
        "status": status,
        "covered": sorted(required & covered),
        "uncovered": sorted(uncovered),
        "ambiguous": ambiguous if (ambiguous and required) else [],
    }


__all__ = ["evaluate_rule_coverage"]
