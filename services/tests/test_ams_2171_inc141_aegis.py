"""#2171 (spec ams-inc-14-1-aegis) — wf_ams_inc_14_1 2.1.0 «hoàn tất đơn báo Thanh toán không thành công», LC / TADS.

AMS v02: ticket (shop, order code, error image — Bước 2.1) → RSA order (lc-rsa-order-read.getOrderHistory) → isPayment
(lc-payment-read.getPaymentHistory by the order's payment code), both as the ticket's Monitor → ONE rule table → ONE
hand-off to WF-W1-02 for every conclusion. Pinned:

* R-1 — read-only: no approval, no 'bấm Thanh toán' (check_order_payment / rsa-pharmacy gone), every MCP call a read;
* R-2 / R-12 — both aegis reads run as the Monitor (item_actor_sso); RSA's 403 = «không đọc được đơn» (#2190 R-20: it does
  not prove the order is missing — never «không tồn tại / khách đã ẩn đơn»), any other failed read stops the run;
* R-3 — the order code from «SO/Chứng từ» or «h3. SO» (a short SO such as 8662400 too), the shop from the ticket;
* R-4 — three rules in order order_not_found → paid → not_paid; no cause diagnosis;
* R-5 — the PL / team / label is table data (ams_inc_14_1_conclusions, 2.4.0), the person comes from W1 ams_team_pic (KhiemHT);
* R-7 — W1 binds the Monitor first (ams_use_case_fields monitor_only), the hand-off carries issue_key + Monitor;
* R-10 (Pha 3, Issue A) — ONE hand-off s03e to WF-W1-02 for every conclusion, business keys + reply_*; no direct
  WF-W1-04 hand-off; a conclusion without a PL keeps the ticket's status in W1-02 (#2393);
* R-11 (Issue B, owner U7 2026-11-25) — image + order code + shop are rows of W1 ams_required_fields (the W1-01 gate
  asks the requester once); the use case does not re-check them, and the rows read what s00b reads (one source);
* Issue C (not reproduced live 2026-11-25) — every key W1-01 hands over is declared by INC-14.1.

Offline: the shipped pack, the real ``derive_column`` op, the required-check skill and the golden file, no DB.
Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._ams_required_check import required_check
from services.tests._golden_fake_engine import compile_workflows, compiled_definition, run_golden
from services.tests.test_ams_2121_sr23_gapfix import _derive, _pack, _steps, _table

ROOT = Path(__file__).resolve().parents[2]
W1 = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, UC = "wf_ams_inc_14_1", "INC-14.1"
DECISION = "outputs.s03a_detect.decisions.0.check_id"
HANDOFF = "s03e_handoff"
IMAGE = [{"filename": "loi.png", "mime_type": "image/png"}]


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _w1(wf_id: str) -> dict:
    return next(w for w in json.loads(W1.read_text("utf-8"))["workflows"] if w["id"] == wf_id)


def _cases() -> dict[str, dict]:
    rows = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _gate(desc: str, summary: str = "", comments: list | None = None, attachments: list | None = None,
          provided: dict | None = None) -> dict:
    """The shared ``ams_ticket_required_check`` (W1-01 s03r_required = INC-14.1 s00r_required) on one ticket."""
    gate, = required_check([{"use_case": UC, "required": _w1_rows(), "summary": summary, "description": desc,
                             "comments": comments or [], "attachments": IMAGE if attachments is None else attachments,
                             "provided": provided or {}, "agent_comment_times": []}])
    return gate


def _ticket(desc: str, attachments: list | None = None, summary: str = "", comments: list | None = None) -> dict:
    """One s00b input row for a ticket with a Monitor: the key / rules come from the real s00r_required skill."""
    gate = _gate(desc, summary, comments, attachments)
    return {"key": gate["key"], "req_rules": gate["rules"], "text": gate["text"], "monitor_email": "m@mock.example",
            "attachments": IMAGE if attachments is None else attachments, "ticket_error": None, "typed": None,
            "issue_key": "TADS-9140", "monitor_reassign": None, "fields_card": None}  # #3028: block skipped (AUTO, or its guard not met)


def test_read_only_on_aegis_as_the_monitor():
    wf = _wf()
    # 2.2.1 (live 26/11): typed code through the W1 row, short reply, need-info back to the reporter;
    # 2.2.0: ghi chú cho team dự án = kết quả + lý do (#2496)
    # 2.4.0 (#2171, tester TADS-68689): the ticket's transfer pictures are read (jira-files, owner credential)
    # 2.4.0: đọc ảnh giao dịch trên ticket (jira-files, thông tin xác thực của chủ quy trình)
    assert wf["version"] == "2.5.0" and wf["status"] == "published"  # 2.5.0: Epic TADS-36578 + one reply when the picture is missing (#2171, tester 16/12); 2.4.4: monitor_seen (#3246); 2.3.2: skip_narrative (#3042); 2.3.1: reassign only with a card (#3028 review); 2.3.0: ams_ticket_fields block, Monitor card on a MANUAL run (#3028); 2.1.0: one W1-02 hand-off + W1 data gate (#2171 Pha 3); 2.0.5: + voucher_code (handoff_only, #2414); 2.0.3: #2259 (single_card)
    assert wf["definition"]["mcp_server_strategies"] == {
        "jira-files": "skill_owner_secret", "lc-payment-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso"}
    steps = wf["definition"]["steps"]
    assert not [s for s in steps if s.get("type") == "approval"]
    assert {s["skill_ref"]["skill_id"] for s in steps}.isdisjoint(
        {"mcp_rsa_check_order_payment", "mcp_rsa_get_order"})
    calls = [s for s in compiled_definition(_pack(), WF)["steps"] if s.get("activity") == "mcp_call"]
    got = {(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"]) for s in calls}
    # 2.3.0 (#3028): the shared ams_ticket_fields block re-reads the ticket with the runner's PAT (MANUAL only)
    # 2.3.0 (#3028): khối ams_ticket_fields đọc lại ticket bằng PAT của người chạy (chỉ lượt tay)
    assert got == {("jira", "jira_get_issue", "read"), ("lc-rsa-order-read", "getOrderHistory", "read"),
                   ("lc-payment-read", "getPaymentHistory", "read"),
                   ("jira-requester-read", "jira_get_issue", "read"),
                   ("jira-files", "jira_get_attachment", "read")}  # 2.4.0: the ticket's pictures / ảnh của ticket
    assert "rsa-pharmacy" not in {s["server_key"] for s in _pack()["mcp_servers"]}
    reads = _steps(WF)
    for sid in ("s01a_get_order_history", "s02a_get_payment_history"):
        assert reads[sid]["for_each"]["actor_from"].endswith(".monitor_email}"), sid


def test_three_rules_in_v02_order_and_no_own_completeness_check():
    rules = _steps(WF)["s03a_detect"]["params"]["rules"]
    # 2.4.0: paid_unrecorded (isPayment false, a matching transfer picture) before not_paid
    # 2.4.0: paid_unrecorded (isPayment false, ảnh giao dịch khớp) đứng trước not_paid
    assert [r["id"] for r in rules] == ["order_not_found", "paid", "paid_unrecorded", "not_paid"]
    on = {r["id"]: {(c["column"], c["value"]) for c in r["conditions"]} for r in rules}
    assert on["paid"] >= {("is_payment", 1), ("order_ok", 1)} and on["not_paid"] >= {("is_payment", 0)}
    assert on["paid_unrecorded"] == {("order_ok", 1), ("is_payment", 0), ("img_paid", 1)}
    assert ("img_paid", 0) in on["not_paid"]
    text = json.dumps(_wf(), ensure_ascii=False)
    assert "missing_info" not in text and "'complete'" not in text and ".complete" not in text


def test_ticket_facts_read_both_description_shapes_and_leave_the_required_data_to_w1():
    code = "99001000000000000001402"
    table, h3 = _derive(WF, "s00b_ticket_facts", [
        _ticket(f"||*SO/Chứng từ*|{code}|\n||*Shop*|99001|"),
        _ticket(f"h3. SO\n{code}\nh3. Shop\n99001")])
    for row in (table, h3):
        assert (row["code"], row["shop"], row["go"]) == (code, "99001", 1)
    # a short SO and no image: the W1 gate owns the image, the use case looks the order up (owner U7)
    short, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n||*Shop*|80006|", [])])
    assert (short["code"], short["shop"], short["go"]) == ("8662400", "80006", 1)
    assert short["lookup"] == [{"order_code": "8662400", "monitor_email": "m@mock.example"}]
    assert "missing" not in short and "complete" not in short
    none, = _derive(WF, "s00b_ticket_facts", [_ticket("Shop báo lỗi thanh toán")])
    assert (none["code_valid"], none["go"], none["lookup"]) == (0, 0, [])


def test_every_conclusion_goes_through_one_w1_02_hand_off():
    steps = _steps(WF)
    assert "s03f_handoff" not in steps
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    # #3028: + the intake block's Monitor card (MANUAL only) / + phiếu gắn Monitor của khối tiếp nhận
    assert [s["id"] for s in hand] == ["ib_fields_handoff", HANDOFF]
    p = steps[HANDOFF]["params"]
    assert steps[HANDOFF]["guard"].startswith("s03b_conclusion.rows_mapped.0.check_id and (")  # every check_id
    assert (p["target_workflow"], p["item_key"], p["single_card"]) == ("wf_ams_w1_02", "${issue_key}:conclusion", True)
    # #3042: no W1-02 model summary before the note (it restated the requester as fact, TADS-68665)
    # #3042: không để W1-02 viết đoạn tóm tắt trước ghi chú (chép lời requester thành khẳng định)
    assert p["handoff_inputs"]["skip_narrative"] is True
    assert p["business_keys"] == ["assignee_team", "pl", "monitor", "reply_cause", "reply_result", "assignee",
                                  "confirmed"]
    assert {"assignee_team", "labels", "pl", "evidence_files", "ticket_note", "monitor",
            "reply_result", "reply_cause", "reply_action", "assignee", "confirmed"} <= set(p["handoff_inputs"])
    table = _table("ams_inc_14_1_conclusions")
    # 2.4.0 (owner 14/12, plan a): s03b reads INC-14.1's own table; paid_unrecorded goes to team Payment like
    # paid; ams_w2_conclusions is left as it was / s03b tra bảng riêng của INC-14.1, bảng chung không đổi
    assert _steps(WF)["s03b_conclusion"]["inputs"]["reference"] == "${table.ams_inc_14_1_conclusions}"
    assert [(r["use_case"], r["project"], r["conclusion"], r["pl"], r["team"], r["labels"], r["epic"])
            for r in table["rows"]] == [
        (UC, "TADS", "paid", "PL1.1", "payment", ["PayNT"], "TADS-36578"),
        (UC, "TADS", "paid_unrecorded", "PL1.1", "payment", ["PayNT"], "TADS-36578")]
    assert p["handoff_inputs"]["epic"] == "${s03b_conclusion.rows_mapped.0.epic?}"
    shared = _table("ams_w2_conclusions")
    assert {c["name"]: c["type"] for c in table["columns"]} == {c["name"]: c["type"] for c in shared["columns"]}
    assert not any(r["use_case"] == UC and r["conclusion"] == "paid_unrecorded" for r in shared["rows"])
    w1 = json.loads(W1.read_text("utf-8"))
    pic = next(t for t in w1["tables"] if t["name"] == "ams_team_pic")["rows"]
    assert {r["assignee"] for r in pic if (r["project"], r["team"]) == ("TADS", "payment")} == {"KhiemHT"}
    fields = next(t for t in w1["tables"] if t["name"] == "ams_use_case_fields")
    assert any(r["use_case"] == UC and r["project"] == "TADS" and r["monitor_only"] for r in fields["rows"])


def _handoffs(tmp_path: Path, monkeypatch) -> tuple[int, dict]:
    """``(scorer exit, {case id: (run, resolved s03e hand-off inputs | None)})`` — the golden, fake engine
    (2.4.0: with the picture doubles / kèm bản giả đọc ảnh)."""
    from services.runtime.executor import _resolve_value
    from services.tests._w2_inc032_doubles import doubles
    from services.tests._w2_inc141_doubles import doubles as picture_doubles

    code, _scores, engine = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                       compile_workflows(_pack(), "long_chau"), tenant="long_chau",
                                       **{**doubles(monkeypatch, WF), **picture_doubles(monkeypatch)})
    out = {}
    for cid, (run_id, state) in zip(_cases(), engine._state.items(), strict=True):
        run = engine.runs[run_id]
        step = next(s for s in state["compiled"].definition["steps"] if s["id"] == HANDOFF)
        sent = any(s["step_id"] == HANDOFF and s["status"] == "succeeded" for s in run["steps"])
        out[cid] = (run, _resolve_value(step["inputs"], state["vars"], fail_loud=True)["inputs"]
                    if sent else None)
    return code, out


def test_the_real_hand_off_matches_w1_02_and_keeps_the_status_without_a_pl(tmp_path, monkeypatch):
    """The payload of each golden run against W1-02's declared inputs (both sides of the seam)."""
    from services.runtime.triggers.targets import check_declared_inputs

    code, runs = _handoffs(tmp_path, monkeypatch)
    assert code == 0
    w1_02 = _w1("wf_ams_w1_02")["definition"]
    sent = {cid: payload for cid, (_run, payload) in runs.items() if payload is not None}
    assert set(runs) - set(sent) == {"d_no_order_code_stops_for_ams", "h_no_monitor", "i_payment_unreadable",
                                     "n_typed_ticket_key_stops", "o_no_monitor_open_opens_monitor_card",
                                     "p_monitor_outside_ams_open_reassigns"}  # o / p: Monitor card only (#3028)
    for cid, hand in sent.items():
        check_declared_inputs(w1_02, hand)
        assert hand["monitor"] == "MonitorMau14", cid  # the ticket's Monitor (golden jira record)
        want = _cases()[cid]["expect"]["decisions"]
        if want[DECISION] in ("paid", "paid_unrecorded"):  # the table's PL (a manual PL wins) · team payment · PayNT
            pl = want["outputs.s03d_ticket_text.rows_derived.0.handoff_pl"]
            assert (hand["pl"], hand["assignee_team"], hand["labels"]) == (pl, "payment", ["PayNT"]), cid
            assert hand["reply_result"] == hand["reply_cause"] == "", cid  # AMS wording pending (OQ)
            # 2.4.0: paid_unrecorded comments with the AMS template #5 (team_comment); paid keeps the note
            # 2.4.0: paid_unrecorded comment theo câu mẫu AMS #5; paid giữ ghi chú như cũ
            if want[DECISION] == "paid_unrecorded":
                assert hand["team_comment"].startswith(
                    "Nhờ team dự án của {assignee} kiểm tra và xử lý giúp AMS case này ạ.\n"), cid
                assert "Dear" not in hand["team_comment"] and "s02" not in hand["team_comment"], cid
            else:
                assert hand["team_comment"] == "", cid
        else:  # no PL / team / label ⇒ W1-02 uc_unassigned keeps the status (#2393), then W1-04 replies
            assert (hand["pl"], hand["assignee_team"], hand["labels"]) == (None, None, None), cid
            assert hand["reply_result"] and hand["reply_cause"] and hand["reply_action"], cid
    # #2494: owner 2026-11-26 uses a structured flag; absent on these producers means keep status.
    reply = {s["id"]: s for s in w1_02["steps"]}["s08_reply_handoff"]["params"]["handoff_inputs"]
    from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars
    assert (reply["result"], reply["cause"]) == ("${reply_result?}", "${reply_cause?}")
    assert _resolve(reply["keep_status"], _run_vars(pl="")) is True


