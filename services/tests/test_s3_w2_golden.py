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
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import pack_v2
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc032_doubles import INC031, doubles as _doubles, platform_run_ids

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


#: (workflow, tenant) — every tenant a workflow installs in (SR-13.1: both; SR-02.1 is FADS
#: only since spec ams-sr-02-1-aegis AD-5)
RUNS = [(wf["id"], t) for wf in _pack()["workflows"]
        for t in pack_v2.workflow_scope(_pack(), wf["id"])]
WORKFLOWS = [wf["id"] for wf in _pack()["workflows"]]


def _run(tmp_path: Path, golden: Path, tenant: str, **engine_kw) -> tuple[int, dict]:
    code, scores, _ = run_golden(golden, tmp_path, compile_workflows(_pack(), tenant),
                                 tenant=tenant, **engine_kw)
    return code, scores


def test_every_workflow_names_its_golden_and_the_files_load():
    assert len(WORKFLOWS) == 31 and len(RUNS) == 32  # + INC-21.2 (#3068, fptshop); ghim của ci đã lệch một workflow (30 / 31 thật, ghim 29 / 30); + INC-26.01 (#2681, long_chau); + SR-20.1 (#2756, fptshop); + INC-24.1 (#2536, long_chau); + SR-02.2 VAC (#2087, long_chau); + SR-02.1 VAC (#2086, long_chau); + INC-06.1 (#2025, moved from W4); + SR-24.01 (#2205); + INC-13.1 (#2293, moved from W3), INC-19.1 (#2219, moved from W3), SR-22.1 (#2132), INC-21.1, SR-22.3 (#2077), SR-23.2 (#2084), SR-23.3 (#2085), SR-23.1 (#2126), SR-22.2 (#2090)
    for wf in _pack()["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        for name in (wf["id"], f"{wf['id']}_broken"):
            golden = load_golden(GOLDEN / f"{name}.jsonl")
            assert golden.config["workflow_id"] == wf["id"]
            assert golden.config["synthetic"] is True
            assert golden.config["pack_id"] == "ams-w2-order-payment-investigation"
        assert len(load_golden(GOLDEN / f"{wf['id']}_broken.jsonl").cases) == 1


@pytest.mark.parametrize(("workflow", "tenant"), RUNS)
def test_the_golden_passes_every_r8_gate(tmp_path, monkeypatch, workflow, tenant):
    with platform_run_ids(workflow):
        code, scores = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant, **{**_doubles(monkeypatch, workflow), **(__import__("services.tests._w2_inc141_doubles", fromlist=["doubles"]).doubles(monkeypatch) if workflow == "wf_ams_inc_14_1" else {})})
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, monkeypatch, workflow):
    tenant = pack_v2.workflow_scope(_pack(), workflow)[0]
    code, scores = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl", tenant,
                        **{**_doubles(monkeypatch, workflow), **(__import__("services.tests._w2_inc141_doubles", fromlist=["doubles"]).doubles(monkeypatch) if workflow == "wf_ams_inc_14_1" else {})})
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def _cases(workflow: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{workflow}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def test_a_mismatched_paid_order_never_hands_back_even_with_a_pl():
    """ams-inc-03-1-aegis R-10/R-14: a picture that does not match ⇒ needs_requester ⇒ W1-04,
    never W1-02. #2252: the mismatch is the AMOUNT (the code no longer decides; the case was
    txn_mismatch_needs_requester)."""
    case = _cases(INC031)["amount_mismatch_needs_requester"]
    assert case["trigger"]["inputs"]["pl"]
    decisions = case["expect"]["decisions"]
    assert decisions["outputs.s06a_detect.decisions.0.check_id"] == "image_mismatch"
    assert decisions["outputs.s06a_detect.decisions.0.mismatch_field"] == "số tiền"
    assert decisions["outputs.s06c_ticket_decision.decisions.0.check_id"] == "needs_requester"
    assert (decisions["steps.s06i_handoff.status"], decisions["steps.s06j_handoff.status"]) == (
        "skipped", "succeeded")
    assert decisions["outputs.s06j_handoff.target_workflow"] == "wf_ams_w1_04"


def test_inc14_reads_only_and_concludes_on_ispayment():  # #2171: no 'bấm Thanh toán', no approval
    cases = _cases("wf_ams_inc_14_1").values()
    got = [c["expect"]["decisions"].get("outputs.s03a_detect.decisions.0.check_id") for c in cases]
    assert {"order_not_found", "paid", "paid_unrecorded", "not_paid"} == {g for g in got if isinstance(g, str)}  # 2.4.0: + transfer pictures (#2171)
    assert all(c["approvals"] == [] and c["expect"]["decisions"]["writes"] == 0 for c in cases)


INC08 = "wf_ams_inc_08_1"
INC08_CALL = "calls.ict-order-read.getOrderByOrderCode"
#: entry check (require an image/clip): the cases whose ticket has none - no RSA call at all
INC08_NO_MEDIA = ("no_attachments_asks_for_media", "only_pdf_and_xlsx_asks_for_media",
                  "lookalike_names_ask_for_media")
#: v1.7.0 (R-15): the cases of a ticket with several codes / codes read from the ticket / the
#: PL already on the ticket (R-16) — test_s3_w2_inc08_orders.py; the rest keep v1.6's meaning
INC08_ORDERS = ("two_orders_paid_and_mismatch_go_to_ict", "paid_and_not_paid_go_to_payment",
                "one_order_not_found_one_paid_hands_off", "every_order_unresolved_degrades",
                "eleven_codes_degrade_before_any_rsa_call",
                "codes_read_from_the_ticket_when_none_typed", "typed_codes_win_over_the_ticket",
                "ticket_already_has_a_pl")
#: the steps that need at least one order read with its payments (all skipped otherwise)
INC08_LATER = ("s01d_payments", "s01e_payment_rows", "s01f_payment_table", "s01g_payment_totals",
               "s01h_gateway_rows", "s01i_oms_rows", "s01j_oms_columns", "s01k_oms_reconcile",
               "s01l_reconcile_state", "s01m_reconcile_summary", "s01n_order_totals",
               "s01o_order_reconcile", "s01p_order_facts", "s03a_detect", "s03b_conclusion",
               "s03c_conclusion_order", "s03d_order_lines", "s03e_ticket_text", "s03f_evidence",
               "s03h_handoff")
INC08_HANDOFF, INC08_EVIDENCE, INC08_TOP = "s03h_handoff", "s03f_evidence", "s03c_conclusion_order"
DECISION = "outputs.s03a_detect.decisions"
#: spec ams-inc-08-1-aegis draft 4: (conclusion, Σ paid, Σ owing, codes of unknown remaining,
#: OMS ↔ gateway mismatches) per mock order — to the đồng (R-8), the mismatch first (OQ-10)
INC08_EXPECTED = {
    "ICT-MOCK-0801": ("paid", 2390000, 0, 0, 0),
    "ICT-MOCK-0802": ("not_paid", 0, 3120000, 0, 0),
    "ICT-MOCK-0805": ("partly_paid", 1000000, 4990000, 0, 0),
    "ICT-MOCK-0806": ("oms_gateway_mismatch", 2590000, 0, 0, 1),   # OMS 2 500 000 ≠ 2 590 000
    "ICT-MOCK-0807": ("oms_gateway_mismatch", 1500000, 0, 0, 1),   # 0807X only in OMS
    "ICT-MOCK-0808": ("not_paid", 0, 0, 1, 0),                     # remainingAmount null
    "ICT-MOCK-0809": ("not_paid", 0, 1500000, 0, 0),               # gateway amount null (R-11)
    "ICT-MOCK-0810": ("paid", 1500000, 0, 0, 0),                   # OMS amount null (R-11)
}


def _decisions(d: dict) -> list[dict]:
    """The pinned decision rows of a case (``outputs.s03a_detect.decisions.<i>.<field>``)."""
    rows: dict[int, dict] = {}
    for key, value in d.items():
        if key.startswith(DECISION + "."):
            i, field = key[len(DECISION) + 1:].split(".", 1)
            rows.setdefault(int(i), {})[field] = value
    return [rows[i] for i in sorted(rows)]


def _rows(table) -> list[dict]:
    """A table output as rows (a frame envelope or a plain list)."""
    return list(table["records"]) if isinstance(table, dict) else list(table)


def test_inc08_concludes_over_every_payment_and_degrades_without_one():
    """spec ams-inc-08-1-aegis R-3/R-8/R-9: one read per order; ONE conclusion over ALL
    payments of the order (0805: a paid deposit + an unpaid final ⇒ partly_paid, never paid),
    the OMS ↔ gateway mismatch first (0806 amount, 0807 a code only in OMS); totals to the đồng
    and a null remainingAmount (0808) never counted as paid; no order / no payment ⇒
    ``degraded`` with the reason, every later step skipped and no conclusion."""
    cases = {cid: c for cid, c in _cases(INC08).items()
             if cid not in INC08_NO_MEDIA + INC08_ORDERS + ("no_monitor_degrades",)}
    assert {c["trigger"]["inputs"]["order_code"] for c in cases.values()} == \
        {f"ICT-MOCK-08{n:02d}" for n in range(1, 11)}
    assert all(c["expect"]["decisions"][INC08_CALL] == 1 for c in cases.values())
    got = {}
    for c in cases.values():
        d = c["expect"]["decisions"]
        if not _decisions(d):
            continue
        (row,) = _decisions(d)  # exactly one order, one conclusion
        got[c["trigger"]["inputs"]["order_code"]] = (
            row["check_id"], row["paid_total"], row["owing_total"], row["unknown_remaining"],
            row["mismatch"])
        totals = d["outputs.s01g_payment_totals.summary.0"]
        assert (totals["Tổng đã thu"], totals["Tổng còn thiếu"]) == got[
            c["trigger"]["inputs"]["order_code"]][1:3]
    assert got == INC08_EXPECTED
    table = _cases(INC08)["remaining_unknown_never_counted_paid"]["expect"]["decisions"][
        "outputs.s01f_payment_table.rows_templated"]
    assert [(r["Số đã thu"], r["Còn phải thu"]) for r in table] == [(None, None)]
    mism = _cases(INC08)["oms_amount_differs_from_gateway"]["expect"]["decisions"]
    assert (mism["outputs.s01k_oms_reconcile.reconciled.0._match"],
            mism["outputs.s01k_oms_reconcile.reconciled.0.total_left"],
            mism["outputs.s01k_oms_reconcile.reconciled.0.total_right"]) == \
        ("mismatch", 2590000, 2500000)
    only = _cases(INC08)["code_only_in_oms"]["expect"]["decisions"]
    assert (only["outputs.s01k_oms_reconcile.reconciled.1.paymentCode"],
            only["outputs.s01k_oms_reconcile.reconciled.1._match"]) == \
        ("PAY-MOCK-0807X", "missing_left")
    for cid in ("no_order_degrades", "no_payments_degrades"):
        d = cases[cid]["expect"]["decisions"]
        assert d["run.status"] == "degraded" and d["run.error"], cid
        assert all(d[f"steps.{s}.status"] == "skipped" for s in (
            "s01d_payments", "s01e_payment_rows", "s01f_payment_table", "s01g_payment_totals",
            "s01k_oms_reconcile", "s01l_reconcile_state", "s01m_reconcile_summary",
            "s01p_order_facts", "s03a_detect", "s03b_conclusion", INC08_EVIDENCE,
            INC08_HANDOFF)), cid
        assert not _decisions(d), cid
    assert cases["no_order_degrades"]["expect"]["decisions"][
        "outputs.s01a_get_order_by_order_code.items"] == [{}]


def _payments_unchecked(steps: dict, _definition: dict) -> None:
    """An order counts as read even without a payment (the fold no longer checks them)."""
    for d in steps["s01b_order_list"]["params"]["derivations"]:
        d["expr"] = d["expr"].replace("len(map_value('payments', o) or []) > 0", "True")


def _no_fold_guard(steps: dict, _definition: dict) -> None:
    steps["s01d_payments"].pop("guard")
    steps["s01d_payments"].pop("degrade_when_skipped")


@pytest.mark.parametrize("mutate", [_payments_unchecked, _no_fold_guard])
def test_inc08_golden_is_red_when_the_degrade_guard_is_reverted(tmp_path, mutate):
    """Red-on-revert: the same golden on a pack whose fold is weakened or removed exits 1 — a
    run without an order or a payment then fails or concludes instead of degrading with its
    reason."""
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(_inc08_pack_with(mutate), "fptshop"),
                                 tenant="fptshop")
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
    for d in steps["s01e_payment_rows"]["params"]["derivations"]:
        if d["as"] == "paid_amount":
            d["expr"] = "num(total) - num(remainingAmount)"


