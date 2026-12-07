"""#2297 (spec ams-inc-15-1-aegis — INC-15.1 1.11.0): several orders per ticket, order codes read from
the ticket, comment-only conclusions to WF-W1-04, ticket-level routing WORST WINS.

* D1 — ``order_code`` is optional; step ``s00n_order_codes`` reads the typed value (one or several
  codes, comma / space / newline, a non-empty typed value wins) else every distinct 20–25 digit code
  of summary + description + comments, cap 5 with a note naming what is dropped; ``s00c`` counts
  ``mã đơn hàng`` as given iff s00n found one.
* D2 — every code is looked up (``for_each`` over ``lookup``, cap 5): per-order facts, ONE merged
  ledger windowed per order (``table_row_window`` 1.1.0 ``group_by``; per-order «nearest the cancel
  time» through the derived ``gap`` column), one voucher image + one points image per order
  (``table_evidence_image`` 1.2.0 ``group_by`` / ``header_key``), ONE ticket note listing every order.
* D3 — conclusions that only comment and upload no image (missing_requester_info, order_not_found,
  order_not_cancelled, no_voucher_line) go to ``s04f_handoff`` (WF-W1-04, keep_status true); the ones
  with PL / images (refunded, history_incomplete, not_refunded, no_phone) go to ``s04e_handoff``
  (WF-W1-02). With several orders the TICKET goes WF-W1-02 as soon as ONE order needs it, WF-W1-04
  only when EVERY order is comment-only (worst wins; the first order never decides).

Offline, no DB: the step expressions on the engine's own evaluator, the real guard evaluator, the golden
cases on the fake engine and red-on-revert runs.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc031_doubles import intake_model
from services.tests.test_ams_2275_intake_block import install_view
from services.tests.test_s3_w2_golden import GOLDEN, PACK_FILE

WF = "wf_ams_inc_15_1"
S00N = "s00n_order_codes"
REPLY = ("missing_requester_info", "order_not_found", "order_not_cancelled", "no_voucher_line")
KEEP_W1_02 = ("refunded", "history_incomplete", "not_refunded", "no_phone")
NEW_CASES = {"o1_order_code_read_from_ticket_text", "o2_typed_code_wins_over_ticket_text",
             "o5_no_order_code_anywhere", "o6_typed_code_wrong_shape_dropped_and_said",
             "x1_refunded_and_not_refunded_worst_wins", "x2_two_comment_only_orders_go_w1_04",
             "x3_not_found_and_not_cancelled_go_w1_04", "x4_refunded_and_not_found_keeps_w1_02",
             "x5_no_phone_refunded_and_no_voucher_line", "x6_more_than_five_codes_over_description_and_comments",
             "x7_comment_only_first_then_pl_order", "x8_lookup_failure_degrades_without_hand_off"}


def code(n: int) -> str:
    return "99001" + "0" * 14 + str(n)


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack or load_pack_file(PACK_FILE))["definition"]["steps"]}


def _derive(step: dict, row: dict) -> dict:
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _s00n(typed=None, summary="", description="", comments=None) -> dict:
    return _derive(_steps()[S00N], {"typed": typed, "summary": summary, "description": description,
                                    "comments": comments, "max_codes": 5})


# ── D1: the extraction ────────────────────────────────────────────────────────────────────────

def test_the_order_code_input_is_optional_and_s00n_is_the_one_reader():
    wf = _wf(load_pack_file(PACK_FILE))
    assert wf["version"] == "1.11.7"  # #2332: 1.11.1 (fields_plan@1.1.0); #2333: 1.11.2 (required_check@1.1.0)  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    inp = next(i for i in wf["definition"]["inputs"] if i["name"] == "order_code")
    assert inp["required"] is False and "pattern" not in inp   # a list of codes is not one pattern
    steps = _steps()
    assert steps[S00N]["depends_on"] == ["s00a_jira_get_issue"]
    row = steps[S00N]["inputs"]["rows"][0]
    assert row["typed"] == "${order_code?}" and row["max_codes"] == 5
    assert row["description"] == "${s00a_jira_get_issue.description?}"
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    text = json.dumps({k: v for k, v in steps.items() if k != S00N}, ensure_ascii=False)
    assert "${order_code}" not in text and "first_code" not in text      # no single-order reader left
    assert steps["s00b_ticket_facts"]["inputs"]["rows"][0]["codes"] == "${s00n_order_codes.rows_derived.0.codes}"
    assert steps["ib_required"]["inputs"]["rows"][0]["provided"]["order_code"] == "${order_code?}"
    assert S00N in steps["s00b_ticket_facts"]["depends_on"] and S00N in steps["s00c_requester_info"]["depends_on"]


@pytest.mark.parametrize(("kw", "codes", "source"), [
    ({"typed": f"{code(1501)}, {code(1508)}\n{code(1503)};{code(1501)}"},
     [code(1501), code(1508), code(1503)], "typed"),
    ({"typed": "LC-MOCK-0321 AB12345"}, ["LC-MOCK-0321", "AB12345"], "typed"),
    ({"typed": code(1503), "description": f"đơn {code(1501)}"}, [code(1503)], "typed"),
    ({"summary": f"Đơn {code(1502)}", "description": f"{code(1501)} và {code(1502)}",
      "comments": [{"body": f"thêm {code(1503)}."}, {"body": "SĐT 0901234567, 50 điểm"}]},
     [code(1502), code(1501), code(1503)], "ticket"),
    ({"description": f"SĐT 0901234567 TADS-12345 {'1' * 19} {'2' * 26}"}, [], "ticket"),
    ({"description": None, "comments": None}, [], "ticket"),
])
def test_s00n_reads_the_typed_codes_else_the_ticket(kw, codes, source):
    col = _s00n(**kw)
    assert col["codes"] == codes and col["source"] == source
    assert col["n_codes"] == len(codes) and col["first_code"] == (codes[0] if codes else "")
    assert col["codes_text"] == ", ".join(codes)


def test_more_than_five_codes_are_capped_and_named_never_dropped_silently():
    seven = [code(n) for n in range(1501, 1508)]
    col = _s00n(description=" ".join(seven[:3]), comments=[{"body": " ".join(seven[3:])}])
    assert col["codes"] == seven[:5] and col["n_found"] == 7 and col["n_dropped"] == 2
    assert col["scope_note"] == ("Ticket có 7 mã đơn; chỉ đọc 5 mã đầu, bỏ qua "
                                 f"{seven[5]}, {seven[6]} — AMS kiểm tay các mã này.")
    five = _s00n(typed=" ".join(seven[:5]))
    assert five["n_dropped"] == 0 and five["scope_note"] == ""


def test_several_codes_no_longer_say_that_only_the_first_is_checked():
    """D1 said «mới kiểm đơn X» until the loop landed; D2 looks every code up, so the note is gone."""
    assert _s00n(typed=f"{code(1503)} {code(1508)}")["scope_note"] == ""
    assert "mới kiểm" not in json.dumps(_steps(), ensure_ascii=False)


def test_a_typed_value_of_the_wrong_shape_is_dropped_loudly_not_replaced_by_the_ticket():
    col = _s00n(typed="ab, " + code(1503), description=f"đơn {code(1501)}")
    assert col["codes"] == [code(1503)] and col["typed_bad"] == ["ab"]
    assert "không đúng dạng" in col["scope_note"] and "ab" in col["scope_note"]
    only_bad = _s00n(typed="ab", description=f"đơn {code(1501)}")
    assert only_bad["codes"] == [] and only_bad["n_codes"] == 0      # typed wins; none valid


def test_a_ticket_segment_over_the_regex_limit_is_skipped_and_said():
    col = _s00n(description="x" * 10001, comments=[{"body": f"đơn {code(1501)}"}])
    assert col["codes"] == [code(1501)] and col["skipped_long"] == 1
    assert "quá dài" in col["scope_note"]


def _s00c(missing_list: list, n_codes: int) -> dict:
    return _derive(_steps()["s00c_requester_info"], {
        "missing_list": missing_list, "missing_text": ", ".join(missing_list),
        "missing_sentence": "", "n_codes": n_codes})


def test_s00c_counts_the_order_code_from_s00n_whatever_the_block_said():
    order = "mã đơn hàng"
    ok = _s00c([order], 1)
    assert ok["requester_ok"] == 1 and ok["missing_list"] == [] and ok["requester_sentence"] == ""
    bad = _s00c(["SĐT khách hàng"], 0)
    assert bad["requester_ok"] == 0 and bad["missing_list"] == [order, "SĐT khách hàng"]
    assert bad["requester_sentence"] == ("Requester chưa cung cấp đủ thông tin trên ticket, còn "
                                         f"thiếu: {order}, SĐT khách hàng.")
    assert _s00c([order, "điểm cần hoàn"], 2)["missing_list"] == ["điểm cần hoàn"]


def test_the_intake_table_row_for_the_order_code_stays_the_label_s00c_filters_on():
    pack = install_view(load_pack_file(PACK_FILE))  # #2333: + W1's ams_required_fields
    table = next(t for t in pack["tables"] if t["name"] == "ams_required_fields")
    row = next(r for r in table["rows"] if (r["use_case"], r["field"]) == ("INC-15.1", "order_code"))
    label = next(d for d in _steps()["s00c_requester_info"]["params"]["derivations"]
                 if d["as"] == "order_label")
    assert evaluate(label["expr"], {"col": {}}) == row["label"] == "mã đơn hàng"


# ── D2: the per-order chain, structurally ─────────────────────────────────────────────────────

def test_every_code_is_looked_up_with_the_cap_of_s00n():
    steps = _steps()
    lookup = next(d for d in steps["s00b_ticket_facts"]["params"]["derivations"] if d["as"] == "lookup")
    col = {"has_monitor": 1, "monitor_email": "nv@example.com", "codes": [code(1501), code(1503)]}
    assert evaluate(lookup["expr"], {"col": col}) == [
        {"order_code": code(1501), "monitor_email": "nv@example.com"},
        {"order_code": code(1503), "monitor_email": "nv@example.com"}]
    assert evaluate(lookup["expr"], {"col": {**col, "has_monitor": 0}}) == []
    fe = steps["s01a_get_order_history"]["for_each"]
    assert (fe["max_items"], fe["on_item_error"]) == (5, "continue")     # = s00n max_codes; classified below
    assert fe["over"] == "${s00b_ticket_facts.rows_derived.0.lookup}"
    for sid in ("s03a_get_order_customer", "s03b_get_point_transactions_by_phone"):
        assert steps[sid]["for_each"]["max_items"] == 5
    assert steps["s00n_order_codes"]["inputs"]["rows"][0]["max_codes"] == 5


_FACTS = ("s01b_order_facts", ("read_failed", "rsa_refused", "lookup_failed", "failure_text", "failed_line",
                               "order_found"))


@pytest.mark.parametrize(("status", "reason", "code_", "refused", "failed", "text"), [
    ("succeeded", "", "", 0, 0, ""),
    ("failed", "not_permitted", "upstream_forbidden", 1, 0, ""),     # the RSA's own 403 = no such order
    ("failed", "timeout", "", 0, 1, "hết thời gian chờ"),
    ("failed", "http", "upstream_unavailable", 0, 1, "lỗi kết nối"),
    ("failed", "sso_required", "", 0, 1, "bị từ chối"),            # the Monitor's session, not the order
    ("failed", "not_permitted", "gateway_forbidden", 0, 1, "bị từ chối"),
    ("failed", "", "", 0, 1, "lỗi tra cứu"),
])
def test_a_failed_lookup_is_never_read_as_order_not_found(status, reason, code_, refused, failed, text):
    """Only the RSA's own 403 (bounded reason + code, never the error text) is «không tìm thấy»;
    any other failure is lookup_failed: no conclusion, no reply to the Requester (review P1)."""
    step = _steps()[_FACTS[0]]
    col = _derive(step, {"order_code": code(1509), "found_code": "", "item_status": status,
                         "item_reason": reason, "item_code": code_, "status": None, "serials": None,
                         "total_voucher": None, "timeline": None, "modified": None, "created": None,
                         "status_name": None, "reason_cancel": None, "monitor_email": "nv@example.com",
                         "read_error": "McpCallError: lc-rsa-order-read.getOrderHistory báo lỗi: 403"})
    assert (col["rsa_refused"], col["lookup_failed"], col["failure_text"]) == (refused, failed, text)
    assert col["order_found"] == 0 and col["fact_item"]["order_found"] == 0
    assert col["failed_line"] == (f"{code(1509)} ({text})" if failed else None)
    assert "McpCallError" not in col["order_sentence"]        # the note is a Jira comment: no raw tool text


def test_a_failed_lookup_holds_the_conclusion_and_every_hand_off():
    steps = _steps()
    for sid in ("s04a_facts", "s04a_detect", "s04b_conclusion"):
        ok = {"s00b_ticket_facts": {"rows_derived": [{"has_monitor": 1}]},
              "s00c_requester_info": {"rows_derived": [{"requester_ok": 1}]},
              "s01c_order_plan": {"rows_derived": [{"n_lookup_failed": 0}]}}
        assert eval_guard_tristate(steps[sid]["guard"], ok) is True, sid
        held = {**ok, "s01c_order_plan": {"rows_derived": [{"n_lookup_failed": 1}]}}
        assert eval_guard_tristate(steps[sid]["guard"], held) is False, sid
        missing = {**ok, "s00c_requester_info": {"rows_derived": [{"requester_ok": 0}]}}
        missing.pop("s01c_order_plan")                    # Bước 2.1 stop: s01c skipped, still concludes
        assert eval_guard_tristate(steps[sid]["guard"], missing) is True, sid
    degrade = steps["s04a_facts"]["degrade_when_skipped"]
    assert degrade["cases"][0]["when"] == "s01c_order_plan.rows_derived.0.n_lookup_failed > 0"
    assert "${s01c_order_plan.rows_derived.0.failed_text}" in degrade["cases"][0]["reason"]
    assert steps["s04c_points_evidence"]["guard"].endswith("s01c_order_plan.rows_derived.0.n_lookup_failed == 0")
    plan = steps["s01c_order_plan"]
    col = _derive(plan, {"ledger": None, "notes": None, "serial_lists": None,
                         "failed_lines": [None, f"{code(2207)} (lỗi kết nối)"]})
    assert (col["n_lookup_failed"], col["failed_text"]) == (1, f"{code(2207)} (lỗi kết nối)")


def test_the_ledger_is_one_table_windowed_per_order_and_imaged_per_order():
    steps = _steps()
    win = steps["s03g_points_window"]
    assert win["skill_ref"] == {"skill_id": "table_row_window", "version": "1.1.0"}
    assert win["params"]["group_by"] == "order_code"
    # a match is the order's OWN rows (a customer's ledger holds other orders' lines too) …
    assert win["params"]["match_column"] == "own_code"
    # … and «nearest the cancel time» is per order through a derived distance column
    assert (win["params"]["nearest_column"], win["params"]["on_no_match"]) == ("gap", "nearest")
    assert win["inputs"]["nearest_value"] == "0"
    assert steps["s03f_points_sorted"]["params"]["by"][0]["field"] == "row_offset"
    for sid, col in (("s02c_voucher_evidence", "Mã đơn"), ("s04c_points_evidence", "Mã đơn")):
        step = steps[sid]
        assert step["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.2.0"}
        assert (step["params"]["group_by"], step["params"]["header_key"], step["params"]["max_groups"]) == (
            col, "order_code", 5)
        assert "{Mã đơn}" in step["inputs"]["filename"] and step["params"]["columns"][0] == col
    assert steps["s04c_points_evidence"]["inputs"]["header"] == "${s04b_conclusion.rows_mapped}"


def test_gap_is_the_distance_to_the_orders_own_cancel_time_not_a_shared_one():
    import pandas as pd

    marks = {d["as"]: d for d in _steps()["s03d_points_marks"]["params"]["derivations"]}
    def row(order, cancel):
        return {"order_code": order, "transactionCode": order, "cancel_time": pd.Timestamp(cancel),
                "transactionDate": pd.Timestamp("2026-11-01T03:31:00Z"), "newer": "yes"}

    for order, cancel, gap in (("A", "2026-11-01T03:30:00Z", 60.0), ("B", "2026-11-01T03:00:00Z", 1860.0)):
        col = row(order, cancel)
        for name in ("own_code", "gap", "order_newer_key"):
            col[name] = evaluate(marks[name]["expr"], {"col": col})
        assert (col["own_code"], col["gap"], col["order_newer_key"]) == (order, gap, f"{order}|yes")
    other = {**row("A", "2026-11-01T03:30:00Z"), "transactionCode": "VC-USE-1"}
    assert evaluate(marks["own_code"]["expr"], {"col": other}) == ""     # another line of the ledger


# ── D3 + worst wins ───────────────────────────────────────────────────────────────────────────

def _order(check_id: str, order: str = code(1503), **kw) -> dict:
    """``s04d_order_text`` on one order's conclusion row."""
    step = _steps()["s04d_order_text"]
    col = {"check_id": check_id, "order_code": order, "order_sentence": f"Đơn {order} trên RSA: ...",
           "voucher_sentence": "", "points_sentence": "", "reason": "r", "pl": None, "assignee": None,
           "team": None, "pl_in": None, "n_orders": 1, **kw}
    return _derive(step, col)