def test_rsa_403_reads_as_unreadable_never_as_a_missing_order(tmp_path, monkeypatch):
    _code, runs = _handoffs(tmp_path, monkeypatch)
    hand = runs["f_rsa_403_not_found"][1]
    words = hand["reply_result"] + " " + hand["reply_cause"] + " " + hand["ticket_note"]
    # 2.1.1 (owner, live TADS-67659): the owner's three sentences, W1-04's «Kết quả / Nguyên nhân» + the action
    assert hand["reply_result"] == "AMS chưa kiểm được thanh toán của đơn 99001000000000000002209 (shop 99001)."
    assert hand["reply_cause"] == "AMS chưa xem được đơn này trên RSA."
    assert hand["reply_action"] == ("Nhờ anh chị kiểm tra lại số đơn trên ticket; nếu số đơn đúng, anh chị phản hồi "
                                    "để AMS kiểm tiếp.")
    assert "không đọc được đơn" in hand["ticket_note"]
    assert "không tồn tại" not in words and "ẩn đơn" not in words and "không tìm thấy" not in words
    # review Pha 4 P3-3: an order that WAS read but belongs to another shop is «khác shop», never «chưa xem được»
    other = runs["g_shop_differs"][1]
    assert other["reply_cause"] == "Đơn này trên RSA thuộc shop 99002, khác shop trên ticket."
    assert "chưa xem được" not in other["reply_cause"] and "không khớp" in other["ticket_note"]
    assert "mã shop" in other["reply_action"] and "nếu số đơn đúng" not in other["reply_action"]


