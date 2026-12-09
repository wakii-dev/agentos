"""#2426 — INC-03.1 2.14.0 / INC-03.2 2.13.0 (spec ams-inc-03-overlay-detail-partial R-1..R-4,
ticket TADS-67497, run INC-03.1 run_f6e5aad61480481d).

Failure 1 (R-1, R-2): the «Chi tiết đơn hàng» picture had a «Phương thức thanh toán» popup on
top; the order number top-left sat on the darkened background, so the image read answered
``doc_type`` other, no number ⇒ the order was «Thiếu ảnh chi tiết đơn». Now:

* ``s02d3_detail_candidates`` lists the pictures to read again — read, not blank, ``doc_type``
  other (or an ``order_detail`` with no number at all) — and ONLY while an order of the ticket
  still has no detail picture (the same «number = end of the code» rule as s04i);
* ``s02d4_detail_reread`` (document_image_extract@1.1.0, for_each, as s02d2) reads ``doc_type``
  + ``order_number`` + ``amount`` again (AD-3: a detail picture is confirmed only with both);
* ``s02e.detail_reread`` / ``fields_dr``: the picture becomes that order's detail picture only
  when the re-read says ``order_detail`` AND the number is EXACTLY the end of a ticket code AND
  an amount was read; fields the OCR does not confirm go the #2360 way (pending ⇒ s04i
  ``sys_confirmed``: number = end of a code, amount = the order's total or one RSA transaction
  — no new acceptance rule). Another number / nothing ⇒ the picture stays «other» with its
  #2415 R-9 reason; the number without an amount ⇒ «other» naming that; a failed call ⇒ the
  picture stays and says so.

Failure 2 (R-3, R-4): one order paid, one order missing its detail ⇒ the whole ticket was
``needs_requester`` (only WF-W1-04) and «Chưa xác nhận được thanh toán» named the paid order.
Now ``s06c`` concludes ``partial``: WF-W1-02 gets the concluded orders only (note, evidence
rows, team comment; PL by ``conclusion_key``, no new table row), WF-W1-04 the missing ones only
(keep_status), and the result sentence is split per group (AD-4: «Đã xác nhận…» for paid
orders, «Đơn … khớp ảnh nhưng RSA chưa ghi nhận thanh toán.» for not-paid ones, then «Chưa xác
nhận được…» for the missing ones).

The pack's OWN expressions on the overlay AND the finished pack, both workflows, pictures through
the REAL deterministic checks of the extract op. Each rule reverted must fail. Order codes and
file names are synthetic (test only, never in the pack).
"""
from __future__ import annotations

import copy
import itertools

import pytest

from services.tests._w2_inc031_doubles import detail_screen, image_extraction, transfer_screen
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W1,
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _guard,
    _steps,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_ams_2383_inc03_code_epic_greeting import _rows as _table_rows
from services.tests.test_s3_w2_pack import _fires

#: synthetic codes ending with the TADS-67497 detail numbers (6875008 / 8242925)
CODE_A, CODE_B = "99001000000000006875008", "99001000000000008242925"
CODE_C = "99001000000000003333333"                  # a third order (AD-4: matched, not paid)
NUM_A, NUM_B = CODE_A[-7:], CODE_B[-7:]
TX_A, TX_B, TX_C = "FT-MOCK-2426-A", "FT-MOCK-2426-B", "FT-MOCK-2426-C"
CK_A, CK_B, DETAIL_A = "ck-a-2426.png", "ck-b-2426.png", "chi-tiet-a-2426.png"
CK_C, DETAIL_C = "ck-c-2426.png", "chi-tiet-c-2426.png"
POPUP_B, NONUM_B = "chi-tiet-popup-b-2426.png", "chi-tiet-khong-so-b-2426.png"
#: what the OCR reads on the popup picture: only the popup — no number, no amount
POPUP_TEXT = "Phương thức thanh toán | Tiền mặt | Chuyển khoản | Ví điện tử | Xác nhận"
OTHER_WHY = (" chưa thấy mã đơn / số đơn nên chưa nhận là ảnh chuyển khoản hay ảnh chi tiết đơn "
             "hàng")
FAILED_WHY = " (đọc lại số đơn trên ảnh lỗi — lỗi hệ thống)"
NO_AMOUNT_WHY = (f" đọc lại thấy số đơn {NUM_B} nhưng chưa thấy số tiền nên chưa nhận là ảnh "
                 "chi tiết đơn hàng")
CANDIDATES, REREAD = "s02d3_detail_candidates", "s02d4_detail_reread"
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]
UC = {"wf_ams_inc_03_1": "INC-03.1", "wf_ams_inc_03_2": "INC-03.2"}
PAID = {"wf_ams_inc_03_1": "paid", "wf_ams_inc_03_2": "paid_voucher_used"}
TOTAL = {CODE_A: 184000, CODE_B: 537000, CODE_C: 250000}
TXN = {CODE_A: TX_A, CODE_B: TX_B, CODE_C: TX_C}

