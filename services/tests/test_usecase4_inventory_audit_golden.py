"""Golden test — Usecase 4: Inventory / stock-movement audit.

Runs the WHOLE 14-worker team end-to-end through the in-process Executor on the
slightly-dirty warehouse scan feeds and asserts the FINAL audit values are correct
(per-SKU net movement, expected closing balance, negative-stock detection,
expected-vs-reported reconciliation + variance, severity scores, the report, and
the approval roll-up). Fully deterministic: NO LLM, NO live web, NO user, NO
Anthropic key.
"""

from __future__ import annotations

from services.runtime.specs.validator import validate_skill_spec
from services.tests.fixtures.usecases._harness import assert_golden, build_team
from services.tests.fixtures.usecases.usecase4_inventory_audit import (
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
    kinds = {op["kind"] for spec in SKILL_SPECS for op in spec["operations"]}
    # The brief requires >= 4 distinct op kinds incl. transform(drop/fill/derive)
    # + merge/reconcile + detect/aggregate + report. This team exercises all 7.
    assert {
        "transform", "merge", "reconcile", "detect", "aggregate", "report", "fetch",
    }.issubset(kinds), f"missing operation kinds: {kinds}"


def test_team_compiles_with_every_spec_bound() -> None:
    definition = build_team(
        GRAPH["nodes"], GRAPH["edges"], SKILL_SPECS,
        workflow_id="wf_usecase4", name="usecase4", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(SKILL_SPECS), (
        "a spec did not bind to its graph node (would silently no-op)"
    )


def test_usecase4_golden_runs_and_final_audit_is_correct() -> None:
    """The headline assertion: the full team runs through the Executor and the
    final audit values (net movement, closing balances, negative-stock findings,
    reconciliation variance, severity scores, approval roll-up) are exact."""
    assert_golden(GOLDEN)
