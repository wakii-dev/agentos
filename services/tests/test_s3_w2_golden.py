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


#: (workflow, tenant) — every tenant a workflow installs in (SR-13.1: both; SR-02.1 is FADS
#: only since spec ams-sr-02-1-aegis AD-5)
RUNS = [(wf["id"], t) for wf in _pack()["workflows"]
        for t in pack_v2.workflow_scope(_pack(), wf["id"])]
WORKFLOWS = [wf["id"] for wf in _pack()["workflows"]]


def _run(tmp_path: Path, golden: Path, tenant: str) -> tuple[int, dict]:
    code, scores, _ = run_golden(golden, tmp_path, compile_workflows(_pack(), tenant),
                                 tenant=tenant)
    return code, scores


def test_every_workflow_names_its_golden_and_the_files_load():
    assert len(WORKFLOWS) == 13 and len(RUNS) == 14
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
INC08_LATER = ("s01b_payment_summary", "s01c_payment_rows", "s01d_payment_table",
               "s01e_payment_totals", "s01f_oms_reconcile", "s01g_reconcile_summary",
               "s03a_detect", "s03b_handoff")
#: spec ams-inc-08-1-aegis draft 4: (conclusion, Σ paid, Σ owing, codes of unknown remaining,
#: OMS ↔ gateway mismatches) per mock order — to the đồng (R-8), the mismatch first (OQ-10)
INC08_EXPECTED = {
    "ICT-MOCK-0801": ("paid", 2390000, 0, 0, 0),
    "ICT-MOCK-0802": ("not_paid", 0, 3120000, 0, 0),
    "ICT-MOCK-0805": ("partly_paid", 1000000, 4990000, 0, 0),
    "ICT-MOCK-0806": ("oms_gateway_mismatch", 2590000, 0, 0, 1),   # OMS 2 500 000 ≠ 2 590 000
    "ICT-MOCK-0807": ("oms_gateway_mismatch", 1500000, 0, 0, 1),   # 0807X only in OMS
    "ICT-MOCK-0808": ("not_paid", 0, 0, 1, 0),                     # remainingAmount null
}


def test_inc08_concludes_over_every_payment_and_degrades_without_one():
    """spec ams-inc-08-1-aegis R-3/R-8/R-9: one read per run; ONE conclusion over ALL
    payments (0805: a paid deposit + an unpaid final ⇒ partly_paid, never paid), the OMS ↔
    gateway mismatch first (0806 amount, 0807 a code only in OMS); totals to the đồng and a
    null remainingAmount (0808) never counted as paid; no order / no payment ⇒
    ``degraded`` with the reason, every later step skipped and no conclusion."""
    cases = _cases(INC08)
    assert sorted(c["trigger"]["inputs"]["order_code"] for c in cases.values()) == \
        [f"ICT-MOCK-080{n}" for n in range(1, 9)]
    assert all(c["expect"]["decisions"][INC08_CALL] == 1 for c in cases.values())
    got = {}
    for c in cases.values():
        d = c["expect"]["decisions"]
        if "outputs.s03a_detect.decisions" not in d:
            continue
        (row,) = d["outputs.s03a_detect.decisions"]  # exactly one conclusion
        got[c["trigger"]["inputs"]["order_code"]] = (
            row["check_id"], row["paid_total"], row["owing_total"], row["unknown_remaining"],
            row["mismatch"])
        totals = d["outputs.s01e_payment_totals.totals.0"]
        assert (totals["Tổng đã thu"], totals["Tổng còn thiếu"]) == got[
            c["trigger"]["inputs"]["order_code"]][1:3]
    assert got == INC08_EXPECTED
    table = _cases(INC08)["remaining_unknown_never_counted_paid"]["expect"]["decisions"][
        "outputs.s01d_payment_table.rows_templated"]
    assert [(r["Số đã thu"], r["Còn phải thu"]) for r in table] == [(None, None)]
    mism = _cases(INC08)["oms_amount_differs_from_gateway"]["expect"]["decisions"]
    assert (mism["outputs.s01f_oms_reconcile.reconciled.0._match"],
            mism["outputs.s01f_oms_reconcile.reconciled.0.total_left"],
            mism["outputs.s01f_oms_reconcile.reconciled.0.total_right"]) == \
        ("mismatch", 2590000, 2500000)
    only = _cases(INC08)["code_only_in_oms"]["expect"]["decisions"]
    assert (only["outputs.s01f_oms_reconcile.reconciled.1.paymentCode"],
            only["outputs.s01f_oms_reconcile.reconciled.1._match"]) == \
        ("PAY-MOCK-0807X", "missing_left")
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


