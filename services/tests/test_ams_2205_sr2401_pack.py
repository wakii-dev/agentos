"""#2205 (spec ams-sr-24-01) — wf_ams_sr_24_1 «MSP hiển thị bị book nhưng không tìm được phiếu book», Long Châu / TADS.
Read-only twin of wf_ams_sr_22_1: ticket → MSP + shop (typed input or the ticket text) → stock per warehouse
(lc-inventory-read) + booking transactions (lc-booking-read), both as the ticket's Monitor → ONE of five closed
conclusion → ONE hand-off: WF-W1-02 for the three business conclusions (the only write path), WF-W1-04 for the two that
could not conclude (ams-e2e-flow-standard §3.1, R-15). Clearing the booking stays manual (no RSA write API):
* R-10 — only ``orphan_book`` carries ``assignee`` (the RSA developer's Jira username, data, not code);
* R-13 — no write step, no approval step in W2; a read failure is NEVER an orphan book;
* R-14 — golden: one case per conclusion + the broken copy; red when the rule or the assignee data is reverted.
Offline: the fake engine (golden once per module), no DB.
"""
from __future__ import annotations
import json
import tempfile
from functools import lru_cache
from pathlib import Path
import pytest
from services.tests.test_ams_2121_sr23_gapfix import _pack, _steps, _table
ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, UC = "wf_ams_sr_24_1", "SR-24.01"
STEPS = ["s00a_jira_get_issue", "s00m_monitor_email", "s00b_ticket_facts",
         "s00c_image_candidates", "s00d_jira_get_attachment", "s00e_image_ocr", "s00f_image_check",
         "s01a_get_inventory", "s02a_get_booking", "s02b_check",
         "s02c_evidence", "s03a_detect", "s03b_conclusion", "s03c_ticket_text", "s03d_handoff", "s03e_handoff_w104"]
CONCLUSIONS = ["missing_info", "read_failed", "no_book", "orphan_book", "book_qty_mismatch", "book_has_transactions"]
DEV_ASSIGNEE = "105671"  # Jira username of the RSA developer (checked on TADS-67005: «assignee = 105671» matches)
D = "outputs.s03a_detect.decisions.0.check_id"
def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))
def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)
def _cases() -> dict[str, dict]:
    rows = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}
@lru_cache(maxsize=1)
def _views() -> dict[str, dict]:
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
    out = Path(tempfile.mkdtemp())
    code, _scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", out, compile_workflows(
        load_pack_file("ams-w2-order-payment-investigation.json"), "long_chau"), tenant="long_chau")
    assert code == 0
    return {(r := json.loads(line)).get("case_id") or r.get("id"): build_view(r)
            for line in (out / "results.jsonl").read_text("utf-8").splitlines()}
