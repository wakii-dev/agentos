"""#2927 — INC-11.1 2.7.0 (owner 2026-12-09; VADS-35295 / 35296 / 35298; design-3cases.md + «Rà design» + addendum-D.md).

B  the gate passes ⇔ ≥1 image of class ``err`` (not ``other_order``): the real VADS-35298 record (right-order screen without error +
   an unreadable image) now asks, no RSA; the requester sentences follow comment-templates.csv (Bước 8).
A  ONE place decides the ticket type: s03e ``issue_type_to`` = 'Incident' → s03c → W1-02 (existing input since INC-21.1) writes it.
C  ONE short comment for the project team (``team_comment``, W1-02 #2360 mechanism): no narrative, no «Đối chiếu thêm», no W1-04 reply.
D  ams_w2_conclusions 1.57.0: the payment_recorded reply cause no longer says «đơn chưa hoàn tất» (RSA answered Completed).

Everything runs through the REAL expression engine on the derivations of the shipped packs (finished AND overlay)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests.test_ams_2700_inc11_image_gate import (
    _ENGINE, _PACKS, ASK, FIX, INC11, M1, OWNER_SENTENCE, SO, SO_35243, _derivations, _pack, _steps, _wf, run_gate,
)

_FIX35298 = json.loads((Path(__file__).parent / "fixtures" / "ams_2700" / "ocr_35298_scrubbed.json").read_text("utf-8"))
_OVERLAY = json.loads((_PACKS / "authoring" / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
_W1 = json.loads((_PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
TEXT, HANDOFF = "s03e_ticket_text", "s03c_handoff"
SUMMARY = '[Test AI] Đơn hàng hoàn tất báo lỗi "Pay_Core.00908"'
PAYMENT_CODE = "PM3058D9-1796717566197"
RESULT = "Cổng thanh toán đã ghi nhận khoản thanh toán của đợt đã kiểm."
CAUSE = "Đội Vaccine sẽ kiểm tra vì sao đơn vẫn báo lỗi dù khoản này đã được ghi nhận."


def _blurry() -> list[dict]:
    return _FIX35298["ocr_unread"]


def _gate35298(reads=True, **kw) -> dict:
    rows = [r["raw"] for r in _FIX35298["reads"]] if reads else []
    ex = _FIX35298["vision"] if reads else []
    meta = {k: _FIX35298[k] for k in ("summary", "description", "reporter_name", "reporter")}
    return run_gate(rows, ex=ex, order_code=_FIX35298["so"], original_lookup_code=[{"order_code": _FIX35298["so"]}], **{**meta, **kw})


def _eval_cols(step: dict, row: dict, only: tuple = ()) -> dict:
    col = dict(row)
    for d in step["params"]["derivations"]:
        if not only or d["as"] in only:
            col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    return col


def _w1_02(step_id: str) -> dict:
    wf = next(w for w in _W1["workflows"] if w["id"] == "wf_ams_w1_02")
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _s03e_row(**kw) -> dict:
    row = {"order_code": SO_35243, "ticket_code": "", "status_text": "Completed", "payment_methods_text": "Chưa có thông tin",
           "deposited_text": "chưa có", "total_bill_text": "200.100 đ", "total_matches_paid": "Chưa đủ số để so sánh",
           "is_payment_text": "Đã ghi nhận thanh toán", "payment_code": PAYMENT_CODE, "summary": SUMMARY,
           "requester_reply_result": RESULT, "requester_reply_cause": CAUSE, "check_id": "payment_recorded"}  # #3018: a s03b row
    row.update(kw)
    return row


def _team_comment(**kw) -> str:
    return _eval_cols(_steps(_pack())[TEXT], _s03e_row(**kw))["team_comment"]


def _w1_02_comment(team_comment: str, assignee: str = "AnhBLV1") -> str:
    row = {"assignee": assignee, "assignee_placeholder": "{assignee}", "old_body": "", "team_comment": team_comment, "uc_note": "",
           "nc_text": "", "no_conclusion": False, "existing_comments": []}
    return _eval_cols(_w1_02("s04e_comment_text"), row)["comment_body"]


# ── B: VADS-35298 (the real record, scrubbed) ─────────────────────────────────────────────────────────


def test_vads_35298_right_order_screen_without_error_plus_blurry_image_asks_and_never_reaches_rsa():
    """Incident run_247b58eae20a45e3: classes ['so_noerr'] + one unreadable image was `pass` (other_media > 0) ⇒ RSA + RSA handoff."""
    out = _gate35298(ocr_unread=_blurry())
    assert out["classes"] == ["so_noerr"] and out["verdict"] == "clear" and out["lookup"] == [] and out["lookup_code"] == []
    assert out["note"] == "" and out["image_check"] == "Chưa có ảnh nào thấy thông báo lỗi của đơn"
    assert out["reply_body"] == (f"Dear anh/chị [~{_FIX35298['reporter_name']}], Ảnh đính kèm đúng đơn {_FIX35298['so']} nhưng chưa thấy "
                                 f"thông báo lỗi. Ảnh screenshot-1.png chưa đọc được nội dung. " + ASK)


def test_vads_35298_only_the_blurry_image_asks_naming_the_file():
    out = _gate35298(reads=False, ocr_unread=_blurry())
    assert out["classes"] == [] and out["verdict"] == "clear" and out["lookup_code"] == []
    assert out["reply_body"].split("], ", 1)[1] == "Ảnh screenshot-1.png chưa đọc được nội dung. " + ASK  # never «chưa thấy lỗi» about it


def test_clip_only_and_heic_only_ask_never_pass():
    clip = _gate35298(reads=False, clips=["thao-tac.mp4"])
    assert clip["verdict"] == "clear" and clip["reply_body"].split("], ", 1)[1] == "Clip thao-tac.mp4 chưa xem được. " + ASK
    heic = _gate35298(reads=False, not_read=[{"file": "a.heic", "why": "HEIC"}])
    assert heic["verdict"] == "clear" and heic["reply_body"].split("], ", 1)[1] == "Ảnh a.heic chưa đọc được nội dung. " + ASK


def test_an_error_image_next_to_a_blurry_one_still_passes_with_a_note_about_the_blurry_one():
    """VADS-35296 / 35295: error image + unreadable image ⇒ push to the project (the unreadable one only adds a note)."""
    out = run_gate([FIX["m2_popup_error"]], ocr_unread=_blurry())
    assert out["classes"] == ["err"] and out["verdict"] == "pass" and len(out["lookup"]) == 1
    assert out["note"].startswith("Xem lại ảnh đính kèm: screenshot-1.png: không đọc được chữ")


def test_other_order_takes_the_buoc_8_wrong_information_sentence():
    out = _gate35298(reads=True, ocr_unread=_blurry())
    assert out["has_other"] == 0  # control: the same ticket's own screen is not another order
    other = run_gate([FIX["m1_clear_list"]])
    assert other["classes"] == ["other_order"] and other["reply_body"].endswith(
        "Nhờ anh/chị check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. Nếu vẫn tiếp tục có nhu cầu "
        "kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh đính kèm cho chính xác ạ.")


@pytest.mark.parametrize("kw", [{"ocr_unread": _blurry()}, {"clips": ["a.mp4"]}, {"not_read": [{"file": "x.heic", "why": "HEIC"}]}, {}])
def test_w1_04_accepts_every_requester_sentence_of_the_gate(kw):
    w1_04 = next(w for w in _W1["workflows"] if w["id"] == "wf_ams_w1_04")
    step = next(s for s in w1_04["definition"]["steps"] if s["id"] == "s01b_reply_check")
    for gate in (_gate35298(**kw), _gate35298(reads=False, **kw), run_gate([FIX["m1_clear_list"]])):
        row = {"issue_key": "VADS-1", "result": "", "cause": "", "requester_action": "", "greeting": "", "keep_status": True,
               "reply_body": gate["reply_body"]}
        col = _eval_cols(step, row)
        assert col["ready"] == 1 and col["leaks"] == [] and col["missing"] == [], gate["reply_body"]


def test_the_gate_has_no_unsure_branch_left_in_the_verdict():
    names = {d["as"] for d in _derivations()}
    assert not names & {"has_unsure", "read_count", "other_media"}
    verdict = next(d["expr"] for d in _derivations() if d["as"] == "verdict")
    assert verdict == "'prerequisite' if col['go'] != 1 else 'clear' if col['has_other'] == 1 or col['has_pass'] == 0 else 'pass'"


# ── A: ONE place decides the ticket type ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("pack", ["finished", "overlay"])
def test_s03e_is_the_one_source_of_the_incident_type_and_s03c_hands_it_to_w1_02(pack):
    if pack == "finished":
        text, hand = _steps(_pack())[TEXT], _steps(_pack())[HANDOFF]
    else:
        steps = _OVERLAY["workflows"][INC11]["steps"]
        text, hand = steps[TEXT], steps[HANDOFF]
    assert {d["as"]: d["expr"] for d in text["params"]["derivations"]}["issue_type_to"] == "'Incident'"
    assert hand["params"]["handoff_inputs"]["issue_type_to"] == "${s03e2_ticket_comment.rows_derived.0.issue_type_to}"
    assert "issue_type_to" in hand["params"]["business_keys"]
    assert text["guard"] == "s02c_payment_all.rows_derived.0.all_decided == 1"  # #3018: every order concluded (one row per order)


def test_no_other_step_of_inc11_names_a_ticket_type():
    steps = _steps(_pack())
    assert {sid for sid, s in steps.items() if "issue_type_to" in json.dumps(s)} == {TEXT, "s03e2_ticket_comment", HANDOFF}  # one decision (s03e), one gather (s03e2, #3018), one hand-off
    assert not [sid for sid, s in steps.items() if "Support Request" in json.dumps(s, ensure_ascii=False)]


@pytest.mark.parametrize("now,to,written", [("Support Request", "Incident", "Incident"), ("Incident", "Incident", ""), ("Support Request", "", "")])
def test_w1_02_writes_incident_over_support_request_and_never_over_incident(now, to, written):
    """W1-02 s02e (unchanged): `type_to` is what `fields.issuetype` writes after the approval; the same type ⇒ no write."""
    s02e = _w1_02("s02e_transform")
    col = _eval_cols(s02e, {"monitor_only": "", "issue_type_to": to, "issue_type_now": now}, ("type_to",))
    assert col["type_to"] == written
    fields_expr = next(d["expr"] for d in s02e["params"]["derivations"] if d["as"] == "fields")
    assert "['issuetype', ({'name': map_value('type_to', col, '')} if map_value('type_to', col, '') else None)]" in fields_expr


# ── C: ONE short comment ──────────────────────────────────────────────────────────────────────────


def test_team_comment_is_the_short_template_with_one_mention():
    assert _team_comment() == (
        "Dear anh/chị {assignee},\n"
        "Nhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ.\n"
        'Vấn đề: \\[Test AI\\] Đơn hàng hoàn tất báo lỗi "Pay_Core.00908"\n'
        f"Đơn {SO_35243}, mã thanh toán {PAYMENT_CODE}, trạng thái đơn: Completed.\n"
        f"Kết quả: {RESULT}\n"
        f"Nguyên nhân: {CAUSE}")
    text = _team_comment()
    assert text.count("{assignee}") == 1 and "Đối chiếu thêm" not in text and "Chưa đủ số" not in text and "[~" not in text


def test_jira_markup_in_the_summary_cannot_make_a_link_a_macro_or_a_second_mention():
    raw = "[FADS] lỗi {assignee} {code} "
    text = _team_comment(summary=raw + "x" * 300)
    line = text.split("\n")[2]
    assert line.startswith("Vấn đề: \\[FADS\\] lỗi \\{assignee\\} \\{code\\} ") and line.count("x") == 200 - len(raw)  # ≤200 chars of summary
    assert text.count("{assignee}") == 1  # only the greeting's placeholder is a placeholder
    assert "Vấn đề" not in _team_comment(summary="").split("\n")[2]  # no summary ⇒ no empty line


def test_w1_02_posts_the_team_comment_verbatim_with_the_assignee_tag():
    body = _w1_02_comment(_team_comment())
    assert body.startswith("Dear anh/chị [~AnhBLV1],\nNhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ.\n")
    assert body.count("[~") == 1 and body.endswith(CAUSE) and "Đối chiếu thêm" not in body


def test_w1_02_comment_survives_a_team_without_a_person():
    body = _w1_02_comment(_team_comment(), assignee="")
    assert body.startswith("Dear anh/chị,\n") and "{assignee}" not in body and "[~" not in body


def test_handoff_carries_the_comment_and_no_longer_the_reply_or_the_note():
    for hand in (_steps(_pack())[HANDOFF], _OVERLAY["workflows"][INC11]["steps"][HANDOFF]):
        hi, keys = hand["params"]["handoff_inputs"], hand["params"]["business_keys"]
        assert hi["team_comment"] == "${s03e2_ticket_comment.rows_derived.0.team_comment}" and hi["skip_narrative"] is True
        assert not {"reply_result", "reply_cause", "ticket_note"} & set(hi) and not {"reply_result", "reply_cause"} & set(keys)
        assert keys == ["assignee_team", "pl", "monitor", "issue_type_to"]


def test_without_reply_inputs_w1_02_hands_nothing_to_w1_04_so_there_is_no_second_comment():
    s00 = _w1_02("s00_run_inputs")
    base = {"handoff_parent": "run_x", "monitor_only_run": False, "fields_only_run": False}
    handoff = _steps(_pack())[HANDOFF]["params"]["handoff_inputs"]
    sent = {k: "x" for k in ("reply_result", "reply_cause") if k in handoff}
    assert _eval_cols(s00, {**base, **sent}, ("reply_run", "reply_missing", "reply_ready"))["reply_ready"] is False
    old = {"reply_result": RESULT, "reply_cause": CAUSE}  # control: what 2.6.0 sent ⇒ W1-04 hand-off ⇒ comment #2
    assert _eval_cols(s00, {**base, **old}, ("reply_run", "reply_missing", "reply_ready"))["reply_ready"] is True


def test_s03e_drops_the_long_note_and_its_inputs():
    text = _steps(_pack())[TEXT]
    assert "ticket_note" not in {d["as"] for d in text["params"]["derivations"]}
    # #3018: one row per order, straight from the conclusion lookup (no long-note inputs on the row)
    assert text["inputs"]["rows"] == "${s03b_conclusion.rows_mapped}"
    exprs = json.dumps(text["params"]["derivations"], ensure_ascii=False)
    assert "requester_reply_cause" in exprs and not {"money_text", "pay_real_text"} & set(re.findall(r"col\['(\w+)'\]", exprs))


# ── D: the requester reply cause of payment_recorded ──────────────────────────────────────────────


@pytest.mark.parametrize("tables", [_pack()["tables"], _OVERLAY["pack"]["tables"]], ids=["finished", "overlay"])
def test_payment_recorded_cause_is_true_for_every_order_status(tables):
    table = next(t for t in tables if t["name"] == "ams_w2_conclusions")
    assert table["version"] in ("1.57.0", "1.58.0")  # 1.58.0 came from ci after #2927
    rows = {r["conclusion"]: r for r in table["rows"] if r["use_case"] == "INC-11.1"}
    assert set(rows) == {"payment_recorded", "payment_not_recorded"}
    assert rows["payment_recorded"]["requester_reply_cause"] == CAUSE and rows["payment_recorded"]["requester_reply_result"] == RESULT
    assert rows["payment_not_recorded"]["requester_reply_cause"] == (
        "Đội Vaccine sẽ đối chiếu giao dịch và kiểm tra vì sao khoản này chưa được ghi nhận.")  # assumes no order status: unchanged
    assert not any("chưa hoàn tất" in r["requester_reply_cause"] for r in table["rows"] if r["use_case"] == "INC-11.1")


def test_owner_sentence_constant_is_the_buoc_8_template():
    assert OWNER_SENTENCE.format(so=SO).endswith("thuận tiện cho việc kiểm tra và tái hiện lỗi lại trên hệ thống.")
