"""#2377 (spec ams-sr-24-01 R-15 / R-16 / R-17, AD-8) — wf_ams_sr_24_1 follows ``ams-e2e-flow-standard.md``.
* R-15 — ONE hand-off per run: W1-02 for the three business conclusions, W1-04 for the two that could not conclude
  (``missing_info`` → ask the requester with ``Dear anh/chị [~reporter],``; ``read_failed`` → tell the Monitor, no greeting).
  A read failure is a system error: it is never put on another person (standard §3), so no PL and no assignee.
* R-16 — ``ams_required_fields`` has the two SR-24.01 rows (the SAME patterns the workflow reads) and W1-01 gives the same
  "complete / missing" verdict as the workflow's own ``s00b_ticket_facts`` on the same ticket text.
* R-17 — every booking line names who created it (``createdBy``, a code; aegis already cut the name).
Offline, no DB: the steps run on the real ``column_derive`` operation and the real W1-01 ``s03r_required`` step.
Red when reverted: the guards (both fire / none fires), the reply columns (empty / wrong greeting), the table rows
(absent), the verdict (W1-01 ≠ workflow), the creator (absent from the line).
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
import pytest
from services.tests.test_ams_2121_sr23_gapfix import _steps, _table
from services.tests.test_ams_2205_sr2401_pack import UC, WF, _derive, _inv, _s02b, _wf
from services.tests.test_ams_2333_required_data import _run
ROOT = Path(__file__).resolve().parents[2]
BUSINESS = ["no_book", "orphan_book", "book_has_transactions"]
CHASE = ["missing_info", "read_failed"]
ALL = ["missing_info", "read_failed", *BUSINESS]
@pytest.fixture(scope="module")
def lib():
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context
    return build_context().library
def _s03c(**over) -> dict:
    row = {"issue_key": "TADS-1", "issue_type": "Support Request", "sku": "00001313", "shop": "80006",
           "sku_valid": 1, "shop_valid": 1, "ticket_unread": 0, "ticket_unread_text": "", "stock_sentence": "",
           "booking_sentence": "", "failure_text": "", "check_id": "no_book", "reason": "r", "pl_row": "",
           "assignee_row": "", "reporter": "nv.mau24", "reporter_name": "nvmau02"}
    row.update(over)
    return _derive("s03c_ticket_text", row)
# ------------------------------------------------------------------------------- R-15: one hand-off per conclusion
@pytest.mark.parametrize("check_id", ALL)
def test_each_conclusion_fires_exactly_one_hand_off(check_id):
    from services.runtime.specs.guard import eval_guard_tristate
    steps = _steps(WF)
    vars_ = {"s03b_conclusion": {"rows_mapped": [{"check_id": check_id}]}}
    to_w102 = eval_guard_tristate(steps["s03d_handoff"]["guard"], vars_)
    to_w104 = eval_guard_tristate(steps["s03e_handoff_w104"]["guard"], vars_)
    assert (to_w102, to_w104) == (check_id in BUSINESS, check_id in CHASE), check_id
@pytest.mark.parametrize(("reporter_name", "reporter", "greeting"), [
    ("nvmau02", "nv.mau24", "Dear anh/chị [~nvmau02],"),
    ("", "nv.mau24", "Dear anh/chị nv.mau24,"),
    ("", "", "Dear anh/chị,"),
])
def test_missing_info_asks_the_requester_and_tags_the_reporter(reporter_name, reporter, greeting):
    d = _s03c(check_id="missing_info", sku="", shop="", sku_valid=0, shop_valid=0,
              reporter_name=reporter_name, reporter=reporter)
    assert d["reply_to"] == "requester" and d["reply_greeting"] == greeting
    assert d["reply_result"] == "Chưa kiểm tra được book vì ticket chưa có mã sản phẩm (MSP) 6–8 chữ số và mã shop 5 chữ số."
    assert d["reply_cause"].split("\n") == ["Mô tả ticket chưa có mã sản phẩm (MSP) 6–8 chữ số.",
                                            "Mô tả ticket chưa có mã shop 5 chữ số."]  # one cause per sentence, named
    assert d["reply_action"] == "Nhờ anh/chị bổ sung mã sản phẩm (MSP) và mã shop vào mô tả ticket."
def test_missing_info_names_only_what_is_missing_and_what_was_read():
    d = _s03c(check_id="missing_info", sku="00001313", shop="8000", sku_valid=1, shop_valid=0)
    assert "sản phẩm" not in d["reply_result"] and "mã shop 5 chữ số" in d["reply_result"]
    assert d["reply_cause"] == "Mô tả ticket chưa có mã shop 5 chữ số (đọc được: 8000)."  # what the ticket had, so the requester sees why
    assert d["reply_action"] == "Nhờ anh/chị bổ sung mã shop vào mô tả ticket."
def test_read_failed_tells_the_monitor_not_the_requester_and_assigns_nobody():
    d = _s03c(check_id="read_failed", failure_text="tồn kho: bị từ chối; giao dịch book: hết thời gian chờ")
    assert d["reply_to"] == "monitor" and d["reply_greeting"] == ""  # no greeting ⇒ W1-04 writes it for the Monitor only
    assert d["reply_result"] == "Quy trình kiểm tra book chưa kết luận được MSP 00001313 tại shop 80006."
    assert d["reply_cause"] == "Chưa đọc được dữ liệu RSA — tồn kho: bị từ chối; giao dịch book: hết thời gian chờ."
    assert d["reply_action"].startswith("Monitor kiểm tra và xử lý") and "chạy lại" in d["reply_action"]
    assert "[~" not in " ".join(str(d[k]) for k in ("reply_result", "reply_cause", "reply_action"))  # the reporter is not tagged
    assert d["handoff_pl"] is None and d["handoff_assignee"] is None  # a system error is never put on a person (standard §3)
def test_read_failed_without_a_reason_still_gives_w1_04_a_cause():
    d = _s03c(check_id="read_failed", failure_text="")
    assert d["reply_cause"] == "Chưa đọc được dữ liệu RSA (không rõ lỗi nào)."  # W1-04 s01b_reply_check drops a run whose cause is empty
@pytest.mark.parametrize("check_id", BUSINESS)
def test_a_business_conclusion_has_no_w1_04_reply(check_id):
    d = _s03c(check_id=check_id)
    assert d["reply_to"] == ""
    assert [d[k] for k in ("reply_greeting", "reply_result", "reply_cause", "reply_action")] == ["", "", "", ""]
@pytest.mark.parametrize("check_id", CHASE)
def test_w1_04_is_never_given_an_empty_result_or_cause_or_a_jira_status_name(check_id):
    """Standard §5.2 (s01b_reply_check): result / cause empty ⇒ the run is dropped; a Jira status name ⇒ not sent."""
    d = _s03c(check_id=check_id, failure_text="giao dịch book: lỗi kết nối", sku="", shop="", sku_valid=0, shop_valid=0)
    for key in ("reply_result", "reply_cause", "reply_action", "reply_greeting"):
        assert not re.search(r"\b\d{1,2}\. [A-Z][a-z]", d[key]), (key, d[key])
    assert d["reply_result"].strip() and d["reply_cause"].strip()
def test_the_w1_04_hand_off_reads_the_reply_columns_of_the_derived_step():
    h = _steps(WF)["s03e_handoff_w104"]["params"]["handoff_inputs"]
    derived = {x["as"] for x in _steps(WF)["s03c_ticket_text"]["params"]["derivations"]}
    for key, col in (("result", "reply_result"), ("cause", "reply_cause"), ("requester_action", "reply_action"),
                     ("greeting", "reply_greeting")):
        assert h[key] == "${s03c_ticket_text.rows_derived.0." + col + "}" and col in derived
# ------------------------------------------------------------------------------- R-16: ams_required_fields
def _w1_rows() -> list[dict]:
    w1 = json.loads((ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(t for t in w1["tables"] if t["name"] == "ams_required_fields")["rows"]
def _workflow_regex(column: str) -> str:
    """The regex literal inside the workflow's own ``regex_extract`` (capture group dropped) — THE one pattern."""
    expr = next(x["expr"] for x in _steps(WF)["s00b_ticket_facts"]["params"]["derivations"] if x["as"] == column)
    literal = re.search(r"regex_extract\(col\['key'\], '(.+)', 1\)", expr).group(1).replace("\\\\", "\\")
    return literal.replace("(\\d{6,8})", "\\d{6,8}").replace("(\\d{5})", "\\d{5}")
