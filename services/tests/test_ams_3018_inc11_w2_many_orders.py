"""#3018 — wf_ams_inc_11_1 2.8.0: a ticket with several order codes is checked order by order (owner 2026-12-10, VADS-35361).

Owner decisions (design-3018.md «Rà design»): cap 5 orders; an image that is another order for EVERY listed order asks again;
#3127 (2.11.0, VADS-35477/35472) replaced D3 b: EVERY listed order needs ≥1 error image, else W1-04 asks for the missing orders' images; one order not found ⇒ the whole ticket stops; ONE team comment grouped by conclusion.
Runs the REAL expression engine on the derivations of the shipped packs (finished AND overlay)."""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2700_inc11_image_gate import _ENGINE, _PACKS, FIX, _pack, _steps, run_gate

A, B, C = "57000000000000000000011", "57000000000000000000022", "57000000000000000000033"
_OVERLAY = _PACKS / "authoring" / "ams-w2-order-payment-investigation.json"


def _run(step_id: str, row: dict, pack=None) -> dict:
    col = dict(row)
    for d in _steps(pack or _pack())[step_id]["params"]["derivations"]:
        col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    return col


def _facts(**kw) -> dict:
    row = {"order_code": "", "ticket_attachments": [{"filename": "screenshot-1.png"}], "monitor_raw": "monitor@example.com",
           "ticket_code_in": "", "order_codes_in": None,
           "summary": "", "description": "", "comments": None, "monitor_name": "", "reporter_name": ""}  # #3352: title/description code check
    row.update(kw)
    return _run("s00b_ticket_facts", row)


def _gate_fact(code: str, classes: list[str], **kw) -> dict:
    fact = {"order_code": code, "classes": classes, "files": [f"img{i}.png" for i in range(len(classes))], "has_pass": 0,
            "has_other": 0, "other_code": "", "review_parts": [], "code_note": "", "verdict": "", "reply_body": "one-order body",
            "note": "", "class_summary": "one-order summary", "image_check": "one-order check",
            "labels": {"err": "có lỗi", "other_order": "đơn khác", "so_noerr": "đúng đơn, không lỗi", "unread": "chưa đọc"},
            "unread_names": [], "clips": [], "greeting": "Dear anh/chị [~req],"}
    fact.update(kw)
    return fact


def _gate_all(facts: list[dict], codes: list[str], new_files: list[str] | None = None) -> dict:
    lk = [{"order_code": c, "monitor_email": "m"} for c in codes]
    return _run("s00d2_gate_all", {"go": 1, "orders_label": "các đơn " + ", ".join(codes), "in_lookup": [],
                                   "in_lookup_code": lk, "facts": facts, "new_files": new_files,
                                   "ask_at": None, "asked_body": None, "talk_after_ask": None, "fresh_ids": None,
                                   "mismatch": 0, "mm_body": "", "mm_same": 0})


# ── s00b: one list of codes ────────────────────────────────────────────────────────────────────────


def test_the_list_of_codes_keeps_ticket_order_drops_repeats_and_one_code_is_the_old_single_order():
    out = _facts(order_code=A, order_codes_in=[C, A, C, B])
    assert out["codes"] == [C, A, B] and out["n_orders"] == 3 and out["go"] == 1
    assert [x["order_code"] for x in out["lookup_code"]] == [C, A, B] and out["lookup"] == []
    one = _facts(order_code=A, ticket_code_in="PK123456")
    assert one["codes"] == [A] and one["lookup"] == [{"order_code": A, "ticket_code": "PK123456", "monitor_email": "monitor@example.com"}]


def test_with_several_orders_the_exam_code_is_not_used_and_more_than_five_stops():
    many = _facts(order_code=A, order_codes_in=[A, B], ticket_code_in="PK123456")
    assert many["ticket_code"] == "" and many["lookup"] == [] and len(many["lookup_code"]) == 2
    over = _facts(order_code=A, order_codes_in=[f"5700000000000000000010{i}" for i in range(6)])
    assert over["over_cap"] == 1 and over["go"] == 0 and over["lookup_code"] == [] and over["stop_reason"] != ""


# ── s00d2: the gate over every order (#3127: every order needs its own error image) ─────────────────


def test_vads_35477_an_error_image_of_one_order_asks_for_the_other_order_and_looks_nothing_up():
    # img0 shows order A with the error: err for A, other_order for B (it names A); img1 is A without error
    facts = [_gate_fact(A, ["err", "so_noerr"]), _gate_fact(B, ["other_order", "other_order"])]
    out = _gate_all(facts, [A, B])
    assert out["kinds"] == ["err", "so_noerr"] and out["missing"] == [B] and out["verdict"] == "clear"
    assert out["lookup_code"] == [] and out["lookup"] == []
    assert out["image_check"] == f"Chưa thấy ảnh thông báo lỗi của đơn {B}"
    assert out["reply_body"].startswith(f"Dear anh/chị [~req], Ảnh đính kèm chưa thấy thông báo lỗi của đơn {B}. Nhờ anh/chị cung cấp")


