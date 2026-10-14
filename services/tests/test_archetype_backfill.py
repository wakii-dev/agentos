"""Archetype backfill on legacy bootstrap agents (spec persona-inherits-archetype T-3).

Every AgentSpec auto-derives an ``archetype`` from its capability prefix (precise) →
kind (coarse) so retroactive I-persona enforcement (T-4) accepts the legacy roster.
Infra/coordination agents (workflow runtime, enterprise orchestrator) get ``""`` and
are exempt. These tests pin the derivation + the per-agent outcome across all domains.
"""
from __future__ import annotations

import pytest

from services.runtime.agents.registry import (
    AgentRegistry,
    AgentSpec,
    Capability,
    archetype_for_agent,
)


def test_capability_prefix_wins_over_kind():
    # Capability PREFIX is the sole signal (AgentKind removed). The one-time-ambiguous
    # DATA_TRANSFORM agents disambiguate purely by their capability prefix.
    assert archetype_for_agent(["reconcile.bi_cqt"]) == "reconcile"
    assert archetype_for_agent(["detect.tax_anomalies"]) == "detect"
    assert archetype_for_agent(["report.tax_excel"]) == "report"
    assert archetype_for_agent(["transform.cqt"]) == "transform"
    assert archetype_for_agent(["map.columns"]) == "mapping"
    assert archetype_for_agent(["approve.tax_resubmit"]) == "approval"  # the human gate
    assert archetype_for_agent(["policy.evaluate"]) == "approval"


def test_unmapped_capability_returns_empty():
    # No kind fallback any more: an unmapped capability prefix → "" (exempt from I-persona).
    assert archetype_for_agent(["something.unknown"]) == ""
    assert archetype_for_agent(["weird.cap"]) == ""
    assert archetype_for_agent([]) == ""


def test_infra_agents_have_no_archetype():
    # The coordinator + enterprise orchestrator have no 1:1 archetype → "" (exempt).
    assert archetype_for_agent(["workflow.coordinate"]) == ""
    assert archetype_for_agent(["orchestrate.cross_domain"]) == ""


def test_agentspec_auto_derives_archetype():
    spec = AgentSpec(
        agent_id="x", capabilities=[Capability(name="reconcile.bi_cqt")], display_name="An Hoa")
    assert spec.archetype == "reconcile"
    # an explicit archetype is respected (not overwritten).
    spec2 = AgentSpec(
        agent_id="y", capabilities=[Capability(name="reconcile.bi_cqt")], archetype="transform")
    assert spec2.archetype == "transform"


def test_every_bootstrap_agent_has_sensible_archetype():
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    from services.runtime.agents.bootstrap_marketing import register_marketing_agents
    from services.runtime.agents.bootstrap_price_intel import register_price_intel_agents
    from services.runtime.agents.bootstrap_pure_llm import register_pure_llm_agents
    from services.runtime.agents.bootstrap_enterprise import register_enterprise_agents

    reg = AgentRegistry()
    for fn in (register_finance_agents, register_marketing_agents,
               register_price_intel_agents, register_pure_llm_agents,
               register_enterprise_agents):
        fn(reg)

    valid = {"fetch", "detect", "mapping", "narrative", "reconcile", "approval",
             "transform", "report", "action", "notify", "sentinel", "evaluator",
             "form_upload"}
    infra_caps = {"workflow.coordinate", "orchestrate.cross_domain"}
    for spec in reg.list_all():
        cap_names = {c.name for c in spec.capabilities}
        if cap_names & infra_caps:
            assert spec.archetype == "", spec.agent_id
        else:
            assert spec.archetype in valid, f"{spec.agent_id} → {spec.archetype!r}"

    # spot-check specific known agents resolve to the right archetype.
    by_id = {s.agent_id: s for s in reg.list_all()}
    assert by_id["reconcile_bi_cqt_v1"].archetype == "reconcile"
    assert by_id["automation_cqt_browser"].archetype == "fetch"
    assert by_id["report_writer_v1"].archetype == "report"
