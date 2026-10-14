"""Golden test — Usecase 5: Web-export competitor price watch (record→fetch→replay).

Runs the WHOLE 12-agent team end-to-end through the in-process Executor: the first
agent REPLAYS a recorded competitor-portal export (its real ``fetch`` op is fed a
deterministic fixture snapshot via the SAME ``config.fetch["fetch_data"]`` hook the
live trial runner uses — no live web, no headless browser), then the team parses,
cleans, dedupes, merges our catalog, derives margin + undercut flags, reconciles
vs the prior snapshot, detects undercuts, aggregates by category, scores, reports.
The golden asserts the FINAL report values are correct. Fully deterministic: NO
LLM, NO live web, NO user, NO Anthropic key.
"""

from __future__ import annotations

from services.runtime.specs.validator import validate_agent_spec
from services.tests.fixtures.usecases._harness import assert_golden, build_team
from services.tests.fixtures.usecases.usecase5_web_export import (
    AGENT_SPECS,
    GOLDEN,
    GRAPH,
)


def test_team_has_at_least_ten_agents() -> None:
    assert len(AGENT_SPECS) >= 10, f"team has {len(AGENT_SPECS)} agents, need >= 10"
    # Every agent has at least one operation (real work, not an empty node).
    for spec in AGENT_SPECS:
        assert spec["operations"], f"{spec['agent_id']} has no operations"


def test_every_agent_spec_is_valid() -> None:
    for spec in AGENT_SPECS:
        result = validate_agent_spec(spec)
        assert result.ok, (
            f"{spec['agent_id']} invalid: {[str(e) for e in result.errors]}"
        )


def test_team_uses_at_least_four_operation_kinds() -> None:
    kinds = {op["kind"] for spec in AGENT_SPECS for op in spec["operations"]}
    # The usecase exercises all 7 kinds; the floor is >= 4 distinct kinds including
    # the required TRANSFORM + MERGE/RECONCILE + DETECT/AGGREGATE + REPORT mix.
    required = {"fetch", "transform", "merge", "reconcile", "detect", "aggregate", "report"}
    assert required.issubset(kinds), f"missing operation kinds: {required - kinds}"


def test_fetch_export_replays_a_recording() -> None:
    """The headline record→fetch→replay step declares a real ``fetch`` op with
    ``source=recording`` (its bytes are supplied deterministically by a snapshot)."""
    fetch_export = next(s for s in AGENT_SPECS if s["agent_id"] == "fetch_export")
    fetch_ops = [op for op in fetch_export["operations"] if op["kind"] == "fetch"]
    assert fetch_ops, "fetch_export must declare a fetch op"
    assert fetch_ops[0]["params"]["source"] == "recording"
    assert fetch_ops[0]["params"]["recording_id"]


def test_team_compiles_with_every_spec_bound() -> None:
    definition = build_team(
        GRAPH["nodes"], GRAPH["edges"], AGENT_SPECS,
        workflow_id="wf_usecase5", name="usecase5", domain="finance",
    )
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == len(AGENT_SPECS), (
        "a spec did not bind to its graph node (would silently no-op)"
    )


def test_usecase5_golden_runs_and_final_report_is_correct() -> None:
    """The headline assertion: the full team runs through the Executor (replaying
    the recorded export) and the final report values (cleaned export, margins,
    undercuts, reconciled changes, category pressure scores) are exact."""
    assert_golden(GOLDEN)
