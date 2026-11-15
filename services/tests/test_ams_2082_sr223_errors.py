"""#2082 (spec ams-sr-22-3-aegis, stage 2) — wf_ams_sr_22_3 1.1.0 concludes only from facts.

CI E2E 2026-11-15 (TADS-66986): an aegis 504 and a gateway refusal of a stale Monitor sign-in
were concluded ``order_not_found`` and handed to WF-W1-02. The rule now (pack data, P1.2):

* P1 — the order read concludes ``order_not_found`` only on RSA's OWN 403 (``for_each``
  ``report[].reason == "not_permitted"`` AND ``.code == "upstream_forbidden"``, stage 1) or an
  answer with no order; ANY other failure (http, timeout, gateway refusal, no reason) degrades
  the run naming what could not be read — no conclusion, no hand-off (the no-Monitor path).
  An invoice read failure likewise never becomes ``einvoice_not_read``. Never error TEXT (#1916).
* P2 — ``asks_who`` only on a real "who did it" question (TADS-66986's wording is not one).
* P3 — ``order_not_found`` is worded neutrally (no "Monitor … không có quyền").
* P4 — the evidence image's "Ghi chú" is empty unless a preview or an unknown code.

Offline (fake engine, no DB). Red when reverted: each test below.
"""
from __future__ import annotations

import asyncio
import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
W2 = ROOT / "services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_22_3.jsonl"
WF = "wf_ams_sr_22_3"
ORDER, INVOICE = "lc-rsa-order-read", "lc-rsa-order-invoice-read"
CODE = "99001000000000000002201"  # completed, official invoice (a clean einvoice_issued)
TADS_66986 = ("Nhờ anh chị kiểm tra giúp thông tin xuất hoá đơn điện tử (HĐĐT) của đơn "
              f"{CODE}: đơn tạo và hoàn tất lúc nào, HĐ đã xuất số mấy.")


