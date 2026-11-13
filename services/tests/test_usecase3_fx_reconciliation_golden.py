"""Golden test — Usecase 3: FX rate reconciliation (a >=10-worker team).

Runs the WHOLE 13-worker team end-to-end through the in-process Executor on the
two slightly-dirty FX-rate sources (treasury sheet + market feed) and asserts the
FINAL reconciliation report values are correct (per-pair basis-point deltas,
reconcile match status, per-base aggregate, tolerance breaches, exposure-weighted
impact, narration). Fully deterministic: NO LLM, NO live web, NO user, NO
Anthropic key.
"""

from __future__ import annotations

from services.runtime.specs.validator import validate_skill_spec
from services.tests.fixtures.usecases._harness import assert_golden, build_team
from services.tests.fixtures.usecases.usecase3_fx_reconciliation import (
    SKILL_SPECS,
    GOLDEN,
    GRAPH,
)


def test_team_has_at_least_ten_workers() -> None:
    assert len(SKILL_SPECS) >= 10, f"team has {len(SKILL_SPECS)} workers, need >= 10"
    # Every worker has at least one operation (real work, not an empty node).
    for spec in SKILL_SPECS:
        assert spec["operations"], f"{spec['skill_id']} has no operations"


def test_every_skill_spec_is_valid() -> None:
    for spec in SKILL_SPECS:
        result = validate_skill_spec(spec)
        assert result.ok, (
            f"{spec['skill_id']} invalid: {[str(e) for e in result.errors]}"
        )


def test_team_uses_at_least_four_distinct_op_kinds() -> None:
    """The team must exercise >= 4 distinct deterministic op kinds, including the
    required transform + merge/reconcile + detect/aggregate + report families."""
    kinds = {op["kind"] for spec in SKILL_SPECS for op in spec["operations"]}
    assert len(kinds) >= 4, f"team uses only {len(kinds)} op kinds: {kinds}"
    # The required families are all present.
    assert "transform" in kinds, kinds
    assert "reconcile" in kinds or "merge" in kinds, kinds
    assert "detect" in kinds or "aggregate" in kinds, kinds
    assert "report" in kinds, kinds
    # In fact this team exercises all of transform/reconcile/merge/aggregate/
    # detect/report (+ a fetch snapshot) — assert the full set as a guard.
    assert {
        "transform", "reconcile", "merge", "aggregate", "detect", "report", "fetch",
    }.issubset(kinds), f"missing operation kinds: {kinds}"


def test_team_compiles_with_every_spec_bound() -> None:
    definition = build_team(
        GRAPH["nodes"], GRAPH["edges"], SKILL_SPECS,
        workflow_id="wf_usecase3", name="usecase3", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(SKILL_SPECS), (
        "a spec did not bind to its graph node (would silently no-op)"
    )


def test_usecase3_golden_runs_and_final_report_is_correct() -> None:
    """The headline assertion: the full team runs through the Executor and the
    final reconciliation report values (deltas, breaches, aggregates, exposure
    weighting, narration) are exact."""
    assert_golden(GOLDEN)
