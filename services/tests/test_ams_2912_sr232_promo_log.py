"""#2912 — SR-23.2 1.5.0, spec ams-sr-23-ict-order-checks R-11 (AMS test sheet 17/11, FB-0025).

RSA keeps no history of the promotions of an order (ICT 09/12). The only trace of an employee
choosing / changing a promotion is the RSA ICT HTTP log (Log Center, aegis ``ict-log-read``):
time, method, path, employee code — no body. Pinned (each red when its rule is reverted):

* R-11a: ONE read by order code, ``scope=actions``, window from order creation − 5 min to the
  retention limit capped at the end of the run day; only lines matching the table
  ``ams_promotion_log_actions`` AND carrying an employee code; sorted, de-duplicated, ≤ 10.
* R-11b: every other branch is SAID (not searched / expired / no line / tool error /
  truncated) and the log never changes the conclusion nor degrades the run.
* R-11c: a requester code that is not on the order adds the no-history sentence.
* R-11d: the order status stays verbatim (PartialReturn).
* AD-17: the Log Center key (skill_owner_secret, log-center-ict), never the Monitor's SSO.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_23_2.jsonl"
WF = "wf_ams_sr_23_2"
NOTE = "outputs.s03d_ticket_text.rows_derived.0.ticket_note"
LOG = "outputs.s01g_promotion_log.rows_derived.0.log_text"
CALL = "calls.ict-log-read.searchRsaOrderLogs"
KEY = "outputs.s03a_detect.decisions.0.check_id"
DISCLAIMER = "Log không ghi thêm hay bỏ, không ghi mã CTKM; hệ thống không lưu lịch sử CTKM trên đơn"


def _pack() -> dict:
    return json.loads(W2.read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _cases() -> dict[str, dict]:
    rows = GOLDEN.read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _d(case: str) -> dict:
    return _cases()[case]["expect"]["decisions"]


def _derive(step: str, rows: list[dict]) -> list[dict]:
    """The step's derivations on ``rows`` through the real ``derive_column`` op."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = json.loads(json.dumps(_steps()[step]["params"]).replace(
        "${tenant.sr021_log_retention_days}", "7"))
    out = asyncio.run(derive_column.execute(params, pd.DataFrame(rows), OpContext(expr=ExprEngine())))
    return out.to_dict("records")


# ------------------------------------------------------------------ AD-17 / AD-18: data + source
def test_the_log_read_is_one_fixed_aegis_read_with_the_log_center_key():
    s = _steps()["s01e_search_promotion_log"]
    assert s["skill_ref"] == {"skill_id": "mcp_ict_log_read_search_rsa_order_logs_scoped", "version": "1.0.0"}
    assert (s["for_each"]["max_items"], s["for_each"]["on_item_error"]) == (1, "continue")
    assert "actor_from" not in s["for_each"]  # not the Monitor: the Log Center key (AD-17)
    assert (s["params"]["scope"], s["params"]["size"]) == ("actions", 500)
    server = next(x for x in _pack()["mcp_servers"] if x["server_key"] == "ict-log-read")
    assert (server["token_strategy"], server["credential_system"]) == (
        "skill_owner_secret", "log-center-ict")
    assert "searchRsaOrderLogs" in server["allow_tools"]
    assert "ict-log-read" not in (_wf()["definition"].get("mcp_server_strategies") or {})


def test_the_promotion_actions_are_table_data_not_code():
    table = _table("ams_promotion_log_actions")
    assert table["version"] == "1.0.0"
    assert [(r["http_method"], r["path_template"]) for r in table["rows"]] == [
        ("POST", "/api/v1/cart/selected-promotion")]
    text = json.dumps(_wf()["definition"]["steps"], ensure_ascii=False)
    assert "selected-promotion" not in text  # no path in an expression (AD-18)
    assert "${table.ams_promotion_log_actions}" in json.dumps(_steps()["s01g_promotion_log"]["inputs"])


# ------------------------------------------------------------------ AD-19: window + retention
def _scope(**over) -> dict:
    row = {"as_of": "2026-11-05", "order_found": 1, "order_code": "ICT-MOCK-0201",
           "created": "2026-11-04T03:00:00.000Z"} | over
    return _derive("s01d_log_scope", [row])[0]


def test_the_window_is_creation_minus_5_min_to_the_end_of_the_run_day():
    got = _scope()
    assert (got["log_go"], got["log_from"], got["log_to"]) == (
        1, "2026-11-04T09:55:00+07:00", "2026-11-05T23:59:59+07:00")
    assert _scope(as_of="2026-11-30")["log_go"] == 0  # 26 days > 7: expired, no call
    assert _scope(as_of="2026-11-11")["log_go"] == 1  # 7 days: still within retention
    capped = _scope(as_of="2026-11-11")
    assert capped["log_to"] == "2026-11-11T23:59:59+07:00"


@pytest.mark.parametrize("over", [{"order_found": 0}, {"created": None}, {"order_code": "12 34"},
                                  {"as_of": "2026-11-03"}])
def test_no_order_or_no_creation_time_or_bad_phrase_never_searches(over):
    assert _scope(**over)["log_items"] == []