#: picture → what the image read (s02d) answers on it
PICTURES: dict[str, dict] = {
    CK_A: {"screen": "transfer", "order_code": CODE_A, "amount": "184.000 đ",
           "paid_at": "10:04 20/11/2026", "transaction_ref": TX_A},
    CK_B: {"screen": "transfer", "order_code": CODE_B, "amount": "537.000 đ",
           "paid_at": "11:04 20/11/2026", "transaction_ref": TX_B},
    CK_C: {"screen": "transfer", "order_code": CODE_C, "amount": "250.000 đ",
           "paid_at": "12:04 20/11/2026", "transaction_ref": TX_C},
    DETAIL_A: {"screen": "detail", "order_number": NUM_A, "amount": "184.000 đ"},
    DETAIL_C: {"screen": "detail", "order_number": CODE_C[-7:], "amount": "250.000 đ"},
    # TADS-67497: the first read sees only the popup (another screen, no number, no amount)
    POPUP_B: {"screen": "popup", "doc_type": "other"},
    NONUM_B: {"screen": "detail", "amount": "537.000 đ"},
}
#: what the re-read (s02d4) answers on the popup picture (AD-3: number + amount)
SEEN = {"doc_type": "order_detail", "order_number": NUM_B, "amount": "537.000 đ"}


def _ocr(name: str) -> str:
    f = PICTURES[name]
    if f["screen"] == "transfer":
        return transfer_screen(f)
    return detail_screen(f) if f["screen"] == "detail" else POPUP_TEXT


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _patched(step: dict, name: str, old: str, new: str) -> dict:
    step = copy.deepcopy(step)
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)
    return step


def _with(step: dict, name: str, new: str) -> dict:
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = new
    return step


def _image_rows(steps: dict, *files: str, codes=(CODE_A, CODE_B), reread=None, failed=(),
                s02d3: dict | None = None, s02e: dict | None = None) -> dict:
    """s02c → s02d (image read) → s02d3 (candidates) → s02d4 (re-read: ``reread`` = file → the
    answer, ``failed`` = files whose call fails) → s02e, each wired as its inputs declare."""
    texts = [_ocr(f) for f in files]
    c = _derive(steps["s02c_image_text"], {
        "images": [{"id": str(k), "filename": f, "mime": "image/png", "size": 10}
                   for k, f in enumerate(files)],
        "shots": [{"base64": f"minio://agentos/tenants/t/x/{f}", "mime_type": "image/png"}
                  for f in files],
        "ocr": [{"document": {"text": t}} for t in texts],
        "fetch": [{"index": k, "status": "succeeded"} for k in range(len(files))],
        "ocr_report": [{"index": k, "status": "succeeded"} for k in range(len(files))],
        "codes": list(codes)})
    fields = steps["s02d_image_fields"]["params"]["fields"]
    ex = [{"extraction": image_extraction(PICTURES, r["file"], fields, r["text"])}
          for r in c["read_items"]]
    cand = _derive(s02d3 or steps[CANDIDATES], {"codes": list(codes), "read": c["read_items"],
                                                 "ex": ex})
    rfields = steps[REREAD]["params"]["fields"]
    dr, report = [], []
    for k, item in enumerate(cand["detail_items"]):
        if item["file"] in failed:
            dr.append(None)
            report.append({"index": k, "status": "failed", "error": "ocr_service_failed"})
            continue
        answer = (reread or {}).get(item["file"]) or {}
        dr.append({"extraction": image_extraction({item["file"]: answer}, item["file"], rfields,
                                                  item["text"])})
        report.append({"index": k, "status": "succeeded"})
    rows = _derive(s02e or steps["s02e_image_rows"], {
        "read": c["read_items"], "ex": ex, "not_read": [], "ocr_unread": c["ocr_unread"],
        "fetch_failed": c["fetch_failed"], "codes": list(codes),
        "near_items": c["near_items"], "rr": [], "rr_report": [],
        "dr_items": cand["detail_items"], "dr": dr, "dr_report": report})
    assert c["near_items"] == []
    return {"cand": cand, "calls": len(cand["detail_items"]), **rows}


