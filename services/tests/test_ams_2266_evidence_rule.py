"""#2266 — enough evidence per order before INC-03 concludes (INC-03.1 2.5.0 / INC-03.2 2.4.0 /
WF-W1-04 1.10.0; specs ams-inc-03-1-aegis R-24…R-29 + AD-21, ams-inc-03-2-aegis R-20; B chốt
2026-11-18; bảng điểm lệch #2266 in §Design).

1. ``s00b``: the order code is read in the ticket DESCRIPTION only (a comment is no source);
   ``confirmed_codes`` = the 23-digit codes in the REPORTER's comments, at any time.
2. ``s02e``: transfer / order_detail by the ``doc_type`` read on the image (#2305, the reading
   rules live in ``test_ams_2304_image_kind_rule.py``); a LOW picture asks for a clearer one
   (never "không đọc được"), a clear one whose key field was not read goes to the Monitor.
3. ``s04i``: per order a transfer (its 23-digit code, or confirmed by the reporter — a
   confirmation only counts for the order whose code it names) and a detail image (last 7
   digits); the two amounts within ``tolerance``; RSA keeps R-7. ``problems`` lists every
   missing / mismatching piece, the state is the first.
4. ``s06f``: one comment for the reporter, 'Dear anh/chị [~reporter],', one line per order.
5. WF-W1-04 ``s01b_reply_check``: an optional ``greeting`` is the first line of the reply,
   checked for internal status names like every field; empty ⇒ the reply as before.

Offline, no DB: the pack's OWN expressions run through ``specs.expr_engine`` (as
``column_derive`` runs them). Both INC-03 workflows share the step frame, so every test runs on
both. Red when reverted: each group has a test that swaps the rule's own expression back and
expects the old (wrong) behaviour.
"""
from __future__ import annotations

import copy

import pytest

from services.tests._w2_inc031_doubles import (
    BLANK_SCREEN,
    OTHER_SCREEN,
    detail_screen,
    transfer_screen,
)
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W1,
    W2,
    WORKFLOWS,
    _derive,
    _facts,
    _img,
    _steps,
    _ticket_text,
)

A = "99001000000000000000331"
B = "99001000000000000000332"
REPORTER = "nv.mau03"


def _with(path, wf: str, sid: str, name: str, old: str, new: str) -> dict:
    """A copy of one step with ``old`` → ``new`` in one derivation (a revert)."""
    step = copy.deepcopy(_steps(path, wf)[sid])
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    assert old in d["expr"], (sid, name)
    d["expr"] = d["expr"].replace(old, new)
    return step


# ── 1. s00b: the description is the only source of codes; reporter confirmations ──────

def _ticket(wf: str, description: str, comments: list[dict], step: dict | None = None,
            excluded: str = "") -> dict:
    return _derive(step or _steps(W2, wf)["s00b_ticket_facts"], {
        "attachments": [{"id": "1", "filename": "a.png", "mime_type": "image/png",
                         "size": 2048}],
        "comments": comments, "description": description, "monitor_email": "m@mock.example",
        "reporter": REPORTER, "single": None, "typed": None, "excluded_indexes": excluded})