def _inc08_pack_with(mutate) -> dict:
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    mutate({s["id"]: s for s in wf["definition"]["steps"]}, wf["definition"])
    return pack


def _num_remaining(steps: dict, _definition: dict) -> None:
    """The silent-wrong trap of T-9: ``num()`` turns a null remainingAmount into 0."""
    for d in steps["s01c_payment_rows"]["params"]["derivations"]:
        if d["as"] == "paid_amount":
            d["expr"] = "num(total) - num(remainingAmount)"


def _no_reconcile(steps: dict, definition: dict) -> None:
    """s02 (the OMS ↔ gateway reconcile + its count) removed: the conclusion reads isPayment
    only (``oms_checked`` falls to 0)."""
    definition["steps"] = [s for s in definition["steps"]
                           if s["id"] not in ("s01f_oms_reconcile", "s01g_reconcile_summary")]
    steps["s03a_detect"]["depends_on"] = ["s01e_payment_totals"]
    definition["result_steps"] = [s for s in definition["result_steps"]
                                  if s["step"] != "s01f_oms_reconcile"]


@pytest.mark.parametrize(("mutate", "red"), [
    (_num_remaining, {"remaining_unknown_never_counted_paid"}),
    (_no_reconcile, {"oms_amount_differs_from_gateway", "code_only_in_oms"}),
])
def test_inc08_golden_is_red_when_the_paid_math_or_the_reconcile_is_reverted(
        tmp_path, mutate, red):
    """Red-on-revert (AD-18, R-9): wrapping remainingAmount in num() counts 0808's unknown
    amount as paid; dropping the reconcile concludes 0806 / 0807 as ``paid``."""
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(_inc08_pack_with(mutate), "fptshop"),
                                 tenant="fptshop")
    assert code == 1
    failed = {c["id"]: json.dumps(c, ensure_ascii=False) for c in scores["cases"]
              if not c["strict"]}
    assert red <= set(failed)
    assert all("outputs.s03a_detect.decisions" in failed[cid]
               or "outputs.s01d_payment_table.rows_templated" in failed[cid] for cid in red)