def test_a_paid_conclusion_without_a_table_row_or_a_pl_stops_with_the_reason():
    """Review Pha 4 P3-5 (as INC-08.1 s03h / SR-22.1 s03e): no row ⇒ no silent hand-off without PL / team."""
    from services.runtime.specs.guard import eval_guard_strict

    step = _steps(WF)[HANDOFF]

    def go(check_id, conclusion=None, pl=None):
        row = {"check_id": check_id, "conclusion": conclusion}
        return eval_guard_strict(step["guard"], {"s03b_conclusion": {"rows_mapped": [row]}, "pl": pl},
                                 raise_with=AssertionError)
    assert go("paid", "paid") and go("paid", None, "PL1.9") and go("not_paid") and go("order_not_found")
    assert not go("paid")
    # 2.4.0: paid_unrecorded also needs its table row (or a manual PL) / paid_unrecorded cũng cần dòng bảng
    assert go("paid_unrecorded", "paid_unrecorded") and go("paid_unrecorded", None, "PL1.9")
    assert not go("paid_unrecorded")
    case, = step["degrade_when_skipped"]["cases"]
    assert "ams_inc_14_1_conclusions" in case["reason"] and "'paid_unrecorded'" in case["when"]


def test_golden_covers_each_conclusion_and_the_stops():
    absent = {"$present": False}
    got = {cid: (c["expect"]["decisions"].get(DECISION, absent), c["expect"]["decisions"]["run.status"])
           for cid, c in _cases().items()}
    assert {v[0] for v in got.values() if v[0] != absent} == {"order_not_found", "paid", "paid_unrecorded",
                                                               "not_paid"}
    assert got["f_rsa_403_not_found"] == ("order_not_found", "succeeded")  # #2190 R-20: RSA 403, not readable
    for cid in ("h_no_monitor", "d_no_order_code_stops_for_ams", "n_typed_ticket_key_stops"):
        stop = _cases()[cid]["expect"]["decisions"]
        assert got[cid] == (absent, "degraded"), cid
        assert (stop["steps.s03e_handoff.status"], stop["writes"], stop["calls.lc-rsa-order-read.getOrderHistory"]) == (
            "skipped", 0, 0), cid
    assert "Ticket chưa có số đơn" in _cases()["d_no_order_code_stops_for_ams"]["expect"]["decisions"]["run.error"]
    # no image on the ticket: the use case does not re-check it, it concludes as usual
    assert got["c_no_image_left_to_the_w1_gate"] == ("paid", "succeeded")
    for c in _cases().values():
        assert not [k for k in c["expect"]["decisions"] if "s03f_handoff" in k], c["id"]


def test_ticket_facts_edge_shapes():
    """Review pass 1: shop with Jira inline markup, no phone cut into a shop, a word in the SO cell, unread ticket."""
    markup, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n|h3. _*Shop*_|30757|")])
    assert (markup["shop"], markup["go"]) == ("30757", 1)
    phone, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n||*Shop*|1900123456|")])
    assert phone["shop"] == ""
    word, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|Khongco|\n||*Shop*|80006|\n99001000000000000001402")])
    assert (word["code"], word["go"]) == ("99001000000000000001402", 1)
    row = _ticket("", [])
    row.update(monitor_email="", ticket_error="http_404")
    bad, = _derive(WF, "s00b_ticket_facts", [row])
    assert (bad["go"], bad["ticket_unread"], bad["lookup"]) == (0, 1, [])


def _check_row(**kw) -> dict:
    """One s02b input row for a readable, matching order / Một dòng đầu vào s02b cho đơn đọc được, khớp shop."""
    row = {"order_found": 1, "shop_match": 1, "order_is_payment": None, "payment_code": "PC-1",
           "pay_lines": [], "total": 250000, "total_bill": None, "pay_status": "succeeded", "hist_is_payment": True,
           "real_amount": 250000, "qr": [], "transfers": []}
    row.update(kw)
    return row


def test_the_amount_due_is_the_total_after_discount():
    """2.4.0 (tester TADS-68689): RSA total 30.000, discount 2.000, totalBill 28.000 ⇒ the amount due is totalBill;
    no totalBill ⇒ total. Red when reverted: «tổng đơn 30000đ, còn thiếu 30000đ»."""
    row, = _derive(WF, "s02b_check", [_check_row(total=30000, total_bill=28000, real_amount=0, hist_is_payment=False)])
    assert row["amount_text"] == "đã thu 0đ / tổng đơn 28000đ, còn thiếu 28000đ"
    old, = _derive(WF, "s02b_check", [_check_row(total=30000, real_amount=0, hist_is_payment=False)])
    assert old["amount_text"] == "đã thu 0đ / tổng đơn 30000đ, còn thiếu 30000đ"
    facts, = _derive(WF, "s01b_order_facts", [{**ORDER_ROW, "total": 30000, "total_bill": 28000}])
    assert "tổng đơn 28000đ" in facts["order_sentence"] and "30000" not in facts["order_sentence"]