def _value(case: str, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view
    found, value = resolve_view(_views()[case], path)
    return value if found else None
def _rule(rule_id: str) -> dict:
    return next(r for r in _steps(WF)["s03a_detect"]["params"]["rules"] if r["id"] == rule_id)
# ------------------------------------------------------------------------------- the workflow (R-13)
def test_a_fragment_carried_verbatim_equal_to_the_generator_long_chau_only():
    from services.tests._dwf_finish_support import finished_text
    frag = _load(PACKS / f"authoring/fragments/{WF}.json")
    pack = _pack()
    assert frag["tenants"] == ["long_chau"] and pack["deployment"]["workflow_tenants"][WF] == ["long_chau"]
    gen = next(w for w in json.loads(finished_text("ams-w2-order-payment-investigation"))["workflows"] if w["id"] == WF)
    assert json.dumps(_wf(), ensure_ascii=False, indent=2) == json.dumps(gen, ensure_ascii=False, indent=2)
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert (_wf()["version"], _wf()["status"]) == ("1.8.3", "published")  # 1.8.3: nhận comment chỉ có mã shop 5 chữ số đứng riêng 1 dòng (đồng bộ ams_required_fields 1.59.1); 1.8.2: sửa câu comment reply_text cho no_book trực tiếp rõ nghĩa hơn; 1.8.1: không gắn PL và Epic khi chưa tới Bước 5 (no_book / book_has_transactions chỉ phản hồi Bước 8); 1.8.0: hỗ trợ nhiều MSP nhiều shop trên 1 ticket (tối đa 10 cặp/ticket, tự lọc trùng, tra từng cặp và tổng hợp kết luận + ảnh bằng chứng chung); 1.7.1: pair_ok yêu cầu cùng 1 ảnh khớp cả MSP & Mã shop (fix TADS-69042 ghép shop ảnh 1 + MSP ảnh 2); 1.7.0: OCR ảnh đính kèm đối chiếu MSP & Mã shop với Description (khuôn SR-03.1: s00c..s00f -> image_desc_mismatch qua W1-04, fail-open khi không đọc được OCR); 1.6.4: truyền awaiting_requester=handoff_reply_only sang W1-02 để Bước 8 (no_book / book_has_transactions) không gắn Due date, chỉ Bước 5/6 mới gắn Due date; 1.6.1: orphan_book gán thẳng 105671 (chuongnv16) qua ams_w2_conclusions 1.61.0; 1.6.0: đọc thêm MSP / mã shop từ comment bổ sung của người dùng (lọc comment bot AMS); 1.5.0: kịch bản comment mẫu AMS (reply_text cho missing_info / no_book / book_has_transactions; team_comment + skip_narrative cho orphan_book / book_qty_mismatch theo Support Request & Incident); 1.4.3 / 1.4.2: khai báo đủ handoff_only connector_code & shop_info từ W1-01 (fix HandoffInputInvalid); 1.4.1: bump tránh trùng 1.4.0 đã publish trên ci; 1.4.0: Phương án 1 tách book_qty_mismatch (PL5.2) / book_has_transactions (match → reply requester), no_book reply_only, PL5.2 PIC từ ams_assignee_by_pl, dọn comment #2474; #2469: ô monitor; #2466: ảnh tối đa 20 giao dịch; #2377: W1-04 for missing_info / read_failed
    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert [s["id"] for s in _wf()["definition"]["steps"]] == STEPS
def test_the_runner_chooses_the_monitor_like_2218_and_it_both_reads_rsa_and_goes_to_w1_02():
    """#2469 (run_fefbf7eb71e4425e, TADS-67602): the chat card had no Monitor field, so a ticket with no Monitor stopped
    before reading RSA. Khuôn #2218 (SR-22.2 / INC-13.1): a required ``monitor`` from ``ams_monitors``; its Jira e-mail
    (s00m) is the SSO of every RSA read, and the same username goes to W1-02. W1-01 passes it (monitor_ams_required)."""
    mon = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "monitor")
    assert mon["required"] is True and mon["x-agentos-options-from"] == {"label": "label", "table": "ams_monitors", "value": "username"}
    steps = _steps(WF)
    assert steps["s00m_monitor_email"]["params"] == {"username": "${monitor}"}
    assert steps["s00m_monitor_email"]["skill_ref"]["skill_id"] == "mcp_jira_jira_get_user_access"
    assert steps["s00b_ticket_facts"]["inputs"]["rows"][0]["monitor_email"] == "${s00m_monitor_email.email?}"
    assert "s00m_monitor_email" in steps["s00b_ticket_facts"]["depends_on"]
    assert steps["s03d_handoff"]["params"]["handoff_inputs"]["monitor"] == "${monitor}"
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    row = next(r for t in w1["tables"] if t["name"] == "ams_use_case_fields" for r in t["rows"] if r["use_case"] == UC)
    assert row["monitor_ams_required"] is True
