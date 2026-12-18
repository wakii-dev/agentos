"""#2084 (spec ams-sr-23-ict-order-checks) — wf_ams_sr_23_2 «Check thông tin khuyến mãi» (ICT/FADS).

Ticket → RSA ICT order (getOrderCheckSnapshot, a refusal degrades to ``order_not_found``) →
every CTKM (requester's + the order's, ≤ 5) through ict-promotion-read getPromotionByCode +
the sibling getPromotionRulesByCode → one row per condition "đạt / không đạt / không đối
chiếu" → ONE conclusion → evidence image → WF-W1-02. Pinned (red when reverted):

* AD-1 the workflow is a hand-written fragment, and the finished pack carries it verbatim;
* AD-2 ONE source — the CTKM condition rules live only in SR-23.2 (moved out of SR-02.1) and
  the OMS step labels only in the table ``ams_oms_employee_steps``;
* R-2 only the order code blocks; missing sheet fields are a visible note, never a gate;
* R-4 / AD-5 exclusion, output and updater rows, and a not-yet-routed rules tool keeps the
  conclusion;
* R-7 chat result tables within the card caps; a closed set of exclusive conclusions.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_23_2.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_23_2.jsonl"
WF = "wf_ams_sr_23_2"
CONCLUSIONS = {"missing_info", "order_not_found", "info_incomplete", "promotion_not_found", "mismatch_found",
               "not_compared", "conditions_not_met", "promotion_not_read", "conditions_met"}
# no PL, ask the requester; promotion_not_found = #3255 (AMS FADS-53943): the CTKM the requester named does not exist
BUOC_8 = {"missing_info", "order_not_found", "info_incomplete", "promotion_not_found"}
KEY, NOTE = "outputs.s03a_detect.decisions.0.check_id", "outputs.s03d_ticket_text.rows_derived.0.ticket_note"
#: derivations that ARE the CTKM condition rules (one source: SR-23.2 only)
RULE_NAMES = {"rows_date", "rows_hour", "rows_shop", "rows_sku", "rows_qty", "rows_amount",
              "rows_excl", "rows_output", "rows_updater"}
STEP_LABELS = ["Tạo đơn", "Xác nhận thu tiền", "Đảm trách", "Huỷ đơn",
               "Thanh toán online thành công", "Soạn hàng", "Người hưởng doanh thu", "Xem chi tiết"]


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict, wf_id: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_load(W2))["definition"]["steps"]}


def _status_table() -> list[dict]:
    """The one OrderStatus table s01b reads (#2121: no status constant left in an expression)."""
    return next(t for t in _load(W2)["tables"] if t["name"] == "ams_oms_order_status")["rows"]


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def test_the_finished_workflow_is_the_fragment():
    from services.tests._dwf_finish_support import finished_text

    fragment = _load(FRAGMENT)
    finished = json.loads(finished_text(W2.stem))
    assert _wf(finished) == fragment["workflow"] == _wf(_load(W2))
    assert finished["deployment"]["workflow_tenants"][WF] == ["fptshop"]
    assert f"workflow:{WF}" in _load(W2)["intent_labels"]


def test_one_source_for_the_ctkm_rules_and_the_oms_step_labels():
    pack = _load(W2)
    owners = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
              for d in (s.get("params") or {}).get("derivations") or []
              if d.get("as") in RULE_NAMES}
    assert owners == {WF, "wf_ams_sr_22_2"}  # SR-02.1 1.3.0 carried them (red on the old pack); SR-22.2 (#2090) = the LC promotion shape, own expressions
    text = json.dumps(pack["workflows"], ensure_ascii=False)
    assert "'Xác nhận thu tiền'" not in text  # no inline step list left anywhere
    table = next(t for t in pack["tables"] if t["name"] == "ams_oms_employee_steps")
    assert [r["label"] for r in table["rows"]] == STEP_LABELS
    assert [r["step"] for r in table["rows"]] == [str(i) for i in range(1, 9)]
    readers = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
               if "${table.ams_oms_employee_steps}" in json.dumps(s.get("inputs"))}
    assert readers == {WF, "wf_ams_sr_02_1", "wf_ams_sr_23_1", "wf_ams_sr_23_3", "wf_ams_sr_22_2"}  # + SR-23.3 (#2085), SR-23.1 (#2126), SR-22.2 (#2090)


def test_step_labels_come_from_the_table_and_an_unknown_step_says_so():
    d = _cases()["d_exclusion_on_order_not_concluded_and_step8"]["expect"]["decisions"]
    labels = [d[f"outputs.s01c_step_people.rows_derived.{i}.step_label"] for i in range(5)]
    assert labels == ["Tạo đơn", "Xác nhận thu tiền", "Soạn hàng", "Xem chi tiết", "Bước 9"]