# ------------------------------------------------------------------ R-11a / R-11b: the sentence
ACTIONS = _table("ams_promotion_log_actions")["rows"]
ERR = _table("ams_tool_error_labels")["rows"]


def _hit(ts, path="/api/v1/cart/selected-promotion", emp="NV-1", method="POST"):
    h = {"ts": ts, "method": method, "path": path}
    return h | ({"employee_code": emp} if emp else {})


def _text(hits=None, **over) -> str:
    rows = _derive("s01f_promotion_log_rows", hits) if hits else None
    row = {"order_found": 1, "go": 1, "expired": 0, "retention": 7,
           "items": [{"hits": hits or [], "truncated": False}],
           "report": [{"index": 0, "status": "succeeded"}], "log_rows": rows,
           "actions": ACTIONS, "err_labels": ERR} | over
    return _derive("s01g_promotion_log", [row])[0]["log_text"]


def test_only_matching_lines_with_an_employee_code_are_said_sorted_and_once():
    hits = [_hit("2026-11-04T03:05:10.100Z", emp="NV-2"),
            _hit("2026-11-04T03:02:00.000Z", path="/api/v1/cart/selected-promotion?s=1"),
            _hit("2026-11-04T03:05:10.900Z", emp="NV-2"),  # same second: once
            _hit("2026-11-04T03:05:10.180Z", emp=None,     # internal line, no employee
                 path="http://ict-be-rca-service.svc/api/v2/cart/selected-promotion"),
            _hit("2026-11-04T03:06:00.000Z", path="/api/v1/cart/selected-promotion", emp=None),
            _hit("2026-11-04T03:08:00.000Z", path="/api/v1/order/finish-order/X", method="PUT")]
    assert _text(hits) == ("NV-1 lúc 04/11/2026 10:02:00 — chọn / đổi KM; NV-2 lúc 04/11/2026 "
                           "10:05:10 — chọn / đổi KM. " + DISCLAIMER)


def test_a_line_without_any_optional_field_does_not_fail_the_step():
    assert _text([{"ts": "2026-11-04T03:05:10.180Z", "kind": "CoreService"}]) == (
        "chưa thấy thao tác chọn / đổi KM trong log")


def test_more_than_ten_lines_are_counted():
    hits = [_hit(f"2026-11-04T03:{m:02d}:00.000Z") for m in range(12)]
    assert _text(hits).endswith("; còn 2 dòng khác. " + DISCLAIMER)


@pytest.mark.parametrize(("over", "expected"), [
    ({"items": [{"hits": [], "truncated": False}]}, "chưa thấy thao tác chọn / đổi KM trong log"),
    ({"items": [{"hits": [], "truncated": True}]},
     "chưa thấy thao tác chọn / đổi KM trong log; còn dòng log chưa xem (kết quả bị cắt)"),
    ({"items": [None], "report": [{"index": 0, "status": "failed",
                                   "error": "McpCallError: call failed, status: 504, response: x"}]},
     "chưa tra được log (hệ thống nguồn trả lời quá lâu)"),
    ({"go": 0, "expired": 1, "items": None, "report": None}, "log đã quá hạn lưu (7 ngày) — không tra"),
    ({"go": 0, "items": None, "report": None},
     "chưa tra log (chưa có giờ tạo đơn, hoặc mã đơn không tra log được)"),
    ({"order_found": 0, "go": 0, "items": None, "report": None}, ""),
])
def test_every_branch_says_what_happened(over, expected):
    assert _text(**over) == expected


def test_raw_tool_errors_never_reach_the_sentence():
    got = _text(items=[None], report=[{"index": 0, "status": "failed",
                                       "error": "McpCallError: something, response: {secret}"}])
    assert "McpCallError" not in got and "response" not in got


# ------------------------------------------------------------------ goldens: end to end
def test_the_golden_covers_every_branch_end_to_end():
    l1, l2, l3 = (_d(c) for c in ("l1_promo_log_two_employees_chose_promotions",
                                  "l2_promo_log_no_promotion_choice",
                                  "l3_promo_log_truncated_says_so"))
    assert l1[CALL] == 1 and l1[LOG].startswith("NV-MOCK-012 lúc 04/11/2026 10:02:00 — chọn / đổi KM; "
                                                "NV-MOCK-011 lúc 04/11/2026 10:05:10")
    assert "Thao tác khuyến mãi của NV (theo log): NV-MOCK-012" in l1[NOTE]
    assert l1["outputs.s02h_check.rows_derived.0.promo_log_text"] == l1[LOG]  # the image line
    assert l2[LOG] == "chưa thấy thao tác chọn / đổi KM trong log"
    assert "kết quả bị cắt" in l3[LOG]
    err = _d("l4_promo_log_tool_error_keeps_the_conclusion")
    assert err["run.status"] == "succeeded" and err[LOG].startswith("chưa tra được log (")
    old = _d("l5_promo_log_expired_no_call")
    assert old[CALL] == 0 and old[LOG] == "log đã quá hạn lưu (7 ngày) — không tra"