def test_ispayment_only_from_a_real_boolean_and_never_silent():
    """Review pass 1: a non-boolean isPayment never becomes «not paid»; no isPayment at all ⇒ -1 ⇒ s03a stops loud."""
    ok, = _derive(WF, "s02b_check", [_check_row()])
    assert (ok["is_payment"], ok["ready"]) == (1, 1)
    text, = _derive(WF, "s02b_check", [_check_row(hist_is_payment="true")])  # string from a drifting connector
    assert (text["is_payment"], text["ready"]) == (-1, 0)
    none, = _derive(WF, "s02b_check", [_check_row(hist_is_payment=None, pay_status="failed")])
    assert (none["is_payment"], none["ready"]) == (-1, 0)
    over, = _derive(WF, "s02b_check", [_check_row(real_amount=300000)])  # overpaid: no negative «còn thiếu»
    assert "còn thiếu 0đ" in over["amount_text"]
    steps = _steps(WF)
    assert steps["s03a_detect"]["guard"].endswith(".ready == 1")
    assert steps["s03a_detect"]["degrade_when_skipped"]["cases"][0]["when"].endswith(".ready == 0")


ORDER_ROW = {"order_code": "8662400", "ticket_shop": "80006", "monitor_email": "m@x", "found_code": "8662400",
             "item_status": "succeeded", "item_reason": None, "item_code": None, "status": 1,
             "status_name": "Confirmed", "shop_code": None, "total": 1000, "total_bill": None,
             "payment": {"paymentCode": "PC-1"}}


def test_order_sentence_never_borrows_the_ticket_shop():
    """Review pass 1: RSA without a shop code ⇒ the sentence says so, it does not print the ticket's shop as RSA's."""
    row, = _derive(WF, "s01b_order_facts", [ORDER_ROW])
    assert "shop 80006" not in row["order_sentence"] and "không có mã shop" in row["order_sentence"]


def test_a_ticket_without_a_shop_is_not_compared_never_a_mismatch():
    """2.1.0: the shop is a W1 gate row, so a manual run without one must not conclude «đơn không khớp shop»."""
    row, = _derive(WF, "s01b_order_facts", [{**ORDER_ROW, "ticket_shop": "", "shop_code": "80006"}])
    assert row["shop_match"] == 1 and "ticket chưa ghi shop, chưa đối chiếu" in row["order_sentence"]
    other, = _derive(WF, "s01b_order_facts", [{**ORDER_ROW, "ticket_shop": "80007", "shop_code": "80006"}])
    assert other["shop_match"] == 0 and "không khớp" in other["order_sentence"]


def test_a_rsa_403_sentence_says_unreadable():
    row, = _derive(WF, "s01b_order_facts", [{**ORDER_ROW, "item_status": "failed", "item_reason": "not_permitted",
                                             "item_code": "upstream_forbidden", "found_code": None}])
    assert (row["rsa_refused"], row["lookup_failed"], row["order_found"]) == (1, 0, 0)
    assert "không đọc được đơn" in row["order_sentence"] and "không tồn tại" not in row["order_sentence"]


# ── Issue B: the W1 required-data rows (owner U7 2026-11-25) read what s00b reads ────────────────────────

def _w1_rows() -> list[dict]:
    table = next(t for t in json.loads(W1.read_text("utf-8"))["tables"] if t["name"] == "ams_required_fields")
    return table["rows"]


def test_w1_asks_for_the_image_the_order_code_and_the_shop():
    rows = {r["field"]: r for r in _w1_rows() if r["use_case"] == UC}
    assert sorted(rows) == ["image", "order_code", "shop"]
    assert (rows["image"]["source"], rows["order_code"]["source"], rows["shop"]["source"]) == (
        "image_attachment", "text", "text")
    assert all(r["ask"] for r in rows.values()) and all(len(r["pattern"]) <= 200 for r in rows.values())


MONITOR_NOTE = [{"author": "Monitor AMS", "body": "Mã đơn 99001000000000000001402, shop 80006"}]

#: ``(description, the order code s00b reads, the shop s00b reads)`` — every shape the W1-01 gate and the use case
#: must read alike (review Pha 4 lượt 3 P2-a: markup / next-line / dash / table shapes; P2-b: a natural reply).
READ = [
    ("*SO/Chứng từ:* 8662400\nShop: 80006", "8662400", "80006"),
    ("SO/Chứng từ:\n8662400\nCửa hàng:\n80006", "8662400", "80006"),                       # P3-d: value next line
    ("SO/Chứng từ - 8662400, shop 80006", "8662400", "80006"),
    ("SO/Chứng từ: *8662400*", "8662400", ""),
    ("SO/Chứng từ: #8662400", "8662400", ""),
    ("SO/Chứng từ: {{8662400}}", "8662400", ""),
    ("SO/Chứng từ: [8662400|https://rsa.example/8662400]", "8662400", ""),
    ("| SO | 8662400 |\n| Shop | 80006 |", "8662400", "80006"),
    ("||SO||8662400||\n||Shop||80006||", "8662400", "80006"),
    ("*SO* 8662400", "8662400", ""),
    ("h3. *SO*\n8662400\nh3. *Shop*\n80006", "8662400", "80006"),
    ("SO 8662400", "8662400", ""),                                                           # P2-b
    ("SO: 8662400", "8662400", ""),
    ("Số SO: 8662400", "8662400", ""),
    ("Mã đơn: 8662400", "8662400", ""),
    ("Mã đơn hàng: 8662400", "8662400", ""),
    ("Shop 80006, SO 8662400, mã đơn 99001000000000000001402", "8662400", "80006"),        # the SO label first
    ("|*Số*|0901234567|", "", ""),                                                           # a phone is never an SO
    ("Số điện thoại: 0901234567, số tiền 150000", "", ""),
    ("Mã đơn vị: 1234, số lượng 2", "", ""),
    # review Pass 4 F1: the folded word «số» ("number") is not the SO label outside a line start / cell / «, ; (»
    ("Ticket số 67595, shop 80006", "", "80006"),
    ("Đơn 99001000000000000001402 lỗi, hoá đơn số 0012345", "99001000000000000001402", ""),
    ("Gọi tổng đài số 18006928 không được", "", ""),
    ("Địa chỉ: số 1234 Nguyễn Trãi", "", ""),
    ("Số 2026", "", ""),
    ("SO 8662400, hoá đơn số 0012345", "8662400", ""),
    ("Shop 80006 (SO 8662400)", "8662400", "80006"),
    ("h3. SO\n8662400", "8662400", ""),
    # F2: a dash between label and value is a separator, never part of the code
    ("SO-8662400", "8662400", ""),
    ("Mã đơn-8662400", "8662400", ""),
    # F3: a phone with separators or +84 is not an SO
    ("Số: 0901 234 567", "", ""),
    ("Số: 0901.234.567", "", ""),
    ("Số: +84901234567", "", ""),
    # F4: the code keeps the ticket's letter case (the key is lowercased)
    ("SO: LC8662400", "LC8662400", ""),
    # review Pass 5 N1: the natural replies to «thiếu mã đơn hàng (số SO…)» are read on both sides
    ("Thông tin: SO 8662400", "8662400", ""),
    ("Thông tin:\nSO 8662400", "8662400", ""),
    ("Mã đơn hàng: SO 8662400", "8662400", ""),
    ("Mã đơn hàng:\nSO 8662400", "8662400", ""),
    ("Shop báo lỗi. SO 8662400", "8662400", ""),
    ("Shop 80006 - SO 8662400", "8662400", "80006"),
    # review Pass 6 P5-1 (precision first: a wrong code looks up the wrong order, a missing one is asked again):
    # a bare «đơn» is not a label — order amounts, waybills and «dọn» stay out; «Đơn số …» is asked again (AD-18)
    ("Tổng đơn hàng 350000, mã 99001000000000000001402", "99001000000000000001402", ""),
    ("Tổng tiền đơn hàng: 1500000", "", ""),
    ("Giá trị đơn hàng 350000 đã chuyển khoản", "", ""),
    ("Đơn 1234567 báo thanh toán không thành công", "", ""),
    ("Vận đơn 123456789 đang giao", "", ""),
    ("Đơn số 8662400", "", ""),
    ("Shop 80006, đơn 8662400, mã đơn 99001000000000000001402", "99001000000000000001402", "80006"),
    ("Hoá đơn 1234567 của khách", "", ""),
    ("Đơn vị 123456, đơn giá 150000", "", ""),
    # N2: an over-long token is not a code (never a crash); N6: a numeric suffix stays on the code
    ("SO: " + "a" * 190 + "1", "", ""),
    ("SO: 8662400-01", "8662400-01", ""),
]