#: the OMS ↔ gateway reconcile of v1.7.0 and the steps that only feed it
_RECONCILE = ("s01h_gateway_rows", "s01i_oms_rows", "s01j_oms_columns", "s01k_oms_reconcile",
              "s01l_reconcile_state", "s01m_reconcile_summary", "s01o_order_reconcile")


def _no_reconcile(steps: dict, definition: dict) -> None:
    """The reconcile removed: the conclusion reads isPayment only (``oms_checked`` falls to 0)."""
    definition["steps"] = [s for s in definition["steps"] if s["id"] not in _RECONCILE]
    steps["s01n_order_totals"]["depends_on"] = ["s01g_payment_totals"]
    steps["s01p_order_facts"]["depends_on"] = ["s01n_order_totals"]
    steps["s01p_order_facts"]["inputs"]["rows"] = "${s01n_order_totals.rows_mapped}"
    definition["result_steps"] = [s for s in definition["result_steps"]
                                  if s["step"] not in _RECONCILE]


@pytest.mark.parametrize(("mutate", "red"), [
    (_num_remaining, {"remaining_unknown_never_counted_paid"}),
    (_no_reconcile, {"oms_amount_differs_from_gateway", "code_only_in_oms",
                     "two_orders_paid_and_mismatch_go_to_ict"}),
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
    assert all(DECISION in failed[cid] or "rows_sorted" in failed[cid]
               or "outputs.s01f_payment_table.rows_templated" in failed[cid] for cid in red)


def test_inc08_golden_is_red_when_a_mismatch_is_expected_as_paid(tmp_path):
    """The scorer gate itself: 0806 (OMS amount ≠ gateway) expected as ``paid`` exits 1."""
    lines = (GOLDEN / f"{INC08}.jsonl").read_text(encoding="utf-8").splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        case = json.loads(line)
        if case["id"] == "oms_amount_differs_from_gateway":
            case["expect"]["decisions"][f"{DECISION}.0.check_id"] = "paid"
            out.append(json.dumps(case, ensure_ascii=False))
    golden = tmp_path / "broken.jsonl"
    golden.write_text("\n".join(out) + "\n", encoding="utf-8")
    code, scores, _ = run_golden(golden, tmp_path / "run", compile_workflows(_pack(), "fptshop"),
                                 tenant="fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_inc08_hands_w1_02_one_ticket_note_and_shows_four_result_tables(tmp_path):
    """OQ-12: W1-02 gets ``ticket_note``, one line per order (totals + conclusion, #2335: no system
    name; the reconcile detail stays on the run, :func:`_detail`). OQ-11: result tables."""
    from services.runtime.executor import _resolve_value
    from services.runtime.run_result_tables import result_tables

    _code, _scores, engine = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                        compile_workflows(_pack(), "fptshop"), tenant="fptshop")
    notes, tables, details = {}, {}, {}
    for cid, (run_id, state) in zip(_cases(INC08), engine._state.items(), strict=True):
        if cid in INC08_ORDERS:
            continue
        definition = state["compiled"].definition
        order = state["vars"]["order_code"]
        run = engine.runs[run_id]
        tables[order] = {t["step_id"]: (t["status"], t["columns"][:4], t["row_count"])
                         for t in result_tables(
                             [{"step_id": s["step_id"], "status": s["status"],
                               "outputs_json": s["outputs"]} for s in run["steps"]],
                             definition)}
        handoff = next(s for s in definition["steps"] if s["id"] == INC08_HANDOFF)
        if run["status"] == "succeeded":
            notes[order] = _resolve_value(handoff["inputs"], state["vars"])["inputs"][
                "ticket_note"]
            details[order] = _detail(run)
    assert details["ICT-MOCK-0806"].endswith(
        "OMS ↔ cổng thanh toán: Đã đối chiếu OMS ↔ cổng thanh toán theo mã thanh toán; Mã "
        "thanh toán lệch giữa OMS và cổng thanh toán (lệch số tiền hoặc chỉ một bên có); Cùng "
        "mã thanh toán, số tiền OMS khác cổng thanh toán — 1 mã đã đối chiếu; mã lệch: 1 (lệch "
        "số tiền 1, chỉ có ở OMS 0, chỉ có ở cổng thanh toán 0, chưa có số tiền để đối chiếu 0).")
    assert "chưa có số tiền để đối chiếu 1)." in details["ICT-MOCK-0809"]
    assert notes["ICT-MOCK-0806"].startswith("Đơn ICT-MOCK-0806 — tổng hoá đơn 2.590.000 đ;")
    assert not [n for n in notes.values() if {"OMS", "RSA", "isPayment"} & set(n.split())]
    assert "\n" not in notes["ICT-MOCK-0806"]  # one order, one line
    assert "tổng đã thu 2.590.000 đ; tổng còn thiếu 0 đ" in notes["ICT-MOCK-0806"]
    assert "tổng hoá đơn 5.990.000 đ; tổng đã thu 1.000.000 đ; tổng còn thiếu 4.990.000 đ" in \
        notes["ICT-MOCK-0805"]
    assert "chưa xác định được số còn thiếu (1 mã chưa có số còn phải thu)" in \
        notes["ICT-MOCK-0808"]
    assert "chỉ có ở OMS 1" in details["ICT-MOCK-0807"]  # #2335: reconcile detail on the run
    assert tables["ICT-MOCK-0805"] == {  # AD-26: the declared column order, not JSONB's
        "s03g_result": ("succeeded", ["orderCode", "check_id", "reason", "unresolved_reason"], 1),
        "s01g_payment_totals": ("succeeded", ["orderCode", "Tổng số mã", "Số mã đã thu",
                                              "Tổng đã thu"], 1),
        "s01f_payment_table": ("succeeded", ["Mã đơn", "Mã thanh toán", "Phương thức",
                                             "Số tiền"], 2),
        "s01l_reconcile_state": ("succeeded", ["orderCode", "paymentCode", "total_left",
                                               "total_right"], 2)}
    assert {sid: st for sid, (st, _c, _n) in tables["ICT-MOCK-0803"].items()} == dict.fromkeys(
        ("s03g_result", "s01g_payment_totals", "s01f_payment_table", "s01l_reconcile_state"),
        "skipped")


def _ticket(*filenames: str) -> dict:
    """The ``jira_get_issue`` answer (jira-requester-read, the aegis Jira contract) of a
    ticket with these attachments."""
    return {"key": "FADS-9202", "summary": "Ticket mẫu", "status": "Open", "comments": [],
            "links": [], "monitor_email": "monitor.mau08@mock.example", "attachments": [
                {"id": str(i), "filename": name, "mime_type": "application/octet-stream"}
                for i, name in enumerate(filenames, 1)]}


class _OneAnswer:
    """A mock-free MCP double (tools/mcp_mock untouched): the ticket read answers ``ticket``
    (default: one image, so the entry check lets the run through), every other call
    answers ``answer``."""

    def __init__(self, answer: dict, ticket: dict | None = None) -> None:
        self.answer, self.ticket = answer, ticket or _ticket("loi.png")

    def run(self, _server, tool, *_a, **_kw) -> dict:
        return self.ticket if tool == "jira_get_issue" else self.answer


_PAID_ORDER = {"orderCode": "ICT-T-1", "orderStatusName": "Hoàn tất", "totalBill": 700000,
               "payments": [{"paymentCode": "PAY-T-1", "isPayment": True, "total": 700000,
                             "remainingAmount": 0, "methods": []}]}


def _detail(run: dict) -> str:
    """#2335: the reconcile detail (``s01p_order_facts.note_tail``) the run keeps, not the note."""
    return "\n".join(str(r.get("note_tail") or "")
                     for r in _rows(run["outputs"]["s01p_order_facts"]["rows_derived"]))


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
    handoff = next(s for s in state["compiled"].definition["steps"] if s["id"] == INC08_HANDOFF)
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
    assert {status[s] for s in _RECONCILE} == {"skipped"}
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert (row["check_id"], row["oms_checked"], row["mismatch"], row["gateway_only"]) == \
        ("paid", 0, None, None)
    assert status[INC08_HANDOFF] == "succeeded"
    assert "chưa đối chiếu OMS" in _detail(run) and "OMS" not in note  # #2335: on the run
    assert "mã lệch: chưa đối chiếu" in _detail(run)


def test_inc08_empty_oms_payments_is_a_gateway_only_mismatch():
    """Review P1 (5b): ``omsPayments: []`` is OMS data saying "nothing recorded" — a paid
    gateway code is then only on the gateway side ⇒ ``oms_gateway_mismatch``, never paid."""
    run, note = _run_inc08({**_PAID_ORDER, "omsPayments": []})
    assert run["status"] == "succeeded"
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert (row["check_id"], row["oms_checked"], row["mismatch"], row["gateway_only"]) == \
        ("oms_gateway_mismatch", 1, 1, 1)
    assert "chỉ có ở cổng thanh toán 1" in _detail(run) and "OMS" not in note  # #2335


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
                      if _decisions(c["expect"]["decisions"])}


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
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert (row["check_id"], row["paid_total"], row["mismatch"]) == ("paid", 700000, 0)
    assert "tổng đã thu 700.000 đ" in note


# ── draft 5: routing, R-11, evidence image, hand-off to W1-02 (R-10, R-11, R-13) ─────────────

#: AD-33 / #2361: the only columns of the image — no partner transaction / payment request code,
#: no payment code, no derived amounts; AD-57: the order code first (ONE image for every order of
#: the ticket: the hand-off to W1-02 carries one evidence_ref, so no per-order image)
EVIDENCE_COLUMNS = ["Mã đơn", "Hình thức", "Số tiền", "Trạng thái", "Ngày thu"]
EVIDENCE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")  # jira_add_attachment.filename
#: golden case → (conclusion, the PL handed over, the team handed over)
INC08_ROUTES = {
    "all_payments_paid": ("paid", "ICT1", "ict"),
    "oms_amount_differs_from_gateway": ("oms_gateway_mismatch", "ICT1", "ict"),
    "code_only_in_oms": ("oms_gateway_mismatch", "ICT1", "ict"),
    "deposit_paid_final_owing": ("partly_paid", "ICT1", "payment"),
    "no_payment_paid": ("not_paid", "ICT1", "payment"),
    "remaining_unknown_never_counted_paid": ("not_paid", "ICT1", "payment"),
    "gateway_amount_null_concludes_from_is_payment": ("not_paid", "ICT1", "payment"),
    "oms_amount_null_paid_goes_to_ict": ("paid", "ICT1", "ict"),
    "manual_pl_wins_team_stays": ("not_paid", "PL-AMS", "payment"),
    "uppercase_jpg_continues": ("paid", "ICT1", "ict"),
    "mp4_clip_with_a_pdf_continues": ("not_paid", "ICT1", "payment"),
    # v1.7.0 (R-15): the worst order of the ticket by the table's priority (AD-56)
    "two_orders_paid_and_mismatch_go_to_ict": ("oms_gateway_mismatch", "ICT1", "ict"),
    "paid_and_not_paid_go_to_payment": ("not_paid", "ICT1", "payment"),
    "one_order_not_found_one_paid_hands_off": ("paid", "ICT1", "ict"),
    "codes_read_from_the_ticket_when_none_typed": ("not_paid", "ICT1", "payment"),
    "typed_codes_win_over_the_ticket": ("not_paid", "ICT1", "payment"),
    # R-16: the ticket already names a PL (``pl: ["ICT1"]`` in the read) — the hand-off still
    # carries the table's PL as TEXT, never the ticket's list (the run seeds its own inputs)
    "ticket_already_has_a_pl": ("not_paid", "ICT1", "payment"),
}
INC08_NO_HANDOFF = ("no_order_degrades", "no_payments_degrades",
                    "no_table_row_degrades_with_reason", "every_order_unresolved_degrades",
                    "eleven_codes_degrade_before_any_rsa_call", "no_monitor_degrades")  # #2349


def _inc08_handoffs(tmp_path: Path, pack: dict | None = None) -> tuple[int, dict, dict]:
    """``(scorer exit, scores, {case id: (run, resolved hand-off inputs | None)})``. The cases
    run in file order, one run each, so the engine's runs line up with the golden's."""
    from services.runtime.executor import _resolve_value

    code, scores, engine = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                      compile_workflows(pack or _pack(), "fptshop"),
                                      tenant="fptshop")
    out = {}
    for cid, (run_id, state) in zip(_cases(INC08), engine._state.items(), strict=True):
        run = engine.runs[run_id]
        step = next(s for s in state["compiled"].definition["steps"]
                    if s["id"] == INC08_HANDOFF)
        sent = any(s["step_id"] == INC08_HANDOFF and s["status"] == "succeeded"
                   for s in run["steps"])
        out[cid] = (run, _resolve_value(step["inputs"], state["vars"], fail_loud=True)["inputs"]
                    if sent else None)
    return code, scores, out


