"""#2158 — INC-03.1 2.2.0 / INC-03.2 2.1.0 / W1-04 1.9.0 (specs ams-inc-03-1-aegis R-15…R-18,
ams-inc-03-2-aegis R-10…R-13; B approve 2026-11-16; CI case TADS-67046).

Offline, no DB: the pack's own expressions run through ``specs.expr_engine`` (as the
``column_derive`` op runs them), its rules through the vectorised condition mask and its guards
through ``specs.guard``. Both workflows share the step frame, so every test runs on both.

1. An order read refused with ``report[].reason = not_permitted`` is classified from the bounded
   ``code`` only, never from the error TEXT. #2190 (B approve 2026-11-17, reverses #2158 here):
   RSA's own 403 (``upstream_forbidden``) is ``not_found`` — the order does not exist or the
   customer hid it (aegis contract) — and the gateway's ``forbidden`` is a ``lookup_error``;
   the ``unviewable`` state is gone. An empty answer is ``not_found``.
2. (#2158, removed by #2190: the ``order_unviewable`` note for the Monitor.)
3. Every WF-W1-04 hand-off keeps the ticket's status (``keep_status``); W1-04 then skips the
   three transition rounds.
4. The order code on the image (R-8 rule, 23 digits): a code on no ticket order ⇒
   ``code_mismatch``, no code ⇒ no error. #2252 (B chốt 2026-11-18, reverses #2158 here):
   digits that are not 23 are NO code (``code_state`` none) — the shop's screen with its 8-digit
   web code (TADS-67150) is used like any picture; ``code_invalid`` is gone. A wrong-length
   code on the TICKET is the new ticket rule ``order_code_invalid``
   (``test_ams_2252_amount_rule.py``). #2266 (B chốt 2026-11-18): a transfer without a code
   belongs to an order only once the reporter confirms it (``transfer_unconfirmed`` until then)
   and every order also needs its detail image (``test_ams_2266_evidence_rule.py``).

Red when reverted: each test below. The #2190 ticket-level routing of the 403 lives in
``test_ams_2190_handoff_version_rsa_403.py``.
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

    # A step's CONSTANT row inputs (no template ref) reach it at run time; the caller's row
    # only supplies the template ones (#2426: concluded_checks / unpaid_checks are data).
    rows = (step.get("inputs") or {}).get("rows")
    const = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    col = {k: v for k, v in const.items() if not (isinstance(v, str) and "${" in v)}
    col.update(row)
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
@pytest.mark.parametrize(("code", "error", "want"), [
    ("upstream_forbidden", RSA_403, (0, 1)),               # TADS-67107: not found
    ("upstream_forbidden", "any other wording", (0, 1)),   # text never read
    ("forbidden", "Monitor m không có quyền xem đơn trên lc-rsa-order-read", (0, 0)),  # gateway
    ("forbidden", RSA_403, (0, 0)),                        # ⇒ lookup_error
])
def test_a_not_permitted_refusal_is_classified_by_its_code_never_its_text(
        wf, code, error, want):
    order = _orders(wf, [None], [{"index": 0, "status": "failed", "error": error,
                                  "reason": "not_permitted", "code": code}])[0]
    assert (order["found"], order["not_found"]) == want
    assert "unviewable" not in order


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_empty_answer_is_not_found_and_a_failure_without_reason_is_a_lookup_error(wf):
    empty = _orders(wf, [{}], [{"index": 0, "status": "succeeded"}])[0]
    assert (empty["found"], empty["not_found"]) == (0, 1)
    # a 403 TEXT without the bounded reason / code (a run recorded before ITEM_REASON_PATCH, or
    # not an MCP failure) is never guessed: not not_found ⇒ lookup_error
    bare = _orders(wf, [None], [{"index": 0, "status": "failed", "error": RSA_403}])[0]
    assert (bare["found"], bare["not_found"]) == (0, 0)
    no_code = _orders(wf, [None], [{"index": 0, "status": "failed", "error": RSA_403,
                                    "reason": "not_permitted"}])[0]
    assert (no_code["found"], no_code["not_found"]) == (0, 0)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_read_no_longer_matches_error_text(wf):
    text = json.dumps(_steps(W2, wf)["s03b_order_list"], ensure_ascii=False)
    assert "denied_text" not in text and "'403'" not in text
    assert "map_value('reason', col['report'][i], '')" in text
    assert "map_value('code', col['report'][i], '')" in text   # #2190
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
    ("9900100000000000000033", "", "none"),                # 22 digits: #2252 no code
    ("990010000000000000003310", "", "none"),              # 24 digits: #2252 no code
    ("82492925", "", "none"),                              # the web code (TADS-67150)
])
def test_the_image_order_code_follows_the_23_digit_rule(wf, raw, code, state):
    got = _image(wf, raw)
    assert (got["code"], got["code_state"]) == (code, state)


def _facts(wf: str, orders: list[dict], usable: list[dict], details: list[dict] | None = None,
           confirmed: tuple = (), **kw) -> list[dict]:
    """``s04i_order_facts`` on these orders. #2266 (R-24): every order needs a detail image
    too — ``details`` None gives each order one clear detail image (its 7-digit suffix, the
    amount of the transfers carrying its code, else its total), so a test on the transfer side
    reads only that side; ``confirmed`` = the order codes the reporter confirmed (R-25)."""
    base = {"error_text": "", "order_status": "x", "total_bill": 100000, "created_at": "",
            "payment_code": "P1", "order_is_payment": True, "h": None, "found": 1,
            "not_found": 0, "serials": [], "total_voucher": 0,
            "order_txns": [{"code": "TX-1", "amounts": [100000]}]}
    rows = [{**base, **o} for o in orders]
    if details is None:
        details = [{"file": f"chi-tiet-{k}.png", "suffix": o["orderCode"][-7:],
                    "amount": sum(i["amount"] for i in usable
                                  if i.get("code") == o["orderCode"]) or o["total_bill"]}
                   for k, o in enumerate(rows)]
    row = {"orders": rows, "usable": usable, "details": details,
           "confirmed_codes": list(confirmed), "unusable_count": 0,
           "fetch_failed_count": 0, "multi": 1 if len(orders) > 1 else 0, "tolerance": 5000,
           "use_case": "x", "project": "TADS", "monitor": "m@mock.example"}
    row.update(kw)
    return _derive(_steps(W2, wf)["s04i_order_facts"], row)["facts"]


def _img(code: str = "", state: str = "none", ref: str = "TX-1", file: str = "a.png") -> dict:
    """One usable TRANSFER image of ``s02e_image_rows`` (100000)."""
    return {"file": file, "txn_ref": ref, "amount": 100000, "order_code": code or "",
            "code": code if state == "valid" else "", "code_state": state, "kind": "transfer",
            "suffix": "", "wallet": ""}


OTHER = "99001000000000000000999"
LC1 = "99001000000000000000331"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_coded_for_no_ticket_order_is_a_code_mismatch(wf):
    fact = _facts(wf, [{"orderCode": LC1}], [_img(OTHER, "valid")])[0]
    assert (fact["state"], fact["mismatch_field"], fact["image_order_codes"]) == (
        "code_mismatch", "mã đơn", OTHER)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_digits_that_are_not_23_are_no_code_and_never_block_the_order(wf):
    """#2252 (B chốt 2026-11-18) reverses #2158's ``code_invalid``: digits that are not 23 are
    no code. #2266 (bảng điểm lệch "Ảnh chuyển khoản không mã"): a transfer without a code is
    the order's only once the reporter confirms it (R-25) — never a code error either way."""
    assert _image(wf, "9900100000000000000033")["code_state"] == "none"
    asks = _facts(wf, [{"orderCode": LC1}], [_img()])[0]
    assert (asks["state"], asks["mismatch_field"], asks["image_order_codes"]) == (
        "transfer_unconfirmed", None, None)
    fact = _facts(wf, [{"orderCode": LC1}], [_img()], confirmed=(LC1,))[0]
    assert (fact["state"], fact["mismatch_field"], fact["image_order_codes"]) == (
        "ok", None, None)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_without_a_code_or_with_the_orders_code_is_never_an_error(wf):
    # #2266 (R-25): no code ⇒ asked until the reporter confirms, never a code error
    assert _facts(wf, [{"orderCode": LC1}], [_img()])[0]["state"] == "transfer_unconfirmed"
    assert _facts(wf, [{"orderCode": LC1}], [_img()], confirmed=(LC1,))[0]["state"] == "ok"
    assert _facts(wf, [{"orderCode": LC1}], [_img(LC1, "valid")])[0]["state"] == "ok"
    # a matching image still wins over a foreign one (OQ-16)
    both = [_img(OTHER, "valid", file="b.png"), _img(LC1, "valid")]
    assert _facts(wf, [{"orderCode": LC1}], both)[0]["state"] == "ok"
    # #2252: a code RSA does not hold no longer decides — the amount does (was txn_missing)
    assert _facts(wf, [{"orderCode": LC1}], [_img(LC1, "valid", ref="TX-9")])[0][
        "state"] == "ok"
    off = {**_img(LC1, "valid", ref="TX-9"), "amount": 200000}
    assert _facts(wf, [{"orderCode": LC1}], [off])[0]["state"] == "amount_mismatch"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_coded_for_another_order_of_the_ticket_belongs_to_that_order(wf):
    second = "99001000000000000000332"
    facts = _facts(wf, [{"orderCode": LC1}, {"orderCode": second}], [_img(LC1, "valid")])
    states = {f["orderCode"]: f["state"] for f in facts}
    # never code_mismatch for the second; #2266: its own transfer is missing (was no_image)
    assert states == {LC1: "ok", second: "transfer_missing"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_state_not_found_then_fetch_failed_then_code(wf):
    assert _facts(wf, [{"orderCode": LC1, "found": 0, "not_found": 1}], [])[0]["state"] == \
        "not_found"
    assert _facts(wf, [{"orderCode": LC1}], [_img(OTHER, "valid")],
                  fetch_failed_count=1)[0]["state"] == "fetch_failed"   # a system fault first


# ── rules: one conclusion each, routed like the owner decided ─────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_new_order_states_have_their_own_conclusion(wf):
    rules = _steps(W2, wf)["s06a_detect"]["params"]["rules"]
    fact = {"pay_flag": "yes", "voucher_state": "not_checked"}
    assert {s: _fires(rules, {**fact, "state": s}) for s in (
        "not_found", "code_mismatch")} == {
        "not_found": ["order_not_found"], "code_mismatch": ["order_code_mismatch"]}
    # #2252: the image's code_invalid state and its order rule are gone
    assert "order_code_invalid" not in {r["id"] for r in rules}
    text = json.dumps(_steps(W2, wf), ensure_ascii=False)
    assert "permission_denied" not in text and "unviewable" not in text   # #2190
    problem = next(d["expr"] for d in _steps(W2, wf)["s06b_ticket_facts"]["params"][
        "derivations"] if d["as"] == "n_problem")
    assert "'image_mismatch', 'order_code_mismatch'" in problem


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_w1_04_hand_off_keeps_the_status(wf):
    hand = _steps(W2, wf)["s06j_handoff"]
    assert hand["params"]["handoff_inputs"]["keep_status"] is True
    whens = [c["when"] for c in hand["degrade_when_skipped"]["cases"]]  # #2489: one case per code
    assert {"lookup_error", "fetch_failed"} <= {w.split("== ")[-1].strip("'") for w in whens}


def _ticket_text(wf: str, decision: str, **kw) -> dict:
    row = {"note_lines": None, "image_lines": None, "fields": None, "decision": decision,
           "decision_reason": "r", "reporter_name": "nv.mau", "reporter": "nv.mau",
           "unusable_text": "", "fetch_failed_text": "", "requester_lines": None, "asks": None,
           "codes_phrase": "đơn LC-1"}
    row.update(kw)
    return _derive(_steps(W2, wf)["s06f_ticket_text"], row)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_code_problem_asks_the_requester_with_the_code_named(wf):
    step = _steps(W2, wf)["s06e_order_lines"]
    # #2266: the order line is the fact's own problem text (s04i → s06e), the file + code named
    fact = _facts(wf, [{"orderCode": LC1}], [_img(OTHER, "valid")])[0]
    mismatch = _derive(step, {**fact, "check_id": "order_code_mismatch", "voucher_text": None})
    # #2304 R-32: the cause named straight, the code read on the image in brackets; #2415
    # (R-10): «Đơn X:» on its own line, then one «+» line per problem
    assert mismatch["requester_line"] == (
        f"Đơn {LC1}:\n+Mã đơn trên ảnh chuyển khoản ({OTHER}) không khớp mã đơn trên ticket")
    assert mismatch["requester_field"] == "mã đơn"
    assert mismatch["requester_ask"] == "kiểm tra lại mã đơn trên ảnh chuyển khoản"
    # #2252: no order line 'mã đơn trên ảnh không hợp lệ' any more
    base = {"orderCode": "LC-1", "image_amounts": None, "image_refs": None, "matched_ref": None,
            "is_payment": "true", "total_bill": 1, "error_text": None, "voucher_text": None,
            "mismatch_field": "mã đơn"}
    gone = _derive(step, {**base, "check_id": "order_code_invalid", "image_order_codes": "123"})
    assert (gone["requester_line"], gone["requester_field"]) == ("", "")


# ── 3. W1-04 keeps the status when asked ──────────────────────────────────────

TRANSITIONS = ("s05a_jira_get_transitions", "s05b_transition", "s05t_target",
               "s05c_jira_transition", "s06a_jira_get_transitions", "s06b_transition",
               "s06t_target", "s06c_jira_transition", "s07a_jira_get_transitions",
               "s07b_transition", "s07t_target", "s07c_jira_transition")  # #2634: + s0Xt_target


def test_w1_04_keep_status_skips_every_transition_but_not_the_card_or_the_comment():
    steps = _steps(W1, "wf_ams_w1_04")
    matched = {"matched": [{"id": "161"}]}
    picked = {"rows_derived": [{"go": True}]}  # #2634: the pick lives in s0Xt_target.go
    for keep, want in ((True, False), (False, True)):
        vars_ = {"s01b_reply_check": {"rows_derived": [{"ready": 1, "keep_status_run": keep}]},
                 "s05b_transition": matched, "s06b_transition": matched,
                 "s07b_transition": matched, "s05t_target": picked, "s06t_target": picked,
                 "s07t_target": picked, "s01_jira_get_issue": {"status": "0. OPEN"}}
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
    assert wf["version"] == "1.16.0"   # #2634: transition by target status; #2415: blank line before requester_action; #2367 (code in name); #2302: + evidence_files; #2285: no auto_approve_from_parent; #2266: + greeting (1.9.0 = #2158 keep_status)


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
    assert (versions["wf_ams_inc_03_1"], versions["wf_ams_inc_03_2"]) == ("2.20.0", "2.19.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420 (aegis image shrink); #2415 (near code ⇒ Monitor, other picture named, reply template); #2367 (code in name); #2383 (code by its 23-digit shape, epic, team comment); #2368 (code from the picture's OCR text); #2360; #2354 (picture usable by its read); #2323 (cross_text bound); #2305 (pictures read on the image); #2304 (image kind by rule); #2266 (evidence per order); #2259: s06i/s06j single_card (2.4.1 = #2253 intent on ci); #2252


# ── #2158 item 2: every stop of the ticket ⇒ a note for the Monitor via WF-W1-04 ────────

STOPS = ("text_too_long", "too_many_codes", "no_image", "too_many_images",
         "lookup_error", "fetch_failed", "no_result")   # #2190: order_unviewable is gone
STOPS_BY_WF = {"wf_ams_inc_03_1": STOPS, "wf_ams_inc_03_2": STOPS + ("no_voucher",)}


def _route(wf: str, decision: str, has_monitor: int) -> dict:
    """Which hand-off runs and whether the run degrades, for one ticket decision."""
    from services.runtime.specs.run_terminal import degrade_causes, review_codes

    text = _ticket_text(wf, decision,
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
    review = review_codes([steps[sid] for sid in ran], results, vars_=vars_)
    return {"ran": ran, "degraded": bool(causes), "text": text, "review": review}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_stop_with_a_monitor_goes_to_the_review_queue_not_a_comment(wf):
    """#2489 (spec ams-needs-review-queue R-3): a stop the AI was not sure about no longer hands
    WF-W1-04 a Jira comment; the run degrades with the stop's own review code, so the run lands in
    the «Cần xử lý» tab of the approvals page (auto_run_failure, kind needs_review)."""
    for decision in STOPS_BY_WF[wf] + ("read_unconfirmed",):
        got = _route(wf, decision, has_monitor=1)
        assert got["ran"] == {"s06i_handoff": False, "s06j_handoff": False}, decision
        assert got["degraded"] is True, decision     # AMS still sees the stop on the run
        assert got["review"] == [decision], decision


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
        assert got["review"] == ([] if decision == "no_monitor" else [decision]), decision


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_requester_and_conclusion_branches_are_not_stops(wf):
    for decision in ("needs_requester", "no_order_code"):
        got = _route(wf, decision, has_monitor=1)
        assert got["ran"]["s06j_handoff"] is True and got["degraded"] is False, decision
        assert got["text"]["stop_to_monitor"] == 0, decision
    concluding = "paid" if wf == "wf_ams_inc_03_1" else "paid_voucher_used"
    assert _route(wf, concluding, has_monitor=1)["ran"]["s06j_handoff"] is False
