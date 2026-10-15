"""Unit tests for the R-9/R-10 skill_type facets (spec persona-inherits-skill_type).

``execution_mode`` (deterministic/llm/conditional) + ``category`` (functional stage)
are declared ON every skill_type and drive cost rollup, the flow trust badge, and the
I-trust HITL invariant. These tests pin: every skill_type carries both facets (fail-closed),
the conditional resolver matches config, and the flow-level rollup computes determinism.
"""
from __future__ import annotations

import pytest

import services.runtime.skill_types as at


def test_every_skill_type_carries_both_facets():
    """Fail-closed completeness: no skill_type may drift in without facets."""
    for t in at.list_skill_types():
        assert t["execution_mode"] in at.EXECUTION_MODES, t["type_id"]
        assert t["category"] in at.CATEGORIES, t["type_id"]


def test_execution_mode_classification():
    # narrative is the always-LLM skill_type; evaluator/mapping are conditional.
    assert at.get_execution_mode("narrative") == "llm"
    assert at.get_execution_mode("evaluator") == "conditional"
    assert at.get_execution_mode("mapping") == "conditional"
    # the table/IO skill_types are deterministic (byte-reproducible).
    for det in ("transform", "reconcile", "fetch", "report", "detect", "form_upload"):
        assert at.get_execution_mode(det) == "deterministic", det


def test_conditional_resolves_from_config():
    # evaluator: only llm_judge calls an LLM.
    assert at.resolve_execution_mode("evaluator", {"eval_method": "rule_based"}) == "deterministic"
    assert at.resolve_execution_mode("evaluator", {"eval_method": "golden_dataset"}) == "deterministic"
    assert at.resolve_execution_mode("evaluator", {"eval_method": "llm_judge"}) == "llm"
    # mapping: heuristic is deterministic, AI (default) is llm.
    assert at.resolve_execution_mode("mapping", {"method": "heuristic"}) == "deterministic"
    assert at.resolve_execution_mode("mapping", {}) == "llm"
    # a non-conditional skill_type ignores config.
    assert at.resolve_execution_mode("transform", {"eval_method": "llm_judge"}) == "deterministic"


def test_category_stages():
    assert at.get_category("fetch") == "ingest"
    assert at.get_category("transform") == "transform"
    assert at.get_category("reconcile") == "assess"
    assert at.get_category("report") == "output"
    assert at.get_category("approval") == "govern"
    assert at.get_category("sentinel") == "monitor"


def test_flow_determinism_all_deterministic():
    # The đối-soát recon flow: fetch → transform → reconcile → report = 100% deterministic.
    flow = [("fetch", {}), ("transform", {}), ("reconcile", {}), ("report", {})]
    summary = at.flow_execution_summary(flow)
    assert summary["determinism"] == "deterministic"
    assert summary["llm_skills"] == 0
    assert summary["needs_llm_hitl"] is False


def test_flow_determinism_with_llm_step():
    # Add a narrative (always-LLM) step → the whole flow is non-deterministic → needs HITL.
    flow = [("fetch", {}), ("transform", {}), ("narrative", {})]
    summary = at.flow_execution_summary(flow)
    assert summary["determinism"] == "llm"
    assert summary["llm_skills"] == 1
    assert summary["needs_llm_hitl"] is True


def test_flow_determinism_conditional_evaluator():
    # A rule_based evaluator keeps the flow deterministic; an llm_judge flips it.
    det = at.flow_execution_summary([("transform", {}), ("evaluator", {"eval_method": "rule_based"})])
    assert det["determinism"] == "deterministic"
    llm = at.flow_execution_summary([("transform", {}), ("evaluator", {"eval_method": "llm_judge"})])
    assert llm["determinism"] == "llm" and llm["llm_skills"] == 1


def test_register_type_rejects_bad_facets():
    # Invalid execution_mode value → ValueError.
    with pytest.raises(ValueError):
        at.register_skill_type("_bad_mode", display_name="x", description="x",
                         config_schema={}, execution_mode="sometimes", category="ingest")
    # Invalid category value → ValueError.
    with pytest.raises(ValueError):
        at.register_skill_type("_bad_cat", display_name="x", description="x",
                         config_schema={}, execution_mode="deterministic", category="nonsense")


def test_register_type_requires_both_facets():
    # The R-9/R-10 facets are now REQUIRED kwargs — a missing facet is a ValueError
    # (fail-closed single source), NOT a silent default that could drift in unlabelled.
    with pytest.raises(ValueError):
        at.register_skill_type("_no_mode", display_name="x", description="x",
                         config_schema={}, category="ingest")
    with pytest.raises(ValueError):
        at.register_skill_type("_no_cat", display_name="x", description="x",
                         config_schema={}, execution_mode="deterministic")
