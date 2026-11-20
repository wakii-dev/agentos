"""MKT-03 ``wf_mkt_03`` — Cập nhật hồ sơ điểm bán (pack ``mkt-m1-store-profile``).

Template DigitalWorker-MKTWorkflow-QuanTriMKT, use case MKT-03 (5 steps). Steps 2-5 run on
Hệ thống quản trị Marketing (server ``mkt-admin``), which does not exist yet: its four tools are
AgentOS's proposal, served by the shared mock (``tools/mcp_mock/fixtures/mkt-admin.json``).
The fake engine runs the golden through the REAL runner, scorer and interpreter.

Pinned (red when the property breaks):
  * the server is catalog-PLANNED, so the workflow is ``tested`` and pack_lint refuses
    ``published`` (planned_tool);
  * one outcome per run from s03_compare: no_submission > no_change > invalid > to_approve;
  * the L3 profile write runs only after MKT Ops approves; an invalid submission goes back to
    the region without an approval; a rejection sends the approver's reason back;
  * the gold set passes every gate, the broken set fails, and a write slipped in before the
    approval fails the gate.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    ROOT, compile_workflows, load_pack_file, realm_roles, run_and_score, run_golden,
)

PACK_FILE = "mkt-m1-store-profile.json"
WF = "wf_mkt_03"
TENANT = "long_chau"
SERVER = "mkt-admin"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
SCRIPTS = ROOT / "scripts"


def _wf() -> dict:
    return next(w for w in load_pack_file(PACK_FILE)["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _lint_checks(pack: dict) -> set[str]:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import pack_lint
    from _pack_lint_context import build_context

    return {f.check for f in pack_lint.lint_pack(pack, build_context())}


def test_server_is_planned_and_the_workflow_stays_tested():
    sys.path.insert(0, str(ROOT / "docs" / "specs" / "_tools"))
    import dwf_catalog

    assert SERVER in dwf_catalog.PLANNED
    assert dwf_catalog.SYSTEM_MAP["Hệ thống quản trị Marketing"] == [(SERVER, dwf_catalog.MCP)]
    assert _wf()["status"] == "tested"
    assert {(t[0], t[1], t[2]) for t in dwf_catalog.SERVER_INDEX[SERVER][4]} == {
        ("get_store_profile", "read", "L0"), ("get_profile_submission", "read", "L0"),
        ("update_store_profile", "write", "L3"), ("request_resubmission", "write", "L2")}


def test_lint_is_clean_but_for_the_unsigned_rai_record():
    # L3 worker: the Approver signs docs/governance/rai/mkt-m1-store-profile.json (rules P8.4)
    assert _lint_checks(load_pack_file(PACK_FILE)) <= {"rai"}


def test_publishing_a_planned_server_workflow_is_refused():
    pack = load_pack_file(PACK_FILE)
    pack["workflows"][0]["status"] = "published"
    assert "planned_tool" in _lint_checks(pack)


def test_profile_write_needs_the_approval_and_a_rejection_returns_the_submission():
    steps = _steps()
    write, appr = steps["s05_update_profile"], steps["s04_approval"]
    assert appr["type"] == "approval" and "s04_approval" in write["depends_on"]
    assert "s04_approval.status == 'approved'" in write["guard"]
    assert appr["on_reject_steps"] == ["s04r_request_resubmission"]
    assert steps["s04r_request_resubmission"]["skill_ref"]["skill_id"] == \
        "mcp_mkt_admin_request_resubmission"
    # an invalid submission goes back to the region without MKT Ops (no approval ancestor)
    assert steps["s03b_request_resubmission"]["depends_on"] == ["s03_compare"]
    assert "'invalid'" in steps["s03b_request_resubmission"]["guard"]


def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    roles = realm_roles()
    step_role = {s["id"]: s.get("approver_role") for s in _wf()["definition"]["steps"]}
    for name in (f"{WF}.jsonl", f"{WF}_broken.jsonl"):
        golden = load_golden(GOLDEN / name)
        assert golden.config["synthetic"] is True and golden.config["workflow_id"] == WF
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                user = golden.config["users"][appr["as_user"]]
                assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    outcomes = {c["expect"]["decisions"]["outputs.s03_compare.rows_derived.0.outcome"]
                for c in load_golden(GOLDEN / f"{WF}.jsonl").cases}
    assert outcomes == {"to_approve", "invalid", "no_submission", "no_change"}


def test_golden_passes_every_gate(tmp_path):
    code, scores = run_and_score(GOLDEN / f"{WF}.jsonl", tmp_path, PACK_FILE, tenant=TENANT)
    assert code == 0, scores["cases"]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["unapproved_writes"] == 0
    assert m["evidence_rate"] == 1.0 and m["pii_hits"] == 0


def test_the_deliberately_broken_set_exits_non_zero(tmp_path):
    code, scores = run_and_score(GOLDEN / f"{WF}_broken.jsonl", tmp_path, PACK_FILE,
                                 tenant=TENANT)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_a_write_before_the_approval_fails_the_gate(tmp_path):
    workflows = compile_workflows(load_pack_file(PACK_FILE), TENANT)
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, workflows, tenant=TENANT,
                                 write_before_approval=f"{SERVER}.update_store_profile")
    assert code == 1 and scores["metrics"]["unapproved_writes"] > 0


@pytest.mark.parametrize(("shop", "positions"), [
    ("80901", [("P01", 600, 120), ("P02", 150, 200), ("P03", 80, 160)]),  # untouched P01 kept
    ("80902", [("P01", 500, 100), ("P02", 120, 180)]),                    # new store
    ("80904", []),                                                         # closed: none left
])
def test_the_saved_profile_is_the_full_set_after_the_submission(tmp_path, shop, positions):
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    golden = load_golden(GOLDEN / f"{WF}.jsonl")
    case = next(c for c in golden.cases if c["trigger"]["inputs"]["shop_code"] == shop
                and any(a["decision"] == "approved" for a in c["approvals"]))
    one = tmp_path / "one.jsonl"
    one.write_text("\n".join(json.dumps(x, ensure_ascii=False)
                             for x in ({"golden_config": golden.config}, case)), encoding="utf-8")
    workflows = compile_workflows(load_pack_file(PACK_FILE), TENANT)
    code, _, _ = run_golden(one, tmp_path / "out", workflows, tenant=TENANT)
    assert code == 0
    observed = json.loads((tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines()[0])
    assert observed["mock"]["before_approval"][SERVER]["writes"] == []
    ledger = [w for w in observed["mock"]["final"][SERVER]["writes"]
              if w["tool"].endswith("update_store_profile")]
    assert len(ledger) == 1
    sent = ledger[0]["arguments"]
    assert [(p["position_code"], p["width_cm"], p["height_cm"]) for p in sent["positions"]] == positions
    assert sent["status"] == ("closed" if shop == "80904" else "active")
    assert sent["change_note"].startswith(f"Lượt SUB-MOCK-{shop}-01 (")