def _facts(steps: dict, *files: str, codes=(CODE_A, CODE_B), paid=(CODE_A, CODE_B),
           **kw) -> dict:
    """… → s04i for the ticket orders (A 537.000đ, B 184.000đ; isPayment by ``paid``)."""
    rows = _image_rows(steps, *files, codes=codes, **kw)
    orders = [{"orderCode": c, "found": 1, "not_found": 0, "error_text": "", "order_status": "x",
               "total_bill": TOTAL[c], "created_at": "", "payment_code": "P-" + c[-4:],
               "order_is_payment": c in paid, "h": None, "serials": [], "total_voucher": 0,
               "order_txns": [{"code": TXN[c], "amounts": [TOTAL[c]]}]} for c in codes]
    got = _derive(steps["s04i_order_facts"], {
        "orders": orders, "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 1 if len(codes) > 1 else 0,
        "tolerance": 5000, "use_case": "x", "project": "TADS", "monitor": "m@mock.example",
        "pending": rows["pending"], "others": rows["others"]})
    return {"rows": rows, "s04i": got, "facts": got["facts"],
            "state": {f["orderCode"]: f["state"] for f in got["facts"]}}


def _route(wf: str, steps: dict, got: dict, *, s06b: dict | None = None,
           s06f: dict | None = None) -> dict:
    """order rules → ticket facts → ticket rule → order lines → ticket texts, then the s06d
    lookup key, the guards of s06d / s06g / s06i / s06j and the run's degrade causes."""
    from services.runtime.specs.run_terminal import degrade_causes

    checks, lines = [], []
    for fact in got["facts"]:
        voucher = "used" if fact["state"] == "ok" and fact["pay_flag"] == "yes" else "not_checked"
        (check,) = _fires(steps["s06a_detect"]["params"]["rules"],
                          {**fact, "voucher_state": voucher})
        checks.append(check)
        lines.append(_derive(steps["s06e_order_lines"],
                             {**fact, "check_id": check, "voucher_text": None}))
    facts = _derive(s06b or steps["s06b_ticket_facts"], {
        "n_codes": len(checks), "n_bad_codes": 0, "text_too_long": 0, "codes_over": 0,
        "has_monitor": 1, "n_images": 3, "images_over": 0,
        "decisions": [{"check_id": c} for c in checks], "use_case": UC[wf], "project": "TADS"})
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    (ticket,) = _fires(rules, facts)
    reason = next(r["reason"] for r in rules if r["id"] == ticket)
    codes = [f["orderCode"] for f in got["facts"]]
    text = _derive(s06f or steps["s06f_ticket_text"], {
        "note_lines": [x["note_line"] for x in lines],
        "image_lines": [x["image_line"] for x in lines],
        "fields": [x["requester_field"] for x in lines], "decision": ticket,
        "decision_key": facts["conclusion_key"], "decision_reason": reason,
        "reporter_name": "nv.mau", "reporter": "nv.mau",
        "unusable_text": got["rows"]["unusable_text"],
        "fetch_failed_text": got["rows"]["fetch_failed_text"],
        "unconfirmed_text": got["s04i"]["unconfirmed_text"], "sys_note": got["s04i"]["sys_note"],
        "others_text": got["rows"]["others_text"],
        "requester_lines": [x["requester_line"] for x in lines],
        "asks": [x["requester_ask"] for x in lines], "has_monitor": 1,
        "codes_phrase": "đơn " + ", ".join(codes), "codes_text": ", ".join(codes),
        "bad_codes_text": "", "order_codes": codes, "order_checks": checks, "order_rows": lines,
        "vouchers": []})
    key = {**facts, "check_id": ticket}[steps["s06d_conclusion"]["params"]["left_on"][2]]
    table = {(r["use_case"], r["project"], r["conclusion"]): r for r in _table_rows(W2)}
    mapped = table.get((UC[wf], "TADS", key))
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": ticket, "reason": reason}]},
             "s06f_ticket_text": {"rows_derived": [text]},
             "s06d_conclusion": {"rows_mapped": [{"pl": mapped["pl"]}] if mapped else []},
             "pl": None, "project_key": "TADS"}
    ran = {sid: _guard(steps[sid]["guard"], vars_) is True
           for sid in ("s06d_conclusion", "s06g_evidence", "s06i_handoff", "s06j_handoff")}
    hands = [{**steps[sid], "id": sid} for sid in ("s06i_handoff", "s06j_handoff")]
    results = {s["id"]: ({"ok": True} if ran[s["id"]] else {"skipped": True}) for s in hands}
    reply = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": text["reply_result"], "cause": text["reply_cause"],
        "requester_action": text["reply_action"], "greeting": text["reply_greeting"],
        "keep_status": True})
    return {"checks": checks, "facts": facts, "ticket": ticket, "text": text, "key": key,
            "pl": mapped["pl"] if mapped else None, "ran": ran, "reply": reply,
            "degraded": bool(degrade_causes(hands, results, vars_=vars_))}


# ── wiring ───────────────────────────────────────────────────────────────────