def test_sr_24_01_has_the_two_required_rows_with_the_workflows_own_patterns():
    rows = {r["field"]: r for r in _w1_rows() if r["use_case"] == UC}
    assert set(rows) == {"sku", "shop"}
    assert rows["sku"]["pattern"] == _workflow_regex("sku_ticket") and rows["shop"]["pattern"] == _workflow_regex("shop_ticket")
    for r in rows.values():
        assert r["source"] == "text" and r["ask"].startswith("thiếu ") and r["label"]
@pytest.mark.parametrize(("case", "description", "complete"), [
    ("table_form", "|h3. +_*Mã shop*_+|80006|\r\n|h3. _*MSP*_|00001313|\r\n|h3. +_*Mô tả lỗi*_+|không thấy lệnh book|", 1),
    ("words", "MSP 00001313 bị book tại shop 80006 nhưng không thấy phiếu", 1),
    ("shop_missing", "MSP 00001313 bị book nhưng không thấy phiếu book", 0),
    ("msp_missing", "Mã shop 80006, không thấy phiếu book ở màn check book", 0),
    ("both_missing", "MSP bị book mà không thấy phiếu", 0),
    ("msp_nine_digits", "MSP 000013130 shop 80006", 0),
    ("msp_five_digits", "MSP 13130 shop 80006", 0),
    ("shop_four_digits", "MSP 00001313 shop 8000", 0),
])
def test_w1_01_and_the_workflow_give_the_same_verdict_on_the_same_ticket(lib, case, description, complete):
    """W1-01 branch B asks before the use case; the workflow's ``info_ok`` must agree, or one of them asks twice / never."""
    w1 = _run(lib, UC, text=description)["s03r_required"]["rows_derived"][0]
    own = _derive("s00b_ticket_facts", {
        "summary": "Ticket mẫu", "description": description, "created": "2026-11-15T18:54:01.000+0700",
        "created_iso": "2026-11-15T18:54:01.000+0700", "sku_input": "", "shop_input": "", "ticket_error": "",
        "monitor_email": "mon@example.com"})
    assert (int(w1["complete"]), int(own["info_ok"])) == (complete, complete), (case, w1["missing_text"])
    if not complete:
        assert w1["missing_text"], case  # W1-01 has a sentence to ask with (the row's ``ask``)
