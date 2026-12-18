"""#3352 — wf_ams_inc_11_1 2.14.0: the order code of the Title and the one of the Description do not match ⇒ ask the Requester which is right.

Reproduced on CI 2026-12-17 (VADS-35827, run_3900ce460c834e77, image 1cd846032): Title 58002100081796717566770, Description 58002386961794978467564
(no code in common). s00b took both as a 2-order ticket, the single screenshot (short code 8467564 = the Description order) served only that order,
s00d2 said «clear» for the Title order and W1-04 asked for «hình ảnh/video». Now s00b compares the 23-digit codes of the Title and the Description
(``mm``), the gate answers with ``verdict == 'mismatch'`` (before OCR and before the per-order image rule), W1-04 posts the owner sentence,
and a human comment after it that names one code picks the order. Real expression engine on the shipped packs (finished AND overlay)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._ams_3018_gate import AGG, aggregate
from services.tests.test_ams_2700_inc11_image_gate import _PACKS, _steps
from services.tests.test_ams_3018_inc11_w2_many_orders import _run
from services.tests.test_ams_3228_inc11_sibling_order import RAWS, _REAL, rows
from services.tests.test_s3_w2_golden import _pack

FX = json.loads((Path(__file__).parent / "fixtures" / "ams_3352" / "run_3900ce460c834e77_ticket.json").read_text("utf-8"))
TITLE, DESC = "58002100081796717566770", "58002386961794978467564"  # = the order of the Title / of the Description
OTHER = "58002555555555555555555"
_OVERLAY = _PACKS / "authoring" / "ams-w2-order-payment-investigation.json"
SENTENCE = ("Dear [~105548], thông tin mã đơn hàng chưa khớp ở Tiêu đề ({a}) và Description ({b}). "
            "Nhờ anh/chị xác nhận lại mã đơn đúng để AMS hỗ trợ ạ.")
ASK = SENTENCE.format(a=TITLE, b=DESC)
BOT, REPORTER = "106178", "105548"


def _com(body: str, at: str, who: str) -> dict:
    return {"created": f"2026-12-17T{at}.000+0700", "author_name": who, "body": body}


def _b(pack=None, **kw) -> dict:
    """s00b_ticket_facts on the real ticket of VADS-35827 (any input can be replaced)."""
    row = {k: FX[k] for k in ("order_code", "order_codes_in", "ticket_attachments", "monitor_raw", "summary", "description", "reporter_name", "monitor_name")}
    row.update({"ticket_code_in": "", "comments": None})
    row.update(kw)
    return _run("s00b_ticket_facts", row, pack)


def _d2(b: dict, facts=None, codes=None) -> dict:
    """s00d2_gate_all fed from s00b the way the step wires it."""
    codes = codes or b["codes"]
    facts = facts or [_fact_no_image(c) for c in codes]
    row = {"go": b["go"], "orders_label": b["orders_label"], "in_lookup": b["lookup"], "in_lookup_code": b["lookup_code"], "facts": facts,
           "new_files": None, "ask_at": None, "asked_body": None, "talk_after_ask": None, "fresh_ids": None,
           "mismatch": b["mm"], "mm_body": b["mm_body"], "mm_same": b["mm_same"]}
    return _run(AGG, row)


def _fact_no_image(code: str) -> dict:
    # what s00d1 hands over for an order that no image serves (the real run: the Title order)
    return {"order_code": code, "classes": ["err"] if code == DESC else ["sibling_order"], "files": ["screenshot-1.png"], "has_pass": 0, "has_other": 0,
            "other_code": "", "review_parts": [], "code_note": "", "verdict": "clear", "reply_body": "one-order body", "note": "",
            "class_summary": "one-order summary", "image_check": "one-order check",
            "labels": {"err": "có lỗi", "sibling_order": "ảnh của đơn khác trong ticket"}, "unread_names": [], "clips": [], "greeting": "Dear anh/chị [~105548],"}


# ── 1: the real ticket ─────────────────────────────────────────────────────────────────────────────────


def test_vads_35827_title_and_description_codes_with_nothing_in_common_are_a_mismatch_asked_before_any_image_rule():
    b = _b()
    assert b["title_codes"] == [TITLE] and b["desc_codes"] == [DESC] and b["mm_raw"] == 1 and b["mm"] == 1
    assert b["go"] == 0 and b["lookup"] == [] and b["lookup_code"] == []          # no OCR, no RSA
    assert b["mm_body"] == ASK and b["mm_same"] == 0
    assert "chưa khớp" in b["stop_reason"] and TITLE in b["stop_reason"] and DESC in b["stop_reason"]
    out = _d2(b)
    assert out["verdict"] == "mismatch" and out["reply_body"] == ASK and out["same_ask"] == 0
    assert "hình ảnh" not in out["reply_body"] and "video" not in out["reply_body"]
    assert out["lookup"] == [] and out["lookup_code"] == [] and out["note"] == ""
    # what the old chain did with the same ticket: a 2-order ticket asked for the image of the Title order
    assert FX["old_s00b"]["go"] == 1 and FX["old_s00b"]["n_orders"] == 2 and "hình ảnh/video" in FX["old_s00d2_reply_body"]


def test_the_mismatch_stops_the_image_reading_the_way_every_go_guard_does():
    b = _b()
    c = _run("s00c_image_candidates", {"attachments": FX["ticket_attachments"], "go_in": b["go"], "comments": None, "monitor_name": BOT, "n_orders": b["n_orders"]})
    assert c["go"] == 0  # s02a/s02b/s02c/s02d guard on s00c.go == 1


def test_the_handoff_is_the_w1_04_reply_that_keeps_the_status_and_asks_no_image():
    steps = _steps(_pack())
    e = steps["s00e_image_reply"]
    assert e["guard"] == ("(s00d2_gate_all.rows_derived.0.verdict == 'clear' or s00d2_gate_all.rows_derived.0.verdict == 'mismatch') "
                          "and s00d2_gate_all.rows_derived.0.same_ask != 1")
    assert e["params"]["target_workflow"] == "wf_ams_w1_04" and e["params"]["handoff_inputs"]["keep_status"] is True
    assert e["params"]["handoff_inputs"]["reply_body"] == "${s00d2_gate_all.rows_derived.0.reply_body}"
    assert set(e["params"]["handoff_inputs"]) == {"issue_key", "reply_body", "keep_status"}  # no project push, no assignee, no type


@pytest.mark.parametrize("reporter, who", [("105548", "Dear [~105548],"), ("nguyen.van-a_1", "Dear [~nguyen.van-a_1],"), ("", "Dear anh/chị,"),
                                           ("Nguyễn Văn A", "Dear anh/chị,"), ("a", "Dear anh/chị,"), ("x y", "Dear anh/chị,")])
def test_the_reporter_is_tagged_only_when_the_username_is_safe(reporter, who):
    b = _b(reporter_name=reporter)
    assert b["mm_body"] == who + f" thông tin mã đơn hàng chưa khớp ở Tiêu đề ({TITLE}) và Description ({DESC}). Nhờ anh/chị xác nhận lại mã đơn đúng để AMS hỗ trợ ạ."


# ── 2: a human answers ─────────────────────────────────────────────────────────────────────────────────


ASKED = _com(ASK, "15:10:00", BOT)


@pytest.mark.parametrize("body, picked", [
    (f"Mã đúng là {TITLE} ạ", TITLE),
    (f"Dạ đơn {DESC} anh nhé", DESC),
    (f"nhầm rồi, đơn đúng là {OTHER}", OTHER),                       # exactly one 23-digit code, even when it is neither
])
def test_a_human_comment_with_exactly_one_code_after_the_ask_chooses_the_order_and_is_not_asked_again(body, picked):
    com = [ASKED, _com(body, "15:20:00", REPORTER)]
    b = _b(comments=com)
    assert b["pick_code"] == picked and b["codes"] == [picked] and b["n_orders"] == 1
    assert b["mm"] == 0 and b["go"] == 1 and b["mm_same"] == 0
    out = _d2(b, [_fact_no_image(picked)])
    assert out["verdict"] != "mismatch" and "chưa khớp" not in out["reply_body"]


def test_the_latest_answer_wins_and_what_came_before_the_ask_or_from_the_bot_does_not_count():
    com = [_com(f"em nghĩ là {DESC}", "15:00:00", REPORTER),                 # before the ask
           ASKED,
           _com(f"nhắc lại {DESC}", "15:11:00", BOT),                         # the bot's own comment
           _com(f"đơn {DESC}", "15:20:00", REPORTER), _com(f"à nhầm, đơn {TITLE}", "15:25:00", REPORTER)]
    b = _b(comments=com)
    assert b["pick_code"] == TITLE and b["codes"] == [TITLE] and b["mm"] == 0
    only_before = _b(comments=[_com(f"đơn {TITLE}", "15:00:00", REPORTER), ASKED])
    assert only_before["pick_code"] == "" and only_before["mm"] == 1 and only_before["mm_same"] == 1


def test_a_comment_that_names_both_codes_or_none_is_no_answer_and_asks_again():
    for body in (f"cả {TITLE} và {DESC}", "đơn nào cũng được", "em kiểm tra lại"):
        b = _b(comments=[ASKED, _com(body, "15:20:00", REPORTER)])
        assert b["pick_code"] == "" and b["mm"] == 1 and b["mm_same"] == 0, body  # talk after the ask ⇒ not the same ask


def test_asked_and_nobody_answered_is_the_same_ask_and_nothing_is_posted_again():
    b = _b(comments=[ASKED])
    assert b["mm"] == 1 and b["mm_ask_at"].startswith("2026-12-17T15:10:00") and b["mm_talk"] == 0 and b["mm_same"] == 1
    out = _d2(b)
    assert out["verdict"] == "mismatch" and out["same_ask"] == 1  # s00e guard: same_ask != 1 ⇒ no handoff
    spacing = _b(comments=[_com("  " + ASK.replace(" ", "\n", 2) + " ", "15:10:00", BOT)])
    assert spacing["mm_same"] == 1
    edited = _b(comments=[_com(SENTENCE.format(a=TITLE, b=OTHER), "15:10:00", BOT)])
    assert edited["mm_same"] == 0  # the ticket changed since the ask: ask again with the new codes


def test_a_comment_after_a_fixed_title_does_not_change_a_ticket_that_is_no_longer_a_mismatch():
    b = _b(summary=f"Đơn {DESC} báo lỗi", comments=[ASKED, _com(f"đơn {TITLE}", "15:20:00", REPORTER)])
    assert b["mm_raw"] == 0 and b["pick_code"] == TITLE and b["codes"] == FX["order_codes_in"] and b["mm"] == 0


# ── 3: what must stay ──────────────────────────────────────────────────────────────────────────────────


def test_a_title_code_that_is_in_the_description_is_a_multi_order_ticket_as_before():
    b = _b(description=FX["description"] + f"\n{TITLE}")
    assert b["mm_raw"] == 0 and b["mm"] == 0 and b["go"] == 1 and b["codes"] == FX["order_codes_in"] and b["n_orders"] == 2
    assert _d2(b)["verdict"] == "clear"  # the per-order image rule (#3228) still applies: order 1 has no image of its own


@pytest.mark.parametrize("summary, description", [
    ("Đơn hàng báo lỗi Pay_Core.00907", FX["description"]),                      # only the Description has a code
    (FX["summary"], "Nhờ anh chị kiểm tra đơn báo lỗi"),                         # only the Title has a code
    ("Lỗi 5800210008179 hoàn tất", "SO: 7566770"),                               # short / foreign codes are not 23-digit codes
    ("", ""),
])
def test_only_23_digit_codes_count_and_one_side_without_a_code_is_no_mismatch(summary, description):
    b = _b(summary=summary, description=description)
    assert b["mm_raw"] == 0 and b["mm"] == 0 and b["go"] == 1


def test_a_code_inside_a_longer_number_is_not_a_code():
    b = _b(summary=FX["summary"], description="SO: 1" + DESC)  # 24 digits
    assert b["desc_codes"] == [] and b["mm"] == 0


def test_two_orders_with_an_image_for_one_still_ask_for_the_image_of_the_other_order():  # !1585 kept
    b = _b(description=FX["description"] + f"\n{TITLE}")  # the Title code is in the Description too
    out = aggregate(rows(RAWS, [TITLE, DESC], ex=_REAL["ex"]))  # both pictures show the Title order (#3228 real run)
    assert b["mm"] == 0 and out["verdict"] == "clear" and out["missing"] == [DESC]
    assert "hình ảnh/video" in out["reply_body"] and "chưa khớp" not in out["reply_body"]


def test_without_a_monitor_the_old_prerequisite_stop_stays_and_nothing_is_asked():
    b = _b(monitor_raw="", monitor_name="")
    assert b["mm_raw"] == 1 and b["mm"] == 0 and b["go"] == 0 and b["stop_reason"].startswith("Ticket chưa có Monitor")
    assert _d2(b)["verdict"] == "prerequisite"


def test_more_than_five_codes_keeps_the_split_the_ticket_stop():
    b = _b(order_codes_in=[f"5700000000000000000010{i}" for i in range(6)])
    assert b["over_cap"] == 1 and b["mm"] == 0 and b["stop_reason"].startswith("Ticket có 6 mã đơn")


# ── the overlay carries the same change ────────────────────────────────────────────────────────────────


def test_the_overlay_carries_the_same_change_versions_and_label():
    ov = json.loads(_OVERLAY.read_text("utf-8"))
    pack = _pack()
    o, f = ov["workflows"]["wf_ams_inc_11_1"], _steps(pack)
    for sid in ("s00b_ticket_facts", "s00d2_gate_all"):
        assert o["steps"][sid]["params"]["derivations"] == f[sid]["params"]["derivations"], sid
        assert o["steps"][sid]["inputs"] == f[sid]["inputs"], sid
    assert o["steps"]["s00e_image_reply"]["guard"] == f["s00e_image_reply"]["guard"]
    assert o["version"] == "2.14.0" and ov["pack"]["pack_version"] == pack["pack_version"] == "0.7.106"
    note = [c for c in pack["_comment"] if c.startswith("#3352 ")]  # newer notes go first (#3356 came after)
    assert len(note) == 1 and note[0] in ov["pack"]["_comment"]
    wf = next(w for w in pack["workflows"] if w["name"] == o["name"])
    assert wf["version"] == "2.14.0"
    labels = next(r for r in wf["definition"]["result_steps"] if r["step"] == "s00d2_gate_all")["value_labels"]["verdict"]
    assert labels["mismatch"] == "Chặn: nhờ xác nhận mã đơn đúng" and labels["clear"].startswith("Chặn: nhờ gửi hình ảnh")