def _distinct(rows: list[dict], name: str) -> list:
    out: list = []
    for r in rows:
        v = r.get(name)
        if v is not None and str(v).strip() != "" and v not in out:
            out.append(v)
    return out


def _ticket(rows: list[dict], **kw) -> dict:
    """``s04d_ticket_text`` over the per-order rows — the projections the engine builds from ``*``."""
    step = _steps()["s04d_ticket_text"]
    col = {"assignees": _distinct(rows, "action_assignee"), "blocks": _distinct(rows, "block"),
           "checks": _distinct(rows, "check_id"), "codes_text": ", ".join(r["order_code"] for r in rows),
           "issue_key": "TADS-1", "issue_type": "", "missing_text": "SĐT khách hàng",
           "keeps": _distinct(rows, "keeps_w1_02"), "pls": _distinct(rows, "action_pl"),
           "points_files": None, "voucher_files": None,
           "reply_actions": _distinct(rows, "reply_action_line"),
           "reply_causes": _distinct(rows, "reply_cause_line"),
           "reply_results": _distinct(rows, "reply_result_line"), "requester_sentence": "",
           "scope_note": "", "teams": _distinct(rows, "action_team"), **kw}
    return _derive(step, col)


def _guard(sid: str, route: str, check_id: str = "refunded") -> bool:
    vars_ = {"s04b_conclusion": {"rows_mapped": [{"check_id": check_id}]},
             "s04d_ticket_text": {"rows_derived": [{"route": route}]}}
    return eval_guard_tristate(_steps()[sid]["guard"], vars_) is True


