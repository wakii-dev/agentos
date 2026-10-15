"""Golden test — Usecase 2: Dataset quality audit (a 14-worker team).

Runs the WHOLE 14-worker team end-to-end through the in-process Executor on a
slightly-dirty inventory extract and asserts the FINAL audit values are correct:
detected nulls / duplicates / outliers, the cleaned data (derived col A+B, dropped
column D, filled blanks), the reconcile-vs-reference mismatches, the quality score,
the threshold gate, and the final report (column D dropped). Fully deterministic:
NO LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

from services.runtime.specs.validator import validate_skill_spec
from services.tests.fixtures.usecases._harness import assert_golden, build_team
from services.tests.fixtures.usecases.usecase2_quality_audit import (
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
    """The brief requires >= 4 distinct op kinds incl. TRANSFORM(drop/fill/derive)
    + MERGE/RECONCILE + DETECT/AGGREGATE + REPORT. Assert the full set is present."""
    kinds = {op["kind"] for spec in SKILL_SPECS for op in spec["operations"]}
    required = {"transform", "aggregate", "detect", "reconcile", "fetch", "report"}
    assert required.issubset(kinds), f"missing operation kinds: {required - kinds}"
    assert len(kinds) >= 4, f"need >= 4 distinct op kinds, got {sorted(kinds)}"

    # TRANSFORM must exercise drop_rows + fill + derive (the literal user example).
    transform_rule_types = {
        rule["type"]
        for spec in SKILL_SPECS
        for op in spec["operations"]
        if op["kind"] == "transform"
        for rule in op["params"].get("rules", [])
    }
    for needed in ("drop_rows", "fill", "derive", "dedupe", "keep_rows"):
        assert needed in transform_rule_types, f"missing transform rule {needed!r}"


def test_team_compiles_with_every_spec_bound() -> None:
    definition = build_team(
        GRAPH["nodes"], GRAPH["edges"], SKILL_SPECS,
        workflow_id="wf_usecase2", name="usecase2", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(SKILL_SPECS), (
        "a spec did not bind to its graph node (would silently no-op)"
    )


def test_usecase2_golden_runs_and_final_audit_is_correct() -> None:
    """The headline assertion: the full team runs through the Executor and the
    final audit values (defects, cleaned data, reconcile, score, report) are exact."""
    assert_golden(GOLDEN)