def test_inc08_hands_w1_02_the_pl_the_team_and_the_evidence_of_its_conclusion(tmp_path):
    """R-10 / R-13: every conclusion gives the table's PL + team and this run's image; a manual
    PL wins and the team still applies; labels follow the table (empty, W1-02 accepts a list)."""
    code, _scores, runs = _inc08_handoffs(tmp_path)
    assert code == 0
    assert set(INC08_ROUTES) | set(INC08_NO_HANDOFF) | set(INC08_NO_MEDIA) == set(runs)
    for cid in INC08_NO_MEDIA:  # no image/clip ⇒ nothing is handed over (see ..._media tests)
        assert runs[cid][1] is None, cid
    for cid, (conclusion, pl, team) in INC08_ROUTES.items():
        run, sent = runs[cid]
        assert _rows(run["outputs"][INC08_TOP]["rows_sorted"])[0]["check_id"] == conclusion, cid
        assert (sent["pl"], sent["assignee_team"], sent["labels"]) == (pl, team, []), cid
        report = run["outputs"][INC08_EVIDENCE]["report"]
        assert sent["evidence_ref"] == report["ref"], cid
        assert sent["evidence_filename"] == f"payment-evidence-{run['run_id']}.png", cid
        assert report["ref"].endswith("/" + sent["evidence_filename"]), cid
        assert EVIDENCE_NAME.match(sent["evidence_filename"]), cid
        assert sent["project_key"] == "FADS", cid