def _wf() -> dict:
    pack = json.loads(W2.read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(step: str, rows: list[dict]) -> list[dict]:
    """The step's derivations on ``rows`` through the real ``derive_column`` op."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[step]["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


def _run(case: dict, fail: dict[str, Exception] | None = None,
         monkeypatch: pytest.MonkeyPatch | None = None) -> dict:
    """One case on the fake engine; ``fail`` = {server: the error its call raises}."""
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.tests import _golden_fake_engine as fake

    if fail:
        real = fake.GoldenMocks.run

        def run(self, server, tool, arguments, **kw):
            if server in fail:
                raise fail[server]
            return real(self, server, tool, arguments, **kw)

        monkeypatch.setattr(fake.GoldenMocks, "run", run)
    config = json.loads(GOLDEN.read_text("utf-8").splitlines()[0])
    case = {**case, "expect": {"decisions": {"writes": 0}, "evidence": [
        {"conclusion": "outputs.s00b_ticket_facts.rows_derived", "tools": ["jira.jira_get_issue"]}]}}
    out = Path(tempfile.mkdtemp())
    golden = out / f"{WF}.jsonl"
    golden.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (config, case)) + "\n",
                      encoding="utf-8")
    fake.run_golden(golden, out / "run", fake.compile_workflows(
        fake.load_pack_file(W2.name), "long_chau"), tenant="long_chau")
    record = json.loads((out / "run" / "results.jsonl").read_text("utf-8").splitlines()[0])
    return build_view(record)


@lru_cache(maxsize=1)
def _golden_cases() -> dict[str, dict]:
    rows = GOLDEN.read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


@lru_cache(maxsize=None)
def _golden_view(case_id: str) -> dict:
    return _run(_golden_cases()[case_id])


def _get(view: dict, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view

    found, value = resolve_view(view, path)
    return value if found else None


def _case(code: str = CODE, description: str = "Nhờ kiểm tra hoá đơn điện tử.") -> dict:
    case = json.loads(json.dumps(_golden_cases()["d_einvoice_issued"]))
    case.pop("expect")
    ticket = case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
    ticket["description"], ticket["summary"] = description, "Kiểm tra HĐĐT (mẫu)"
    case["trigger"]["inputs"]["order_code"] = code
    return case


def _mcp(reason: str | None, code: str = "") -> Exception:
    from services.runtime.tools.mcp_client_hub import McpCallError

    if reason is None:  # not an MCP call failure: no report[].reason at all
        return RuntimeError("activity start-to-close timeout")
    return McpCallError("lỗi (mẫu) — text the workflow must never read", reason=reason,
                        code=code)


def _assert_no_conclusion(view: dict) -> None:
    assert _get(view, "run.status") == "degraded"
    for path in ("outputs.s03a_detect.decisions.0.check_id", "outputs.s03e_handoff",
                 "outputs.s03c_evidence.report", "outputs.s03d_ticket_text.rows_derived"):
        assert _get(view, path) is None, path


# ── P1: classification of the order read ─────────────────────────────────────────────────

@pytest.mark.parametrize(("reason", "code", "words"), [
    ("http", "", "lỗi kết nối"),                       # aegis 504 (aegis#238)
    ("timeout", "upstream_timeout", "hết thời gian chờ"),
    ("not_permitted", "forbidden", "bị từ chối"),        # the GATEWAY refused, not RSA
    ("not_permitted", "", "bị từ chối"),                 # a refusal without a code
    ("auth", "upstream_unauthorized", "bị từ chối"),
    (None, "", "lỗi tra cứu"),                           # not an MCP failure: no reason
])
def test_an_order_read_failure_that_is_not_rsa_s_own_403_concludes_nothing(
        monkeypatch, reason, code, words):
    view = _run(_case(), {ORDER: _mcp(reason, code)}, monkeypatch)
    _assert_no_conclusion(view)
    assert _get(view, "run.error") == (
        f"Chưa tra được đơn {CODE} trên RSA ({words}) — chưa kết luận, chưa chuyển WF-W1-02; "
        "chạy lại sau.")
    assert _get(view, "outputs.s01b_order_facts.rows_derived.0.lookup_failed") == 1
    assert not (view.get("calls") or {}).get(f"{INVOICE}.getOrderInvoice")


def test_rsa_s_own_403_concludes_order_not_found_in_neutral_words():
    view = _golden_view("b_order_not_found")
    assert _get(view, "run.status") == "succeeded"
    assert _get(view, "outputs.s01b_order_facts.rows_derived.0.rsa_refused") == 1
    assert _get(view, "outputs.s03a_detect.decisions.0.check_id") == "order_not_found"
    assert _get(view, "outputs.s03e_handoff.target_workflow") == "wf_ams_w1_02"


def test_a_504_in_the_golden_degrades_with_one_order_call_and_no_hand_off():
    view = _golden_view("k_order_read_504")
    _assert_no_conclusion(view)
    assert "(lỗi kết nối)" in _get(view, "run.error")
    assert (view.get("calls") or {}).get(f"{ORDER}.getOrderHistory") == 1


@pytest.mark.parametrize(("reason", "code"), [("not_permitted", "upstream_forbidden"),
                                              ("http", ""), (None, "")])
def test_an_invoice_read_failure_never_becomes_einvoice_not_read(monkeypatch, reason, code):
    view = _run(_case(), {INVOICE: _mcp(reason, code)}, monkeypatch)
    _assert_no_conclusion(view)
    assert _get(view, "run.error").startswith(
        f"Chưa đọc được hoá đơn điện tử của đơn {CODE} trên RSA (")


def test_the_workflow_reads_bounded_fields_never_the_error_text():
    """Rule #1916: ``report[].status/.reason/.code`` only — ``report[].error`` is not bound."""
    text = json.dumps(_wf(), ensure_ascii=False)
    assert ".report.0.error" not in text
    rows = _steps()["s01b_order_facts"]["inputs"]["rows"][0]
    assert (rows["item_status"], rows["item_reason"], rows["item_code"]) == (
        "${s01a_get_order_history.report.0.status?}",
        "${s01a_get_order_history.report.0.reason?}", "${s01a_get_order_history.report.0.code?}")
    assert _steps()["s02c_check_table"]["guard"] == "s02b_invoice_facts.rows_derived.0.ready == 1"
    for sid in ("s03a_detect", "s03b_conclusion"):  # + the buyer read since #2108 (AD-11)
        assert _steps()[sid]["guard"] == "s02e_buyer_facts.rows_derived.0.ready == 1"


# ── P2: asks_who ─────────────────────────────────────────────────────────────────────────

def test_asks_who_is_only_a_real_who_did_it_question():
    expect = {TADS_66986: 0,
              "[AI TEST] SR-22.3 Check log cấp phát hóa đơn điện tử": 0,
              "Kiểm tra hoá đơn điện tử của đơn, số hoá đơn 123": 0,
              "Nhờ kiểm tra giúp user nào thêm MST công ty vào HĐ": 1,
              "NV nào sửa sai tên đơn vị mua": 1,
              "Nhân viên nào đã sửa tên đơn vị mua trên HĐ VAT": 1,
              "ai đã huỷ hoá đơn của đơn này": 1,
              "cho hỏi ai hủy HĐ": 1,
              "Ai đã xuất HĐ của đơn này?": 1,  # sentence start (review pass 3)
              "AI xuất hoá đơn điện tử cho đơn": 0}  # the tag 'AI', not the word 'ai'
    rows = [{"summary": t, "description": "", "order_code": "", "monitor_email": "",
             "ticket_error": None}
            for t in expect]
    got = [r["asks_who"] for r in _derive("s00b_ticket_facts", rows)]
    assert dict(zip(expect, got)) == expect


def test_the_tads_66986_wording_gets_no_who_sentence_in_the_golden():
    no = _golden_view("l_who_not_asked_tads66986_wording")
    yes = _golden_view("m_who_asked_user_added_tax_code")
    note = "outputs.s03d_ticket_text.rows_derived.0.ticket_note"
    assert "Truy vết thao tác" not in _get(no, note)
    assert "Truy vết thao tác" in _get(yes, note)


# ── P3: neutral order_not_found ──────────────────────────────────────────────────────────

BLAME = re.compile(r"(?i)monitor|không có quyền|cấp quyền|lỗi tra cứu")


def test_order_not_found_is_worded_neutrally():
    rule = next(r for r in _steps()["s03a_detect"]["params"]["rules"]
                if r["id"] == "order_not_found")
    assert not BLAME.search(rule["reason"])
    note = _get(_golden_view("b_order_not_found"),
                "outputs.s03d_ticket_text.rows_derived.0.ticket_note")
    assert f"RSA không trả đơn {CODE[:-2]}09 (không có đơn hoặc đơn không được xem)" in note
    assert not BLAME.search(note) and "403" not in note and "McpCallError" not in note


# ── P4: evidence image "Ghi chú" ─────────────────────────────────────────────────────────

def test_the_evidence_note_is_empty_unless_a_preview_or_an_unknown_code():
    def note(case_id: str) -> dict:  # the R-11 form since #2108: one row per field
        frame = _get(_golden_view(case_id), "outputs.s03c_evidence.report.frame")
        form = {r["Trường"]: r["Giá trị"] for r in frame}
        return {"Ghi chú": "" if form["Ghi chú hóa đơn"] == "—" else form["Ghi chú hóa đơn"],
                "Hình thức": form["Hình thức hóa đơn"]}

    for case_id in ("d_einvoice_issued", "e_einvoice_not_read_reduced", "c_order_not_completed"):
        row = note(case_id)
        assert row["Ghi chú"] == "", case_id
    preview = note("f_einvoice_not_read_preview")
    assert preview["Ghi chú"].startswith("bản xem trước, chưa phải HĐ chính thức")
    assert preview["Hình thức"] not in preview["Ghi chú"]
    unknown = note("h_unknown_status_code")
    assert unknown["Ghi chú"] == "mã chưa có nghĩa ở cột Trạng thái — AMS xem trên RSA"