def _comment(author: str, body: str) -> dict:
    return {"author": author, "author_name": "Mẫu", "created": "2026-11-18T09:00:00", "body": body}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_code_only_in_a_comment_is_no_order_code(wf):
    got = _ticket(wf, "Khách chuyển khoản nhưng đơn không đẩy về shop.",
                  [_comment(REPORTER, f"Mã đơn {A}")])
    assert (got["codes"], got["count"], got["go"]) == ([], 0, 0)
    assert got["confirmed_codes"] == [A]          # still a confirmation (R-25)
    described = _ticket(wf, f"Đơn {A} không đẩy về shop.", [_comment(REPORTER, f"Đơn {B}")])
    assert described["codes"] == [A]               # the comment's B is never an order


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_non_bot_comment_confirms_in_any_order_without_repeats(wf):
    """#3087 (owner A): comments of EVERYONE confirm; only the ones the bot posted (the ledger
    ``excluded_indexes``, never the author name) are left out."""
    comments = [_comment("monitor.mau01", f"Nhờ xác nhận đơn {B}"),
                _comment(REPORTER, f"Ảnh x.png là của đơn {A}"),
                _comment("nv.khac", f"Đơn {B}"),
                _comment(REPORTER, f"Xác nhận lại {A} và {B}")]
    got = _ticket(wf, f"Đơn {A}, {B}.", comments)
    assert got["confirmations"] == [[B], [A], [B], [A, B]]
    assert got["confirmed_codes"] == [B, A]
    bot = _ticket(wf, f"Đơn {A}, {B}.", comments, excluded="0\n2")      # the bot's own comments
    assert bot["confirmations"] == [[A], [A, B]] and bot["confirmed_codes"] == [A, B]
    assert _ticket(wf, f"Đơn {A}.", [_comment("nv.khac", f"Đơn {A}")])["confirmed_codes"] == [A]
    assert _ticket(wf, f"Đơn {A}.", [_comment(REPORTER, f"Đơn {A}")],
                   excluded="0")["confirmed_codes"] == []

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_description_rule_is_red_when_comments_are_read_again(wf):
    step = _with(W2, wf, "s00b_ticket_facts", "ticket_text", "cell_text(col['description'])",
                 "cell_text(col['description']) + ' ' + join_text(col['requester_comments'], "
                 "' ')")
    got = _ticket(wf, "Không có mã.", [_comment(REPORTER, f"Mã đơn {A}")], step=step)
    assert got["codes"] == [A]                     # the #2252 behaviour the rule removed


# ── 2. s02e: unclear pictures (the kind + the suffix: test_ams_2304_image_kind_rule.py) ──

def _rows(wf: str, *pics: tuple[str, dict], step: dict | None = None) -> dict:
    """``s02e_image_rows`` on pictures given as (OCR text, fields read on the image)."""
    files = [f"p{k}.png" for k in range(len(pics))]
    return _derive(step or _steps(W2, wf)["s02e_image_rows"], {
        "read": [{"file": f, "text": t} for f, (t, _d) in zip(files, pics)],
        "ex": [{"extraction": {"data": d}} for _t, d in pics],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})


def _transfer(**data) -> tuple[str, dict]:
    """#2305 (document-image-read R-5): the kind is the ``doc_type`` read on the image."""
    return transfer_screen(data), {"doc_type": "transfer", **data}


def _detail(number, amount="700.000 đ") -> tuple[str, dict]:
    data = {"order_number": number, "amount": amount}
    return detail_screen(data), {"doc_type": "order_detail", **data}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_each_kind_counts_once_and_low_or_unconfirmed_pictures_are_split(wf):
    got = _rows(wf, _transfer(amount="700.000 đ"), _detail("4321007"),
                (OTHER_SCREEN, {"doc_type": "other"}), _transfer(amount=""),
                _detail("4321007", amount=""), (BLANK_SCREEN, {}))
    assert [i["file"] for i in got["usable"]] == ["p0.png"]
    assert [i["file"] for i in got["details"]] == ["p1.png"]
    # #2305 (R-6): another screen is not counted (never asked); #2415 (R-9) names it with its
    # reason (``others``) instead of dropping it in silence — still not unusable, not asked.
    # #2354 (document-image-read R-9): a picture of the right kind whose needed field was NOT
    # READ is asked again of the reporter naming that field; only a disagreeing read goes to
    # the Monitor
    assert [o["file"] for o in got["others"]] == ["p2.png"] and got["others_count"] == 1
    assert got["unusable_count"] == 3
    assert [(u["file"], u["kind"]) for u in got["unusable"]] == [
        ("p5.png", ""), ("p3.png", "transfer"), ("p4.png", "order_detail")]
    assert got["unconfirmed"] == []
    assert "không đọc được" not in got["unusable_text"]
    assert got["unusable_text"] == (
        "gửi lại ảnh p5.png rõ nét hơn (JPG/PNG, dưới 3 MB); gửi lại ảnh p3.png thấy rõ số "
        "tiền; gửi lại ảnh p4.png thấy rõ số tiền")


