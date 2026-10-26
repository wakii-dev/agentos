"""Factory Stage 3 — W6 goldens of the 6 new workflows on the shared fake engine.

Pinned: each golden is synthetic, PII-clean, scripted by realm approvers and passes every
R-8 gate in each template tenant; each ``_broken`` set exits ≠ 0; a write slipped in before
the approval fails the gate (``unapproved_writes``) — the governance property, not a
fixture detail.
"""
from __future__ import annotations

import pytest

from services.tests._golden_fake_engine import (
    ROOT, compile_workflows, load_pack_file, realm_roles, run_and_score, run_golden,
)

PACK_FILE = "ams-w6-access-config-admin.json"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TENANTS = {"wf_ams_inc_17_1": ("long_chau",), "wf_ams_inc_17_2": ("long_chau",),
           "wf_ams_sr_05_1": ("fptshop", "long_chau"), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("fptshop", "long_chau")}
CASES = [(wf, t) for wf, ts in TENANTS.items() for t in ts]


@pytest.mark.parametrize("wf", list(TENANTS))
def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers(wf):
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    pack = load_pack_file(PACK_FILE)
    workflow = next(w for w in pack["workflows"] if w["id"] == wf)
    assert workflow["golden"] == f"services/tests/fixtures/workflow_golden/{wf}.jsonl"
    roles = realm_roles()
    step_role = {s["id"]: s.get("approver_role") for s in workflow["definition"]["steps"]}
    for name in (f"{wf}.jsonl", f"{wf}_broken.jsonl"):
        golden = load_golden(GOLDEN / name)
        assert golden.config["synthetic"] is True and golden.config["workflow_id"] == wf
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                user = golden.config["users"][appr["as_user"]]
                assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(load_golden(GOLDEN / f"{wf}.jsonl").cases) >= 3


@pytest.mark.parametrize(("wf", "tenant"), CASES)
def test_golden_passes_every_gate_in_each_template_tenant(tmp_path, wf, tenant):
    code, scores = run_and_score(GOLDEN / f"{wf}.jsonl", tmp_path, PACK_FILE, tenant=tenant)
    assert code == 0, scores["cases"]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["unapproved_writes"] == 0
    assert m["evidence_rate"] == 1.0 and m["pii_hits"] == 0


@pytest.mark.parametrize("wf", list(TENANTS))
def test_the_deliberately_broken_set_exits_non_zero(tmp_path, wf):
    code, scores = run_and_score(GOLDEN / f"{wf}_broken.jsonl", tmp_path, PACK_FILE,
                                 tenant=TENANTS[wf][0])
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize(("wf", "write"), [
    ("wf_ams_inc_17_1", "uservices.create_fim_ticket"),
    ("wf_ams_sr_05_1", "dsms.create_warehouses"),
    ("wf_ams_sr_10_1", "doc-library.grant_user_access"),
])
def test_a_write_before_the_approval_fails_the_gate(tmp_path, wf, write):
    tenant = TENANTS[wf][0]
    workflows = compile_workflows(load_pack_file(PACK_FILE), tenant)
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path, workflows, tenant=tenant,
                                 write_before_approval=write)
    assert code == 1 and scores["metrics"]["unapproved_writes"] > 0


def test_inc_17_2_outside_the_group_degrades_without_a_fim_ticket(tmp_path):
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    _, _, engine = run_golden(GOLDEN / "wf_ams_inc_17_2.jsonl", tmp_path, workflows,
                              tenant="long_chau")
    degraded = [r for r in engine.runs.values() if r["status"] == "degraded"]
    assert len(degraded) == 1 and "HR" in degraded[0]["error"]
    fim = [r["run_id"] for r in engine.runs.values()
           if any(st["step_id"] == "s03_create_fim_ticket" and st["status"] == "succeeded"
                  for st in r["steps"])]
    assert len(fim) == 2  # only the two in-group cases log a FIM ticket
    assert {st["step_id"]: st["status"] for st in degraded[0]["steps"]}[
        "s03_create_fim_ticket"] == "skipped"