def test_reads_are_the_aegis_tools_and_nothing_is_written():
    steps = _steps()
    tools = {s["skill_ref"]["skill_id"] for s in steps.values()
             if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert tools == {"mcp_jira_jira_get_issue", "mcp_ict_order_read_get_order_check_snapshot",
                     "mcp_ict_promotion_read_get_promotion_by_code",
                     "mcp_ict_promotion_read_get_promotion_rules_by_code",
                     "mcp_ict_log_read_search_rsa_order_logs_scoped",  # #2912 R-11: NV chọn / đổi KM
                     "mcp_ict_promotion_read_get_promotion_targets_by_code",  # R-13 (#3171): tên thay mã
                     "mcp_ict_promotion_read_get_promotion_field_configures"}
    for sid in ("s01a_get_order_check_snapshot", "s02a_get_promotion_by_code",
                "s02b_get_promotion_rules_by_code", "s01e_search_promotion_log"):
        assert steps[sid]["for_each"]["on_item_error"] == "continue"  # degrade-to-resolvable
    assert steps["s02a_get_promotion_by_code"]["for_each"]["max_items"] == 5
    server = next(s for s in _load(W2)["mcp_servers"] if s["server_key"] == "ict-promotion-read")
    assert server["allow_tools"] == ["getPromotionByCode", "getPromotionRulesByCode",
                                     "getPromotionTargetsByCode", "getPromotionFieldConfigures"]  # R-13
    assert server["token_strategy"] == "user"
    assert steps["s03e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"


def test_conclusions_are_exclusive_and_cover_every_reachable_fact_row():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == CONCLUSIONS
    cols = ["code_valid", "order_found", "complete", "asked_missing", "asked_open", "any_not_met",
            "any_unread", "promo_absent"]
    for combo in itertools.product((0, 1), repeat=len(cols)):
        row = dict(zip(cols, combo))
        if row["code_valid"] == 0 and row["order_found"] == 1:
            continue  # unreachable: no code ⇒ no read
        if row["order_found"] == 0 and any(row[c] for c in cols[2:]):
            continue  # unreachable: no order ⇒ no promotion read
        hit = [r["id"] for r in rules
               if all(row[c["column"]] == c["value"] for c in r["conditions"])]
        assert len(hit) == 1, (row, hit)


def test_conclusion_rows_hand_over_to_ict1():
    table = next(t for t in _load(W2)["tables"] if t["name"] == "ams_w2_conclusions")
    rows = {r["conclusion"]: r for r in table["rows"] if r["use_case"] == "SR-23.2"}
    assert set(rows) == CONCLUSIONS - BUOC_8
    assert {(r["project"], r["pl"], r["assignee"]) for r in rows.values()} == {("FADS", "ICT1", "")}


def _d(case: str) -> dict:
    return _cases()[case]["expect"]["decisions"]


def _rows(case: str, step: str = "s02f_promo_table") -> list[dict]:
    return [v for k, v in _d(case).items()
            if k.startswith(f"outputs.{step}.rows_templated.") and "$present" not in v]


def test_owner_oq3_missing_fields_read_the_data_and_ask_back_without_a_verdict():
    """Owner 2026-11-14 OQ-3 «Đọc dữ liệu + hỏi lại»; a missing order code stays a hard stop."""
    d = _d("i_ticket_missing_fields_reads_and_asks_back")
    assert d[KEY] == "info_incomplete" and d["outputs.s03b_conclusion.rows_mapped.0.pl"] is None
    assert d["calls.ict-order-read.getOrderCheckSnapshot"] == 1  # read anyway (AMS has the data)
    assert d["calls.ict-promotion-read.getPromotionByCode"] == 1
    assert d["outputs.s03d_ticket_text.rows_derived.0.evidence_files.0.ref"] == {"$present": True}
    assert "Nhờ requester bổ sung: mã / tên cơ cấu khuyến mãi" in d[NOTE]  # #2812 wording; #2646 FB-0022: no «mã user»
    assert "mã user thao tác" not in d[NOTE]
    assert "chưa kết luận khuyến mãi đạt hay không đạt" in d[NOTE]  # #2812 wording
    assert _d("i2_code_label_without_a_code")["outputs.s00b_ticket_facts.rows_derived.0.missing"] == [
        "mã / tên cơ cấu khuyến mãi"]  # #3184: AMS template FADS-53875, no hint suffix
    miss = _d("a_missing_info")
    assert miss[KEY] == "missing_info" and miss["calls.ict-order-read.getOrderCheckSnapshot"] == 0


def test_owner_oq4_a_code_not_on_the_order_follows_the_order_status():
    """Owner 2026-11-14 OQ-4 «Theo trạng thái đơn»: OrderStatus Completed 4 / Cancel 2 (RAI
    gitlab:1722 enums.ts) ⇒ mismatch; Confirmed 1 ⇒ not compared, conditions still shown."""
    assert _d("e_code_not_on_completed_order")[KEY] == "mismatch_found"
    assert _d("e2_code_not_on_cancelled_order")[KEY] == "mismatch_found"
    open_ = _d("e3_code_not_on_open_order")
    assert open_[KEY] == "not_compared" and "đơn chưa hoàn tất, CTKM KM-MOCK-01 chưa áp" in open_[NOTE]
    assert {r["code"] for r in _rows("e3_code_not_on_open_order")} == {"KM-MOCK-01"}
    assert _d("e4_code_is_only_the_voucher_code")[KEY] == "not_compared"  # G-ICT-9
    assert _d("e4_code_is_only_the_voucher_code")["calls.ict-promotion-read.getPromotionByCode"] == 1


def test_a_code_on_the_order_failing_a_condition_concludes_not_met():
    """Kiro P2-8: the not-met verdict for codes that ARE on the order (date, SKU, minimum bill)."""
    # R-13 (#3171): the image groups the checks into 7 rows per code (time, input…)
    # m2: KM-MOCK-04 both misses the SKU and excludes MOCK-SKU-001 — two rows since R-13 split them
    for case, condition in (("m_code_on_order_ended", ["Thời gian hiệu lực"]),
                            ("m2_code_on_order_other_sku", ["Điều kiện đầu vào"]),  # R-18: the excluded SKU folds into the input row
                            ("m3_code_on_order_below_minimum_bill", ["Điều kiện đầu vào"])):
        assert _d(case)[KEY] == "conditions_not_met", case
        assert [r["condition"] for r in _rows(case) if r["status"] == "không đạt"] == condition


def test_the_requesters_code_comes_from_the_ticket_text_on_the_w1_path():
    """Kiro P1-1: W1-01 hands over only `promotion_code` (= the ORCA voucher field); the code the
    requester wrote reaches the workflow through the ticket text. Every own input that W1-01 does
    not hand over is a chat-only field whose fact is also read from the text."""
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    s07c = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
                for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    handed = set(s07c["params"]["handoff_inputs"])
    own = {i["name"]: i for i in _wf(_load(W2))["definition"]["inputs"] if not i.get("handoff_only")}
    # #2912: as_of (the log-retention anchor, like SR-23.1) is not a ticket fact — on the W1
    # path it takes its own default «today» (seed_declared_inputs, #2128), never the chat
    assert own["as_of"]["default"] == {"relative": "D"} and own["as_of"]["advanced"] is True
    assert set(own) - handed - {"as_of"} == {"expected_promotion_code", "requester_goal"}
    assert all("chat" in own[n]["label"] for n in set(own) - handed - {"as_of"})
    case = _cases()["c_conditions_met_code_from_ticket_text"]
    assert "expected_promotion_code" not in case["trigger"]["inputs"]  # exactly W1-01's inputs
    assert case["trigger"]["inputs"]["promotion_code"] == ""
    d = case["expect"]["decisions"]
    assert d["outputs.s00b_ticket_facts.rows_derived.0.asked_codes"] == ["KM-MOCK-01"]
    assert d[KEY] == "conditions_met"
    assert _d("c2_chat_code_lowercase")["outputs.s00b_ticket_facts.rows_derived.0.asked_codes"] == [
        "KM-MOCK-01"]  # one rule, any case


def test_raw_tool_errors_never_reach_the_ticket_note_or_the_image():
    """Kiro P2-3: a short reason from ams_tool_error_labels; the raw error stays on the run page."""
    for case in _cases().values():
        d = case["expect"]["decisions"]
        text = d[NOTE] + json.dumps(d.get("outputs.s03c_evidence.report.frame", []), ensure_ascii=False)
        assert "McpCallError" not in text and "response:" not in text, case["id"]
    assert "tài khoản chạy chưa có quyền xem" in _d("b_order_refused")[NOTE]
    assert _d("b_order_refused")["calls.ict-promotion-read.getPromotionByCode"] == 0
    assert _d("g_promotion_config_refused")[KEY] == "promotion_not_read"


def test_an_overlapping_exclusion_is_shown_not_concluded_and_unread_rules_show_three_rows():
    """Kiro P2-7: PromotionExcludeTypeEnum's meaning / serialisation is unproven ⇒ an excluded code
    on the order is 'không đối chiếu' (both directions on ICT-MOCK-2302); P2-2: the output row is
    there even when the rules tool is not routed."""
    excl = {r["code"]: r["status"] for r in _rows("d_exclusion_on_order_not_concluded_and_step8")
            if r["condition"] == "Cơ cấu loại trừ"}  # R-13 (#3171): the compact image's row
    assert excl == {"KM-MOCK-01": "không đối chiếu", "KM-MOCK-23": "không đối chiếu"}
    unread = {r["condition"]: r["status"] for r in _rows("h_rules_tool_not_routed")
              if r["required"] == "chưa đọc được"}
    assert unread == {"Điều kiện đầu ra": "không đối chiếu"}  # R-13: 7 rows per code, no updater row
    assert _d("h_rules_tool_not_routed")[KEY] == "conditions_met"


def test_an_order_without_any_promotion_still_gets_its_evidence_image():
    d = _d("f_no_code_no_promotion")  # Kiro P2-1
    assert d["outputs.s03d_ticket_text.rows_derived.0.evidence_files.0.ref"] == {"$present": True}
    assert d["outputs.s03c_evidence.report.row_count"] == 1


def test_sr_02_1_no_longer_advertises_or_checks_promotions():
    """Kiro P2-6 / P2-4: SR-02.1's description and its check table hold no promotion fact."""
    wf = _wf(_load(W2), "wf_ams_sr_02_1")
    assert "khuyến mãi" not in wf["description"].lower()
    table = next(s for s in wf["definition"]["steps"] if s["id"] == "s01h_check_table")
    assert {r["kind"] for r in table["inputs"]["rows"]} == {"sku", "amount", "transaction"}


def test_every_reply_says_current_configuration_and_never_a_customer_field():
    for c in _cases().values():
        note = c["expect"]["decisions"]["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
        if "Khuyến mãi —" in note:
            assert "cấu hình CTKM hiện tại, không phải lúc tạo đơn" in note
        assert not any(w in note.lower() for w in ("sđt", "số điện thoại", "customer"))


def test_chat_result_tables_fit_the_card():
    from services.runtime.ai.chat_card_run_result import (
        CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS, CHAT_RESULT_MAX_TABLES)

    result = _wf(_load(W2))["definition"]["result_steps"]
    assert len(result) <= CHAT_RESULT_MAX_TABLES
    assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in result)
    # the per-code table holds ≤ 5 rows (max 5 codes), the people table ≤ 8 OMS steps + unknowns
    assert "s02f_promo_table" not in {r["step"] for r in result}  # 5 codes × ~14 rows: run page
    assert 5 <= CHAT_RESULT_MAX_ROWS


def test_the_rules_read_is_one_aegis_tool_with_the_fixture_allowlist():
    from services.runtime.skills.contract_trial import trial
    from services.runtime.workforce_seed import load_pack

    import tools.mcp_mock as mock

    lib = load_pack("library-ict-sales")
    assert lib["pack_version"] == "1.16.0"  # 1.15.0 SR-12.1 po-status (#2459); 1.14.0 R-13 (#3171); 1.5.0 SR-23.2 … 1.10.0 (#2307) getPosOrderStatus; 1.11.0 INC-09.1 (#2176); 1.12.0 #3064; 1.13.0 #3151 warranty orderCode
    (entry,) = [e for e in lib["skills"]
                if e["skill_id"] == "mcp_ict_promotion_read_get_promotion_rules_by_code"]
    assert lib["skills"][11] is entry  # appended in 1.5.0, published entries untouched
    doc = _load(ROOT / "tools/mcp_mock/fixtures/ict-promotion-read.json")
    (tool,) = [t for t in doc["tools"] if t["name"] == "getPromotionRulesByCode"]
    assert (entry["mcp_server"], entry["tools"], entry["version"], entry["delegation_level"]) == (
        "ict-promotion-read", ["getPromotionRulesByCode"], "1.0.0", "L0")
    props = tool["output_schema"]["properties"]
    assert list(props) == ["code", "updateBy", "creationTime", "promotionExcludes", "outputs"]
    assert [o["name"] for o in entry["spec"]["outputs"]] == list(props)
    names = json.dumps(tool["output_schema"]).casefold()
    assert "updatebyname" not in names and "createdby" not in names and "note" not in names
    assert trial(mock, entry)


def test_a_rules_item_is_used_only_for_its_own_code():
    """for_each ``items`` / ``report`` are aligned by index (None for a failed item); a rules item
    of ANOTHER code (or none) is never read as this code's rules — 'không đối chiếu', not 'đạt'."""
    from services.runtime.specs.expr_engine import evaluate

    derivations = {d["as"]: d["expr"]
                   for d in _steps()["s02e_promo_conditions"]["params"]["derivations"]}
    codes = ["KM-A", "KM-B", "KM-C"]
    col = {"codes": codes, "items": [{"code": c, "name": c} for c in codes],
           "report": [{"index": i, "status": "succeeded"} for i in range(3)], "line_rows": [],
           "applied_rows": [{"promotionCode": c} for c in codes],
           "rul_items": [{"code": "KM-A", "promotionExcludes": [
                             {"code": "KM-B", "promotionExcludeType": "ByOrder"}]},
                         {"code": "KM-X", "promotionExcludes": []}, None],
           "rul_report": [{"index": 0, "status": "succeeded"}, {"index": 1, "status": "succeeded"},
                          {"index": 2, "status": "failed", "error": "status: 404"}],
           "err_labels": [{"status": "404", "label": "không tìm thấy, hoặc công cụ chưa được mở ở hub"}]}
    for name in ("err_map", "promos", "rules", "order_codes_all", "rows_excl"):
        col[name] = evaluate(derivations[name], {"col": col, **col})
    got = {r["code"]: (r["status"], r["actual"]) for r in col["rows_excl"]}
    assert got["KM-A"][0] == "không đối chiếu"  # an overlap is shown, never concluded (P2-7)
    assert got["KM-A"][1].startswith("KM khác trên đơn: KM-B, KM-C;")  # never itself
    assert got["KM-B"] == ("không đối chiếu", "hệ thống không trả quy tắc của mã này")
    assert got["KM-C"][0] == "không đối chiếu" and "công cụ chưa được mở" in got["KM-C"][1]


def test_no_exclusion_type_concludes_an_exclusion():
    """Kiro P2-7 (supersedes the ByOrder-only rule): every exclusion type — ByOrder included — is
    'không đối chiếu' on an overlap; no overlap is 'đạt'."""
    from services.runtime.specs.expr_engine import evaluate

    derivations = {d["as"]: d["expr"]
                   for d in _steps()["s02e_promo_conditions"]["params"]["derivations"]}

    def status(kind):
        col = {"codes": ["KM-A"], "items": [{"code": "KM-A"}], "line_rows": [],
               "report": [{"index": 0, "status": "succeeded"}],
               "applied_rows": [{"promotionCode": "KM-A"}, {"promotionCode": "KM-B"}],
               "rul_items": [{"code": "KM-A", "promotionExcludes": [
                   {"code": "KM-B", "promotionExcludeType": kind}]}],
               "rul_report": [{"index": 0, "status": "succeeded"}], "err_labels": []}
        for name in ("err_map", "promos", "rules", "order_codes_all", "rows_excl"):
            col[name] = evaluate(derivations[name], {"col": col, **col})
        return col["rows_excl"][0]["status"]

    assert {status(k) for k in ("ByOrder", "ByProduct", "ByPayment", "Option", "2", 2, None)} == {
        "không đối chiếu"}


def _ticket_codes(summary: str, description: str) -> list[str]:
    """#2333: as the workflow runs it — s00p_chat_inputs → gate s00r_required (THE ticket text)
    → s00b_ticket_facts."""
    from services.tests.test_ams_2121_sr23_gapfix import _derive, _table

    row = {"summary": summary, "description": description, "order_code": "ICT-MOCK-0201",
           "expected": None, "goal": None, "ticket_error": None,
           "required": _table("ams_required_fields")["rows"]}
    return list(_derive("wf_ams_sr_23_2", "s00b_ticket_facts", [row])[0]["asked_codes"])


def test_a_generic_promotion_word_before_the_label_does_not_hide_the_code():
    """Review of 68f18db1: regex_extract keeps only the FIRST label match, so a summary like
    'Check CTKM đơn …' (the very wording W1 routes on) or the sheet label 'Mã cơ cấu khuyến mãi:'
    captured a plain word and lost the code. Red when the digit lookahead is reverted."""
    assert _ticket_codes("Check CTKM đơn hàng ICT-MOCK-0201",
                         "Mã CTKM: KM-MOCK-99. Mong muốn: xác nhận") == ["KM-MOCK-99"]
    assert _ticket_codes("Kiểm tra thông tin khuyến mãi",
                         "Mã cơ cấu khuyến mãi: KM-MOCK-99") == ["KM-MOCK-99"]
    assert _ticket_codes("Kiểm tra cơ cấu khuyến mãi đơn", "Mã CTKM: km01, KM02") == [
        "KM01", "KM02"]
    assert _ticket_codes("Check CTKM ICT-MOCK-0201", "Đơn bị sai KM") == []  # never the order


def test_owner_oq4_a_returned_order_is_final_a_deposit_order_is_not():
    """ict-nest-oms OrderStatus (RAI gitlab:1018 order-button.enum.ts:6-7): FullReturn 3 /
    PartialReturn 5 follow a completed order ⇒ final like Completed 4 / Cancel 2; Confirmed 1 /
    FinishDeposit 6 ⇒ not completed."""
    from services.runtime.specs.expr_engine import evaluate

    ders = _steps()["s01b_order_facts"]["params"]["derivations"]

    def state(status):
        col = dict.fromkeys(("error", "order_status", "created", "modified", "commit", "created_by",
                             "total_bill"))
        col.update({"lookup": [{"order_code": "X1", "monitor_email": "m@x"}], "order_code": "X1",
                    "monitor_email": "m@x", "code_valid": 1, "has_monitor": 1,  # #2523: the Monitor reads
                    "found_code": "X1",
                    "order_status_code": status, "err_labels": [], "asked": ["KM-9"],
                    "promotions": [{"promotionCode": "KM-1"}], "status_table": _status_table()})
        for d in ders:
            col[d["as"]] = evaluate(d["expr"], {"col": col, **col})
        return col["asked_rows"][0]["state"]

    assert {s: state(s) for s in (1, 2, 3, 4, 5, 6)} == {
        1: "missing_open", 2: "missing_final", 3: "missing_final", 4: "missing_final",
        5: "missing_final", 6: "missing_open"}


def test_3255_a_code_that_does_not_exist_is_answered_to_the_requester_not_sent_to_step_5():
    """AMS FADS-53943 (16/12): a CTKM the requester named that Promotion does not have ⇒ Bước 8 reply, no PL, no Bước 5
    comment; the reply names only the missing codes; a read error (403) is NOT «does not exist»."""
    d = _d("y_code_does_not_exist_replies_to_requester")
    p = "outputs.s03d_ticket_text.rows_derived.0."
    assert d[KEY] == "promotion_not_found" and d["outputs.s03b_conclusion.rows_mapped.0.pl"] is None
    assert d[p + "handoff_reply_text"] == ("Dear anh/chị check thấy CTKM KM-MOCK-99 không tồn tại, nhờ anh/ chị check lại "
                                           "và chỉnh sửa lên Description giúp em")
    assert d[p + "handoff_reply_only"] is True and d[p + "handoff_pl"] is None and d[p + "handoff_epic"] is None
    assert d[p + "handoff_team_comment"] in ("", None) and d[p + "issue_type_to"] == "Support Request"
    two = _d("y2_one_code_missing_one_not_on_order")  # KM-MOCK-99 (absent) + KM-MOCK-16 (exists, not on the order)
    assert two[KEY] == "promotion_not_found" and "KM-MOCK-16" not in two[p + "handoff_reply_text"]
    assert _d("p_promotion_read_error")[KEY] == "mismatch_found"  # 403 on KM-MOCK-98: read error, not «absent»
    for cid in ("e_code_not_on_completed_order", "p_mismatch_promotion_not_on_order"):  # an EXISTING code not on the order
        assert _d(cid)[KEY] == "mismatch_found" and _d(cid)["outputs.s03b_conclusion.rows_mapped.0.pl"] == "ICT1", cid


def test_r18_the_image_rows_ams_asked_for():
    """#3321 R-18 (AMS 17/12, FADS-54120): five rows per code, no «Đối tượng áp dụng» / «Loại trừ thuộc tính»; an excluded SKU on
    the order still reads «không đạt» on «Điều kiện đầu vào» (the image never contradicts the conclusion); «Cơ cấu loại trừ»
    compares a code on the order with the code the requester asked for too."""
    rows = _rows("e_code_not_on_completed_order")  # asked KM-MOCK-16 (not on the order) + KM-MOCK-01 (on the order)
    assert [r["condition"] for r in rows if r["code"] == "KM-MOCK-01"] == [
        "Thời gian hiệu lực", "Kênh áp dụng", "Điều kiện đầu vào", "Điều kiện đầu ra", "Cơ cấu loại trừ"]
    excl = {r["code"]: r["required"] for r in rows if r["condition"] == "Cơ cấu loại trừ"}
    assert excl == {"KM-MOCK-16": "so với KM-MOCK-01", "KM-MOCK-01": "so với KM-MOCK-16"}
    m2 = [r for r in _rows("m2_code_on_order_other_sku") if r["condition"] == "Điều kiện đầu vào"]
    assert m2[0]["status"] == "không đạt" and "thuộc danh sách loại trừ: MOCK-SKU-001" in m2[0]["actual"]


def test_r18_the_discount_on_the_order_is_rounded():
    """999.999,9973 đ of two discount lines reads 1000000 đ, not 999999 đ (AMS FADS-54120)."""
    from services.runtime.specs.expr_engine import evaluate

    lines = [{"promotionCode": "KM-1026-0151", "discount": 89433.5873}, {"promotionCode": "KM-1026-0151", "discount": 910566.41}]
    expr = ("cell_text(int(round(sum([num(map_value('discount', r)) or 0 for r in rows "
            "if upper_text(cell_text(map_value('promotionCode', r))) == 'KM-1026-0151']))))")
    d_output = next(x["expr"] for x in _steps()["s02e_promo_conditions"]["params"]["derivations"] if x["as"] == "d_output")
    assert "cell_text(int(round(sum([num(map_value('discount', r)) or 0" in d_output
    assert evaluate(expr, {"rows": lines}) == "1000000"


def test_r18_channel_the_order_channel_against_the_listed_channels():
    """#3321 R-18 (f): «Kênh áp dụng = Tất cả» (channels []) = every channel ⇒ «đạt» (chị QuyenLT26 17/12); a CTKM that lists
    channels is compared with the order's channel (orderChanel, aegis !555) through ams_order_channel_map — listed ⇒
    «đạt», not listed ⇒ «không đạt»; no order channel, or a channel the table does not map ⇒ «không đối chiếu» (no guess)."""
    from services.runtime.specs.expr_engine import evaluate

    expr = next(x["expr"] for x in _steps()["s02e_promo_conditions"]["params"]["derivations"] if x["as"] == "d_channel")
    cmap = next(t for t in _load(W2)["tables"] if t["name"] == "ams_order_channel_map")["rows"]
    promos = [{"i": 0, "code": "KM-A", "found": 1, "p": {"channels": []}},
              {"i": 1, "code": "KM-B", "found": 1, "p": {"channels": ["mRSA", "WebRSA"]}},
              {"i": 2, "code": "KM-C", "found": 1, "p": {"channels": ["WebRSA"]}},
              {"i": 3, "code": "KM-D", "found": 0, "p": None}]

    def run(order_channel):
        col = {"fc_name": {"Channel|mRSA": "mRSA", "Channel|WebRSA": "WebRSA"}, "promos": promos,
               "order_channel": order_channel, "channel_map": cmap}
        return [(r["code"], r["required"], r["actual"], r["status"]) for r in evaluate(expr, {"col": col, **col})]

    # R-18 (i): with an order channel, «Tất cả» shows it as RSA writes it; none ⇒ «mọi kênh đều thoả»
    all_met = ("KM-A", "Tất cả", "Mobile app RSA", "đạt")
    no_channel = ("KM-A", "Tất cả", "mọi kênh đều thoả", "đạt")
    # R-18 (h): the order channel reads as the RSA order screen writes it («Kênh bán hàng: Mobile app RSA»)
    assert run("2") == run(2) == [all_met, ("KM-B", "mRSA, WebRSA", "Mobile app RSA", "đạt"),
                                  ("KM-C", "WebRSA", "Mobile app RSA", "không đạt")]
    for missing in (None, ""):
        assert run(missing) == [no_channel, ("KM-B", "mRSA, WebRSA", "đơn chưa có dữ liệu kênh", "không đối chiếu"),
                                ("KM-C", "WebRSA", "đơn chưa có dữ liệu kênh", "không đối chiếu")]
    assert [r[3] for r in run("5")] == ["đạt", "đạt", "đạt"]  # 5 = WebRSA (1.1.0), listed by KM-B and KM-C
    assert [r[3] for r in run("6")] == ["đạt", "không đối chiếu", "không đối chiếu"]  # 6: legacy app, not mapped
    assert run("6")[1][2] == "App FPTSHOP"  # RSA label only, still not compared
    # no RSA label ⇒ the Promotion channel name; neither ⇒ the old wording
    assert run("9")[1][2] == "kênh đơn mã 9 chưa có trong bảng ánh xạ kênh"
    assert run("12")[1][2] == "WebFSTUDIO"


def test_r18_channel_wiring_one_table_and_the_contract():
    """The order channel reaches s02e from the order read, the mapping is ONE data table (2 = mRSA confirmed 17/12; 1, 5, 7,
    12 where every source agrees; 1.2.0: rsa_label = ict-rsa-web listOrderChannel, and 8 / 13 as RSA itself names them;
    6 stays unmapped), and the contract fixture — the seed output_schema the hub prunes with (additionalProperties
    false) — declares the keys aegis !555 adds, or the hub would drop them silently."""
    row = _steps()["s02e_promo_conditions"]["inputs"]["rows"][0]
    assert row["order_channel"] == "${s01a_get_order_check_snapshot.items.0.orderChanel?}"
    assert row["channel_map"] == "${table.ams_order_channel_map}"
    table = next(t for t in _load(W2)["tables"] if t["name"] == "ams_order_channel_map")
    assert table["version"] == "1.2.0"
    assert {r["order_channel"]: r["promotion_channel"] for r in table["rows"] if r["promotion_channel"]} == {
        "1": "WebFPTSHOP", "2": "mRSA", "5": "WebRSA", "7": "RSAEcom", "8": "AppCTV", "12": "WebFSTUDIO",
        "13": "AppFPTShop"}
    labels = {r["order_channel"]: r["rsa_label"] for r in table["rows"]}
    assert (labels["2"], labels["5"], labels["8"], labels["13"]) == (
        "Mobile app RSA", "Web bán hàng RSA", "App CTV", "App FPTShop")
    fx = _load(ROOT / "tools/mcp_mock/fixtures/ict-order-read.json")
    schema = next(t for t in fx["tools"] if t["name"] == "getOrderCheckSnapshot")["output_schema"]
    assert {"orderChanel", "shopCode"} <= set(schema["properties"]) and schema["additionalProperties"] is False
    line = schema["properties"]["lines"]["items"]
    assert {"sectorCode", "sectorName", "productTypeCode", "productTypeName", "brandCode", "brandName"} <= set(
        line["properties"]) and line["additionalProperties"] is False


def test_r18_the_input_row_shop_or_products_and_category():
    """#3321 R-18 (g): a CTKM with no shop condition puts no shop part on «Điều kiện đầu vào» (no «shop mọi shop» / «shop
    đơn chưa có mã shop»); the «Hoặc» products (itemInputs[].itemInputReplaces) are joined with «hoặc» and count as the
    product condition; a category condition is compared with the line's sectorCode (Promotion CategoryCode = PIM level 1,
    promotion-portal-api PIMProfile.cs:24); a brand that differs never reads «không đạt» (the two code lists are not
    confirmed to be the same) and a line without a category reads «không đối chiếu»."""
    from services.runtime.specs.expr_engine import evaluate

    expr = next(x["expr"] for x in _steps()["s02e_promo_conditions"]["params"]["derivations"] if x["as"] == "d_input")
    lines = [{"itemCode": "SKU-A", "sectorCode": "01", "brandCode": "B1"}, {"itemCode": "SKU-N", "sectorCode": ""}]
    promos = [
        {"i": 0, "code": "KM-OR", "found": 1, "skus": ["SKU-C"], "p": {"itemInputs": [{"itemCode": "SKU-A"}]}},
        {"i": 1, "code": "KM-CAT", "found": 1, "skus": ["SKU-A"], "p": {"itemInputs": [{"categoryCode": "01"}]}},
        {"i": 2, "code": "KM-CAT2", "found": 1, "skus": ["SKU-A"], "p": {"itemInputs": [{"categoryCode": "02"}]}},
        {"i": 3, "code": "KM-NOCAT", "found": 1, "skus": ["SKU-N"], "p": {"itemInputs": [{"categoryCode": "02"}]}},
        {"i": 4, "code": "KM-BRAND", "found": 1, "skus": ["SKU-A"], "p": {"itemInputs": [{"brandCode": "B9"}]}},
        {"i": 5, "code": "KM-SHOP", "found": 1, "skus": ["SKU-A"], "p": {"itemInputs": []}}]
    rows_shop = [{"i": k, "required": "mọi shop", "actual": "đơn chưa có mã shop (OQ-20)", "status": "đạt"}
                 for k in range(5)] + [{"i": 5, "required": "31438", "actual": "31438", "status": "đạt"}]
    # the «Hoặc» group comes from getPromotionTargetsByCode.itemInputGroups (s02i), read only when that answer is the code's
    tgts = [{"i": 0, "ok": 1, "grp": [{"itemCode": "SKU-A", "replaces": [{"itemCode": "SKU-B"}, {"itemCode": "SKU-C"}]}]},
            {"i": 1, "ok": 0, "grp": [{"itemCode": "X", "replaces": [{"itemCode": "SKU-A"}]}]}]
    col = {"promos": promos, "line_rows": lines, "rows_qty": [], "rows_amount": [], "rows_shop": rows_shop, "tgts": tgts}
    got = {r["code"]: r for r in evaluate(expr, {"col": col, **col})}
    assert got["KM-OR"]["required"] == "sản phẩm áp: SKU-A hoặc SKU-B hoặc SKU-C" and got["KM-OR"]["status"] == "đạt"
    assert [got[c]["status"] for c in ("KM-CAT", "KM-CAT2", "KM-NOCAT", "KM-BRAND")] == [
        "đạt", "không đạt", "không đối chiếu", "không đối chiếu"]
    assert "ngành hàng / thương hiệu trên đơn: 01 / B1" in got["KM-CAT"]["actual"]
    for code in ("KM-OR", "KM-CAT", "KM-BRAND"):
        assert "shop" not in got[code]["required"] and "shop" not in got[code]["actual"], code
    assert got["KM-SHOP"]["required"].endswith("; shop 31438") and got["KM-SHOP"]["actual"].endswith("; shop 31438")


def test_r18_the_promotion_contract_declares_the_or_products():
    """aegis getPromotionTargetsByCode adds itemInputGroups (itemCode + replaces = itemInputReplaces); the seed output_schema
    (additionalProperties false) must declare it or the hub drops it silently; tgts carries it to d_input."""
    fx = _load(ROOT / "tools/mcp_mock/fixtures/ict-promotion-read.json")
    props = next(t for t in fx["tools"] if t["name"] == "getPromotionTargetsByCode")["output_schema"]["properties"]
    grp = props["itemInputGroups"]["items"]
    rep = grp["properties"]["replaces"]["items"]
    assert grp["additionalProperties"] is False and rep["additionalProperties"] is False
    assert set(grp["properties"]) == {"itemCode", "replaces"}
    assert set(rep["properties"]) == {"itemCode", "categoryCode", "brandCode", "quantity"}
    tgts = next(x["expr"] for x in _steps()["s02e_promo_conditions"]["params"]["derivations"] if x["as"] == "tgts")
    assert "'grp': [g for g in (map_value('itemInputGroups', r) or [])" in tgts


def test_3376_the_step8_reply_lists_every_problem_in_one_numbered_comment():
    """#3376 (AMS 17/12, TADS-69131): 2+ kinds of problem (order codes differ between Tiêu đề and Description, order not
    found, CTKM not found, missing fields) ⇒ ONE numbered comment; one kind (even several missing fields) ⇒ the approved
    sentence; no reply before ⇒ still no reply (when to reply is unchanged)."""
    from services.runtime.specs.expr_engine import evaluate

    ex = {d["as"]: d["expr"] for d in _steps()["s03d_ticket_text"]["params"]["derivations"]}
    base = {"reporter_tag": "[~req]", "summary_order_codes": ["80006293511794816299577"],
            "desc_order_codes": ["80006293511794816299576"], "order_code": "80006293511794816299577",
            "absent_codes": [], "mismatch_other_items": [], "ask_items": [],
            "mismatch_case": False, "absent_case": False, "promo_absent_case": False}

    def reply(**over):
        col = {**base, **over}
        for k in ("reply_single", "reply_problems"):
            col[k] = evaluate(ex[k], {"col": col, **col})
        return evaluate(ex["handoff_reply_text"], {"col": col, **col})

    head = ("Dear [~req], chưa đủ cơ sở để kiểm tra nhờ anh/ chị check lại và chỉnh sửa/ bổ sung lên Description các "
            "thông tin như sau:\n")
    mismatch = "Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006293511794816299577) và Description (80006293511794816299576)"
    assert reply(mismatch_case=True, mismatch_other_items=["Mã CTKM"], absent_codes=["KM-X"]) == (
        head + "1) " + mismatch + "\n2) Chương trình khuyến mãi KM-X không tồn tại\n3) Thiếu thông tin Mã CTKM")
    assert reply(ask_items=["thời gian áp dụng"], absent_codes=["KM-X"]) == (
        head + "1) Chương trình khuyến mãi KM-X không tồn tại\n2) Thiếu thông tin thời gian áp dụng")
    # one kind of problem: the approved sentences, unchanged
    assert reply(promo_absent_case=True, absent_codes=["KM-X"]).startswith("Dear [~req] check thấy CTKM KM-X không tồn tại")
    # FADS-54301 (18/12): several missing fields only ⇒ numbered too
    assert reply(ask_items=["mã đơn hàng (20–25 chữ số)", "mã / tên cơ cấu khuyến mãi"]) == (
        head + "1) Thiếu thông tin mã đơn hàng (20–25 chữ số)\n2) Thiếu thông tin mã / tên cơ cấu khuyến mãi")
    assert reply(ask_items=["thời gian áp dụng"]).startswith("Dear [~req], nhờ anh/ chị cung cấp thêm thông tin")
    assert reply(absent_codes=["KM-X"]) == ""  # no Bước 8 reply before ⇒ none now


def test_r18i_the_image_has_no_source_line():
    """AMS 18/12 (FADS-54297): no «Nguồn: RSA ICT …» footer — the canonical switch of table_evidence_image 1.3.0."""
    s03c = _steps()["s03c_evidence"]
    assert s03c["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.3.0"}
    assert s03c["params"]["show_source_line"] is False