def test_inc08_no_conclusion_or_no_table_row_hands_nothing_over_and_says_why(tmp_path):
    _code, _scores, runs = _inc08_handoffs(tmp_path)
    for cid in INC08_NO_HANDOFF:
        run, sent = runs[cid]
        assert sent is None and run["status"] == "degraded" and run["error"], cid
    assert runs["no_order_degrades"][0]["error"].startswith("Không tìm thấy đơn")
    assert "chưa có giao dịch thanh toán" in runs["no_payments_degrades"][0]["error"]
    missed = runs["no_table_row_degrades_with_reason"][0]
    assert "kết luận not_paid của project TADS trong bảng ams_w2_conclusions" in missed["error"]
    # nothing will carry the image, so it is not drawn (and a storage fault cannot hide the reason)
    assert {s["step_id"]: s["status"] for s in missed["steps"]}[INC08_EVIDENCE] == "skipped"


def test_inc08_a_manual_pl_with_no_table_row_still_hands_over_without_a_team():
    """R-10: the manual PL passes the guard alone; no row ⇒ no team, so W1-02 stays on its own
    PL person (AD-32 is about a DECLARED team). W1-02 reads ``${labels?}``, null is allowed."""
    from services.runtime.executor import _resolve_value
    from services.tests._golden_fake_engine import GoldenEngine

    engine = GoldenEngine(compile_workflows(_pack(), "fptshop"), _OneAnswer(
        {**_PAID_ORDER, "omsPayments": [{"paymentCode": "PAY-T-1", "total": 700000}]}),
        tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "TADS-1", "issue_type": "Incident", "project_key": "TADS",
        "order_code": "ICT-T-1", "pl": "PL-AMS"}}, "finance.lead")
    (run,), (state,) = engine.runs.values(), engine._state.values()
    assert run["status"] == "succeeded", run["error"]
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == INC08_HANDOFF)
    sent = _resolve_value(step["inputs"], state["vars"], fail_loud=True)["inputs"]
    assert (sent["pl"], sent["assignee_team"], sent["labels"]) == ("PL-AMS", None, None)


