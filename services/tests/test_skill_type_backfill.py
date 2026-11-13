"""SkillType backfill on legacy bootstrap workers (spec persona-inherits-skill_type T-3).

Every Worker auto-derives an ``skill_type`` from its capability prefix (precise) →
kind (coarse) so retroactive I-persona enforcement (T-4) accepts the legacy roster.
Infra/coordination workers (workflow runtime, enterprise orchestrator) get ``""`` and
are exempt. These tests pin the derivation + the per-worker outcome across all domains.
"""
from __future__ import annotations

import pytest

from services.runtime.workers.registry import (
    WorkerRegistry,
    Worker,
    Capability,
    skill_type_for_worker,
)


def test_capability_prefix_wins_over_kind():
    # Capability PREFIX is the sole signal (AgentKind removed). The one-time-ambiguous
    # DATA_TRANSFORM workers disambiguate purely by their capability prefix.
    assert skill_type_for_worker(["reconcile.bi_cqt"]) == "reconcile"
    assert skill_type_for_worker(["detect.tax_anomalies"]) == "detect"
    assert skill_type_for_worker(["report.tax_excel"]) == "report"
    assert skill_type_for_worker(["transform.cqt"]) == "transform"
    assert skill_type_for_worker(["map.columns"]) == "mapping"
    assert skill_type_for_worker(["approve.tax_resubmit"]) == "approval"  # the human gate
    assert skill_type_for_worker(["policy.evaluate"]) == "approval"


def test_unmapped_capability_returns_empty():
    # No kind fallback any more: an unmapped capability prefix → "" (exempt from I-persona).
    assert skill_type_for_worker(["something.unknown"]) == ""
    assert skill_type_for_worker(["weird.cap"]) == ""
    assert skill_type_for_worker([]) == ""


def test_infra_workers_have_no_skill_type():
    # The coordinator + enterprise orchestrator have no 1:1 skill_type → "" (exempt).
    assert skill_type_for_worker(["workflow.coordinate"]) == ""
    assert skill_type_for_worker(["orchestrate.cross_domain"]) == ""


def test_agentspec_auto_derives_skill_type():
    spec = Worker(
        worker_id="x", capabilities=[Capability(name="reconcile.bi_cqt")], display_name="An Hoa")
    assert spec.skill_type == "reconcile"
    # an explicit skill_type is respected (not overwritten).
    spec2 = Worker(
        worker_id="y", capabilities=[Capability(name="reconcile.bi_cqt")], skill_type="transform")
    assert spec2.skill_type == "transform"


def test_every_bootstrap_worker_has_sensible_skill_type():
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.bootstrap_marketing import register_marketing_workers
    from services.runtime.workers.bootstrap_price_intel import register_price_intel_workers
    from services.runtime.workers.bootstrap_pure_llm import register_pure_llm_workers
    from services.runtime.workers.bootstrap_enterprise import register_enterprise_workers

    reg = WorkerRegistry()
    for fn in (register_finance_workers, register_marketing_workers,
               register_price_intel_workers, register_pure_llm_workers,
               register_enterprise_workers):
        fn(reg)

    valid = {"fetch", "detect", "mapping", "narrative", "reconcile", "approval",
             "transform", "report", "action", "notify", "sentinel", "evaluator",
             "form_upload"}
    infra_caps = {"workflow.coordinate", "orchestrate.cross_domain"}
    for spec in reg.list_all():
        cap_names = {c.name for c in spec.capabilities}
        if cap_names & infra_caps:
            assert spec.skill_type == "", spec.worker_id
        else:
            assert spec.skill_type in valid, f"{spec.worker_id} → {spec.skill_type!r}"

    # spot-check specific known workers resolve to the right skill_type.
    by_id = {s.worker_id: s for s in reg.list_all()}
    assert by_id["reconcile_bi_cqt_v1"].skill_type == "reconcile"
    assert by_id["automation_cqt_browser"].skill_type == "fetch"
    assert by_id["report_writer_v1"].skill_type == "report"