def test_the_hand_off_guards_follow_the_ticket_level_route():
    assert (_guard("s04e_handoff", "w1_02"), _guard("s04f_handoff", "w1_02")) == (True, False)
    assert (_guard("s04e_handoff", "w1_04"), _guard("s04f_handoff", "w1_04")) == (False, True)
    vars_ = {"s04b_conclusion": {"rows_mapped": []}}      # nothing concluded (no Monitor email): neither
    for sid in ("s04e_handoff", "s04f_handoff"):
        assert eval_guard_tristate(_steps()[sid]["guard"], vars_) is not True
    steps = _steps()
    assert steps["s04f_handoff"]["params"]["target_workflow"] == "wf_ams_w1_04"
    assert steps["s04f_handoff"]["params"]["allowed_targets"] == ["wf_ams_w1_04"]
    assert steps["s04f_handoff"]["params"]["item_key"] == "${issue_key}:reply"
    assert steps["s04f_handoff"]["params"]["handoff_inputs"]["keep_status"] is True
    assert steps["s04e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"
    assert steps["s04e_handoff"]["params"]["handoff_inputs"]["pl"] == "${s04d_ticket_text.rows_derived.0.handoff_pl?}"


@pytest.mark.parametrize("check_id", REPLY + KEEP_W1_02)
def test_one_order_goes_to_the_hand_off_of_its_conclusion(check_id):
    row = _order(check_id)
    assert row["keeps_w1_02"] == int(check_id in KEEP_W1_02)
    assert _ticket([row])["route"] == ("w1_02" if check_id in KEEP_W1_02 else "w1_04")


@pytest.mark.parametrize(("checks", "route"), [
    (("not_refunded", "refunded"), "w1_02"),
    (("order_not_cancelled", "not_refunded"), "w1_02"),            # the FIRST order does not decide
    (("not_refunded", "order_not_found"), "w1_02"),
    (("refunded", "order_not_found"), "w1_02"),                    # images of the refunded order go up
    (("no_phone", "no_voucher_line"), "w1_02"),
    (("order_not_cancelled", "no_voucher_line"), "w1_04"),
    (("order_not_found", "order_not_cancelled", "no_voucher_line"), "w1_04"),
])
def test_worst_wins_over_several_orders(checks, route):
    rows = [_order(c, code(1500 + i + 1)) for i, c in enumerate(checks)]
    assert _ticket(rows)["route"] == route


def test_the_pl_of_the_order_that_needs_action_goes_up_and_the_note_lists_every_order():
    rows = [_order("order_not_cancelled", code(1503), n_orders=2),
            _order("not_refunded", code(1502), n_orders=2, pl="PL2.2", assignee="CuongVD", team="loyalty")]
    ticket = _ticket(rows)
    assert (ticket["route"], ticket["handoff_pl"], ticket["handoff_assignee"], ticket["handoff_team"]) == (
        "w1_02", "PL2.2", "CuongVD", "loyalty")
    note = ticket["ticket_note"]
    # #2451: b179bf5c (INC-15.1/15.2) — the note lists every order but no «Kết luận» / PL line
    assert note.index(f"Đơn {code(1503)} trên RSA") < note.index(f"Đơn {code(1502)} trên RSA")
    assert "Kết luận" not in note and "Chuyển PL" not in note
    assert ticket["reply_result"] == "" and ticket["is_reply"] == 0
    only = _ticket([_order("no_phone", code(1507))])
    assert only["handoff_pl"] is None and "Kết luận" not in only["ticket_note"]
    assert f"Đơn {code(1507)} trên RSA" in only["ticket_note"]


@pytest.mark.parametrize("check_id", REPLY)
def test_a_comment_only_order_writes_a_requester_reply_without_internal_wording(check_id):
    row = _order(check_id)
    ticket = _ticket([row])
    assert ticket["is_reply"] == 1 and ticket["reply_result"] and ticket["reply_cause"]
    assert (ticket["reply_action"] != "") is (check_id in ("missing_requester_info", "order_not_found"))
    assert ticket["evidence_files"] == []
    for text in (ticket["reply_result"], ticket["reply_cause"], ticket["reply_action"]):
        assert "1. Confirm" not in text and "2. In Progress" not in text and "McpCallError" not in text


def test_the_reply_lists_each_orders_conclusion_and_the_cap_note():
    note = "Ticket có 7 mã đơn; chỉ đọc 5 mã đầu, bỏ qua A, B — AMS kiểm tay các mã này."
    rows = [_order("order_not_cancelled", code(1503)), _order("no_voucher_line", code(1508)),
            _order("order_not_found", code(1509), order_sentence="Đơn x: RSA trả về đơn rỗng — thô (RSA báo: McpCallError 403)")]
    ticket = _ticket(rows, scope_note=note)
    for c in (code(1503), code(1508), code(1509)):
        assert c in ticket["reply_result"]
    assert ticket["reply_result"].endswith(note)
    assert "McpCallError" not in ticket["reply_cause"] and code(1509) in ticket["reply_cause"]
    assert code(1509) in ticket["reply_action"]
    missing = _ticket([_order("missing_requester_info", "")], missing_text="mã đơn hàng, SĐT khách hàng")
    assert missing["reply_cause"] == "Ticket chưa có: mã đơn hàng, SĐT khách hàng."
    assert "(ticket chưa có số đơn)" in missing["reply_result"]


def test_the_evidence_files_are_every_voucher_and_every_points_image_of_the_run():
    def d(name):
        return {"filename": name, "ref": f"minio://{name}", "format": "png"}

    ticket = _ticket([_order("not_refunded")], voucher_files=[d("v1.png"), d("v2.png")], points_files=[d("p1.png")])
    assert [f["filename"] for f in ticket["evidence_files"]] == ["v1.png", "v2.png", "p1.png"]
    assert _ticket([_order("not_refunded")])["evidence_files"] == []


# ── the golden: the new cases, then red-on-revert ─────────────────────────────────────────────

def _run(tmp_path, pack: dict):
    return run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, "long_chau"),
                      tenant="long_chau", model=intake_model)