def _evidence_inputs(tmp_path: Path, case_id: str) -> dict:
    """The image step's resolved inputs (title, source line, file name) in a golden case."""
    from services.runtime.executor import _resolve_value

    _code, _scores, engine = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path / case_id,
                                        compile_workflows(_pack(), "fptshop"), tenant="fptshop")
    state = list(engine._state.values())[list(_cases(INC08)).index(case_id)]
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == INC08_EVIDENCE)
    return _resolve_value(step["inputs"], state["vars"])


def test_inc08_the_image_holds_only_the_declared_fields_and_names_its_source(tmp_path):
    """AD-33: only the allowlisted columns reach the image, "Đã thu" as words; the heading names
    the order, and the source line says API (not a screen capture), the run, the conclusion
    and the totals. What is drawn is read off the frame the renderer got."""
    _code, _scores, runs = _inc08_handoffs(tmp_path)
    run = runs["deposit_paid_final_owing"][0]
    report = run["outputs"][INC08_EVIDENCE]["report"]
    assert report["columns"] == EVIDENCE_COLUMNS
    drawn = report["frame"]
    assert [r["Trạng thái"] for r in drawn] == ["Đã thu", "Chưa thu"]
    assert [r["Số tiền"] for r in drawn] == [1000000, 4990000]  # the amount of THAT payment code
    assert not {"TXN", "PRQ"} & {w for r in drawn for v in r.values()
                                 for w in re.findall(r"TXN|PRQ", str(v))}
    text = _evidence_inputs(tmp_path, "deposit_paid_final_owing")
    assert text["filename"] == f"payment-evidence-{run['run_id']}.png"
    assert text["title"] == "Kết luận: Thu một phần — đã thu 1.000.000 đ / tổng đơn 5.990.000 đ"
    assert text["source_note"] == "Nguồn: hệ thống FPTShop"
    from services.runtime.report_delivery.renderers import _cell_text  # #2361: drawn cells
    shown = [text["title"], text["source_note"],
             *(_cell_text(v, "—") for r in drawn for v in r.values())]
    for word in ("run_", "API", "RSA", "OMS", "isPayment", "UTC", "partly_paid"):
        assert not [s for s in shown if word in s], word