def test_vads_35472_two_error_images_of_the_same_order_ask_for_every_missing_order():
    facts = [_gate_fact(A, ["other_order", "other_order"]), _gate_fact(B, ["err", "err"]), _gate_fact(C, ["other_order", "other_order"])]
    out = _gate_all(facts, [A, B, C])
    assert out["verdict"] == "clear" and out["has_other"] == 0 and out["lookup_code"] == []
    assert f"chưa thấy thông báo lỗi của các đơn {A}, {C}." in out["reply_body"]


def test_every_order_with_its_own_error_image_passes_and_every_order_is_looked_up():
    facts = [_gate_fact(A, ["err", "other_order"]), _gate_fact(B, ["other_order", "err"])]
    out = _gate_all(facts, [A, B])
    assert out["missing"] == [] and out["verdict"] == "pass" and out["image_check"] == "Tiếp tục tra RSA VAC"
    assert [x["order_code"] for x in out["lookup_code"]] == [A, B]


def test_an_error_image_without_an_order_code_counts_for_every_order():
    # no code on the image ⇒ the one-order gate calls it err for each order
    out = _gate_all([_gate_fact(A, ["err"]), _gate_fact(B, ["err"])], [A, B])
    assert out["verdict"] == "pass" and out["missing"] == []


def test_after_the_ask_the_new_image_of_the_missing_order_and_the_old_error_image_pass_the_ticket():
    # no ask loop: old img0 = A's error (other_order for B), new img1 = B's error (other_order for A)
    files = ["screenshot-1.png", "screenshot-2.png"]
    facts = [_gate_fact(A, ["err", "other_order"], files=files), _gate_fact(B, ["other_order", "err"], files=files)]
    out = _gate_all(facts, [A, B], new_files=["screenshot-2.png"])
    assert out["idx_new"] == [1] and out["verdict"] == "pass"


def test_old_images_of_another_order_do_not_ask_again_once_the_new_images_are_right():
    files = ["old-1.png", "new-1.png", "new-2.png"]
    facts = [_gate_fact(A, ["other_order", "err", "other_order"], files=files),
             _gate_fact(B, ["other_order", "other_order", "err"], files=files)]
    assert _gate_all(facts, [A, B], new_files=["new-1.png", "new-2.png"])["verdict"] == "pass"
    # no image after the ask ⇒ every image is in scope, the other-order image asks again (as before)
    assert _gate_all(facts, [A, B], new_files=[])["verdict"] == "clear"
    # new_files that match no read file (names differ) ⇒ fall back to every image, never a silent pass
    assert _gate_all(facts, [A, B], new_files=["unknown.png"])["has_other"] == 1


def test_a_new_image_of_an_order_not_on_the_ticket_still_asks_with_the_other_order_text():
    other = "57000000000000000000099"
    files = ["a.png", "b.png"]
    facts = [_gate_fact(A, ["err", "other_order"], files=files, other_code=other),
             _gate_fact(B, ["other_order", "other_order"], files=files, other_code=other)]
    out = _gate_all(facts, [A, B], new_files=["b.png"])
    assert out["verdict"] == "clear" and out["has_other"] == 1 and out["image_check"] == "Ảnh là của đơn khác ticket"
    assert f"Ảnh đính kèm đang là đơn {other}" in out["reply_body"]


def test_an_image_of_an_order_not_on_the_ticket_asks_again_and_looks_nothing_up():
    other = "57000000000000000000099"
    facts = [_gate_fact(c, ["err", "other_order"], other_code=other) for c in (A, B)]
    facts[0]["classes"] = ["so_noerr", "other_order"]
    facts[1]["classes"] = ["other_order", "other_order"]
    out = _gate_all(facts, [A, B])
    assert out["kinds"] == ["so_noerr", "other_order"] and out["verdict"] == "clear"
    assert out["lookup_code"] == [] and out["lookup"] == [] and other in out["reply_body"]


def test_no_error_image_for_any_order_asks_again():
    facts = [_gate_fact(A, ["so_noerr"]), _gate_fact(B, ["other_order"])]
    out = _gate_all(facts, [A, B])
    assert out["verdict"] == "clear" and out["lookup_code"] == [] and out["reply_body"].startswith("Dear anh/chị [~req],")