def test_read_only_no_approval_no_write_and_only_the_monitor_reads_rsa():
    steps = _steps(WF)
    assert not [s for s in steps.values() if s["type"] == "approval"]
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert {s for s in skills if s.startswith("mcp_")} == {
        "mcp_jira_jira_get_issue", "mcp_jira_jira_get_user_access", "mcp_jira_files_jira_get_attachment",
        "mcp_lc_inventory_read_get_inventory_items_shops",
        "mcp_lc_booking_read_get_booking_transaction_by_sku_whs_code"}  # no mcp_jira_write_*, no RSA write
    assert _wf()["definition"]["mcp_server_strategies"] == {"lc-inventory-read": "item_actor_sso",
                                                            "lc-booking-read": "item_actor_sso"}
    for sid in ("s01a_get_inventory", "s02a_get_booking"):
        fe = steps[sid]["for_each"]
        assert (fe["actor_from"], fe["max_items"], fe["on_item_error"]) == ("${lookup.monitor_email}", 10, "continue")
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for key, tool in (("lc-inventory-read", "getInventoryItemsShops"), ("lc-booking-read", "getBookingTransactionBySkuWhsCode")):
        assert servers[key]["allow_tools"] == [tool] and servers[key]["delegation_level"] == "L0"
        assert (servers[key]["transport"], servers[key]["token_strategy"]) == ("aegis", "user")