def test_inc08_a_run_whose_image_was_not_stored_fails_instead_of_handing_over(monkeypatch):
    """R-13: no ``report.ref`` (nothing persisted) ⇒ the hand-off's own ``${…report.ref}`` is an
    unresolved reference: the run FAILS at that step, never a ticket without its evidence."""
    from services.tests import _golden_fake_engine as fe

    monkeypatch.setattr(fe, "_stand_in_refs", lambda *_a: None)
    engine = fe.GoldenEngine(compile_workflows(_pack(), "fptshop"), _OneAnswer(
        {**_PAID_ORDER, "omsPayments": [{"paymentCode": "PAY-T-1", "total": 700000}]}),
        tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-1", "issue_type": "Incident", "project_key": "FADS",
        "order_code": "ICT-T-1"}}, "finance.lead")
    (run,) = engine.runs.values()
    assert run["status"] == "failed"
    assert run["error"].startswith(f"{INC08_HANDOFF}: UnresolvedReferenceError")
    assert INC08_HANDOFF not in run["outputs"]


def _pass_match_through(steps: dict, _definition: dict) -> None:
    """R-11 reverted: the state step keeps keyed_reconcile's ``mismatch`` for a null amount."""
    steps["s01l_reconcile_state"]["params"]["derivations"][0]["expr"] = "col['_match']"