def test_the_two_steps_sit_between_the_code_reread_and_the_image_rows():
    for wf in WORKFLOWS:
        steps = _steps(W2, wf)
        ids = list(steps)
        assert ids.index("s02d2_code_reread") < ids.index(CANDIDATES) < ids.index(REREAD) \
            < ids.index("s02e_image_rows")
        assert steps[CANDIDATES]["depends_on"] == ["s02d2_code_reread"]
        assert steps[REREAD]["depends_on"] == [CANDIDATES]
        assert steps["s02e_image_rows"]["depends_on"] == [REREAD]
        assert steps[CANDIDATES]["skill_ref"] == {"skill_id": "column_derive", "version": "1.0.1"}
        step = steps[REREAD]
        assert step["skill_ref"] == steps["s02d2_code_reread"]["skill_ref"] == {
            "skill_id": "document_image_extract", "version": "1.2.0"}  # #2823 T-5c
        assert step["for_each"] == {"over": f"${{{CANDIDATES}.rows_derived.0.detail_items}}",
                                    "as": "det", "max_items": 50, "on_item_error": "continue"}
        assert "detail_count or 0) > 0" in step["guard"]
        assert step["inputs"] == {"image": {"ref": "${det.ref}", "mime": "${det.mime}"},
                                  "cross_text": "${det.text}",
                                  "code_candidates": "${s00b_ticket_facts.rows_derived.0.run_codes}"}  # #2823 T-5c
        assert [(f["name"], f["type"], f.get("cross_check", False)) for f in
                step["params"]["fields"]] == [("doc_type", "enum", False),
                                              ("order_number", "code", True),
                                              ("amount", "string", True)]   # AD-3: + amount
        row = steps["s02e_image_rows"]["inputs"]["rows"][0]
        assert (row["dr_items"], row["dr"], row["dr_report"]) == (
            f"${{{CANDIDATES}.rows_derived.0.detail_items?}}", f"${{{REREAD}.items?}}",
            f"${{{REREAD}.report?}}")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_values(wf):
    finished, overlay = _wf_steps(W2, wf), _wf_steps(W2_OVERLAY, wf)
    for sid in (CANDIDATES, REREAD):
        for key in ("guard", "inputs", "params", "skill_ref", "title"):
            assert finished[sid][key] == overlay[sid][key], (sid, key)
    assert finished[REREAD]["for_each"] == overlay[REREAD]["for_each"]
    for sid in ("s02e_image_rows", "s06b_ticket_facts", "s06c_ticket_decision",
                "s06d_conclusion", "s06f_ticket_text", "s06g_evidence"):
        for part in ("params", "inputs"):
            assert finished[sid].get(part) == overlay[sid].get(part), (sid, part)
    for sid in ("s06d_conclusion", "s06g_evidence", "s06i_handoff", "s06j_handoff"):
        assert finished[sid]["guard"] == overlay[sid]["guard"], sid
    for sid in ("s06i_handoff", "s06j_handoff"):
        assert finished[sid]["degrade_when_skipped"] == overlay[sid]["degrade_when_skipped"]


def test_the_thresholds_are_data_beside_s02e_and_no_ticket_value_is_in_the_pack(pack):
    _wf, steps = pack
    mine = {d["as"]: d["expr"] for d in steps[CANDIDATES]["params"]["derivations"]}
    rows = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    for name in ("code_strip", "blank_pattern", "suffix_min", "suffix_max"):
        assert mine[name] == rows[name], name
    text = str(steps)
    for value in (CODE_A, CODE_B, CODE_C, NUM_B, CK_A, POPUP_B, NONUM_B):
        assert value not in text, value


# ── R-1 / R-2: the popup picture ─────────────────────────────────────────────

def test_r1_the_popup_picture_is_the_only_one_read_again(pack):
    _wf, steps = pack
    rows = _image_rows(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: SEEN})
    assert rows["cand"]["missing_codes"] == [CODE_B]
    assert [i["file"] for i in rows["cand"]["detail_items"]] == [POPUP_B]
    assert rows["cand"]["detail_items"][0]["text"] == POPUP_TEXT