def _view() -> dict:
    return install_view(load_pack_file(PACK_FILE))


def _mutated(mutate) -> dict:
    pack = _view()
    mutate(_steps(pack), pack)
    return pack


def _red(tmp_path, mutate) -> set[str]:
    code_, scores, _ = _run(tmp_path, _mutated(mutate))
    assert code_ == 1
    return {c["id"] for c in scores["cases"] if not c["strict"]}


def test_the_golden_is_green_and_carries_the_new_cases(tmp_path):
    cases = [json.loads(line)["id"] for line in
             (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]]
    assert NEW_CASES <= set(cases) and len(cases) == 35
    code_, scores, _ = _run(tmp_path, _view())
    assert code_ == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0


def _derivation(steps: dict, sid: str, name: str) -> dict:
    return next(d for d in steps[sid]["params"]["derivations"] if d["as"] == name)


def _no_extraction(steps: dict, pack: dict) -> None:
    _derivation(steps, S00N, "all_codes")["expr"] = "col['typed_ok']"


def _no_cap(steps: dict, pack: dict) -> None:
    _derivation(steps, S00N, "codes")["expr"] = "col['all_codes']"
    _derivation(steps, S00N, "n_dropped")["expr"] = "0"


def _typed_never_wins(steps: dict, pack: dict) -> None:
    _derivation(steps, S00N, "all_codes")["expr"] = (
        "col['ticket_codes'] if len(col['ticket_codes']) > 0 else col['typed_ok']")