# ── 3. s04i: three pieces of evidence per order ──────────────────────────────────────

def _d(code: str, amount: int = 100000, file: str = "d.png") -> dict:
    return {"file": file, "suffix": code[-7:], "amount": amount}


def _state(wf: str, usable, details, confirmed=(), orders=None, **kw) -> dict:
    return {f["orderCode"]: f for f in _facts(wf, orders or [{"orderCode": A}], usable,
                                              details=details, confirmed=confirmed, **kw)}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_new_state_of_one_order(wf):
    coded = [_img(A, "valid")]
    assert _state(wf, coded, [_d(A)])[A]["state"] == "ok"
    assert _state(wf, coded, [])[A]["state"] == "detail_missing"
    assert _state(wf, [], [_d(A)])[A]["state"] == "transfer_missing"
    assert _state(wf, [_img()], [_d(A)])[A]["state"] == "transfer_unconfirmed"
    assert _state(wf, coded, [_d(OTHER7)])[A]["state"] == "detail_code_mismatch"
    assert _state(wf, coded, [], unusable_count=1)[A]["state"] == "unclear"
    assert _state(wf, coded, [_d(A, 106000)])[A]["state"] == "detail_amount_mismatch"


OTHER7 = "99001000000000000000999"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_problem_of_an_order_is_listed_the_first_is_its_state(wf):
    fact = _state(wf, [_img(OTHER7, "valid")], [], unusable_count=1)[A]
    assert fact["problems"] == ["code_mismatch", "unclear", "detail_missing"]
    assert fact["state"] == "code_mismatch" and fact["mismatch_field"] == "mã đơn"
    assert fact["problem_text"] == (
        f"Mã đơn trên ảnh chuyển khoản ({OTHER7}) không khớp mã đơn trên ticket. Có ảnh chưa "
        "rõ nét — nhờ gửi lại ảnh rõ hơn. Thiếu ảnh chi tiết đơn hàng.")


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("detail", "state", "shown"), [
    (105000, "ok", ""), (95000, "ok", ""),                  # 5.000 đ off: inclusive
    (105001, "detail_amount_mismatch", "105.001đ"), (94999, "detail_amount_mismatch", "94.999đ")])