def test_r2_a_reread_number_and_amount_confirmed_by_the_system_make_it_that_orders_detail(pack):
    """TADS-67497 (AD-3): neither the number nor the amount is in the OCR text (the popup).
    ocr-core-quality R-5: the number (a code) is verified by the tile re-read of the same
    picture, which sees it; the amount stays unverified ⇒ the #2360 system confirmation
    (amount = the order's total ± 5.000đ) ⇒ both orders conclude. Before R-5 the number was
    unverified too (only the OCR text could confirm it) and confirmed by the ticket code."""
    wf, steps = pack
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: SEEN})
    img = next(i for i in got["rows"]["images"] if i["file"] == POPUP_B)
    assert img["kind"] == "order_detail" and rows_others(got) == []
    (pending,) = got["rows"]["pending"]
    assert (pending["file"], sorted(pending["uv"]), pending["amount"]) == (
        POPUP_B, ["amount"], 537000)
    assert [p["file"] for p in got["s04i"]["sys_confirmed"]] == [POPUP_B]
    assert got["s04i"]["unconfirmed_text"] == ""
    note = got["s04i"]["sys_note"]
    assert f"Ảnh {POPUP_B}: " in note and "trùng số cuối mã đơn" not in note
    assert "số tiền 537000 khớp tổng tiền đơn" in note
    assert got["state"] == {CODE_A: "ok", CODE_B: "ok"}
    route = _route(wf, steps, got)
    assert route["checks"] == [PAID[wf], PAID[wf]] and route["ticket"] == PAID[wf]
    assert route["ran"]["s06i_handoff"] and not route["ran"]["s06j_handoff"]


def rows_others(got: dict) -> list[str]:
    return [o["file"] for o in got["rows"]["others"]]


def test_r2_red_when_the_reread_is_no_longer_merged(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "fields_dr",
                "[{**f, 'dr_note': '', 'dr_why': ''} for f in col['fields_read']]")
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: SEEN}, s02e=off)
    assert got["state"][CODE_B] == "detail_missing" and rows_others(got) == [POPUP_B]


def test_ad3_a_reread_without_the_amount_keeps_the_picture_other_and_says_why(pack):
    wf, steps = pack
    seen = {"doc_type": "order_detail", "order_number": NUM_B}
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: seen})
    assert got["rows"]["others"] == [{"file": POPUP_B, "kind": "other",
                                      "text": f"Ảnh {POPUP_B}{NO_AMOUNT_WHY}"}]
    assert got["rows"]["pending"] == [] and got["s04i"]["sys_confirmed"] == []
    assert got["state"] == {CODE_A: "ok", CODE_B: "detail_missing"}
    lines = next(f["problem_lines"] for f in got["facts"] if f["orderCode"] == CODE_B)
    assert f"+Ảnh {POPUP_B}{NO_AMOUNT_WHY}" in lines.split("\n")
    assert _route(wf, steps, got)["ticket"] == "partial"


def test_ad3_red_when_the_amount_is_no_longer_required(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "fields_dr",
                   "1 if q and (q['amt'] != '' or oa == 1) else 0", "1 if q else 0")
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, s02e=off,
                 reread={POPUP_B: {"doc_type": "order_detail", "order_number": NUM_B}})
    assert rows_others(got) == []           # a detail picture with no amount was taken


def test_ad3_the_amount_is_only_confirmed_by_the_existing_system_rule(pack):
    """A re-read amount far from the order's total and from every RSA transaction is never
    taken: the picture stays the Monitor's (#2360 read_unconfirmed), no new acceptance rule."""
    wf, steps = pack
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B,
                 reread={POPUP_B: {**SEEN, "amount": "600.000 đ"}})
    assert got["s04i"]["sys_confirmed"] == []
    assert POPUP_B in got["s04i"]["unconfirmed_text"]
    assert got["state"][CODE_B] == "read_unconfirmed"
    assert _route(wf, steps, got)["ticket"] == "read_unconfirmed"


def test_ad3_red_when_the_reread_amount_is_dropped(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "fields_dr",
                   "'amount': ({**q['amt_ev'], 'read_value': q['amt'], 'source': "
                   "'reread_detail'} if q['amt'] != '' else (map_value('amount', f['ev'], {}) "
                   "or {}))", "'amount': {}")
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: SEEN}, s02e=off)
    assert got["s04i"]["sys_confirmed"] == [] and got["state"][CODE_B] != "ok"


@pytest.mark.parametrize("answer", [
    {"doc_type": "order_detail", "order_number": "8242952",       # another number: never «near»
     "amount": "537.000 đ"},
    {"doc_type": "order_detail", "order_number": CODE_B[-8:-1],   # digits of the code, not its end
     "amount": "537.000 đ"},
    {"doc_type": "other", "order_number": NUM_B, "amount": "537.000 đ"},   # not a detail screen
    {"doc_type": "order_detail", "amount": "537.000 đ"},          # no number read
    {},
])
def test_r2_any_other_reread_leaves_the_picture_other_with_its_reason(pack, answer):
    wf, steps = pack
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, reread={POPUP_B: answer})
    assert got["rows"]["others"] == [{"file": POPUP_B, "kind": "other",
                                      "text": f"Ảnh {POPUP_B}{OTHER_WHY}"}]
    assert got["s04i"]["sys_confirmed"] == []
    assert got["state"] == {CODE_A: "ok", CODE_B: "detail_missing"}
    assert _route(wf, steps, got)["ticket"] == "partial"