def test_inc08_golden_is_red_when_the_missing_amount_check_is_reverted(tmp_path):
    """R-11 red-on-revert: a null amount counts as a mismatch again ⇒ 0809 / 0810 conclude
    ``oms_gateway_mismatch``, the golden exits 1 on exactly these two cases."""
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(_inc08_pack_with(_pass_match_through),
                                                   "fptshop"), tenant="fptshop")
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == {
        "gateway_amount_null_concludes_from_is_payment", "oms_amount_null_paid_goes_to_ict"}


def test_inc08_golden_is_red_when_the_routing_row_changes(tmp_path):
    """R-10 red-on-change: not_paid's team moved to ict in the table ⇒ the not_paid cases fail
    (the table is the data the routing comes from, no code knows a team)."""
    pack = _pack()
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    next(r for r in table["rows"] if r["conclusion"] == "not_paid")["team"] = "ict"
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(pack, "fptshop"), tenant="fptshop")
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == {
        "no_payment_paid", "remaining_unknown_never_counted_paid",
        "gateway_amount_null_concludes_from_is_payment", "manual_pl_wins_team_stays",
        "mp4_clip_with_a_pdf_continues", "paid_and_not_paid_go_to_payment",
        "codes_read_from_the_ticket_when_none_typed", "typed_codes_win_over_the_ticket",
        "ticket_already_has_a_pl"}


def test_the_other_w2_use_case_ignores_the_new_table_column(tmp_path):
    """INC-07.1 reads the same table by use case + conclusion: its golden is untouched."""
    code, scores = _run(tmp_path, GOLDEN / "wf_ams_inc_07_1.jsonl", "long_chau")
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]


def test_not_paid_reaches_khiemht_across_both_workflows(tmp_path, monkeypatch):
    """One value traced across the hand-off: INC-08.1 not_paid → table team ``payment`` → the
    inputs W1-02 receives → ``ams_team_pic`` → assignee KhiemHT on the Jira write, and this
    run's image on the attachment. Both workflows run on the fake engine; the hand-off inputs
    are the ones INC-08.1 resolved, nothing is retyped."""
    from services.tests import test_s1_w1_02_pic_evidence as w1
    from services.tests.test_s1_w1_pack import _pack as w1_pack
    from services.tests.test_s1_w1_pack import TENANT as W1_TENANT

    _code, _scores, runs = _inc08_handoffs(tmp_path / "w2")
    (tmp_path / "w1").mkdir()
    sent = runs["no_payment_paid"][1]
    assert sent["assignee_team"] == "payment"
    # W1-02 runs in its own golden's ticket: the hand-off's team + evidence + note go in as sent
    writes = w1._w1_02_writes(
        compile_workflows(w1_pack(), W1_TENANT), tmp_path / "w1", monkeypatch,
        "no_team_no_evidence_stays_as_before",
        inputs={"pl": sent["pl"], "assignee_team": sent["assignee_team"],
                "evidence_ref": sent["evidence_ref"],
                "evidence_filename": sent["evidence_filename"]},
        expect={"outputs.s01_mapping.rows_mapped.0.assignee": None,
                "outputs.s02e_transform.rows_derived.0.fields":
                    {**w1.ANSWER_ICT21, "customfield_10530": [{"id": "31015"}],  # PL ICT1
                     "assignee": {"name": "KhiemHT"}},
                "steps.s01_mapping.status": "skipped",
                "steps.s02c_team_pic.status": "succeeded",
                "steps.s02d_evidence_check.status": "succeeded",
                "calls.jira-files-write.jira_add_attachment": 1,
                "steps.s06a_jira_add_attachment.status": "succeeded"})
    assert w1._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "KhiemHT"}
    attached = w1._sent(writes, "jira_add_attachment")
    assert (attached["content_base64"], attached["filename"]) == (sent["evidence_ref"],
                                                                  sent["evidence_filename"])
    w1._no_project_line(writes)  # #2335 (R-6): the person is the Jira field below, not the comment