def test_the_two_pictures_agree_within_the_tolerance(wf, detail, state, shown):
    fact = _state(wf, [_img(A, "valid")], [_d(A, detail)])[A]
    assert fact["state"] == state
    if state != "ok":
        assert fact["mismatch_field"] == "số tiền"
        assert fact["problem_text"] == (f"Số tiền trên ảnh chi tiết đơn ({shown}) khác ảnh "
                                        "chuyển khoản (100.000đ).")   # #2304: 184.000đ form


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_transfers_of_an_order_are_summed_against_its_detail_image(wf):
    two = [_img(A, "valid", file="a.png"), {**_img(A, "valid", file="b.png"), "amount": 50000}]
    fact = _state(wf, two, [_d(A, 150000)], orders=[{"orderCode": A, "total_bill": 150000}])[A]
    assert (fact["state"], fact["image_files"], fact["detail_amounts"]) == (
        "ok", "a.png, b.png", "150000")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_confirmation_only_assigns_to_the_order_it_names(wf):
    orders = [{"orderCode": A}, {"orderCode": B, "total_bill": 250000,
                                 "order_txns": [{"code": "TX-2", "amounts": [250000]}]}]
    pics = [_img(file="a.png"), {**_img(file="b.png"), "amount": 250000}]
    details = [_d(A), _d(B, 250000, "d2.png")]
    got = _state(wf, pics, details, confirmed=(A,), orders=orders)
    assert (got[A]["state"], got[A]["image_files"]) == ("ok", "a.png")
    assert got[B]["state"] == "transfer_unconfirmed"
    assert got[B]["problem_text"] == (
        "Ảnh chuyển khoản b.png chưa có mã đơn hàng — nhờ gửi ảnh có mã đơn, hoặc comment ghi "
        "đúng mã đơn 23 số để xác nhận.")
    both = _state(wf, pics, details, confirmed=(A, B), orders=orders)
    assert {c: f["state"] for c, f in both.items()} == {A: "ok", B: "ok"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_confirmed_order_with_two_uncoded_transfers_of_its_amount_is_asked_again(wf):
    orders = [{"orderCode": A}, {"orderCode": B}]
    pics = [_img(file="a.png"), _img(file="c.png")]
    got = _state(wf, pics, [_d(A), _d(B, 300000, "d2.png")], confirmed=(A,), orders=orders)
    assert got[A]["state"] == "transfer_unconfirmed"
    assert got[A]["problem_text"] == (
        "Ảnh chuyển khoản a.png, c.png chưa có mã đơn hàng, đã có comment xác nhận nhưng chưa "
        "xác định được ảnh nào là của đơn này — nhờ gửi ảnh có mã đơn, hoặc comment ghi đúng "
        "mã đơn 23 số để xác nhận.")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_detail_suffix_shared_by_two_ticket_codes_pairs_neither(wf):
    twin = "99002000000000000000331"            # the same last 7 digits as A
    orders = [{"orderCode": A}, {"orderCode": twin}]
    got = _state(wf, [_img(A, "valid"), _img(twin, "valid", file="b.png")], [_d(A)],
                 orders=orders)
    assert {c: f["state"] for c, f in got.items()} == {A: "detail_missing",
                                                       twin: "detail_missing"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_confirmation_is_red_when_it_is_no_longer_read(wf):
    step = copy.deepcopy(_steps(W2, wf)["s04i_order_facts"])
    d = next(d for d in step["params"]["derivations"] if d["as"] == "nocode_pick")
    old = "x['orderCode'] not in (col['confirmed_codes'] or [])"
    assert old in d["expr"]
    d["expr"] = d["expr"].replace(old, "True")
    row = {"orders": [{"orderCode": A, "error_text": "", "order_status": "x",
                       "total_bill": 100000, "created_at": "", "payment_code": "P1",
                       "order_is_payment": True, "h": None, "found": 1, "not_found": 0,
                       "serials": [], "total_voucher": 0,
                       "order_txns": [{"code": "TX-1", "amounts": [100000]}]}],
           "usable": [_img()], "details": [_d(A)], "confirmed_codes": [A],
           "unusable_count": 0, "fetch_failed_count": 0, "multi": 0, "tolerance": 5000,
           "use_case": "x", "project": "TADS", "monitor": "m@mock.example"}
    assert _derive(step, row)["facts"][0]["state"] == "transfer_unconfirmed"
    assert _state(wf, [_img()], [_d(A)], confirmed=(A,))[A]["state"] == "ok"


# ── 4. s06f: one comment for the reporter, one line per order ────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_reporter_is_greeted_once_and_each_order_has_its_line(wf):
    # #2415 (R-10): «Đơn X:» on its own line, one «+» line per problem, one ask sentence
    lines = [f"Đơn {A}:\n+Thiếu ảnh chi tiết đơn hàng",
             f"Đơn {B}:\n+Ảnh chuyển khoản b.png chưa có mã đơn hàng"]
    asks = ["gửi ảnh chi tiết đơn hàng trên hệ thống", "gửi ảnh chuyển khoản có mã đơn"]
    got = _ticket_text(wf, "needs_requester", requester_lines=lines + [""], asks=asks,
                       codes_phrase=f"đơn {A}, {B}",
                       unusable_text="gửi lại ảnh c.png rõ nét hơn (JPG/PNG, dưới 3 MB)")
    assert got["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert got["reply_result"] == f"Chưa xác nhận được thanh toán của đơn {A}, {B}."
    assert got["reply_cause"] == ("Còn thiếu hoặc lệch bằng chứng của từng đơn:\n"
                                  + lines[0] + "\n" + lines[1])
    assert got["reply_action"] == (
        "Nhờ anh/chị gửi ảnh chi tiết đơn hàng trên hệ thống và gửi ảnh chuyển khoản có mã đơn "
        "và gửi lại ảnh c.png rõ nét hơn (JPG/PNG, dưới 3 MB).")
    assert "[~" not in got["reply_action"] and "không đọc được" not in got["reply_action"]


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("decision", "greeted"), [
    ("needs_requester", True), ("no_order_code", True), ("order_code_invalid", True),
    ("paid", False), ("lookup_error", False), ("fetch_failed", False), ("no_image", False)])
def test_only_a_question_to_the_reporter_is_greeted(wf, decision, greeted):
    got = _ticket_text(wf, decision, has_monitor=1)
    assert got["reply_greeting"] == ("Dear anh/chị [~nv.mau]," if greeted else "")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_only_the_unclear_pictures_make_a_cause_when_no_order_line_is_left(wf):
    got = _ticket_text(wf, "needs_requester",
                       unusable_text="gửi lại ảnh c.png rõ nét hơn (JPG/PNG, dưới 3 MB)")
    assert got["reply_cause"] == "Có ảnh đính kèm chưa rõ nét, chưa đủ bằng chứng của đơn."


# ── 5. WF-W1-04: the greeting is the reply's first line, checked like every field ──────

def _reply(greeting=None, step: dict | None = None) -> dict:
    return _derive(step or _steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": "Chưa xác nhận được thanh toán.",
        "cause": "Còn thiếu ảnh chi tiết đơn.", "requester_action": "Nhờ anh/chị gửi ảnh.",
        "keep_status": True, "greeting": greeting})


def test_w1_04_the_greeting_is_the_first_line_of_the_reply():
    got = _reply("  Dear anh/chị [~nv.mau],  ")
    assert got["ready"] == 1
    assert got["reply_text"] == ("Dear anh/chị [~nv.mau],\nKết quả: Chưa xác nhận được thanh "
                                 "toán.\nNguyên nhân: Còn thiếu ảnh chi tiết đơn.\n\nNhờ anh/chị "
                                 "gửi ảnh.")


@pytest.mark.parametrize("greeting", [None, "", "   "])
def test_w1_04_without_a_greeting_the_reply_is_as_before(greeting):
    got = _reply(greeting)
    assert got["reply_text"].startswith("Kết quả: ") and got["ready"] == 1
    legacy = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": "r", "cause": "c", "requester_action": None})
    assert legacy["reply_text"] == "Kết quả: r\nNguyên nhân: c"      # a sender without it


def test_w1_04_a_greeting_with_an_internal_status_name_stops_the_reply():
    got = _reply("Dear anh/chị, ticket đang ở 1. Confirm")
    assert (got["ready"], got["reply_text"]) == (0, "")
    assert got["leaks"] == ["lời chào"]
    assert got["stop_reason"] == "có tên trạng thái Jira nội bộ trong lời chào"


def test_w1_04_the_greeting_check_is_red_when_it_is_removed():
    step = _with(W1, "wf_ams_w1_04", "s01b_reply_check", "leaks",
                 "['lời chào', col['greeting_text']], ", "")
    assert _reply("Dear anh/chị, ticket đang ở 1. Confirm", step=step)["ready"] == 1


def test_w1_04_declares_the_greeting_as_an_optional_hand_off_input():
    import json

    wf = next(w for w in json.loads(W1.read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_04")
    item = next(i for i in wf["definition"]["inputs"] if i["name"] == "greeting")
    assert (item.get("type", "string"), item["required"], item["handoff_only"]) == (
        "string", False, True)
    assert wf["version"] == "1.16.0"  # #2266 1.10.0 → #2285 1.10.1 (greeting kept) → #2634 1.14.1