def test_r2_red_when_a_number_is_taken_without_matching_a_ticket_code(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "detail_reread",
                   " and len([t for t in col['ticket_codes'] if t[-len(v):] == v]) > 0", "")
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, s02e=off, reread={
        POPUP_B: {"doc_type": "order_detail", "order_number": "8242952", "amount": "537.000 đ"}})
    assert rows_others(got) == []            # the wrong number made the picture a detail


def test_r1_a_failed_reread_keeps_the_picture_and_says_so(pack):
    _wf, steps = pack
    got = _facts(steps, CK_A, DETAIL_A, CK_B, POPUP_B, failed=(POPUP_B,))
    assert got["rows"]["others"][0]["text"] == f"Ảnh {POPUP_B}{OTHER_WHY}{FAILED_WHY}"
    assert got["state"][CODE_B] == "detail_missing"
    assert f"+Ảnh {POPUP_B}{OTHER_WHY}{FAILED_WHY}" in next(
        f["problem_lines"] for f in got["facts"] if f["orderCode"] == CODE_B).split("\n")


def test_r1_a_detail_picture_without_any_number_is_read_again_too(pack):
    _wf, steps = pack
    plain = _facts(steps, CK_A, DETAIL_A, CK_B, NONUM_B)
    assert [i["file"] for i in plain["rows"]["cand"]["detail_items"]] == [NONUM_B]
    assert plain["state"][CODE_B] == "unclear"             # «chưa thấy số đơn» as before
    got = _facts(steps, CK_A, DETAIL_A, CK_B, NONUM_B, reread={NONUM_B: SEEN})
    assert got["state"] == {CODE_A: "ok", CODE_B: "ok"}
    # the first read already has the amount (verified on its OCR): the number alone is enough
    number_only = _facts(steps, CK_A, DETAIL_A, CK_B, NONUM_B, reread={
        NONUM_B: {"doc_type": "order_detail", "order_number": NUM_B}})
    assert number_only["state"] == {CODE_A: "ok", CODE_B: "ok"}


def test_r1_a_picture_with_enough_information_is_never_read_again(pack):
    _wf, steps = pack
    # every order has its detail picture: the «other» picture is not read again
    one = _image_rows(steps, CK_A, DETAIL_A, POPUP_B, codes=(CODE_A,))
    assert one["cand"]["missing_codes"] == [] and one["calls"] == 0
    assert [o["file"] for o in one["others"]] == [POPUP_B]
    # an order lacks its detail, but no picture is «other» or a numberless detail
    two = _image_rows(steps, CK_A, DETAIL_A, CK_B)
    assert two["cand"]["missing_codes"] == [CODE_B] and two["calls"] == 0


def test_r1_red_when_the_missing_detail_condition_is_dropped(pack):
    _wf, steps = pack
    off = _patched(steps[CANDIDATES], "detail_items", "len(col['missing_codes']) > 0 and ", "")
    assert _image_rows(steps, CK_A, DETAIL_A, POPUP_B, codes=(CODE_A,), s02d3=off)["calls"] == 1


# ── R-3 / R-4: one order concluded, one order for the requester ──────────────

def _partial(steps: dict, wf: str, *, s06b: dict | None = None, s06f: dict | None = None,
             **kw) -> dict:
    got = _facts(steps, CK_A, DETAIL_A, CK_B, **kw)
    assert got["state"] == {CODE_A: "ok", CODE_B: "detail_missing"}
    return _route(wf, steps, got, s06b=s06b, s06f=s06f)


def test_r3_a_mixed_ticket_hands_w1_02_and_w1_04_in_one_run(pack):
    wf, steps = pack
    route = _partial(steps, wf)
    assert route["checks"] == [PAID[wf], "detail_missing"] and route["ticket"] == "partial"
    assert route["key"] == PAID[wf] and route["pl"] == "PL1.2"
    assert route["ran"] == {"s06d_conclusion": True, "s06g_evidence": True,
                            "s06i_handoff": True, "s06j_handoff": True}
    assert route["degraded"] is False
    assert steps["s06j_handoff"]["params"]["handoff_inputs"]["keep_status"] is True


def test_r3_w1_02_carries_only_the_concluded_order(pack):
    wf, steps = pack
    text = _partial(steps, wf)["text"]
    assert [r["orderCode"] for r in text["w102_rows"]] == [CODE_A]
    assert text["w102_phrase"] == f"đơn {CODE_A}"
    assert steps["s06g_evidence"]["inputs"]["rows"] == \
        "${s06f2_w102_rows.rows_unnested}"
    assert "${s06f_ticket_text.rows_derived.0.w102_phrase}" in \
        steps["s06g_evidence"]["inputs"]["title"]
    note = text["ticket_note"].split("\n")
    assert note[0].startswith("Kết luận kiểm tra: Kết luận một phần")
    assert [x for x in note if x.startswith("Đơn ")] == [
        x for x in note if x.startswith(f"Đơn {CODE_A} — ")] != []
    assert CODE_B not in text["ticket_note"]
    assert f"- Mã đơn hàng: {CODE_A}\n" in text["team_comment"]
    assert CODE_B not in text["team_comment"]


