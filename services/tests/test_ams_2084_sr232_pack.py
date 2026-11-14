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
CONCLUSIONS = {"missing_info", "order_not_found", "no_promotion", "mismatch_found",
               "conditions_not_met", "promotion_not_read", "conditions_met"}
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
    assert owners == {WF}  # SR-02.1 1.3.0 carried them (red on the old pack)
    text = json.dumps(pack["workflows"], ensure_ascii=False)
    assert "'Xác nhận thu tiền'" not in text  # no inline step list left anywhere
    table = next(t for t in pack["tables"] if t["name"] == "ams_oms_employee_steps")
    assert [r["label"] for r in table["rows"]] == STEP_LABELS
    assert [r["step"] for r in table["rows"]] == [str(i) for i in range(1, 9)]
    readers = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
               if "${table.ams_oms_employee_steps}" in json.dumps(s.get("inputs"))}
    assert readers == {WF, "wf_ams_sr_02_1"}


def test_step_labels_come_from_the_table_and_an_unknown_step_says_so():
    d = _cases()["d_exclusion_conflict_and_step8"]["expect"]["decisions"]
    labels = [d[f"outputs.s01c_step_people.rows_derived.{i}.step_label"] for i in range(5)]
    assert labels == ["Tạo đơn", "Xác nhận thu tiền", "Soạn hàng", "Xem chi tiết", "Bước 9"]