@pytest.mark.parametrize(("desc", "summary", "comments"), [(d, "", None) for d in [
    "||*SO/Chứng từ*|8662400|\n||*Shop*|80006|",                      # short SO (TADS-67594 shape)
    "||*SO*|8662400|\n||*Shop*|80006|",
    "h3. SO\n99001000000000000001402\nh3. Shop\n99001",
    "||*SO/Chứng từ*|8662400|\n|h3. _*Shop*_|30757|",
    "||*SO/Chứng từ*|8662400|\n||*Shop*|1900123456|",                 # a phone is not a shop
    "||*SO/Chứng từ*|Khongco|\n||*Shop*|80006|\n99001000000000000001402",
    "||*SO/Chứng từ*|Khongco|\n||*Shop*|80006|",
    "Số 0901234567 của khách\nshop 80006",                              # «Số» + a phone is not an SO
    "Số đơn: 8662400, nhà thuốc 80006",
    "Shop báo thanh toán không thành công",                             # TADS-67595 shape
    "Dear anh/chị,\n- thiếu mã đơn hàng (số SO/Chứng từ hoặc mã đơn 23 chữ số)\n- thiếu mã shop",  # the ask itself
    # review Pha 4 P2-1: «Số» folds to «so» — a «h3. Số …» heading is not the SO label; a plain SO/Chứng từ cell is
    "h3. Số điện thoại\n0912345678\nh3. Shop\n80006",
    "h3. Số đơn hàng\n8662400\nh3. Shop\n80006",
    "|SO/Chứng từ|8662400|\n|Shop|80006|",
    "SO/Chứng từ: 8662400\nShop: 80006",
    "h3. SO/Chứng từ\n\n8662400\nh3. Shop\n\n80006",
    "||*Shop*|80006||*SO/Chứng từ*|8662400|",                          # P2-2: two cells on one row
] + [d for d, _code, _shop in READ]] + [
    # review Pha 4 P2-2: both sides read the same text — summary, description, every comment
    ("Shop báo lỗi thanh toán", "[AI TEST] đơn 99001000000000000001402 shop 80006", None),
    ("Shop báo lỗi thanh toán", "", MONITOR_NOTE),
])
def test_the_w1_gate_and_the_use_case_agree_on_what_the_ticket_names(desc, summary, comments):
    """One source (lesson #2398): present at the W1-01 gate ⇔ s00b reads a value from the same ticket."""
    gate = _gate(desc, summary, comments)
    facts, = _derive(WF, "s00b_ticket_facts", [_ticket(desc, summary=summary, comments=comments)])
    missing = gate["missing_list"]
    assert (not any("mã đơn" in m for m in missing)) is bool(facts["code_valid"]), (missing, facts["code"])
    assert ("mã shop" not in missing) is bool(facts["shop"]), (missing, facts["shop"])


@pytest.mark.parametrize(("desc", "code", "shop"), READ)
def test_s00b_reads_the_value_the_gate_row_names(desc, code, shop):
    facts, = _derive(WF, "s00b_ticket_facts", [_ticket(desc)])
    assert (facts["code"], facts["shop"]) == (code, shop)


def test_s00b_reads_with_the_w1_rows_on_the_shared_key_and_no_pattern_of_its_own():
    """Pha 4 lượt 3: ONE text (s00r_required, khuôn SR-22.1 / INC-21.1) and ONE pattern (the table row)."""
    steps = _steps(WF)
    req, ledger = steps["s00r_required"], steps["s00r_required_agent_comments"]
    assert (req["skill_ref"], ledger["skill_ref"]) == ({"skill_id": "ams_ticket_required_check", "version": "1.2.0"},
                                                      {"skill_id": "ticket_agent_comments", "version": "1.0.0"})
    row = req["inputs"]["rows"][0]
    assert (row["use_case"], row["required"], row["provided"]) == (
        UC, "${table.ams_required_fields}", {"order_code": "${order_code?}"})
    assert row["agent_comment_times"] == "${s00r_required_agent_comments.rows}"
    s00b = steps["s00b_ticket_facts"]
    assert "s00r_required" in s00b["depends_on"]
    assert s00b["inputs"]["rows"][0]["key"] == "${s00r_required.rows_derived.0.key}"
    assert set(s00b["inputs"]["rows"][0]) >= {"key", "req_rules"} and "description" not in s00b["inputs"]["rows"][0]
    exprs = " ".join(d["expr"] for d in s00b["params"]["derivations"])
    # 2.1.1: the typed code alone is folded — the W1 row is written for the folded key (review P1-1)
    assert exprs.count("fold_text") == 1 and "'so ' + fold_text(col['typed_raw'])" in exprs
    assert "chung" not in exprs and "shop|" not in exprs  # no own label pattern
    # a table without exactly one order_code / shop row of INC-14.1 fails loud, never «no code»
    bad = _ticket("SO 8662400")
    bad["req_rules"] = [r for r in bad["req_rules"] if r["field"] != "order_code"]
    with pytest.raises(Exception, match="mã đơn hàng"):
        _derive(WF, "s00b_ticket_facts", [bad])


def test_a_platform_comment_is_not_read_as_the_requester_s_order_code():
    """P3-c: the shared skill drops a comment the platform wrote (its UTC time is in the ledger)."""
    jira, ledger = "2026-11-25T15:00:00.123+0700", "2026-11-25T08:00:00.123000Z"  # Jira's time · the ledger's UTC
    gate, = required_check([{"use_case": UC, "required": _w1_rows(), "summary": "", "description": "shop 80006",
                             "comments": [{"body": "Mã đơn 99001000000000000001402", "created": jira}],
                             "attachments": IMAGE, "provided": {}, "agent_comment_times": [{"created": ledger}]}])
    row = {"key": gate["key"], "req_rules": gate["rules"], "text": gate["text"], "monitor_email": "m@mock.example",
           "attachments": IMAGE,
           "ticket_error": None, "typed": None, "issue_key": "TADS-9140",
           "monitor_reassign": None, "fields_card": None}  # #3028: block skipped (AUTO, or its guard not met)
    facts, = _derive(WF, "s00b_ticket_facts", [row])
    assert (facts["code"], facts["go"]) == ("", 0) and any("mã đơn" in m for m in gate["missing_list"])