def test_two_hand_offs_each_with_its_own_conclusions_and_only_declared_inputs():
    """R-15 (ams-e2e-flow-standard §3.1): W1-02 only for the three business conclusions, W1-04 for the rest; one per run."""
    steps = _steps(WF)
    hands = [sid for sid, s in steps.items() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert hands == ["s03d_handoff", "s03e_handoff_w104"]
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    declared = {w["id"]: {i["name"] for i in w["definition"].get("inputs", [])} for w in w1["workflows"]
                if w["id"] in ("wf_ams_w1_02", "wf_ams_w1_04")}
    assert declared["wf_ams_w1_04"], "W1-04 must declare its inputs"
    for sid, target, kinds in (("s03d_handoff", "wf_ams_w1_02", ["no_book", "orphan_book", "book_qty_mismatch", "book_has_transactions"]),
                               ("s03e_handoff_w104", "wf_ams_w1_04", ["missing_info", "image_desc_mismatch", "read_failed"])):
        hand = steps[sid]
        assert hand["params"]["allowed_targets"] == [target] == [hand["params"]["target_workflow"]]
        assert set(hand["params"]["handoff_inputs"]) <= declared[target], (sid, set(hand["params"]["handoff_inputs"]) - declared[target])
        assert hand["guard"] == f"s03b_conclusion.rows_mapped.0.check_id in {kinds}"  # disjoint: exactly one fires
    w104 = steps["s03e_handoff_w104"]["params"]["handoff_inputs"]
    assert w104["keep_status"] is True and w104["issue_key"] == "${issue_key}"  # never moves the ticket (standard §5.2)
    assert set(w104) == {"issue_key", "result", "cause", "requester_action", "greeting", "keep_status", "reply_body"}
    w1_01 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    s07c = next(s for s in w1_01["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in s07c["params"]["allowed_targets"]
    sr24_declared = {i["name"] for i in _wf()["definition"]["inputs"]}
    w1_sent = set(s07c["params"]["handoff_inputs"])
    assert w1_sent <= sr24_declared, f"W1-01 s07c_action passes undeclared inputs to {WF}: {sorted(w1_sent - sr24_declared)}"
    assert {"connector_code", "shop_info"} <= sr24_declared
# ------------------------------------------------------------------------------- conclusions (R-10, R-13)
def test_five_closed_conclusions_and_a_read_failure_can_never_be_an_orphan_book():
    rules = _steps(WF)["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["missing_info", "image_desc_mismatch", "read_failed", "no_book", "orphan_book", "book_qty_mismatch", "book_has_transactions"]
    for rid in ("no_book", "orphan_book", "book_qty_mismatch", "book_has_transactions"):  # the four that read a book figure need a clean read
        assert {"column": "read_failed", "op": "==", "value": 0} in _rule(rid)["conditions"]
    assert {"column": "txn_count", "op": "==", "value": 0} in _rule("orphan_book")["conditions"]
    assert {"column": "txn_count", "op": ">", "value": 0} in _rule("book_qty_mismatch")["conditions"]
    assert {"column": "qty_status", "op": "!=", "value": "match"} in _rule("book_qty_mismatch")["conditions"]
    assert {"column": "txn_count", "op": ">", "value": 0} in _rule("book_has_transactions")["conditions"]
    assert {"column": "qty_status", "op": "==", "value": "match"} in _rule("book_has_transactions")["conditions"]
    assert {"column": "has_book", "op": "==", "value": 1} in _rule("orphan_book")["conditions"]
def test_both_book_conclusions_share_one_row_shape_pl5_2_and_nobody_is_in_the_data():
    """Phương án 1: orphan_book + book_qty_mismatch → PL5.2 (in_masterdata=True, W1-02 resolves PIC from ams_assignee_by_pl); book_has_transactions (match) + no_book → no PL (reply requester)."""
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == UC}
    assert list(rows) == CONCLUSIONS and {r["project"] for r in rows.values()} == {"TADS"}
    a, b = dict(rows["orphan_book"]), dict(rows["book_qty_mismatch"])
    assert (a["pl"], a["assignee"], a["epic"], a["pl_classify_only"], a["in_masterdata"]) == ("PL5.2", DEV_ASSIGNEE, "TADS-8763", False, True)
    assert (b["pl"], b["assignee"], b["epic"], b["pl_classify_only"], b["in_masterdata"]) == ("PL5.2", "", "TADS-29776", False, True)
    for cid in ("no_book", "book_has_transactions"):  # reply requester: PL5.2 + Epic TADS-29776 (classify only, nobody assigned)
        assert (rows[cid]["pl"], rows[cid]["assignee"], rows[cid]["epic"], rows[cid]["pl_classify_only"], rows[cid]["in_masterdata"]) == ("PL5.2", "", "TADS-29776", True, True), cid
    for cid in ("missing_info", "read_failed"):  # ask back / tell Monitor: no PL, no Epic, nobody assigned
        assert (rows[cid]["pl"], rows[cid]["assignee"], rows[cid]["epic"], rows[cid]["in_masterdata"]) == ("", "", "", True), cid
    assert _table("ams_w2_conclusions")["version"] == "1.66.1"  # 1.61.0: SR-24.01 orphan_book → PL5.2 + TADS-8763 + 105671; các case còn lại → PL5.2 + TADS-29776
    assert "105671" not in json.dumps(_wf(), ensure_ascii=False)  # the person is table data, never workflow code
def test_the_workflow_has_no_attachment_gate_skill_and_writes_nothing():
    text = json.dumps(_wf(), ensure_ascii=False)
    assert "ams_attachment_gate" not in text
    assert all(c["expect"]["decisions"]["writes"] == 0 for c in _cases().values())
# ------------------------------------------------------------------------------- the golden (R-14)
def test_the_golden_has_a_case_per_conclusion_and_runs_offline():
    seen = {_cases()[c]["expect"]["decisions"].get(D) for c in _cases()}
    assert set(CONCLUSIONS) <= seen
    # #2352 (approvals-rejected-block-failed-runs R-3): a read that failed on a system fault
    # (aegis 504) still concludes read_failed, but its hand-off to W1-02 is held ⇒ failed
    assert {c["expect"]["decisions"]["run.status"] for c in _cases().values()} == {
        "succeeded", "degraded", "failed"}
    assert {cid for cid, c in _cases().items()
            if c["expect"]["decisions"]["run.status"] == "failed"} == {
        "e_read_failed_504_is_not_orphan"}
    assert all(c["expect"]["decisions"]["writes"] == 0 for c in _cases().values())
    for cid in _cases():
        assert _value(cid, "run.status") == _cases()[cid]["expect"]["decisions"]["run.status"]
def test_orphan_book_is_concluded_only_from_a_clean_read_of_stock_with_book_and_no_transaction():
    assert _value("b_orphan_book_real_ticket_shape", D) == "orphan_book"
    assert _value("b_orphan_book_real_ticket_shape", "outputs.s02b_check.rows_derived.0.book_total") == 40
    assert _value("b_orphan_book_real_ticket_shape", "outputs.s02b_check.rows_derived.0.txn_count") == 0
    assert _value("e_read_failed_504_is_not_orphan", D) == "read_failed"  # same shape of request, aegis 504
    assert _value("e_read_failed_504_is_not_orphan", "outputs.s02b_check.rows_derived.0.has_book") == 0
    assert _value("d_book_has_transactions", D) == "book_qty_mismatch"
    assert _value("f_default_shop_has_transaction", D) == "book_has_transactions"
    assert _value("c_no_book_typed_inputs_win", D) == "no_book"
def test_msp_and_shop_come_from_the_typed_input_first_then_the_ticket_in_its_real_shape():
    facts = "outputs.s00b_ticket_facts.rows_derived.0."
    assert (_value("b_orphan_book_real_ticket_shape", facts + "sku"), _value("b_orphan_book_real_ticket_shape", facts + "shop")) == ("00006938", "99241")
    assert (_value("c_no_book_typed_inputs_win", facts + "sku"), _value("c_no_book_typed_inputs_win", facts + "shop")) == ("00006938", "99242")
    for cid in ("a_missing_msp_and_shop_asks_back", "g_shop_missing_asks_back_without_reading"):  # no half guess, no aegis call
        assert _value(cid, D) == "missing_info"
        assert _value(cid, "calls.lc-inventory-read.getInventoryItemsShops") == 0
        assert _value(cid, "calls.lc-booking-read.getBookingTransactionBySkuWhsCode") == 0
def test_the_booking_window_is_the_sheets_90_days_back_from_the_ticket_creation_day():
    facts = "outputs.s00b_ticket_facts.rows_derived.0."
    assert _value("b_orphan_book_real_ticket_shape", facts + "from_date") == "2026-08-17T00:00:00.000Z"  # ticket created 2026-11-15, minus 90 days (AD-6)
    assert _value("b_orphan_book_real_ticket_shape", facts + "to_date") == "2026-12-31T23:59:59.000Z"
    assert _value("i_jira_unreadable_degrades", facts + "from_date") == ""
def test_no_monitor_and_an_unreadable_ticket_degrade_with_their_reason_and_hand_nothing_over():
    for cid, text in (("h_no_monitor_degrades", "Chưa đọc được email tài khoản Jira của Monitor đã chọn"), ("i_jira_unreadable_degrades", "Chưa đọc được ticket Jira")):
        assert _value(cid, "run.status") == "degraded" and text in _value(cid, "run.error")
        assert _value(cid, "outputs.s03d_handoff.target_workflow") is None
        assert _value(cid, "outputs.s03e_handoff_w104.target_workflow") is None
        assert _value(cid, "calls.lc-inventory-read.getInventoryItemsShops") == 0
def test_the_handoff_note_names_the_stock_the_transactions_and_the_person():
    note = _value("b_orphan_book_real_ticket_shape", "outputs.s03c_ticket_text.rows_derived.0.ticket_note")
    for part in ("00006938", "99241", "kho 99241010", "đã đặt (book) 40", "không có giao dịch nào", "90 ngày"):
        assert part in note
    d_note = _value("d_book_has_transactions", "outputs.s03c_ticket_text.rows_derived.0.ticket_note")
    assert ", người tạo " in d_note  # R-17 (sheet Bước 6.2: người giao dịch): the creator's code, never a name (aegis cut it)
    assert _value("b_orphan_book_real_ticket_shape", "outputs.s03c_ticket_text.rows_derived.0.handoff_pl") == "PL5.2"
    assert _value("b_orphan_book_real_ticket_shape", "outputs.s03c_ticket_text.rows_derived.0.handoff_assignee") == DEV_ASSIGNEE
    assert _value("b_orphan_book_real_ticket_shape", "outputs.s03c_ticket_text.rows_derived.0.handoff_epic") == "TADS-8763"
    assert _value("f_default_shop_has_transaction", "outputs.s03c_ticket_text.rows_derived.0.handoff_pl") is None
    assert _value("f_default_shop_has_transaction", "outputs.s03c_ticket_text.rows_derived.0.handoff_epic") is None
    assert _value("f_default_shop_has_transaction", "outputs.s03c_ticket_text.rows_derived.0.handoff_pl_classify_only") is False
    assert _value("f_default_shop_has_transaction", "outputs.s03c_ticket_text.rows_derived.0.handoff_reply_only") is True
    assert _value("a_missing_msp_and_shop_asks_back", "outputs.s03c_ticket_text.rows_derived.0.handoff_assignee") is None
def test_the_broken_golden_exits_non_zero():
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
    out = Path(tempfile.mkdtemp())
    code, scores, _ = run_golden(GOLDEN / f"{WF}_broken.jsonl", out, compile_workflows(
        load_pack_file("ams-w2-order-payment-investigation.json"), "long_chau"), tenant="long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0
def test_the_pack_goldens_lane_lists_the_workflow():
    rows = _load(ROOT / "scripts/e2e/fixtures/pack_goldens.json")["goldens"]
    assert any(r["workflow_id"] == WF and r["tenant"] == "long_chau" for r in rows)
# ------------------------------------------------------------------------------- review fixes (G8 pass 1, spec bản 4.9)
def _derive(step_id: str, row: dict) -> dict:
    """One step of the workflow's own derivations, run by the real ``column_derive`` operation (no engine, no DB)."""
    import asyncio
    import pandas as pd
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    out = asyncio.run(derive_column.execute(_steps(WF)[step_id]["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()
def _s02b(**over) -> dict:
    row = {"use_case": UC, "project": "TADS", "sku": "00006938", "shop": "99241", "sku_valid": 1, "shop_valid": 1, "info_ok": 1,
           "from_date": "2026-08-17T00:00:00.000Z", "to_date": "2026-12-31T23:59:59.000Z",
           "lookup": [{"sku": "00006938", "shop": "99241"}],
           "inv_items": [], "inv_status": "succeeded", "inv_reason": None,
           "bk_items": [], "bk_status": "succeeded", "bk_reason": None, "page_size": 200, "images_ok": 1}
    row.update(over)
    return _derive("s02b_check", row)
def _inv(*orders) -> list[dict]:
    return [{"whsCode": f"W{n}", "whsName": f"Kho {n}", "quantity": 10, "quantityOrder": q, "quantityAvailable": 10 - q if isinstance(q, (int, float)) else 10}
            for n, q in enumerate(orders, 1)]
@pytest.mark.parametrize("orders", [(40, -40), (-5,), (3,), (0, 7)])
def test_any_warehouse_row_with_a_book_other_than_zero_is_a_book_never_netted_across_warehouses(orders):
    d = _s02b(inv_items=_inv(*orders))
    assert (d["has_book"], d["read_failed"]) == (1, 0)  # +40 here and -40 there is two things to look at, not "no book"
def test_a_clean_read_with_no_row_or_only_zero_rows_is_no_book():
    for items in ([], _inv(0), _inv(0, 0)):
        d = _s02b(inv_items=items)
        assert (d["has_book"], d["read_failed"], d["inv_failed"]) == (0, 0, 0)
@pytest.mark.parametrize("items", [
    [{"whsCode": "W1", "quantity": 10}],                 # the book number is missing
    [{"whsCode": "W1", "quantityOrder": None}],          # ... or null
    [{"whsCode": "W1", "quantityOrder": "abc"}],         # ... or not a number
    [{"whsCode": "W1", "quantityOrder": 40}, {"whsCode": "W2"}],  # one bad row spoils the read
    [{}],                                                # a row with nothing in it is not "no row" (G8 pass 2)
    [{"whsCode": "W1", "quantityOrder": 40}, None],      # ... nor is a null row
    None,                                                # no ``items`` at all
])
def test_a_succeeded_stock_read_of_the_wrong_shape_is_a_failed_read_never_zero_stock(items):
    d = _s02b(inv_items=items)
    assert (d["read_failed"], d["inv_failed"], d["has_book"]) == (1, 1, 0)
    assert "trả lời sai dạng" in d["inv_why"] and "tồn kho" in d["failure_text"]
    assert "chưa đọc được" in d["stock_sentence"]  # the ticket note says so, it does not claim "không có dòng tồn nào"
@pytest.mark.parametrize("bk_items", [None, [{}], [None], [{"transNum": "MOCK001"}, {}]])
def test_a_succeeded_booking_read_without_a_list_or_with_an_empty_row_is_a_failed_read_never_no_transaction(bk_items):
    d = _s02b(inv_items=_inv(40), bk_items=bk_items)
    assert (d["read_failed"], d["bk_failed"], d["has_book"]) == (1, 1, 0)  # not orphan_book: an empty row is not "no transaction"
    assert "trả lời sai dạng" in d["bk_why"] and "giao dịch book" in d["failure_text"]
    assert "số đã đặt" not in d["bk_why"]  # a booking row has no book figure: the reason must not say so


def test_an_empty_list_of_transactions_is_a_real_no_transaction():
    d = _s02b(inv_items=_inv(40), bk_items=[])
    assert (d["txn_count"], d["bk_failed"], d["read_failed"], d["has_book"]) == (0, 0, 0, 1)  # an empty list is a real "no transaction"
def test_a_transport_failure_keeps_its_own_reason_and_the_shape_check_does_not_mask_it():
    d = _s02b(inv_items=None, inv_status="failed", inv_reason="timeout")
    assert (d["inv_failed"], d["inv_bad"]) == (1, 0) and d["inv_why"] == "hết thời gian chờ"
    d = _s02b(inv_status="failed", inv_reason="sso_required", bk_status="failed", bk_reason="http")
    assert d["inv_why"] == "bị từ chối" and d["bk_why"] == "lỗi kết nối"
def test_a_full_page_of_transactions_says_the_note_reads_only_the_newest_200():
    txns = [{"id": f"T{n}", "transNum": f"MOCK{n:03d}", "transName": "Bán hàng", "transType": 1, "quantityTrans": 1,
             "createdDate": "2026-10-01T00:00:00Z"} for n in range(200)]
    d = _s02b(inv_items=_inv(40), bk_items=txns)
    assert d["txn_count"] == 200 and "chỉ đọc 200 giao dịch mới nhất" in d["booking_sentence"]
    assert "chỉ đọc 200" not in _s02b(inv_items=_inv(40), bk_items=txns[:199])["booking_sentence"]
@pytest.mark.parametrize("created, frm, to", [
    ("2026-12-30T10:00:00.000+0700", "2026-10-01T00:00:00.000Z", "2026-12-31T23:59:59.000Z"),   # December ticket: the window still ends 31/12
    ("2026-01-05T08:00:00.000+0700", "2025-10-07T00:00:00.000Z", "2026-12-31T23:59:59.000Z"),   # January ticket: 90 days reach into last year
])
def test_the_booking_window_is_90_days_back_to_the_end_of_the_ticket_year_at_the_edges_of_the_year(created, frm, to):
    d = _derive("s00b_ticket_facts", {"summary": "Hỗ trợ check book MSP: 00006938. Shop: 99241", "description": "", "created": created,
                                       "created_iso": created, "sku_input": "", "shop_input": "", "ticket_error": "",
                                       "monitor_email": "monitor.mau24@mock.example"})
    assert (d["from_date"], d["to_date"]) == (frm, to)
