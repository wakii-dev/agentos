"""#3152 — wf_ams_inc_11_1 2.12.0: no second identical image ask, and the run reason names the right orders.

Reproduced on CI 2026-12-14 (AMS retest):
* VADS-35577: the requester attached an image at 10:27:01 and commented at 10:27:11; W1-01 read the ticket between
  the two, INC-11.1 asked at 10:29:32, the next W1-01 saw the 10:27:11 comment (new requester content) and INC-11.1
  posted the SAME ask again at 10:31:47 on the same image. Now ``s00d2_gate_all.same_ask`` = 1 only when the bot's
  latest ask has the same words, and since it nobody but the bot commented and no file was added ⇒ no W1-04 hand-off.
* VADS-35568: 2 orders, only order 1 without an error image; the Jira ask named order 1 but the run reason said
  «các đơn 1, 2». The 'clear' reason no longer lists the ticket's orders; the missing ones are named in the ask (W1-04
  card + Jira comment). A reason built from the gate's columns trips pack_lint user_text (its literal closure).
Real expression engine on the shipped finished pack; data is synthetic."""
from __future__ import annotations

import json

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.runtime.specs.run_terminal import _case_reasons
from services.tests.test_ams_2700_inc11_image_gate import _PACKS, _steps
from services.tests.test_ams_3018_inc11_w2_many_orders import _gate_fact, _run
from services.tests.test_ams_inc11_latest_image import ASK_NOERR, ASK_OTHER, MON, REP, _att, _com, _s00c
from services.tests.test_s3_w2_golden import _pack

A, B = "99000000000000000000001", "99000000000000000000002"
W1_ASK = "[~900002] AMS đã tiếp nhận ticket. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: thiếu hình ảnh báo lỗi."
IMG = [_att(1, "screenshot-1.png", "10:27:01")]


def _gate(s00c: dict, facts: list[dict], codes: list[str], pack=None) -> dict:
    """``s00d2_gate_all`` fed the way the step's inputs wire it (optional ``…?`` refs always present)."""
    row = {"go": 1, "orders_label": ("đơn " + codes[0]) if len(codes) == 1 else "các đơn " + ", ".join(codes),
           "in_lookup": [], "in_lookup_code": [{"order_code": c, "monitor_email": "m"} for c in codes], "facts": facts}
    for k in ("new_files", "ask_at", "asked_body", "talk_after_ask", "fresh_ids"):
        row[k] = s00c.get(k)
    row.update({"mismatch": 0, "mm_body": "", "mm_same": 0})  # #3352
    return _run("s00d2_gate_all", row, pack)


def _other(body: str = ASK_OTHER) -> list[dict]:
    return [_gate_fact(A, ["other_order"], has_other=1, other_code=B, verdict="clear", reply_body=body,
                       image_check="Ảnh là của đơn khác ticket")]


def test_vads_35577_the_same_ask_is_not_posted_again_when_the_requester_added_nothing_since():
    # the requester's comment (10:27:11) came BEFORE the bot's ask (10:29:32): nothing new since the ask
    com = [_com(W1_ASK, "10:26:04", MON), _com("Dear [~900001], anh đính kèm ảnh", "10:27:11", REP),
           _com(ASK_OTHER, "10:29:32", MON)]
    c = _s00c(IMG, com)
    assert c["ask_at"].startswith("2026-12-11T10:29:32") and c["talk_after_ask"] == 0 and c["fresh_ids"] == []
    assert c["asked_body"] == ASK_OTHER
    out = _gate(c, _other("  " + ASK_OTHER.replace(" ", "\n", 3) + " "), [A])  # spacing/line breaks do not matter
    assert out["verdict"] == "clear" and out["same_ask"] == 1


@pytest.mark.parametrize("extra_com, extra_att", [
    ([_com("Dear [~900001], ảnh đây ạ", "10:30:10", REP)], []),          # the requester answered (text only)
    ([], [_att(2, "screenshot-2.png", "10:30:10")]),                     # a new file after the ask
    ([_com("AMS: nhờ anh xem lại", "10:30:10", "900009")], []),          # anyone but the bot counts
])
def test_anything_new_after_the_ask_asks_again(extra_com, extra_att):
    com = [_com(ASK_OTHER, "10:29:32", MON)] + extra_com
    c = _s00c(IMG + extra_att, com)
    assert _gate(c, _other(), [A])["same_ask"] == 0