# ------------------------------------------------------------------------------- R-17: who made the booking
def test_every_booking_line_names_its_creator_by_code_only():
    d = _s02b(inv_items=_inv(40), bk_items=[
        {"transName": "Bán hàng đơn hàng", "transNum": "N1", "transType": 1, "quantity": 3,
         "createdDate": "2026-10-01T03:00:00.000+00:00", "createdBy": "E12345"},
        {"transName": "LCNB", "transNum": "N2", "transType": 5, "quantity": 9,
         "createdDate": "2026-10-02T03:00:00.000+00:00", "createdBy": "E67890"}])
    assert [line.endswith(s) for line, s in zip(d["txn_lines"], (", người tạo E12345", ", người tạo E67890"), strict=True)] == [True, True]
    assert "createdByName" not in json.dumps(_wf(), ensure_ascii=False)  # aegis cut the person's name; the workflow never asks for it
def test_a_line_without_a_creator_does_not_invent_one():
    d = _s02b(inv_items=_inv(40), bk_items=[{"transName": "LCNB", "transNum": "N2", "transType": 5, "quantity": 9,
                                              "createdDate": "2026-10-02T03:00:00.000+00:00"}])
    assert "người tạo" not in d["txn_lines"][0]
def test_the_conclusion_table_keeps_the_developer_only_for_the_orphan_book():
    rows = {r["conclusion"]: (r["pl"], r["assignee"]) for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == UC}
    assert rows["orphan_book"] == ("PL1.1", "105671") and rows["read_failed"] == ("", "")
# ------------------------------------------------------------------------------- R-15 on the golden engine (ci #2352: run_faults)
W104 = "outputs.s03e_handoff_w104.target_workflow"
def test_a_system_fault_on_the_read_holds_the_w1_04_hand_off_the_platform_decides_not_the_pack():
    """#2352: a 504 is a SYSTEM fault: the pack still concludes ``read_failed`` (and writes its reply), but the run is
    failed and the hand-off is held (tab «Chạy lỗi»). The decision is the platform's (``run_faults``), never the pack's."""
    from services.tests.test_ams_2205_sr2401_pack import _value
    cid = "e_read_failed_504_is_not_orphan"
    assert _value(cid, "outputs.s03a_detect.decisions.0.check_id") == "read_failed"
    assert _value(cid, "run.status") == "failed" and _value(cid, "steps.s03e_handoff_w104.status") == "failed"
    assert _value(cid, W104) is None and _value(cid, "steps.s03d_handoff.status") == "skipped"
def test_a_business_answer_on_the_stock_read_still_reaches_the_monitor_through_w1_04():
    from services.tests.test_ams_2205_sr2401_pack import _value
    cid = "j_business_answer_on_the_stock_read_still_reaches_the_monitor"
    assert _value(cid, "outputs.s03a_detect.decisions.0.check_id") == "read_failed"
    assert _value(cid, "run.status") == "succeeded"  # the source system ANSWERED (403): not a platform fault, nothing is held
    assert _value(cid, W104) == "wf_ams_w1_04" and _value(cid, "steps.s03d_handoff.status") == "skipped"
    assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.reply_greeting") in ("", None)  # the Monitor, not the reporter
    assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.handoff_assignee") is None  # nobody is assigned (standard §3)
def test_the_missing_info_cases_ask_the_requester_through_w1_04_and_never_through_w1_02():
    from services.tests.test_ams_2205_sr2401_pack import _value
    for cid in ("a_missing_msp_and_shop_asks_back", "g_shop_missing_asks_back_without_reading"):
        assert _value(cid, W104) == "wf_ams_w1_04" and _value(cid, "steps.s03d_handoff.status") == "skipped", cid
        assert _value(cid, "outputs.s03c_ticket_text.rows_derived.0.reply_greeting") == "Dear anh/chị nv.mau24,", cid
        assert _value(cid, "run.status") == "succeeded", cid