def test_a_code_w1_01_already_read_counts_as_present():
    gate = _gate("shop 80006", provided={"order_code": "8662400"})
    assert gate["complete"] == 1, gate["missing_list"]


# ── Issue C (not reproduced on W1-01 1.61.0 → INC-14.1 2.0.6, 2026-11-25): one pin ───────────────────────

def test_every_key_w1_01_hands_over_is_declared_by_inc_14_1():
    from services.runtime.triggers.targets import check_declared_inputs

    action = {s["id"]: s for s in _w1("wf_ams_w1_01")["definition"]["steps"]}["s07c_action"]["params"]
    assert WF in action["allowed_targets"]
    declared = {i["name"]: str(i["type"][0] if isinstance(i.get("type"), list) else i.get("type") or "")
                for i in _wf()["definition"]["inputs"]}
    sample = {"object": {}, "array": [], "boolean": True, "integer": 1, "number": 1}
    check_declared_inputs(_wf()["definition"], {  # an undeclared key (2026-11-19: voucher_code) refuses
        k: sample.get(declared.get(k, ""), "x") for k in action["handoff_inputs"]})


# ── #2496 (2026-11-26): the note for the project team carries no request; the reply is unchanged ─────────

#: one case per reply / hand-off branch: (check_id, s01a item, s01a report, s02a item)
INC141_CASES = {
    "paid": ("paid", {"orderCode": "8662400", "shopCode": "80006", "payment": {"paymentCode": "PC-1"}},
             {"status": "succeeded"}, {"isPayment": True, "totalRealAmount": 1000000}),
    "not_paid": ("not_paid", {"orderCode": "8662400", "shopCode": "80006", "payment": {"paymentCode": "PC-1"}},
                 {"status": "succeeded"}, {"isPayment": False, "totalRealAmount": 0}),
    "order_missing": ("order_not_found", {}, {"status": "succeeded"}, {}),
    "order_refused": ("order_not_found", {}, {"status": "failed", "reason": "not_permitted",
                                              "code": "upstream_forbidden"}, {}),
    "shop_differs": ("order_not_found", {"orderCode": "8662400", "shopCode": "80007",
                                         "payment": {"paymentCode": "PC-1"}}, {"status": "succeeded"}, {}),
}


def inc141_note(p: dict, case: str) -> dict:
    """s01b → s02b → s03d of pack ``p`` through their real bindings for one ``INC141_CASES`` case."""
    from services.runtime.executor import _resolve_value
    from services.tests.test_ams_2498_inc211_sku_tokens import steps
    from services.tests.test_s3_w2_inc211 import _derive as derive

    check_id, item, report, pay = INC141_CASES[case]
    st = steps(p, WF)
    rules = {r["id"]: r["reason"] for r in st["s03a_detect"]["params"]["rules"]}
    row = next((r for r in next(t for t in p["tables"] if t["name"] == "ams_inc_14_1_conclusions")["rows"]
                if (r["use_case"], r["conclusion"]) == (UC, check_id)), {})
    vars_ = {"s00b_ticket_facts": {"rows_derived": [{"code": "8662400", "shop": "80006", "monitor_email": "m@x"}]},
             "s01a_get_order_history": {"items": [{"orderStatus": 1, "orderStatusName": "Confirmed",
                                                   "total": 1000000, **item}] if item else [], "report": [report]},
             "s02a_get_payment_history": {"items": [{"qr": [], "transfers": [], **pay}] if pay else [],
                                          "report": [{"status": "succeeded"}] if pay else []},
             "s03b_conclusion": {"rows_mapped": [{"check_id": check_id, "reason": rules[check_id],
                                                  "pl": row.get("pl"), "team": row.get("team")}]},
             "s03c_evidence": {"report": {}}, "s00a_jira_get_issue": {"issuetype": "Incident"},
             "issue_key": "TADS-3", "run_id": "run_x", "pl": None}
    for sid in ("s01b_order_facts", "s02b_check", "s03d_ticket_text"):
        got = derive(st[sid]["params"], _resolve_value(st[sid]["inputs"], vars_, fail_loud=True)["rows"][0])
        vars_[sid] = {"rows_derived": [got]}
    return got


def inc141_notes() -> list[tuple[str, str]]:
    from services.tests.test_ams_2498_inc211_sku_tokens import pack

    p = pack()
    return [(f"INC-14.1 {case}", inc141_note(p, case)["ticket_note"]) for case in INC141_CASES]


#: 2.2.1 (#2171, live 26/11, owner approved 2026-11-26): the short Requester replies; paid has none (AD-16)
CI_REPLIES_14 = {
    "paid": ("", "", "", "PL1.1"),
    "not_paid": ("Đơn 8662400: đã thu 0đ / tổng đơn 1000000đ, còn thiếu 1000000đ.",
                 "Hệ thống chưa nhận đủ tiền nên chưa cho hoàn tất đơn.",
                 "Nhờ shop kiểm tra giao dịch của khách (QR / chuyển khoản / thẻ), thu đủ tiền rồi bấm hoàn tất lại; "
                 "nếu khách đã trả thì gửi ảnh giao dịch thành công lên ticket.", None),
    "order_missing": ("AMS chưa kiểm được thanh toán của đơn 8662400 (shop 80006).",
                      "AMS chưa xem được đơn này trên RSA.",
                      "Nhờ anh chị kiểm tra lại số đơn trên ticket; nếu số đơn đúng, anh chị phản hồi để AMS kiểm tiếp.",
                      None),
    "order_refused": ("AMS chưa kiểm được thanh toán của đơn 8662400 (shop 80006).",
                      "AMS chưa xem được đơn này trên RSA.",
                      "Nhờ anh chị kiểm tra lại số đơn trên ticket; nếu số đơn đúng, anh chị phản hồi để AMS kiểm tiếp.",
                      None),
    "shop_differs": ("AMS chưa kiểm được thanh toán của đơn 8662400 (shop 80006).",
                     "Đơn này trên RSA thuộc shop 80007, khác shop trên ticket.",
                     "Nhờ anh chị kiểm tra lại số đơn và mã shop trên ticket rồi phản hồi lại.", None),
}


@pytest.mark.parametrize("case", list(INC141_CASES))
def test_the_note_drops_the_request_and_the_reply_is_the_approved_text(case):
    from services.tests.test_ams_2498_inc211_sku_tokens import pack

    new = inc141_note(pack(), case)
    assert tuple(new[k] for k in ("reply_result", "reply_cause", "reply_action", "handoff_pl")) == (
        CI_REPLIES_14[case])
    note = new["ticket_note"]
    assert "nhờ" not in note.lower() and "Chuyển" not in note and "RSA" not in note, note
    assert note.split("\n")[-1].startswith("Kết luận: "), note
    if new["handoff_pl"]:  # the PL goes to Jira through W1-02's fields, not as a sentence
        assert new["handoff_pl"] not in note