def test_a_different_ask_or_no_earlier_ask_is_always_posted():
    asked_other = _s00c(IMG, [_com(ASK_OTHER, "10:29:32", MON)])
    noerr = [_gate_fact(A, ["clear"], verdict="clear", reply_body=ASK_NOERR, image_check="x")]
    assert _gate(asked_other, noerr, [A])["same_ask"] == 0           # the new ask has other words
    assert _gate(_s00c(IMG, [_com(W1_ASK, "10:26:04", MON)]), _other(), [A])["same_ask"] == 0  # W1-01 ask is not an image ask
    assert _gate(_s00c(IMG, []), _other(), [A])["same_ask"] == 0     # first ask
    passed = [_gate_fact(A, ["err"], has_pass=1, verdict="pass", image_check="Tiếp tục tra RSA VAC")]
    assert _gate(asked_other, passed, [A])["same_ask"] == 0          # only a 'clear' verdict can be a repeat


def _reasons(s00c: dict, d2: dict, pack=None) -> list[str]:
    cases = _steps(pack or _pack())["s01b_order_facts"]["degrade_when_skipped"]
    v = {"s00b_ticket_facts": {"rows_derived": [{"go": 1}]}, "s00c_image_candidates": {"rows_derived": [s00c]},
         "s00d2_gate_all": {"rows_derived": [d2]}}
    return [t for t, _r, _c in _case_reasons(cases, v)]


def test_vads_35568_the_run_reason_no_longer_lists_an_order_that_has_its_error_image():
    c = _s00c(IMG, [])
    facts = [_gate_fact(A, ["other_order"]), _gate_fact(B, ["err"])]
    d2 = _gate(c, facts, [A, B])
    assert d2["missing"] == [A] and d2["verdict"] == "clear" and d2["same_ask"] == 0
    reasons = _reasons(c, d2)
    assert reasons == ["Ảnh đính kèm chưa đủ hoặc chưa đúng ảnh thông báo lỗi của đơn ghi trên ticket — chưa tra RSA "
                       "VAC, đã nhờ Requester gửi hình ảnh báo lỗi (WF-W1-04, Monitor duyệt; đơn còn thiếu ghi trong "
                       "lời xin ảnh)."]
    assert B not in reasons[0] and f"đơn {A}" in d2["reply_body"]  # the missing order is named in the ask itself


def test_a_repeat_has_one_reason_and_no_hand_off():
    c = _s00c(IMG, [_com(ASK_OTHER, "10:29:32", MON)])
    d2 = _gate(c, _other(), [A])
    assert _reasons(c, d2) == ["Đã xin Requester ảnh báo lỗi; sau lời xin đó Requester chưa thêm tệp hay bình luận — "
                               "không xin lại, chờ Requester."]
    guard = _steps(_pack())["s00e_image_reply"]["guard"]
    v = {"s00d2_gate_all": {"rows_derived": [d2]}}
    assert eval_guard_tristate(guard, v) is False
    v["s00d2_gate_all"]["rows_derived"][0] = {**d2, "same_ask": 0}
    assert eval_guard_tristate(guard, v) is True


def test_the_overlay_carries_the_same_change():
    ov = json.loads((_PACKS / "authoring" / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    o, f = ov["workflows"]["wf_ams_inc_11_1"]["steps"], _steps(_pack())
    for sid in ("s00c_image_candidates", "s00d2_gate_all", "s00e_image_reply"):
        assert o[sid].get("guard") == f[sid].get("guard")
        assert o[sid].get("params", {}).get("derivations") == f[sid].get("params", {}).get("derivations"), sid
    assert o["s00d2_gate_all"]["inputs"] == f["s00d2_gate_all"]["inputs"]
    assert o["s01b_order_facts"]["degrade_when_skipped"] == f["s01b_order_facts"]["degrade_when_skipped"]
