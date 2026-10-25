"""Factory Stage 3 H5 "QHLĐ – Hợp đồng" — the WF-HR-07 goldens, scored OFFLINE (R-8 format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: the compiled MCP steps on the real mock contracts (inside, econtract,
long-chill), the real ``template_columns_select`` transform, the real ``for_each`` item
expansion, the real guard evaluator and terminal status. No LLM is involved (WF-HR-07 has
no model step). The real run on kind is the stage gate, not this file.

ENGINE PARITY SHIM (integration request to the fake-engine owner): both real engines
dispatch a ``for_each`` step BEFORE its guard — the guard is evaluated per item, with the
item bound (``workflow.RunWorkflow._execute_step`` → ``step_for_each.run_on_temporal``;
``Executor._run_step`` → ``run_in_process``). The fake engine evaluates the guard once at
step level first, where the item is unbound, and would skip the whole step. ``_ItemGuard``
moves a ``for_each`` step's guard to the per-item check only — the real engines' order.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests import _golden_fake_engine as fake
from services.tests._golden_fake_engine import PACKS, compile_workflows, realm_roles, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "hr-h5-labor-contract-review.json"
TENANTS = ("fptshop", "long_chau")
WORKFLOW = "wf_hr_07"
#: every L3 write of WF-HR-07 and the approval that must precede it in the same run
L3_WRITES = {"s04_create_contract": "s03_approval",
             "s06_submit_contract_signing": "s05_approval",
             "s11b_attach_contract": "s10_approval"}


class _ItemGuard(fake.GoldenEngine):
    """Module doc: a ``for_each`` step's guard runs per item only (real-engine order)."""

    def __init__(self, workflows, *args, **kwargs):
        workflows = copy.deepcopy(workflows)
        for compiled in workflows.values():
            for step in compiled.definition["steps"]:
                if step.get("for_each") and step.get("guard"):
                    step["_item_guard"] = step.pop("guard")
        super().__init__(workflows, *args, **kwargs)

    def _for_each(self, run, state, step):
        if "_item_guard" in step:
            step = {**step, "guard": step["_item_guard"]}
        return super()._for_each(run, state, step)


@pytest.fixture(autouse=True)
def _real_engine_order(monkeypatch):
    monkeypatch.setattr(fake, "GoldenEngine", _ItemGuard)


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None):
    return run_golden(golden, tmp_path, compile_workflows(pack or _pack(), tenant),
                      tenant=tenant)


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in rows}


def _steps(pack: dict) -> dict[str, dict]:
    wf = next(w for w in pack["workflows"] if w["id"] == WORKFLOW)
    return {s["id"]: s for s in wf["definition"]["steps"]}


# ── the golden files ─────────────────────────────────────────────────────────


def test_the_golden_files_are_synthetic_pii_clean_and_use_realm_approvers():
    roles = realm_roles()
    wf = next(w for w in _pack()["workflows"] if w["id"] == WORKFLOW)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WORKFLOW}.jsonl"
    steps = _steps(_pack())
    for name in (WORKFLOW, f"{WORKFLOW}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WORKFLOW
        assert golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                role = steps[appr["step_id"]]["approver_role"]
                assert role in roles[golden.config["users"][appr["as_user"]]]
    assert len(load_golden(GOLDEN / f"{WORKFLOW}_broken.jsonl").cases) == 1


@pytest.mark.parametrize("tenant", TENANTS)
def test_the_golden_passes_every_r8_gate_in_both_tenants(tmp_path, tenant):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WORKFLOW}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WORKFLOW}_broken.jsonl", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── properties the goldens rest on (each red when its mechanism breaks) ──────


def test_the_contract_goes_to_the_run_s_own_cbnv_and_kind_only(tmp_path):
    """2026-09 lists 4 biến động; an HĐTV run for NV-MOCK-0201 creates ONE contract, for
    that CBNV, with the HR-confirmed fields; the signed file lands on HIS Inside record."""
    _run(tmp_path, GOLDEN / f"{WORKFLOW}.jsonl", "fptshop")
    record = _records(tmp_path)["h07_hdtv_new_hire_full_chain"]
    created = record["run"]["outputs"]["s04_create_contract"]
    assert [r["status"] for r in created["report"]] == [
        "succeeded", "skipped", "skipped", "skipped"]
    writes = {k: [w["tool"] for w in s["writes"]]
              for k, s in record["mock"]["final"].items() if s["writes"]}
    assert writes == {
        "econtract": ["econtract.create_contract", "econtract.submit_contract_signing"],
        "inside": ["inside.attach_contract"],
        "long-chill": ["long-chill.send_employee_message"] * 2}


def test_a_kind_guard_without_the_change_type_creates_a_wrong_contract(tmp_path):
    """Drop the kind mapping from the s04 guard (author error): the resignation's run
    then creates an HĐTV — the golden goes red (the degraded case)."""
    pack = copy.deepcopy(_pack())
    step = _steps(pack)["s04_create_contract"]
    step["guard"] = "item.employee_id == employee_id"
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WORKFLOW}.jsonl", "long_chau", pack)
    assert code == 1
    bad = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert "h07_change_type_not_matching_contract_kind_degrades" in bad


def test_a_missing_required_field_stops_the_run_before_any_contract(tmp_path):
    """NV-MOCK-0202 has no contract end date on Inside ⇒ the create step fails loud
    ('Chạy lỗi → dừng, báo QHLĐ'); nothing is written on eContract."""
    _run(tmp_path, GOLDEN / f"{WORKFLOW}.jsonl", "long_chau")
    run = _records(tmp_path)["h07_missing_contract_end_stops_before_any_contract"]["run"]
    assert run["status"] == "failed" and run["error"].startswith("s04_create_contract")


def test_every_l3_write_follows_its_approval_in_the_same_run():
    steps = _steps(_pack())
    order = list(steps)
    for write, approval in L3_WRITES.items():
        assert order.index(approval) < order.index(write), write
        assert steps[approval]["type"] == "approval"