def test_r3_w1_04_carries_only_the_missing_order(pack):
    wf, steps = pack
    route = _partial(steps, wf)
    text = route["text"]
    assert text["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert text["reply_cause"] == ("Còn thiếu hoặc lệch bằng chứng của từng đơn:\n"
                                   f"Đơn {CODE_B}:\n+Thiếu ảnh chi tiết đơn hàng")
    assert text["reply_action"] == "Nhờ anh/chị gửi ảnh chi tiết đơn hàng trên hệ thống."
    assert route["reply"]["ready"] == 1


def test_r3_red_when_the_ticket_is_never_partial(pack):
    wf, steps = pack
    off = _with(steps["s06b_ticket_facts"], "partial", "0")
    route = _partial(steps, wf, s06b=off)
    assert route["ticket"] == "needs_requester"
    assert route["ran"]["s06i_handoff"] is False                  # the paid order waits again


def test_r3_red_when_w1_02_gets_every_order(pack):
    wf, steps = pack
    off = _with(steps["s06f_ticket_text"], "w102_rows", "map_value('order_rows', col, None) or []")
    rows = _partial(steps, wf, s06f=off)["text"]["w102_rows"]
    assert [r["orderCode"] for r in rows] == [CODE_A, CODE_B]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_r3_the_pl_comes_from_the_concluded_orders_no_new_table_row(wf):
    steps = _steps(W2, wf)
    assert steps["s06d_conclusion"]["params"]["left_on"] == ["use_case", "project",
                                                             "conclusion_key"]
    rows = {r["conclusion"] for r in _table_rows(W2) if r["use_case"] == UC[wf]}
    assert rows == ({"paid", "not_paid", "mixed"} if wf == "wf_ams_inc_03_1" else
                    {"paid_voucher_used", "not_paid", "paid_voucher_unused", "mixed"})
    # not paid + missing ⇒ the not_paid row (PL1.1); every non-mixed ticket keeps its own key
    got = _facts(steps, CK_A, DETAIL_A, CK_B, paid=())
    route = _route(wf, steps, got)
    assert (route["ticket"], route["key"], route["pl"]) == ("partial", "not_paid", "PL1.1")


def test_r3_a_ticket_that_is_not_mixed_behaves_as_before(pack):
    wf, steps = pack
    only_missing = _route(wf, steps, _facts(steps, CK_B, codes=(CODE_B,)))
    assert only_missing["ticket"] == "needs_requester"
    assert (only_missing["ran"]["s06i_handoff"], only_missing["ran"]["s06j_handoff"]) == (
        False, True)
    assert only_missing["text"]["reply_result"] == \
        f"Chưa xác nhận được thanh toán của đơn {CODE_B}."
    full = _route(wf, steps, _facts(steps, CK_A, DETAIL_A, codes=(CODE_A,)))
    assert full["ticket"] == PAID[wf] and full["key"] == PAID[wf]
    assert (full["ran"]["s06i_handoff"], full["ran"]["s06j_handoff"]) == (True, False)
    assert full["text"]["w102_phrase"] == f"đơn {CODE_A}" and full["text"]["reply_result"] == ""


_ORDER_IDS = {
    "wf_ams_inc_03_1": ("order_lookup_error", "image_fetch_failed", "image_read_unconfirmed",
                        "detail_missing", "paid", "not_paid"),
    "wf_ams_inc_03_2": ("order_lookup_error", "image_fetch_failed", "image_read_unconfirmed",
                        "detail_missing", "paid_voucher_used", "paid_voucher_unused",
                        "not_paid", "no_voucher"),
}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_r3_the_ticket_rules_still_conclude_exactly_once(wf):
    """s06b (real expressions) → s06c on every mix of order results: one conclusion each;
    partial ⇔ a concluded order + an order for the requester and no stop (INC-03.2: no
    no_voucher order either)."""
    steps = _steps(W2, wf)
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    concluded = set(_ORDER_IDS[wf][4:7] if wf == "wf_ams_inc_03_2" else _ORDER_IDS[wf][4:])
    for picks in itertools.product((0, 1), repeat=len(_ORDER_IDS[wf])):
        ids = [i for i, on in zip(_ORDER_IDS[wf], picks, strict=True) if on]
        facts = _derive(steps["s06b_ticket_facts"], {
            "n_codes": max(len(ids), 1), "n_bad_codes": 0, "text_too_long": 0, "codes_over": 0,
            "has_monitor": 1, "n_images": 1, "images_over": 0,
            "decisions": [{"check_id": i} for i in ids], "use_case": UC[wf], "project": "TADS"})
        fired = _fires(rules, facts)
        assert len(fired) == 1, (ids, fired)
        stop = {"order_lookup_error", "image_fetch_failed", "image_read_unconfirmed"} & set(ids)
        want = ("detail_missing" in ids and bool(concluded & set(ids)) and not stop
                and "no_voucher" not in ids)
        assert (fired == ["partial"]) is want, ids


