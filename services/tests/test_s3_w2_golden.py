"""Factory Stage 3 W2 — the 13 workflow goldens, scored OFFLINE (R-8 gate format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: published library definitions, compiled MCP steps on the real mock
contract (tools/mcp_mock fixtures), the pack's own data-flow bindings, the generated
comparison / rule / lookup / hand-off parts, the real guard evaluator and terminal status.
Every case is synthetic and follows the AMS-Top20-v02 Bước sheet. The real run on kind
(through the ingress) is the stage gate, not this file.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import pack_v2
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


#: (workflow, tenant) — every tenant a workflow installs in (SR-02.1 / SR-13.1: both)
RUNS = [(wf["id"], t) for wf in _pack()["workflows"]
        for t in pack_v2.workflow_scope(_pack(), wf["id"])]
WORKFLOWS = [wf["id"] for wf in _pack()["workflows"]]


def _run(tmp_path: Path, golden: Path, tenant: str) -> tuple[int, dict]:
    code, scores, _ = run_golden(golden, tmp_path, compile_workflows(_pack(), tenant),
                                 tenant=tenant)
    return code, scores


def test_every_workflow_names_its_golden_and_the_files_load():
    assert len(WORKFLOWS) == 13 and len(RUNS) == 15
    for wf in _pack()["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        for name in (wf["id"], f"{wf['id']}_broken"):
            golden = load_golden(GOLDEN / f"{name}.jsonl")
            assert golden.config["workflow_id"] == wf["id"]
            assert golden.config["synthetic"] is True
            assert golden.config["pack_id"] == "ams-w2-order-payment-investigation"
        assert len(load_golden(GOLDEN / f"{wf['id']}_broken.jsonl").cases) == 1


@pytest.mark.parametrize(("workflow", "tenant"), RUNS)
def test_the_golden_passes_every_r8_gate(tmp_path, workflow, tenant):
    code, scores = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, workflow):
    tenant = pack_v2.workflow_scope(_pack(), workflow)[0]
    code, scores = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl", tenant)
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def _cases(workflow: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{workflow}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def test_a_mismatched_paid_order_never_hands_back_even_with_a_pl():
    """Bước 4.1 No → Bước 8 (reply the requester): no hand-off to WF-W1-02 although AMS
    gave a PL — the guard reads the conclusion, not only the PL."""
    case = _cases("wf_ams_inc_03_1")["order_mismatch_reply_requester"]
    assert case["trigger"]["inputs"]["pl"]
    assert case["expect"]["decisions"]["steps.s06b_handoff.status"] == "skipped"
    assert case["expect"]["decisions"]["run.status"] == "degraded"


def test_inc14_rejected_approval_runs_no_payment_check():
    case = _cases("wf_ams_inc_14_1")["ams_rejects_no_check"]
    assert case["approvals"] == [{"as_user": "approver", "decision": "rejected",
                                  "step_id": "s02_approval"}]
    assert case["expect"]["decisions"]["calls.rsa-pharmacy.check_order_payment"] == 0


def test_inc07_pl_comes_from_the_template_table():
    cases = _cases("wf_ams_inc_07_1")
    got = {cid: c["expect"]["decisions"]["outputs.s03a_detect.decisions"][0]["check_id"]
           for cid, c in cases.items()}
    assert got == {"voucher_booked_pl2_2": "pl_pl2_2", "voucher_used_pl1": "pl_pl1",
                   "voucher_not_on_promotion": "info_mismatch"}
    assert all("pl" not in c["trigger"]["inputs"] for c in cases.values())


INC08 = "wf_ams_inc_08_1"
INC08_CALL = "calls.ict-order-read.getOrderByOrderCode"
INC08_LATER = ("s01b_payment_summary", "s03a_detect", "s03b_handoff")


def test_inc08_concludes_over_every_payment_and_degrades_without_one():
    """spec ams-inc-08-1-aegis R-3: one read per run; paid / not_paid / partly_paid over ALL
    payments of the order (0805: a paid deposit + an unpaid final ⇒ partly_paid, never
    paid); no order / no payment ⇒ ``degraded`` with the reason, every later step skipped
    — no step is reached with an empty order — and no conclusion."""
    cases = _cases(INC08)
    assert sorted(c["trigger"]["inputs"]["order_code"] for c in cases.values()) == \
        [f"ICT-MOCK-080{n}" for n in range(1, 6)]
    assert all(c["expect"]["decisions"][INC08_CALL] == 1 for c in cases.values())
    got = {c["trigger"]["inputs"]["order_code"]:
           c["expect"]["decisions"]["outputs.s03a_detect.decisions"][0]["check_id"]
           for c in cases.values() if "outputs.s03a_detect.decisions" in c["expect"]["decisions"]}
    assert got == {"ICT-MOCK-0801": "paid", "ICT-MOCK-0802": "not_paid",
                   "ICT-MOCK-0805": "partly_paid"}
    for cid in ("no_order_degrades", "no_payments_degrades"):
        d = cases[cid]["expect"]["decisions"]
        assert d["run.status"] == "degraded" and d["run.error"], cid
        assert all(d[f"steps.{s}.status"] == "skipped" for s in INC08_LATER), cid
        assert "outputs.s03a_detect.decisions" not in d, cid
    assert cases["no_order_degrades"]["expect"]["decisions"][
        "outputs.s01a_get_order_by_order_code"] == {}


@pytest.mark.parametrize("weakened", [
    "s01a_get_order_by_order_code.orderCode",            # payments no longer checked
    None,                                                # guard removed
])
def test_inc08_golden_is_red_when_the_degrade_guard_is_reverted(tmp_path, weakened):
    """Red-on-revert: the same golden on a pack whose fold guard is weakened or removed
    exits 1 — a run without an order or a payment then fails or concludes instead of
    degrading with its reason."""
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == INC08_LATER[0])
    if weakened is None:
        step.pop("guard")
        step.pop("degrade_when_skipped")
    else:
        step["guard"] = weakened
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(pack, "fptshop"), tenant="fptshop")
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} & {
        "no_order_degrades", "no_payments_degrades"}