def test_inc08_golden_is_red_when_a_mismatch_is_expected_as_paid(tmp_path):
    """The scorer gate itself: 0806 (OMS amount ≠ gateway) expected as ``paid`` exits 1."""
    lines = (GOLDEN / f"{INC08}.jsonl").read_text(encoding="utf-8").splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        case = json.loads(line)
        if case["id"] == "oms_amount_differs_from_gateway":
            row = case["expect"]["decisions"]["outputs.s03a_detect.decisions"][0]
            row["check_id"] = "paid"
            out.append(json.dumps(case, ensure_ascii=False))
    golden = tmp_path / "broken.jsonl"
    golden.write_text("\n".join(out) + "\n", encoding="utf-8")
    code, scores, _ = run_golden(golden, tmp_path / "run", compile_workflows(_pack(), "fptshop"),
                                 tenant="fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_inc08_hands_w1_02_one_ticket_note_and_shows_four_result_tables(tmp_path):
    """OQ-12: W1-02 receives ``ticket_note`` — one deterministic paragraph (conclusion,
    totals, unknown count, mismatches; numbers from the steps, no model). OQ-11: the run
    page's result tables come from the declared steps' own outputs (run_result_tables)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.run_result_tables import result_tables

    _code, _scores, engine = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                        compile_workflows(_pack(), "fptshop"), tenant="fptshop")
    notes, tables = {}, {}
    for run_id, state in engine._state.items():
        definition = state["compiled"].definition
        order = state["vars"]["order_code"]
        run = engine.runs[run_id]
        tables[order] = {t["step_id"]: (t["status"], t["columns"][:4], t["row_count"])
                         for t in result_tables(
                             [{"step_id": s["step_id"], "status": s["status"],
                               "outputs_json": s["outputs"]} for s in run["steps"]],
                             definition)}
        handoff = next(s for s in definition["steps"] if s["id"] == "s03b_handoff")
        if run["status"] == "succeeded":
            notes[order] = _resolve_value(handoff["inputs"], state["vars"])["inputs"][
                "ticket_note"]
    assert notes["ICT-MOCK-0806"].endswith(
        "OMS ↔ cổng thanh toán: Đã đối chiếu OMS ↔ cổng thanh toán theo mã thanh toán; Mã "
        "thanh toán lệch giữa OMS và cổng thanh toán (lệch số tiền hoặc chỉ một bên có); Cùng "
        "mã thanh toán, số tiền OMS khác cổng thanh toán — 1 mã đã đối chiếu; mã lệch: 1 (lệch "
        "số tiền 1, chỉ có ở OMS 0, chỉ có ở cổng thanh toán 0).")
    assert notes["ICT-MOCK-0806"].startswith(
        "Đơn ICT-MOCK-0806 (RSA ICT) — kết luận oms_gateway_mismatch: Ghi nhận thanh toán OMS "
        "lệch cổng thanh toán")
    assert "tổng đã thu 2590000 đ, tổng còn thiếu 0 đ" in notes["ICT-MOCK-0806"]
    assert "tổng còn thiếu 4990000 đ" in notes["ICT-MOCK-0805"]
    assert "(1 mã chưa có số còn phải thu, không tính vào tổng)" in notes["ICT-MOCK-0808"]
    assert "chỉ có ở OMS 1" in notes["ICT-MOCK-0807"]
    assert tables["ICT-MOCK-0805"] == {  # AD-26: the declared column order, not JSONB's
        "s03a_detect": ("succeeded", ["check_id", "reason", "order_status", "total_bill"], 1),
        "s01e_payment_totals": ("succeeded", ["Tổng số mã", "Số mã đã thu", "Tổng đã thu",
                                              "Tổng còn thiếu"], 1),
        "s01d_payment_table": ("succeeded", ["Mã thanh toán", "Phương thức", "Số tiền",
                                             "Đã thu"], 2),
        "s01f_oms_reconcile": ("succeeded", ["paymentCode", "total_left", "total_right",
                                             "_match"], 2)}
    assert {sid: st for sid, (st, _c, _n) in tables["ICT-MOCK-0803"].items()} == dict.fromkeys(
        ("s03a_detect", "s01e_payment_totals", "s01d_payment_table", "s01f_oms_reconcile"),
        "skipped")


class _OneAnswer:
    """A mock-free MCP double: every call answers ``answer`` (tools/mcp_mock untouched)."""

    def __init__(self, answer: dict) -> None:
        self.answer = answer

    def run(self, *_a, **_kw) -> dict:
        return self.answer


_PAID_ORDER = {"orderCode": "ICT-T-1", "orderStatusName": "Hoàn tất", "totalBill": 700000,
               "payments": [{"paymentCode": "PAY-T-1", "isPayment": True, "total": 700000,
                             "remainingAmount": 0, "methods": []}]}


def _run_inc08(answer: dict) -> tuple[dict, str]:
    """``(run, ticket_note)`` of one INC-08.1 run on the fake engine with ``answer``."""
    from services.runtime.executor import _resolve_value
    from services.tests._golden_fake_engine import GoldenEngine

    workflows = compile_workflows(_pack(), "fptshop")
    engine = GoldenEngine(workflows, _OneAnswer(answer), tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS",
        "order_code": "ICT-T-1", "pl": "ICT1"}}, "finance.lead")
    (run,), (state,) = engine.runs.values(), engine._state.values()
    handoff = next(s for s in state["compiled"].definition["steps"] if s["id"] == "s03b_handoff")
    note = _resolve_value(handoff["inputs"], state["vars"])["inputs"]["ticket_note"]
    return run, note


@pytest.mark.parametrize("oms", [{}, {"omsPayments": None}])
def test_inc08_without_oms_data_still_concludes_and_hands_off(oms):
    """Review P1 (5a): no OMS data ⇒ the run is degraded with the reconcile's reason, but the
    conclusion (isPayment) and the hand-off to W1-02 still happen, as v1.2.0; the mismatch
    facts are null (never a silent 0) and the ticket note says OMS was not reconciled."""
    run, note = _run_inc08({**_PAID_ORDER, **oms})
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "degraded"
    assert run["error"].startswith("Chưa có dữ liệu ghi nhận OMS từ RSA ICT — chưa đối chiếu")
    assert (status["s01f_oms_reconcile"], status["s01g_reconcile_summary"]) == ("skipped",) * 2
    (row,) = run["outputs"]["s03a_detect"]["decisions"]
    assert (row["check_id"], row["oms_checked"], row["mismatch"], row["gateway_only"]) == \
        ("paid", 0, None, None)
    assert status["s03b_handoff"] == "succeeded"
    assert "chưa đối chiếu OMS" in note and "mã lệch: chưa đối chiếu" in note


def test_inc08_empty_oms_payments_is_a_gateway_only_mismatch():
    """Review P1 (5b): ``omsPayments: []`` is OMS data saying "nothing recorded" — a paid
    gateway code is then only on the gateway side ⇒ ``oms_gateway_mismatch``, never paid."""
    run, note = _run_inc08({**_PAID_ORDER, "omsPayments": []})
    assert run["status"] == "succeeded"
    (row,) = run["outputs"]["s03a_detect"]["decisions"]
    assert (row["check_id"], row["oms_checked"], row["mismatch"], row["gateway_only"]) == \
        ("oms_gateway_mismatch", 1, 1, 1)
    assert "chỉ có ở cổng thanh toán 1" in note


def _string_only_codes(monkeypatch) -> None:
    """The ict-order-read contract as draft 4 shipped it (#1810): OMS codes string-only."""
    import tools.mcp_mock as mock

    real = mock.load_fixture

    def load(server_key: str) -> dict:
        data = real(server_key)
        if server_key == "ict-order-read":
            oms = data["tools"][0]["output_schema"]["properties"]["omsPayments"]["items"]
            for key in ("paymentType", "paymentStatus"):
                oms["properties"][key]["type"] = ["string", "null"]
        return data

    monkeypatch.setattr(mock, "load_fixture", load)


def test_inc08_golden_is_red_when_the_oms_codes_are_string_only_again(tmp_path, monkeypatch):
    """#1810 red-on-revert: the mock answers ICT's numeric ``paymentType`` /
    ``paymentStatus``; the fake engine checks every answer with the hub's output gate, so a
    contract back at ``string|null`` fails each OMS case as CI did — the golden exits 1."""
    _string_only_codes(monkeypatch)
    code, scores = _run(tmp_path, GOLDEN / f"{INC08}.jsonl", "fptshop")
    assert code == 1
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert failed == {cid for cid, c in _cases(INC08).items()
                      if "outputs.s03a_detect.decisions" in c["expect"]["decisions"]}


def test_inc08_concludes_on_ict_numeric_payment_codes():
    """#1810: an order as ICT answers it (``paymentType: 1, paymentStatus: 4`` = a completed
    payment) passes the hub's gate on the shipped contract and concludes ``paid``; the codes
    are carried, not interpreted (no step reads them)."""
    import tools.mcp_mock as mock
    from services.runtime.tools.mcp_client_hub import _validate
    from services.runtime.tools.mcp_wire import contract_view

    answer = {**_PAID_ORDER, "omsPayments": [
        {"paymentCode": "PAY-T-1", "total": 700000, "paymentType": 1, "paymentStatus": 4,
         "paymentDate": "2026-11-04T09:00:00"}]}
    schema = mock.load_fixture("ict-order-read")["tools"][0]["output_schema"]
    _validate(contract_view(answer, schema), schema, what="Kết quả trả về")
    run, note = _run_inc08(answer)
    assert run["status"] == "succeeded"
    (row,) = run["outputs"]["s03a_detect"]["decisions"]
    assert (row["check_id"], row["paid_total"], row["mismatch"]) == ("paid", 700000, 0)
    assert "tổng đã thu 700000 đ" in note