# ── 2.1.1 (live 26/11, TADS-67659 / chat TADS-67595 run_d82cfa6089c942cd, tester TADS-67664) ──────────────
#: words of AMS's own runbook / system a Requester reply must not carry (owner, live 26/11)
_INTERNAL = r"Bước \d|tài khoản Monitor|từ chối trả dữ liệu|isPayment|RSA Long Châu|\(mã \d+\)"


@pytest.mark.parametrize(("typed", "code", "rejected"), [
    ("TADS-9140", "", "TADS-9140"),  # the ticket key the chat typed into «Mã đơn hàng» (run_d82cfa6089c942cd)
    ("tads9140", "", "tads9140"),  # the same key, other spelling
    ("Khongco", "", "Khongco"),  # a word: not the W1 row's value
    ("0901234567", "", "0901234567"),  # a phone: the W1 row refuses it
    (" 8662400 ", "8662400", ""),  # a short SO passes the W1 row
    ("99001000000000000001402", "99001000000000000001402", ""),  # a 23-digit code
    ("SO-8662400", "8662400", ""),  # review P1-1: the value the row reads, as on the ticket
    ("FADS-123456", "", "FADS-123456"),  # review P1-1: another ticket's key (upper case) is not a code
    ("TADS-1234567", "", "TADS-1234567"),
])
def test_a_typed_order_code_passes_the_w1_row_and_is_not_the_ticket_key(typed, code, rejected):
    """s00b: a hand-typed code is read with the SAME W1 ams_required_fields order_code row as the ticket (after a bare
    «SO» label that row accepts) and must not be the ticket key; else it is no code. Red when reverted: the typed
    TADS-9140 / Khongco / phone became the code and RSA was asked for «đơn TADS-9140»."""
    row = {**_ticket("Shop 80006 báo lỗi khi hoàn tất đơn."), "typed": typed}
    facts, = _derive(WF, "s00b_ticket_facts", [row])
    assert (facts["code"], facts["typed_rejected"], facts["go"]) == (code, rejected, 1 if code else 0)


def test_a_rejected_typed_code_falls_back_to_the_ticket_s_code_and_the_stop_names_it():
    row = {**_ticket("||*SO/Chứng từ*|8662400|\n||*Shop*|80006|"), "typed": "TADS-9140"}
    facts, = _derive(WF, "s00b_ticket_facts", [row])
    assert (facts["code"], facts["go"]) == ("8662400", 1)  # the ticket's own code wins over a rejected typed one
    stop = _cases()["n_typed_ticket_key_stops"]["expect"]["decisions"]
    assert stop["run.error"].startswith("Mã đơn nhập tay «TADS-9614» không phải số đơn")
    assert stop["calls.lc-rsa-order-read.getOrderHistory"] == 0 and stop["writes"] == 0
    assert _cases()["n_typed_ticket_key_stops"]["trigger"]["inputs"]["order_code"] == "TADS-9614"


def test_every_requester_reply_is_short_plain_and_never_repeats(tmp_path, monkeypatch):
    """Owner 26/11: each reply ≤ 3 sentences, no internal words, no sentence twice; the note is data + result, no
    runbook step and no next step. Red when reverted: «… (RSA từ chối trả dữ liệu đơn: tài khoản Monitor …)» and
    «không đọc được đơn» said twice; «Kết luận: Bước 4.1 → Bước 8 …» in the note."""
    import re

    _code, runs = _handoffs(tmp_path, monkeypatch)
    replied = 0
    for cid, (_run, hand) in runs.items():
        if hand is None:
            continue
        note = hand["ticket_note"]
        assert not re.search(r"Bước \d|→|Chuyển PL|nhờ", note, re.I), (cid, note)  # the note itself: #2498
        if not hand["reply_result"]:
            continue
        replied += 1
        parts = [hand["reply_result"], hand["reply_cause"], hand["reply_action"]]
        text = " ".join(parts)
        assert len(re.findall(r"[.?!](?:\s|$)", text)) <= 3, (cid, text)
        assert not re.search(_INTERNAL, text), (cid, text)
        assert len(set(parts)) == 3, (cid, parts)
    assert replied == 6  # b, e, f, g, j, s (2.4.0)


def test_order_not_found_goes_back_to_the_reporter_without_status_change_or_pl(tmp_path, monkeypatch):
    """SR-13.1's live 26/11 rule (TADS-67664) for INC-14.1's ask-the-requester outcome: Assignee = the reporter,
    confirmed=false, no PL ⇒ W1-02 never moves the status, even after AMS picks a PL + Monitor on the card;
    not_paid too (the shop acts). paid keeps its PL1.1 lane. Red when reverted: assignee / confirmed
    not handed."""
    from services.tests._ams_need_info_w102 import assert_back_to_the_requester

    _code, runs = _handoffs(tmp_path, monkeypatch)
    # review P2-7: not_paid asks the shop to act ⇒ back to the requester too (a card PL must never confirm it)
    for cid in ("e_order_empty", "f_rsa_403_not_found", "g_shop_differs", "b_not_paid", "j_h3_description_not_paid",
                "s_transfer_picture_before_the_order_not_paid"):
        assert_back_to_the_requester(runs[cid][1], "nv.mau14")
    hand = runs["a_paid"][1]
    assert (hand["pl"], hand["assignee"], hand["confirmed"]) == ("PL1.1", None, None)



# ── 2.4.0 (#2171, tester TADS-68689, owner cách 2): the ticket's transfer picture ───────────────────────────────

#: 13 last digits = epoch ms 15:25:05 10/12/2026 (VN) / 13 số cuối = giờ tạo đơn
PIC_CODE = "99001000141796891105931"
PIC_TEXT = "Chuyển tiền thành công 28,000 VND CONG TY CO PHAN NHA THUOC LONG CHAU (MAU)"


def _pic(doc="transfer", amount="28,000 VND", at="15:40 - 10/12/2026", ref="ZLPMOCK1", text=PIC_TEXT,
         code=PIC_CODE, due=28000, to="CONG TY CO PHAN NHA THUOC LONG CHAU (MAU)") -> dict:
    """One s02g row for one read picture / Một dòng s02g cho một ảnh đã đọc."""
    row, = _derive(WF, "s02g_image_match", [{
        "code": code, "due": due, "readable": 1, "read": [{"file": "a.png", "text": text}],
        "ex": [{"extraction": {"data": {"doc_type": doc, "amount": amount, "paid_at": at, "transaction_ref": ref,
                                        "recipient": to}}}]}])
    return row