def test_one_order_takes_every_text_of_the_one_order_gate_unchanged():
    f = _gate_fact(A, ["err"], verdict="pass", has_pass=1)
    out = _gate_all([f], [A])
    assert (out["reply_body"], out["class_summary"], out["image_check"], out["note"]) == (
        "one-order body", "one-order summary", "one-order check", "")


def test_a_code_repeated_on_the_ticket_is_named_once_in_the_note():
    """#3127 (VADS-35472): «(PAY_CORE.00907, PAY_CORE.00907)» when summary and description both carry the code."""
    out = run_gate([FIX["m2_popup_error"]], summary="Pay_Core.00901", description="Lỗi Pay_Core.00901 khi thanh toán")
    assert "(PAY_CORE.00901)" in out["note"] and "PAY_CORE.00901, PAY_CORE.00901" not in out["note"]


# ── s01a3: lookups stay with their order ───────────────────────────────────────────────────────────


def test_each_lookup_result_stays_with_its_order_and_a_failed_lookup_is_an_order_not_found():
    by_code = [{"orderCode": A, "orderPayments": [{"paymentCode": "PM-A"}]}, None,
               {"orderCode": C, "orderPayments": [{"paymentCode": "PM-C"}]}]
    out = _run("s01a3_order_rows", {"codes": [A, B, C], "ticket_code": "", "monitor_email": "m", "typed": "PM-C",
                                    "by_ticket": None, "by_code": by_code})
    assert out["found"] == [1, 0, 1] and out["n_found"] == 2 and out["missing_text"] == B
    assert [o["typed"] for o in out["orders"]] == ["", "", "PM-C"]  # the typed payment code goes to the order that owns it
    assert out["orders"][2]["by_code"]["orderCode"] == C and out["orders"][1]["by_code"] is None


# ── s03e2: ONE comment grouped by conclusion ────────────────────────────────────────────────────────


def _fact(code, check_id, result, cause, pm, priority=1):
    return {"order_code": code, "payment_code": pm, "status_text": "Completed", "check_id": check_id, "reply_result": result,
            "reply_cause": cause, "pl": "Vaccine", "team": "rsa_vaccine", "epic": "", "labels": [], "priority": priority,
            "join": "both"}


def test_several_orders_make_one_dear_comment_grouped_by_conclusion():
    facts = [_fact(A, "payment_recorded", "R1", "C1", "PM-A"), _fact(B, "payment_not_recorded", "R2", "C2", "PM-B"),
             _fact(C, "payment_recorded", "R1", "C1", "PM-C")]
    out = _run("s03e2_ticket_comment", {"facts": facts, "row_comment": "single", "summary_line": "[AI TEST] Pay_Core",
                                            "issue_type_to": "Incident"})
    assert out["all_concluded"] == 1 and out["issue_type_to"] == "Incident" and out["top_pl"] == "Vaccine"
    assert out["team_comment"].split("\n") == [
        "Dear anh/chị {assignee},", "Nhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS các đơn này ạ.",
        "Kết quả: R1",
        f"Đơn: {A} (mã thanh toán PM-A, trạng thái Completed); {C} (mã thanh toán PM-C, trạng thái Completed)",
        "Kết quả: R2", f"Đơn: {B} (mã thanh toán PM-B, trạng thái Completed)"]


def test_one_order_keeps_the_2_7_0_comment_byte_for_byte_and_an_unconcluded_order_stops_the_ticket():
    one = _run("s03e2_ticket_comment", {"facts": [_fact(A, "x", "R", "C", "PM")], "row_comment": "the 2.7.0 text",
                                        "summary_line": "s", "issue_type_to": "Incident"})
    assert one["team_comment"] == "the 2.7.0 text"
    bad = _fact(B, "y", "R", "C", "PM-B")
    bad["join"] = ""
    stop = _run("s03e2_ticket_comment", {"facts": [_fact(A, "x", "R", "C", "PM"), bad], "row_comment": "", "summary_line": "s",
                                         "issue_type_to": "Incident"})
    assert stop["all_concluded"] == 0 and B in stop["stop_text"]


@pytest.mark.parametrize("step_id", ["s00b_ticket_facts", "s00d0_gate_rows", "s00d2_gate_all", "s01a3_order_rows",
                                     "s02a0_pay_plan", "s02b0_pay_rows", "s02c_payment_all", "s03e2_ticket_comment"])
def test_the_overlay_has_the_same_expressions_as_the_finished_pack(step_id):
    overlay = json.loads(_OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_inc_11_1"]["steps"]
    assert overlay[step_id]["params"]["derivations"] == _steps(_pack())[step_id]["params"]["derivations"]
