"""Golden test — Usecase 1: Retail price intelligence (the reference team).

Runs the WHOLE 12-worker team end-to-end through the in-process Executor on the
slightly-dirty fixture feeds and asserts the FINAL report values are correct
(category aggregates, detected price anomalies, period comparison, scores). Fully
deterministic: NO LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

import pytest

from services.runtime.specs.validator import validate_skill_spec
from services.tests.fixtures.usecases._harness import assert_golden, build_team
from services.tests.fixtures.usecases.usecase1_price_intel import (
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


def test_team_uses_all_seven_operation_kinds() -> None:
    kinds = {op["kind"] for spec in SKILL_SPECS for op in spec["operations"]}
    assert {
        "fetch", "merge", "transform", "reconcile", "detect", "aggregate", "report",
    }.issubset(kinds), f"missing operation kinds: {kinds}"


def test_team_compiles_with_every_spec_bound() -> None:
    definition = build_team(
        GRAPH["nodes"], GRAPH["edges"], SKILL_SPECS,
        workflow_id="wf_usecase1", name="usecase1", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(SKILL_SPECS), (
        "a spec did not bind to its graph node (would silently no-op)"
    )


def test_usecase1_golden_runs_and_final_report_is_correct() -> None:
    """The headline assertion: the full team runs through the Executor and the
    final report values (aggregates, anomalies, period deltas, scores) are exact."""
    assert_golden(GOLDEN)
