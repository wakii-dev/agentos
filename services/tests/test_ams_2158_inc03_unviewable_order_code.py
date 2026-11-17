"""#2158 — INC-03.1 2.2.0 / INC-03.2 2.1.0 / W1-04 1.9.0 (specs ams-inc-03-1-aegis R-15…R-18,
ams-inc-03-2-aegis R-10…R-13; B approve 2026-11-16; CI case TADS-67046).

Offline, no DB: the pack's own expressions run through ``specs.expr_engine`` (as the
``column_derive`` op runs them), its rules through the vectorised condition mask and its guards
through ``specs.guard``. Both workflows share the step frame, so every test runs on both.

1. An order read refused with ``report[].reason = not_permitted`` (any code) is ``unviewable``
   — "chưa xem được đơn: Monitor thiếu quyền RSA Long Châu hoặc mã đơn không đúng" — never
   ``not_found`` and never read from the error TEXT; an empty answer is ``not_found``.
2. A ticket ``order_unviewable`` hands WF-W1-04 a note for the Monitor (no requester tag).
3. Every WF-W1-04 hand-off keeps the ticket's status (``keep_status``); W1-04 then skips the
   three transition rounds.
4. The order code on the image (R-8 rule, 23 digits): a code on no ticket order ⇒
   ``code_mismatch``, digits that are not 23 ⇒ ``code_invalid``, no code ⇒ no error.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests.test_s3_w2_pack import _fires

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W2_OVERLAY = PACKS / "authoring/ams-w2-order-payment-investigation.json"
WORKFLOWS = ("wf_ams_inc_03_1", "wf_ams_inc_03_2")


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _steps(path: Path, wf_id: str) -> dict[str, dict]:
    wf = next(w for w in _load(path)["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(step: dict, row: dict) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


# ── 1. classification of the order read: bounded reason, never text ──────────

def _orders(wf: str, items: list, report: list) -> list[dict]:
    return _derive(_steps(W2, wf)["s03b_order_list"], {
        "codes": ["LC-1"], "items": items, "report": report, "monitor": "m@mock.example"})["orders"]


RSA_403 = ("call failed, status: 403, response: {\"message\": \"Đơn hàng không tồn tại hoặc "
           "khách hàng đã ẩn đơn\"}")


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("code", "error"), [
    ("upstream_forbidden", RSA_403),                                         # TADS-67046
    ("forbidden", "Monitor m không có quyền xem đơn trên lc-rsa-order-read"),  # the gateway
    ("forbidden", "any other wording"),                                      # text never read
])
def test_a_not_permitted_refusal_is_unviewable_whatever_the_code_or_text(wf, code, error):
    order = _orders(wf, [None], [{"index": 0, "status": "failed", "error": error,
                                  "reason": "not_permitted", "code": code}])[0]
    assert (order["found"], order["unviewable"], order["not_found"]) == (0, 1, 0)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_empty_answer_is_not_found_and_a_failure_without_reason_is_a_lookup_error(wf):
    empty = _orders(wf, [{}], [{"index": 0, "status": "succeeded"}])[0]
    assert (empty["found"], empty["unviewable"], empty["not_found"]) == (0, 0, 1)
    # a 403 TEXT without the bounded reason (a run recorded before ITEM_REASON_PATCH, or not an
    # MCP failure) is never guessed: neither unviewable nor not_found ⇒ lookup_error
    bare = _orders(wf, [None], [{"index": 0, "status": "failed", "error": RSA_403}])[0]
    assert (bare["found"], bare["unviewable"], bare["not_found"]) == (0, 0, 0)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_read_no_longer_matches_error_text(wf):
    text = json.dumps(_steps(W2, wf)["s03b_order_list"], ensure_ascii=False)
    assert "denied_text" not in text and "'403'" not in text
    assert "map_value('reason', col['report'][i], '')" in text
    assert "regex_match(r['error']" not in text


# ── 4. the order code on the image (R-8 rule) ─────────────────────────────────

def _image(wf: str, order_code) -> dict:
    row = {"read": [{"file": "a.png", "text": "x"}],
           "ex": [{"extraction": {"data": {"order_code": order_code, "amount": "100.000 đ",
                                           "paid_at": "10:04 04/11/2026",
                                           "transaction_ref": "TX-1"}}}],
           "not_read": [], "ocr_unread": [], "fetch_failed": []}
    return _derive(_steps(W2, wf)["s02e_image_rows"], row)["images"][0]


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("raw", "code", "state"), [
    (None, "", "none"), ("", "", "none"), ("không có", "", "none"),
    ("99001000000000000000331", "99001000000000000000331", "valid"),
    ("Mã đơn: 9900 1000 0000 0000 0000 331", "99001000000000000000331", "valid"),
    ("9900100000000000000033", "", "invalid"),             # 22 digits (B: an error)
    ("990010000000000000003310", "", "invalid"),           # 24 digits
])
def test_the_image_order_code_follows_the_23_digit_rule(wf, raw, code, state):
    got = _image(wf, raw)
    assert (got["code"], got["code_state"]) == (code, state)


def _facts(wf: str, orders: list[dict], usable: list[dict], **kw) -> list[dict]:
    base = {"error_text": "", "order_status": "x", "total_bill": 100000, "created_at": "",
            "payment_code": "P1", "order_is_payment": True, "h": None, "found": 1,
            "unviewable": 0, "not_found": 0, "serials": [], "total_voucher": 0,
            "order_txns": [{"code": "TX-1", "amounts": [100000]}]}
    row = {"orders": [{**base, **o} for o in orders], "usable": usable, "unusable_count": 0,
           "fetch_failed_count": 0, "matched": None, "windows": None, "amb_rows": None,
           "multi": 1 if len(orders) > 1 else 0, "tolerance": 5000, "use_case": "x",
           "project": "TADS", "monitor": "m@mock.example"}
    row.update(kw)
    return _derive(_steps(W2, wf)["s04i_order_facts"], row)["facts"]


def _img(code: str = "", state: str = "none", ref: str = "TX-1", file: str = "a.png") -> dict:
    return {"file": file, "txn_ref": ref, "amount": 100000, "order_code": code or "",
            "code": code if state == "valid" else "", "code_state": state}


OTHER = "99001000000000000000999"
LC1 = "99001000000000000000331"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_coded_for_no_ticket_order_is_a_code_mismatch(wf):
    fact = _facts(wf, [{"orderCode": LC1}], [_img(OTHER, "valid")])[0]
    assert (fact["state"], fact["mismatch_field"], fact["image_order_codes"]) == (
        "code_mismatch", "mã đơn", OTHER)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_digits_that_are_not_23_are_a_code_invalid(wf):
    fact = _facts(wf, [{"orderCode": LC1}], [_img("9900100000000000000033", "invalid")])[0]
    assert (fact["state"], fact["mismatch_field"]) == ("code_invalid", "mã đơn")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_without_a_code_or_with_the_orders_code_is_never_an_error(wf):
    assert _facts(wf, [{"orderCode": LC1}], [_img()])[0]["state"] == "ok"
    assert _facts(wf, [{"orderCode": LC1}], [_img(LC1, "valid")])[0]["state"] == "ok"
    # a matching image still wins over a foreign / invalid one (OQ-16)
    both = [_img(OTHER, "valid", file="b.png"), _img("123", "invalid", file="c.png"), _img()]
    assert _facts(wf, [{"orderCode": LC1}], both)[0]["state"] == "ok"
    # an image with no usable match and no code keeps the old states (TADS-67046's image)
    assert _facts(wf, [{"orderCode": LC1}], [_img(ref="TX-9")])[0]["state"] == "txn_missing"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_coded_for_another_order_of_the_ticket_belongs_to_that_order(wf):
    second = "99001000000000000000332"
    facts = _facts(wf, [{"orderCode": LC1}, {"orderCode": second}], [_img(LC1, "valid")],
                   matched=[], windows=[])
    states = {f["orderCode"]: f["state"] for f in facts}
    assert states == {LC1: "ok", second: "no_image"}   # never code_mismatch for the second


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_state_order_unviewable_then_fetch_failed_then_code(wf):
    assert _facts(wf, [{"orderCode": LC1, "found": 0, "unviewable": 1}], [])[0]["state"] == \
        "unviewable"
    assert _facts(wf, [{"orderCode": LC1}], [_img(OTHER, "valid")],
                  fetch_failed_count=1)[0]["state"] == "fetch_failed"   # a system fault first


# ── rules: one conclusion each, routed like the owner decided ─────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_new_order_states_have_their_own_conclusion(wf):
    rules = _steps(W2, wf)["s06a_detect"]["params"]["rules"]
    fact = {"pay_flag": "yes", "voucher_state": "not_checked"}
    assert {s: _fires(rules, {**fact, "state": s}) for s in (
        "unviewable", "code_mismatch", "code_invalid")} == {
        "unviewable": ["order_unviewable"], "code_mismatch": ["order_code_mismatch"],
        "code_invalid": ["order_code_invalid"]}
    assert "permission_denied" not in json.dumps(_steps(W2, wf), ensure_ascii=False)
    problem = next(d["expr"] for d in _steps(W2, wf)["s06b_ticket_facts"]["params"][
        "derivations"] if d["as"] == "n_problem")
    assert "'order_code_mismatch', 'order_code_invalid'" in problem


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_order_unviewable_goes_to_w1_04_keeping_the_status(wf):
    steps = _steps(W2, wf)
    hand = steps["s06j_handoff"]
    text = _ticket_text(wf, "order_unviewable", monitor_lines=["chưa xem được đơn LC-1 — x"],
                        has_monitor=1)
    decision = {"s06c_ticket_decision": {"decisions": [{"check_id": "order_unviewable"}]},
                "s06f_ticket_text": {"rows_derived": [text]}}
    assert text["stop_to_monitor"] == 1
    assert _guard(hand["guard"], decision) is True
    assert hand["params"]["handoff_inputs"]["keep_status"] is True
    assert "order_unviewable" not in hand["degrade_when_skipped"]["cases"][0]["when"]
    assert "'lookup_error', 'fetch_failed'" in hand["degrade_when_skipped"]["cases"][0]["when"]
    assert _guard(steps["s06i_handoff"]["guard"], {**decision, "pl": "PL1.2"}) is False


def _ticket_text(wf: str, decision: str, monitor_lines=None, **kw) -> dict:
    row = {"note_lines": None, "image_lines": None, "fields": None, "decision": decision,
           "decision_reason": "r", "reporter_name": "nv.mau", "reporter": "nv.mau",
           "unusable_text": "", "fetch_failed_text": "", "requester_lines": None, "asks": None,
           "monitor_lines": monitor_lines, "codes_phrase": "đơn LC-1"}
    row.update(kw)
    return _derive(_steps(W2, wf)["s06f_ticket_text"], row)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_unviewable_note_is_for_the_monitor_and_tags_no_requester(wf):
    line = _derive(_steps(W2, wf)["s06e_order_lines"], {
        "orderCode": "LC-1", "check_id": "order_unviewable", "image_amounts": None,
        "image_refs": None, "matched_ref": None, "is_payment": "chưa có", "total_bill": None,
        "error_text": None, "mismatch_field": None, "voucher_text": None})
    assert line["monitor_line"] == ("chưa xem được đơn LC-1 — Monitor thiếu quyền RSA Long Châu "
                                    "hoặc mã đơn không đúng")
    assert (line["requester_line"], line["requester_ask"]) == ("", "")
    got = _ticket_text(wf, "order_unviewable", monitor_lines=[line["monitor_line"]])
    reply = (got["reply_result"], got["reply_cause"], got["reply_action"])
    assert reply[0] == ("Chưa kiểm tra được thanh toán: chưa xem được đơn LC-1 — Monitor thiếu "
                        "quyền RSA Long Châu hoặc mã đơn không đúng.")
    assert all(r and "[~" not in r and "nv.mau" not in r for r in reply)
    gate = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": reply[0], "cause": reply[1],
        "requester_action": reply[2], "keep_status": True})
    assert (gate["ready"], gate["keep_status_run"]) == (1, True)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_code_problem_asks_the_requester_with_the_code_named(wf):
    step = _steps(W2, wf)["s06e_order_lines"]
    base = {"orderCode": "LC-1", "image_amounts": None, "image_refs": None, "matched_ref": None,
            "is_payment": "true", "total_bill": 1, "error_text": None, "voucher_text": None,
            "mismatch_field": "mã đơn"}
    mismatch = _derive(step, {**base, "check_id": "order_code_mismatch",
                              "image_order_codes": OTHER})
    assert mismatch["requester_line"] == (
        f"Đơn LC-1: mã đơn trên ảnh ({OTHER}) không trùng khớp với mã đơn của ticket")
    assert mismatch["requester_field"] == "mã đơn"
    invalid = _derive(step, {**base, "check_id": "order_code_invalid",
                             "image_order_codes": "123"})
    assert invalid["requester_line"] == (
        "Đơn LC-1: mã đơn trên ảnh (123) không hợp lệ, không đủ 23 chữ số")


# ── 3. W1-04 keeps the status when asked ──────────────────────────────────────

TRANSITIONS = ("s05a_jira_get_transitions", "s05b_transition", "s05c_jira_transition",
               "s06a_jira_get_transitions", "s06b_transition", "s06c_jira_transition",
               "s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")


def test_w1_04_keep_status_skips_every_transition_but_not_the_card_or_the_comment():
    steps = _steps(W1, "wf_ams_w1_04")
    matched = {"matched": [{"id": "161"}]}
    for keep, want in ((True, False), (False, True)):
        vars_ = {"s01b_reply_check": {"rows_derived": [{"ready": 1, "keep_status_run": keep}]},
                 "s05b_transition": matched, "s06b_transition": matched,
                 "s07b_transition": matched, "s01_jira_get_issue": {"status": "0. OPEN"}}
        assert {sid: _guard(steps[sid]["guard"], vars_) for sid in TRANSITIONS} == \
            {sid: want for sid in TRANSITIONS}, keep
        for sid in ("s03_approval", "s04_jira_add_comment"):
            assert _guard(steps[sid]["guard"], vars_) is True, (sid, keep)
        unless = steps["s07c_jira_transition"]["degrade_when_skipped"]["unless"]
        assert _guard(unless, vars_) is keep    # a kept status is not a degraded run


@pytest.mark.parametrize(("value", "want"), [(True, True), ("true", True), (None, False),
                                             (False, False), ("", False)])
def test_w1_04_reads_keep_status_as_a_flag(value, want):
    got = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": "r", "cause": "c", "requester_action": None,
        "keep_status": value})
    assert got["keep_status_run"] is want


def test_w1_04_declares_keep_status_as_a_hand_off_flag():
    wf = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_04")
    item = next(i for i in wf["definition"]["inputs"] if i["name"] == "keep_status")
    assert (item["type"], item["required"], item["handoff_only"]) == ("boolean", False, True)
    assert wf["version"] == "1.9.0"


def test_the_finished_pack_matches_the_overlay_for_the_2158_steps():
    for wf in WORKFLOWS:
        overlay = _load(W2_OVERLAY)["workflows"][wf]
        finished = _steps(W2, wf)
        for sid in ("s02e_image_rows", "s03b_order_list", "s04i_order_facts", "s06a_detect",
                    "s06b_ticket_facts", "s06c_ticket_decision", "s06e_order_lines",
                    "s06f_ticket_text", "s06j_handoff"):
            for part in ("params", "inputs"):
                for key, value in (overlay["steps"][sid].get(part) or {}).items():
                    assert finished[sid][part][key] == value, (wf, sid, part, key)
    versions = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    assert (versions["wf_ams_inc_03_1"], versions["wf_ams_inc_03_2"]) == ("2.2.1", "2.1.1")  # #2175


# ── #2158 item 2: every stop of the ticket ⇒ a note for the Monitor via WF-W1-04 ────────

STOPS = ("text_too_long", "too_many_codes", "no_image", "too_many_images", "order_unviewable",
         "lookup_error", "fetch_failed", "no_result")
STOPS_BY_WF = {"wf_ams_inc_03_1": STOPS, "wf_ams_inc_03_2": STOPS + ("no_voucher",)}


def _route(wf: str, decision: str, has_monitor: int) -> dict:
    """Which hand-off runs and whether the run degrades, for one ticket decision."""
    from services.runtime.specs.run_terminal import degrade_causes

    text = _ticket_text(wf, decision, monitor_lines=["chưa xem được đơn LC-1 — x"],
                        has_monitor=has_monitor, decision_reason="Lý do mẫu — việc cần làm mẫu",
                        note_lines=["Đơn LC-1 — chi tiết mẫu."])
    steps = _steps(W2, wf)
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": decision,
                                                     "reason": "Lý do mẫu"}]},
             "s06f_ticket_text": {"rows_derived": [text]}, "s06d_conclusion": {"rows_mapped": []},
             "pl": None, "project_key": "TADS"}
    ran = {sid: _guard(steps[sid]["guard"], vars_) is True
           for sid in ("s06i_handoff", "s06j_handoff")}
    results = {sid: ({"skipped": True} if not ok else {"ok": True}) for sid, ok in ran.items()}
    causes = degrade_causes([steps[sid] for sid in ran], results, vars_=vars_)
    return {"ran": ran, "degraded": bool(causes), "text": text}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_stop_with_a_monitor_hands_w1_04_a_note_and_still_degrades(wf):
    for decision in STOPS_BY_WF[wf]:
        got = _route(wf, decision, has_monitor=1)
        assert got["ran"] == {"s06i_handoff": False, "s06j_handoff": True}, decision
        assert got["degraded"] is True, decision     # AMS still sees the stop on the run
        text = got["text"]
        reply = (text["reply_result"], text["reply_cause"], text["reply_action"])
        assert all(reply), decision
        assert all("[~" not in r and "nv.mau" not in r for r in reply), decision  # Monitor only
        gate = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
            "issue_key": "TADS-1", "result": reply[0], "cause": reply[1],
            "requester_action": reply[2], "keep_status": True})
        assert (gate["ready"], gate["keep_status_run"]) == (1, True), decision


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_stop_reply_names_the_reason_and_what_to_do(wf):
    text = _route(wf, "lookup_error", has_monitor=1)["text"]
    assert text["reply_result"] == "Quy trình kiểm tra thanh toán chưa kết luận được đơn LC-1."
    assert text["reply_cause"] == "Lý do mẫu — việc cần làm mẫu. Đơn LC-1 — chi tiết mẫu."
    assert text["reply_action"].startswith("Monitor kiểm tra và xử lý theo lý do trên")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_no_monitor_and_stops_without_a_monitor_keep_the_old_degrade_without_hand_off(wf):
    for decision in ("no_monitor",) + STOPS_BY_WF[wf][:4]:
        got = _route(wf, decision, has_monitor=0)
        assert got["ran"] == {"s06i_handoff": False, "s06j_handoff": False}, decision
        assert got["degraded"] is True and got["text"]["stop_to_monitor"] == 0, decision
        assert got["text"]["reply_result"] == "", decision


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_requester_and_conclusion_branches_are_not_stops(wf):
    for decision in ("needs_requester", "no_order_code"):
        got = _route(wf, decision, has_monitor=1)
        assert got["ran"]["s06j_handoff"] is True and got["degraded"] is False, decision
        assert got["text"]["stop_to_monitor"] == 0, decision
    concluding = "paid" if wf == "wf_ams_inc_03_1" else "paid_voucher_used"
    assert _route(wf, concluding, has_monitor=1)["ran"]["s06j_handoff"] is False