def test_the_log_never_changes_the_conclusion():
    base = _d("c_conditions_met_code_from_ticket_text")[KEY]
    for cid in ("l1_promo_log_two_employees_chose_promotions", "l2_promo_log_no_promotion_choice",
                "l3_promo_log_truncated_says_so", "l4_promo_log_tool_error_keeps_the_conclusion",
                "l5_promo_log_expired_no_call"):
        assert _d(cid)[KEY] == base, cid
    assert "s01g_promotion_log" not in json.dumps(_steps()["s03a_detect"])


def test_r11c_a_code_not_on_the_order_says_there_is_no_history():
    r = _d("r_partial_return_status_verbatim_and_no_history")
    assert r[KEY] == "mismatch_found"
    assert ("Hệ thống không lưu lịch sử CTKM trên đơn nên không biết CTKM KM-MOCK-01 từng áp "
            "rồi rớt hay chưa từng áp.") in r[NOTE]
    for cid in ("e_code_not_on_completed_order", "e3_code_not_on_open_order"):
        assert "Hệ thống không lưu lịch sử CTKM trên đơn" in _d(cid)[NOTE], cid
    assert "Hệ thống không lưu lịch sử CTKM" not in _d("c_conditions_met_code_from_ticket_text")[NOTE]
    # a voucher-only code is not a missing promotion: no history sentence
    assert "Hệ thống không lưu lịch sử CTKM" not in _d("e4_code_is_only_the_voucher_code")[NOTE]


def test_3256_the_image_reads_the_status_like_the_rsa_screen():
    """AMS FADS-53943 (16/12, chị QuyenLT26: «lấy theo trạng thái giống RSA»): the image says «Trả hàng một phần», the
    RSA screen's wording; the ticket note and chat keep the system name (R-11d)."""
    k = "outputs.s02h_check.rows_derived.0.status_plain"
    assert _d("r_partial_return_status_verbatim_and_no_history")[k] == "Trả hàng một phần"
    assert _d("v_evidence_names_and_order_lines")[k] == "Hoàn tất"
    assert _d("e2_code_not_on_cancelled_order")[k] == "Đơn hủy"  # #3294: RSA status filter wording
    r = _d("r_partial_return_status_verbatim_and_no_history")
    assert "trạng thái PartialReturn;" in r[NOTE]


def test_r11d_the_order_status_stays_verbatim():
    r = _d("r_partial_return_status_verbatim_and_no_history")
    assert r["outputs.s01b_order_facts.rows_derived.0.status_text"] == "PartialReturn (mã 5)"
    assert "Đơn hàng: trạng thái PartialReturn;" in r[NOTE]


def test_the_image_and_the_chat_show_the_log_line():
    # R-13a (#3171, AMS FADS-53851): the image keeps only the 6 order lines; the log line stays in the chat
    # and the ticket note.
    info = _steps()["s03c_evidence"]["params"]["info"]
    assert "promo_log_text" not in [i["from"] for i in info]
    result = {r["step"]: r for r in _wf()["definition"]["result_steps"]}
    assert result["s01g_promotion_log"]["columns"] == ["log_text"]


# ------------------------------------------------------------------ red on revert (mutations)
def _mutated(mutate) -> list[str]:
    """``[failed case ids]`` of the SR-23.2 golden on a pack whose step was mutated."""
    import tempfile

    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    pack = load_pack_file(W2.name)
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    mutate({s["id"]: s for s in wf["definition"]["steps"]}, pack)
    code, scores, _ = run_golden(GOLDEN, Path(tempfile.mkdtemp()), compile_workflows(pack, "fptshop"),
                                 tenant="fptshop")
    assert code == 1
    return sorted(c["id"] for c in scores["cases"] if not c["strict"])


def _no_employee_filter(steps, _pack):
    for d in steps["s01g_promotion_log"]["params"]["derivations"]:
        if d["as"] == "picked":
            d["expr"] = d["expr"].replace(" and cell_text(map_value('employee', r)) != ''", "")


def _search_when_expired(steps, _pack):
    for d in steps["s01d_log_scope"]["params"]["derivations"]:
        if d["as"] == "log_go":
            d["expr"] = d["expr"].replace(" and col['log_expired'] == 0", "")


def _no_table_row(_steps, pack):
    next(t for t in pack["tables"] if t["name"] == "ams_promotion_log_actions")["rows"] = []


def _no_history_sentence(steps, _pack):
    for d in steps["s03d_ticket_text"]["params"]["derivations"]:
        if d["as"] == "ticket_note":
            d["expr"] = d["expr"].replace(" col['history_sentence'],", "")


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_employee_filter, {"l1_promo_log_two_employees_chose_promotions"}),
    (_search_when_expired, {"l5_promo_log_expired_no_call"}),
    (_no_table_row, {"l1_promo_log_two_employees_chose_promotions", "l3_promo_log_truncated_says_so"}),
    (_no_history_sentence, {"r_partial_return_status_verbatim_and_no_history"}),
])
def test_the_golden_is_red_when_a_rule_is_reverted(mutate, red):
    assert red <= set(_mutated(mutate))