def _order_always_given(steps: dict, pack: dict) -> None:
    _derivation(steps, "s00c_requester_info", "order_given")["expr"] = "1"


def _first_code_only(steps: dict, pack: dict) -> None:
    """Revert D2: only the first code is looked up (the D1 state)."""
    _derivation(steps, "s00b_ticket_facts", "lookup")["expr"] = (
        "[{'order_code': c, 'monitor_email': col['monitor_email']} for c in (col['codes'] or [])[:1]] "
        "if col['has_monitor'] == 1 else []")


def _first_order_decides(steps: dict, pack: dict) -> None:
    """Revert worst-wins: the first order's conclusion routes the whole ticket."""
    _derivation(steps, "s04d_ticket_text", "route")["expr"] = (
        "'w1_02' if col['checks'][0] in ['refunded', 'history_incomplete', 'not_refunded', 'no_phone'] else 'w1_04'")


def _all_to_w1_02(steps: dict, pack: dict) -> None:
    """Revert D3: only missing_requester_info goes to W1-04 (the #2260 state)."""
    _derivation(steps, "s04d_ticket_text", "route")["expr"] = (
        "'w1_04' if col['checks'] == ['missing_requester_info'] else 'w1_02'")


def _failure_is_not_found(steps: dict, pack: dict) -> None:
    """Revert the review fix: every failed lookup reads as «không tìm thấy» (no lookup_failed)."""
    _derivation(steps, "s01b_order_facts", "lookup_failed")["expr"] = "0"