@pytest.mark.parametrize(("kw", "paid", "why"), [
    ({}, 1, ""),
    ({"at": "2026-12-10T15:25:00"}, 1, ""),                                     # the minute the order was created
    ({"at": "10/12/2026 15:30"}, 1, ""),                                       # day-first pattern
    ({"amount": "30.000đ"}, 1, ""),                                            # more than due is enough
    ({"at": "21:49 - 07/10/2026"}, 0, "giao dịch lúc 21:49 07/10/2026, trước giờ tạo đơn 15:25 10/12/2026"),
    ({"at": "16:00 - 11/12/2026"}, 0, "quá 24 giờ sau giờ tạo đơn 15:25 10/12/2026"),
    ({"at": ""}, 0, "chưa đọc được giờ giao dịch"),
    ({"amount": "20.000"}, 0, "số tiền 20000đ nhỏ hơn số phải trả 28000đ"),
    ({"amount": ""}, 0, "chưa đọc được số tiền"),
    ({"text": "Giao dịch không thành công 28,000 Long Châu"}, 0, "chưa thấy giao dịch thành công"),
    ({"to": "CONG TY ABC"}, 0, "người nhận không phải Long Châu"),
    # review P2: «long chau» only in the memo / chỉ nội dung chuyển khoản nhắc Long Châu
    ({"to": "NGUYEN VAN MAU", "text": PIC_TEXT + " Nội dung: tra tien long chau"}, 0, "người nhận không phải Long Châu"),
    ({"to": ""}, 0, "người nhận không phải Long Châu"),
    ({"text": "Lệnh chuyển thành công, giao dịch đang được xử lý 28,000"}, 0, "chưa thấy giao dịch thành công"),  # review P3: pending
    ({"code": "8662400"}, 0, "chưa biết giờ tạo đơn để đối chiếu giờ giao dịch"),  # a short SO tells no time
    ({"due": None}, 0, "chưa có tổng đơn để đối chiếu số tiền"),
])
def test_a_transfer_picture_matches_only_on_the_owner_s_four_checks(kw, paid, why):
    """Owner cách 2: success + amount ≥ due + recipient Long Châu + time in [order created, +24 h]; the order code on
    the picture is not required. Red when reverted: the tester's 07/10 picture made the order paid, or a picture
    was never read and the shop was asked to collect again."""
    row = _pic(**kw)
    assert (row["img_paid"], row["has_transfer"]) == (paid, 1), row["mismatch_text"]
    assert why in row["mismatch_text"] and (row["mismatch_text"] == "") is (paid == 1)
    if paid:
        assert row["paid_line"].startswith("chuyển ") and "thành công cho Long Châu" in row["paid_line"]


def test_a_picture_that_is_not_a_transfer_changes_nothing():
    row = _pic(doc="other", text="Thanh toán [Chuyển khoản] không thành công! Vui lòng thử lại")
    assert (row["img_paid"], row["has_transfer"], row["image_note"]) == (0, 0, "")
    none, = _derive(WF, "s02g_image_match", [{"code": PIC_CODE, "due": 28000, "readable": 0, "read": None, "ex": None}])
    assert (none["img_paid"], none["has_transfer"]) == (0, 0)


def test_the_match_rule_lives_in_one_place():
    """Changing the rule = editing s02g's constants (rule_checks …), nothing else reads the pictures' facts."""
    steps = _steps(WF)
    ders = {d["as"]: d["expr"] for d in steps["s02g_image_match"]["params"]["derivations"]}
    assert ders["rule_checks"] == "['status', 'amount', 'recipient', 'time']"
    assert "col['rule_checks']" in ders["transfers"] and "col['rule_checks']" in ders["reasons"]
    others = json.dumps({k: v for k, v in steps.items() if k != "s02g_image_match"}, ensure_ascii=False)
    assert "s02f_image_fields.items" not in others.replace('"${s02f_image_fields.items?}"', "")
    assert "long chau" not in others and "window_minutes" not in others
    # the picture chain runs only for a found order that is not paid / chỉ đọc ảnh khi đơn khớp, isPayment = false
    for sid in ("s02c_jira_get_attachment", "s02d_image_ocr", "s02e_image_text", "s02f_image_fields"):
        assert steps[sid]["guard"].startswith("s02b_check.rows_derived.0.order_ok == 1 and "
                                              "s02b_check.rows_derived.0.is_payment == 0"), sid
    assert steps["s03a_detect"]["depends_on"] == ["s02g_image_match"]



def test_two_pictures_keep_their_own_reads_and_one_match_is_enough():
    """Review P3-3: the read / extraction lists are zipped by position; the second picture can match."""
    rows = [{"file": "x.png", "text": "Thanh toán [Chuyển khoản] không thành công! Vui lòng thử lại"},
            {"file": "y.png", "text": PIC_TEXT}]
    ex = [{"extraction": {"data": {"doc_type": "other"}}},
          {"extraction": {"data": {"doc_type": "transfer", "amount": "28,000 VND", "paid_at": "15:40 - 10/12/2026",
                                   "transaction_ref": "ZLPMOCK2", "recipient": "LONG CHAU"}}}]
    row, = _derive(WF, "s02g_image_match", [{"code": PIC_CODE, "due": 28000, "readable": 2, "read": rows, "ex": ex}])
    assert (row["img_paid"], row["has_transfer"], row["unread_count"]) == (1, 1, 0)
    assert "ZLPMOCK2" in row["paid_line"]
    bad = [ex[1], {"extraction": {"data": {**ex[1]["extraction"]["data"], "paid_at": "21:49 - 07/10/2026"}}}]
    two, = _derive(WF, "s02g_image_match", [{"code": PIC_CODE, "due": 28000, "readable": 2,
                                             "read": [rows[1], rows[1]], "ex": bad[::-1]}])
    assert two["img_paid"] == 1  # one matching picture is enough / một ảnh khớp là đủ
    late = {"extraction": {"data": {**ex[1]["extraction"]["data"], "paid_at": "16:00 - 11/12/2026"}}}
    mixed, = _derive(WF, "s02g_image_match", [{"code": PIC_CODE, "due": 28000, "readable": 2,
                                               "read": [rows[1], rows[1]], "ex": [bad[1], late]}])
    assert mixed["img_paid"] == 0 and not mixed["early_transfer_only"]


def test_the_file_name_never_reaches_the_text_and_an_unread_picture_is_said():
    """Review P3-1 / P2-1: a picture is named by its place (the file name may carry a name or phone); a picture that
    was not read is said in the note and the reply does not ask for a picture already on the ticket."""
    row = _pic(at="21:49 - 07/10/2026")
    assert row["mismatch_text"].startswith("ảnh 1: ") and "a.png" not in row["mismatch_text"] + row["image_note"]
    unread, = _derive(WF, "s02g_image_match", [{"code": PIC_CODE, "due": 28000, "readable": 1, "read": [], "ex": []}])
    assert (unread["unread_count"], unread["image_note"]) == (1, "Chưa đọc được 1 ảnh trên ticket.")
    step = _steps(WF)["s03d_ticket_text"]
    base = {k: None for k in step["inputs"]["rows"][0]}
    base.update(check_id="not_paid", order_code="8662400", issue_key="TADS-1", amount_text="đã thu 0đ")
    said, = _derive(WF, "s03d_ticket_text", [{**base, "unread_count": 1, "has_transfer": 0}])
    assert "gửi ảnh" not in said["reply_action"] and "chưa đọc được ảnh" in said["reply_cause"]
    asked, = _derive(WF, "s03d_ticket_text", [{**base, "unread_count": 0, "has_transfer": 0}])
    assert "gửi ảnh giao dịch thành công" in asked["reply_action"]


def test_a_total_bill_of_zero_is_no_amount_due():
    """Review P2-2: RSA's default totalBill 0 never becomes «tổng đơn 0đ» / a free pass for any picture."""
    row, = _derive(WF, "s02b_check", [_check_row(total=30000, total_bill=0, real_amount=0, hist_is_payment=False)])
    assert row["amount_text"] == "đã thu 0đ / tổng đơn 30000đ, còn thiếu 30000đ"