# ── R-4 / AD-4: the result sentence, per group ───────────────────────────────

PAID_LINE = "Đã xác nhận thanh toán của đơn {}."
UNPAID_LINE = "Đơn {} khớp ảnh nhưng RSA chưa ghi nhận thanh toán."
ASK_LINE = "Chưa xác nhận được thanh toán của đơn {}."


def _three(steps: dict, wf: str, *, s06f: dict | None = None) -> dict:
    """A paid (or voucher-used), C matched but not paid, B without its detail picture."""
    got = _facts(steps, CK_A, DETAIL_A, CK_C, DETAIL_C, CK_B, codes=(CODE_A, CODE_C, CODE_B),
                 paid=(CODE_A, CODE_B))
    assert got["state"] == {CODE_A: "ok", CODE_C: "ok", CODE_B: "detail_missing"}
    return _route(wf, steps, got, s06f=s06f)


def test_r4_the_result_names_each_group(pack):
    wf, steps = pack
    text = _partial(steps, wf)["text"]
    assert text["reply_result"] == " ".join((PAID_LINE.format(CODE_A), ASK_LINE.format(CODE_B)))
    assert _partial(steps, wf)["reply"]["reply_text"].startswith(
        "Dear anh/chị [~nv.mau],\nKết quả: " + PAID_LINE.format(CODE_A))


def test_ad4_a_not_paid_order_has_its_own_sentence_in_order(pack):
    wf, steps = pack
    route = _three(steps, wf)
    assert route["checks"] == [PAID[wf], "not_paid", "detail_missing"]
    assert (route["ticket"], route["key"], route["pl"]) == ("partial", "mixed", "PL1.1")
    assert route["text"]["reply_result"] == " ".join((
        PAID_LINE.format(CODE_A), UNPAID_LINE.format(CODE_C), ASK_LINE.format(CODE_B)))
    # W1-02 carries both concluded orders (paid and not paid), W1-04 only the missing one
    assert [r["orderCode"] for r in route["text"]["w102_rows"]] == [CODE_A, CODE_C]
    assert CODE_B not in route["text"]["ticket_note"]
    assert CODE_A not in route["text"]["reply_cause"] and CODE_C not in \
        route["text"]["reply_cause"]


def test_ad4_only_not_paid_and_missing_drops_the_paid_sentence(pack):
    wf, steps = pack
    route = _route(wf, steps, _facts(steps, CK_A, DETAIL_A, CK_B, paid=()))
    assert route["text"]["reply_result"] == " ".join((UNPAID_LINE.format(CODE_A),
                                                      ASK_LINE.format(CODE_B)))
    assert "Đã xác nhận" not in route["text"]["reply_result"]


def test_ad4_two_not_paid_orders_share_one_sentence(pack):
    wf, steps = pack
    got = _facts(steps, CK_A, DETAIL_A, CK_C, DETAIL_C, CK_B, codes=(CODE_A, CODE_C, CODE_B),
                 paid=(CODE_B,))
    route = _route(wf, steps, got)
    assert route["text"]["reply_result"] == " ".join((
        UNPAID_LINE.format(f"{CODE_A}, {CODE_C}"), ASK_LINE.format(CODE_B)))


def test_ad4_red_when_a_not_paid_order_is_said_confirmed(pack):
    wf, steps = pack
    off = _with(steps["s06f_ticket_text"], "unpaid_ids", "[]")
    result = _three(steps, wf, s06f=off)["text"]["reply_result"]
    assert result.startswith(PAID_LINE.format(f"{CODE_A}, {CODE_C}"))   # the bug AD-4 forbids
    assert "khớp ảnh nhưng RSA chưa ghi nhận" not in result


def test_r4_red_when_the_result_lists_every_order_again(pack):
    wf, steps = pack
    old = _patched(steps["s06f_ticket_text"], "reply_result",
                   "' ') if col['part'] == 1 else ('Chưa xác nhận được thanh toán của '",
                   "' ') if False else ('Chưa xác nhận được thanh toán của '")
    result = _partial(steps, wf, s06f=old)["text"]["reply_result"]
    assert result == ASK_LINE.format(f"{CODE_A}, {CODE_B}")   # TADS-67497