def test_reads_are_the_aegis_tools_and_nothing_is_written():
    steps = _steps()
    tools = {s["skill_ref"]["skill_id"] for s in steps.values()
             if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert tools == {"mcp_jira_jira_get_issue", "mcp_ict_order_read_get_order_check_snapshot",
                     "mcp_ict_promotion_read_get_promotion_by_code",
                     "mcp_ict_promotion_read_get_promotion_rules_by_code"}
    for sid in ("s01a_get_order_check_snapshot", "s02a_get_promotion_by_code",
                "s02b_get_promotion_rules_by_code"):
        assert steps[sid]["for_each"]["on_item_error"] == "continue"  # degrade-to-resolvable
    assert steps["s02a_get_promotion_by_code"]["for_each"]["max_items"] == 5
    server = next(s for s in _load(W2)["mcp_servers"] if s["server_key"] == "ict-promotion-read")
    assert server["allow_tools"] == ["getPromotionByCode", "getPromotionRulesByCode"]
    assert server["token_strategy"] == "user"
    assert steps["s03e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"


def test_conclusions_are_exclusive_and_cover_every_reachable_fact_row():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == CONCLUSIONS
    cols = ["code_valid", "order_found", "has_promo", "asked_missing", "any_not_met", "any_unread"]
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
    assert set(rows) == CONCLUSIONS - {"missing_info", "order_not_found"}  # Bước 8: no PL
    assert {(r["project"], r["pl"], r["assignee"]) for r in rows.values()} == {("FADS", "ICT1", "")}


def test_only_the_order_code_blocks_missing_fields_are_a_note():
    cases = _cases()
    full = cases["c_conditions_met"]["expect"]["decisions"]
    bare = cases["i_ticket_missing_fields_note"]["expect"]["decisions"]
    key = "outputs.s03a_detect.decisions.0.check_id"
    assert full[key] == bare[key] == "conditions_met"
    assert bare["outputs.s00b_ticket_facts.rows_derived.0.missing"] == [
        "mã user thao tác", "mã / tên cơ cấu khuyến mãi", "thời gian áp dụng", "mong muốn"]
    assert "Ticket chưa nêu: mã user thao tác" in bare[
        "outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    miss = cases["a_missing_info"]["expect"]["decisions"]
    assert miss[key] == "missing_info"
    assert miss["calls.ict-order-read.getOrderCheckSnapshot"] == 0


def test_refusals_degrade_to_a_conclusion_quoting_the_error():
    d = _cases()["b_order_refused"]["expect"]["decisions"]
    assert d["outputs.s03a_detect.decisions.0.check_id"] == "order_not_found"
    assert "status: 403" in d["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    assert d["calls.ict-promotion-read.getPromotionByCode"] == 0  # no order ⇒ no CTKM read
    g = _cases()["g_promotion_config_refused"]["expect"]["decisions"]
    assert g["outputs.s03a_detect.decisions.0.check_id"] == "promotion_not_read"


def test_exclusion_conflict_fails_and_the_unrouted_rules_tool_keeps_the_conclusion():
    d = _cases()["d_exclusion_conflict_and_step8"]["expect"]["decisions"]
    rows = [v for k, v in d.items() if k.startswith("outputs.s02f_promo_table.rows_templated.")
            and "$present" not in v]
    excl = {r["code"]: r["status"] for r in rows if r["condition"] == "Chương trình KM loại trừ"}
    # ByOrder (KM-MOCK-23 excludes 01) concludes; ByProduct (01 excludes 23) is not compared (F2)
    assert excl == {"KM-MOCK-01": "không đối chiếu", "KM-MOCK-23": "không đạt"}
    assert d["outputs.s03a_detect.decisions.0.check_id"] == "conditions_not_met"
    h = _cases()["h_rules_tool_not_routed"]["expect"]["decisions"]
    rows = [v for k, v in h.items() if k.startswith("outputs.s02f_promo_table.rows_templated.")
            and "$present" not in v]
    unread = [r for r in rows if r["condition"] in ("Chương trình KM loại trừ",
                                                    "Người cập nhật CTKM")]
    assert unread and {r["status"] for r in unread} == {"không đối chiếu"}
    assert h["outputs.s03a_detect.decisions.0.check_id"] == "conditions_met"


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
    assert lib["pack_version"] == "1.5.0"
    (entry,) = [e for e in lib["skills"]
                if e["skill_id"] == "mcp_ict_promotion_read_get_promotion_rules_by_code"]
    assert lib["skills"][-1] is entry  # appended, published entries untouched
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
                          {"index": 2, "status": "failed", "error": "status: 404"}]}
    for name in ("promos", "rules", "order_codes_all", "rows_excl"):
        col[name] = evaluate(derivations[name], {"col": col, **col})
    got = {r["code"]: (r["status"], r["actual"]) for r in col["rows_excl"]}
    assert got["KM-A"] == ("không đạt", "KM khác trên đơn: KM-B, KM-C")  # never itself (ByOrder)
    assert got["KM-B"] == ("không đối chiếu", "hệ thống không trả quy tắc của mã này")
    assert got["KM-C"][0] == "không đối chiếu" and "status: 404" in got["KM-C"][1]


def test_only_the_byorder_name_concludes_an_exclusion():
    """F2 / OQ-6: an exclusion type other than the name 'ByOrder' (ByProduct, or a bare number whose
    enum ordinal is unverified) is 'không đối chiếu', never 'không đạt'."""
    from services.runtime.specs.expr_engine import evaluate

    derivations = {d["as"]: d["expr"]
                   for d in _steps()["s02e_promo_conditions"]["params"]["derivations"]}

    def status(kind):
        col = {"codes": ["KM-A"], "items": [{"code": "KM-A"}], "line_rows": [],
               "report": [{"index": 0, "status": "succeeded"}],
               "applied_rows": [{"promotionCode": "KM-A"}, {"promotionCode": "KM-B"}],
               "rul_items": [{"code": "KM-A", "promotionExcludes": [
                   {"code": "KM-B", "promotionExcludeType": kind}]}],
               "rul_report": [{"index": 0, "status": "succeeded"}]}
        for name in ("promos", "rules", "order_codes_all", "rows_excl"):
            col[name] = evaluate(derivations[name], {"col": col, **col})
        return col["rows_excl"][0]["status"]

    assert status("ByOrder") == "không đạt"
    assert {status(k) for k in ("ByProduct", "ByPayment", "Option", "2", 2, None)} == {
        "không đối chiếu"}