def _refusal_is_a_failure(steps: dict, pack: dict) -> None:
    _derivation(steps, "s01b_order_facts", "rsa_refused")["expr"] = "0"


def _pl_to_w1_04(steps: dict, pack: dict) -> None:
    _derivation(steps, "s04d_ticket_text", "route")["expr"] = "'w1_04'"


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_extraction, {"o1_order_code_read_from_ticket_text", "x6_more_than_five_codes_over_description_and_comments"}),
    (_no_cap, {"x6_more_than_five_codes_over_description_and_comments"}),
    (_typed_never_wins, {"o2_typed_code_wins_over_ticket_text"}),
    (_order_always_given, {"o5_no_order_code_anywhere", "o6_typed_code_wrong_shape_dropped_and_said"}),
    (_first_code_only, {"x1_refunded_and_not_refunded_worst_wins", "x2_two_comment_only_orders_go_w1_04",
                        "x3_not_found_and_not_cancelled_go_w1_04", "x5_no_phone_refunded_and_no_voucher_line",
                        "x6_more_than_five_codes_over_description_and_comments"}),
    (_first_order_decides, {"x7_comment_only_first_then_pl_order"}),
    (_all_to_w1_02, {"a_not_cancelled", "b_cancelled_no_voucher_line", "x2_two_comment_only_orders_go_w1_04",
                     "x3_not_found_and_not_cancelled_go_w1_04"}),
    (_failure_is_not_found, {"x8_lookup_failure_degrades_without_hand_off"}),
    (_refusal_is_a_failure, {"x3_not_found_and_not_cancelled_go_w1_04", "x4_refunded_and_not_found_keeps_w1_02"}),
    (_pl_to_w1_04, {"c_cancelled_refunded", "d_cancelled_not_refunded_no_serial",
                    "x1_refunded_and_not_refunded_worst_wins"}),
])
def test_the_golden_is_red_when_a_2297_rule_is_reverted(tmp_path, mutate, red):
    """Red-on-revert, one per rule: no ticket extraction / no cap note / typed not winning / the order
    always counted as given / only the first code looked up / the first order deciding the route /
    comment-only conclusions back on W1-02 / PL conclusions on W1-04 / a failed lookup read as «không tìm
    thấy» / the RSA's own 403 read as a failed lookup."""
    failed = _red(tmp_path, mutate)
    assert red <= failed, (red - failed, failed)