@pytest.mark.parametrize(("payments", "oms", "conclusion", "unknown"), [
    # one real amount beside a null makes the column float: the op compares NaN and says "match"
    ([("P1", True, 100, 0), ("P2", False, None, 9)], [("P1", 100), ("P2", 9)], "partly_paid", 1),
    ([("P1", True, 100, 0), ("P2", True, 9, 0)], [("P1", 100), ("P2", None)], "paid", 1),
    ([("P1", True, None, 0)], [("P1", None)], "paid", 1),
    ([("P1", False, None, 9)], [("P1", 9)], "not_paid", 1),
    ([("P1", True, 0, 0)], [("P1", 0)], "paid", 0),  # 0 is an amount, not a missing one
])
def test_inc08_a_missing_amount_is_stated_whatever_the_column_type(payments, oms, conclusion,
                                                                   unknown):
    """R-11: an amount missing on either side is "chưa có số tiền", never "OMS khớp"."""
    run, note = _run_inc08({
        "orderCode": "ICT-T-1", "orderStatusName": "Hoàn tất", "totalBill": 109,
        "payments": [{"paymentCode": c, "isPayment": p, "total": t, "remainingAmount": r,
                      "methods": []} for c, p, t, r in payments],
        "omsPayments": [{"paymentCode": c, "total": t} for c, t in oms]})
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert (row["check_id"], row["amount_unknown"], row["mismatch"]) == (conclusion, unknown, 0)
    assert ("có mã chưa có số tiền" in row["reason"]) == bool(unknown)
    assert f"chưa có số tiền để đối chiếu {unknown}" in _detail(run) and "OMS" not in note


# ── INC-15.1 on aegis (spec ams-inc-15-1-aegis, #2032) ────────────────────────

INC15 = "wf_ams_inc_15_1"


def test_inc15_assignee_and_pl_are_table_data_never_a_step():
    """R-8: the account and the PL live in ams_w2_conclusions; no step names them."""
    text = json.dumps(next(w for w in _pack()["workflows"] if w["id"] == INC15), ensure_ascii=False)
    assert "CuongVD14" not in text and "PL2.2" not in text


def test_inc15_ledger_dates_are_parsed_once_as_declared_iso():
    """The dt_* primitives read only real moments (a text date reads as null — silent wrong):
    the ONE step that compares dates declares ISO-8601 for each date column it reads; every
    other INC-15.1 step formats times as text only (no dt_ call)."""
    steps = {s["id"]: s for s in next(
        w for w in _pack()["workflows"] if w["id"] == INC15)["definition"]["steps"]}
    marks = steps["s03d_points_marks"]["params"]
    assert marks["column_formats"] == dict.fromkeys(
        ("transactionDate", "created", "cancel_time"), "ISO8601")
    for sid, step in steps.items():
        exprs = [d["expr"] for d in (step.get("params") or {}).get("derivations") or []]
        assert sid == "s03d_points_marks" or not any("dt_" in e for e in exprs), sid


def _inc15_pack_with(mutate) -> dict:
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC15)
    mutate({s["id"]: s for s in wf["definition"]["steps"]})
    return pack


def _derivation(steps: dict, step: str, name: str) -> dict:
    return next(d for d in steps[step]["params"]["derivations"] if d["as"] == name)


def _refund_any_code(steps: dict) -> None:
    """The refund line no longer has to carry the ORDER's code (a gift refund then counts)."""
    _derivation(steps, "s03e_points_rows", "refund_rows")["expr"] = (
        "[i for i in col['items_list'] if i and cell_text(map_value('transactionType', i, '')) "
        "== '1' and cell_text(map_value('transactionSubType', i, '')) == '6']")


def _short_ignores_dates(steps: dict) -> None:
    """'Not read far enough' decided on the counts alone (totalCount > rows read)."""
    _derivation(steps, "s03e_points_rows", "history_short")["expr"] = (
        "1 if len(col['order_rows']) == 0 and not_null(col['total']) and "
        "col['total'] > col['read_count'] else 0")


def _serial_only_voucher_line(steps: dict) -> None:
    """A voucher line read from the serials alone (the real CI order has none)."""
    _derivation(steps, "s01b_order_facts", "voucher_line")["expr"] = (
        "1 if col['serial_count'] > 0 else 0")


@pytest.mark.parametrize(("mutate", "red"), [
    (_refund_any_code, {"d_cancelled_not_refunded_no_serial", "manual_pl_wins_on_not_refunded"}),
    (_short_ignores_dates, {"long_ledger_covers_order"}),
    (_serial_only_voucher_line, {"d_cancelled_not_refunded_no_serial", "e2_phone_on_ticket_only",
                                 "g_ledger_newer_than_order"}),
])
def test_inc15_golden_is_red_when_a_reviewed_rule_is_reverted(tmp_path, mutate, red):
    """Red-on-revert (R-2, R-6, OQ-2): counting any type 1 / sub 6 line as the order's refund,
    deciding 'not read far enough' without the dates, or reading the voucher line from the
    serials only each turns the named cases into a wrong conclusion."""
    code, scores, _ = run_golden(GOLDEN / f"{INC15}.jsonl", tmp_path,
                                 compile_workflows(_inc15_pack_with(mutate), "long_chau"),
                                 tenant="long_chau")
    assert code == 1
    failed = {c["id"]: json.dumps(c, ensure_ascii=False) for c in scores["cases"]
              if not c["strict"]}
    assert red <= set(failed)
    assert all("outputs.s04a_detect.decisions.0.check_id" in failed[cid] for cid in red)
