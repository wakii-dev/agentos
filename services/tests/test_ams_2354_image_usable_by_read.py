"""#2354 — INC-03.1 2.8.0 / INC-03.2 2.7.0: a picture is usable by WHAT IT READS, never by its
size (spec document-image-read R-7, R-9; B chốt 2026-11-20).

Failure (E2E TADS-67322 on 2.7.1): a 172 × 312 transfer read with its amount, its 23-digit
order code and its transaction code (each confirmed by the OCR of the same picture) was asked
again as «ảnh chưa rõ». Root: ``s02e_image_rows.low`` made every picture with a long edge
< ``min_long_edge`` (800) unusable BEFORE its content was looked at. Why not caught: every
double of a small picture (#2305) was also a picture the OCR could not read.

R-7: low (asked again as «chưa rõ nét») = the OCR text is empty / only «Trống…»; a failed
download, a file > 3 MB or not delivered stay as before. ``min_long_edge`` stays data and only
marks a picture ``small``. R-9: a field the kind needs (transfer: amount; order detail: order
number + amount) that was NOT READ is one reporter sentence naming the kind, the file and the
field («Ảnh chi tiết đơn hàng <tệp> chưa thấy số tiền»), the ask adds «gửi ảnh gốc, không
cắt/thu nhỏ» for a small picture; a read the OCR does not confirm still goes to the Monitor.

The pack's OWN expressions (``s02e`` → ``s04i`` → ``s06a``/``s06c`` → ``s06e``/``s06f``) run on
the overlay AND the finished pack, both workflows, on pictures whose fields come from the REAL
deterministic checks of the extract op (``_w2_inc031_doubles.image_extraction``; synthetic
values). Each case is also run with the rule reverted and must then fail.
"""
from __future__ import annotations

import copy

import pytest

from services.tests._w2_inc031_doubles import INC031_IMAGES, image_extraction, ocr_text
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _guard,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_s3_w2_pack import _fires

CODE = "99001000000000000000335"          # synthetic (the mock alias of LC-MOCK-0305)
TRANSFER, DETAIL = "e2e-ck-0305.png", "chi-tiet-don-0335.png"
#: TADS-67322 shape: a 172 × 312 transfer that prints everything the kind needs
CK_SMALL = "ck-nho-172x312-0305.png"
#: a small detail read in full; small / big details whose amount (or number) is not on them
D_SMALL_OK, D_SMALL_NO_AMOUNT, D_BIG_NO_AMOUNT, D_NO_NUMBER = (
    "chi-tiet-nho-du-0305.png", "chi-tiet-nho-thieu-tien-0305.png",
    "chi-tiet-thieu-tien-0305.png", "chi-tiet-thieu-so-don-0305.png")
#: a small transfer whose amount is not on it; a full-size picture the OCR reads «Trống»
CK_SMALL_NO_AMOUNT, BLANK_BIG = "ck-nho-thieu-tien-0305.png", "trong-lon-2354.png"
IMAGES = {**INC031_IMAGES,
          CK_SMALL: {"screen": "transfer", "order_code": CODE, "amount": "184.000đ",
                     "paid_at": "12:23 27/10/2026", "transaction_ref": "EW-MOCK-0305-1",
                     "size": (172, 312)},
          D_SMALL_OK: {"screen": "detail", "order_number": "0000335", "amount": "184.000 đ",
                       "size": (360, 640)},
          D_SMALL_NO_AMOUNT: {"screen": "detail", "order_number": "0000335",
                              "size": (360, 640)},
          D_BIG_NO_AMOUNT: {"screen": "detail", "order_number": "0000335"},
          D_NO_NUMBER: {"screen": "detail", "size": (360, 640)},
          CK_SMALL_NO_AMOUNT: {"screen": "transfer", "order_code": CODE,
                               "transaction_ref": "EW-MOCK-0305-1", "size": (172, 312)},
          BLANK_BIG: {"screen": "blank"}}
#: the #2305 expressions this change replaces (used to prove each test red on a revert)
OLD_LOW = ("[1 if regex_match(f['text'], col['blank_pattern']) or (not_null(lg) and lg < "
           "col['min_long_edge']) else 0 for f in col['fields_raw'] for wd in [map_value("
           "'width', f['size'])] for ht in [map_value('height', f['size'])] for lg in [(wd if "
           "wd >= ht else ht) if not_null(wd) and not_null(ht) else None]]")
OLD_UNCLEAR = ("'unclear': (('Ảnh ' + col['u_files']) if col['u_files'] != '' else 'Có ảnh') "
               "+ ' chưa rõ nét — nhờ gửi lại ảnh rõ hơn'")
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _with(step: dict, name: str, old: str | None, new: str) -> dict:
    """A copy of one step with derivation ``name`` reverted (``old`` None: the whole expr)."""
    step = copy.deepcopy(step)
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    if old is None:
        d["expr"] = new
    else:
        assert old in d["expr"], (name, old)
        d["expr"] = d["expr"].replace(old, new)
    return step


def _s02e(steps: dict, *files: str, step: dict | None = None, not_read=(),
          fetch_failed=()) -> dict:
    fields = steps["s02d_image_fields"]["params"]["fields"]
    read = [{"file": f, "text": ocr_text(IMAGES, f)} for f in files]
    ex = [{"extraction": image_extraction(IMAGES, f, fields, r["text"])}
          for f, r in zip(files, read)]
    return _derive(step or steps["s02e_image_rows"], {
        "read": read, "ex": ex, "not_read": list(not_read), "ocr_unread": [],
        "fetch_failed": list(fetch_failed)})


def _fact(steps: dict, *files: str, s02e: dict | None = None, s04i: dict | None = None,
          rows: dict | None = None, **kw) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order (CODE, total 184.000đ, paid)."""
    rows = rows or _s02e(steps, *files, step=s02e, **kw)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": "EW-MOCK-0305-1", "amounts": [184000]}]}
    got = _derive(s04i or steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example"})
    return {"rows": rows, "fact": got["facts"][0]}


def _ticket(steps: dict, got: dict) -> dict:
    """The order rule, the ticket rule and the WF-W1-04 texts of that one order."""
    fact = got["fact"]
    (check,) = _fires(steps["s06a_detect"]["params"]["rules"],
                      {**fact, "voucher_state": "not_checked"})
    facts = _derive(steps["s06b_ticket_facts"], {
        "n_codes": 1, "n_bad_codes": 0, "text_too_long": 0, "codes_over": 0, "has_monitor": 1,
        "n_images": 2, "images_over": 0, "decisions": [{"check_id": check}], "use_case": "x",
        "project": "TADS"})
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    (ticket,) = _fires(rules, facts)
    line = _derive(steps["s06e_order_lines"], {**fact, "check_id": check, "voucher_text": None})
    text = _derive(steps["s06f_ticket_text"], {
        "note_lines": [line["note_line"]], "image_lines": [line["image_line"]],
        "fields": [line["requester_field"]], "decision": ticket,
        "decision_reason": next(r["reason"] for r in rules if r["id"] == ticket),
        "reporter_name": "nv.mau", "reporter": "nv.mau",
        "unusable_text": got["rows"]["unusable_text"],
        "fetch_failed_text": got["rows"]["fetch_failed_text"],
        "unconfirmed_text": got["rows"]["unconfirmed_text"],
        "requester_lines": [line["requester_line"]], "asks": [line["requester_ask"]],
        "has_monitor": 1, "codes_phrase": f"đơn {CODE}", "bad_codes_text": ""})
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": ticket}]},
             "s06f_ticket_text": {"rows_derived": [text]}, "s06d_conclusion": {"rows_mapped": []},
             "pl": None}
    ran = {sid: _guard(steps[sid]["guard"], vars_) is True
           for sid in ("s06i_handoff", "s06j_handoff")}
    return {"check": check, "ticket": ticket, "text": text, "ran": ran}


# ── the rule is data, in both packs alike ────────────────────────────────────

def test_the_size_is_a_hint_only_and_the_threshold_stays_data(pack):
    _wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    assert data["min_long_edge"] == "800"
    assert "min_long_edge" not in data["low"] and "blank_pattern" in data["low"]
    assert "min_long_edge" in data["small"]
    assert data["kind_labels"] == (
        "{'transfer': 'Ảnh chuyển khoản', 'order_detail': 'Ảnh chi tiết đơn hàng'}")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_expressions(wf):
    touched = {"s02e_image_rows": {"low", "small", "kind_labels", "unconfirmed", "missing",
                                   "unusable"},
               "s04i_order_facts": {"u_files", "u_causes", "u_sentence", "evid_text"},
               "s06f_ticket_text": {"ticket_note", "detail_text"}}
    for sid, names in touched.items():
        exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)[sid]["params"]["derivations"]
                  if d["as"] in names} for p in (W2, W2_OVERLAY)]
        assert set(exprs[0]) == names and exprs[0] == exprs[1], (wf, sid)


# ── (a) TADS-67322: a small picture read in full concludes the order ─────────

@pytest.mark.parametrize("detail", [DETAIL, D_SMALL_OK])
def test_a_a_small_transfer_read_in_full_is_usable_and_the_order_is_paid(pack, detail):
    wf, steps = pack
    got = _fact(steps, CK_SMALL, detail)
    rows = got["rows"]
    assert [i["low"] for i in rows["images"]] == [0, 0]
    assert rows["small"][0] == 1
    assert [i["file"] for i in rows["usable"]] == [CK_SMALL]
    assert rows["usable"][0]["code"] == CODE and rows["usable"][0]["amount"] == 184000
    assert [d["file"] for d in rows["details"]] == [detail]
    assert rows["unusable"] == [] and rows["unconfirmed"] == []
    fact = got["fact"]
    assert (fact["state"], fact["problems"], fact["pay_flag"]) == ("ok", [], "yes")
    assert "chưa rõ" not in fact["problem_text"]
    if wf == "wf_ams_inc_03_1":       # INC-03.2 concludes only after its voucher read
        (check,) = _fires(steps["s06a_detect"]["params"]["rules"],
                          {**fact, "voucher_state": "not_checked"})
        assert check == "paid"


def test_a_red_when_the_size_makes_the_picture_low_again(pack):
    _wf, steps = pack
    old = _with(steps["s02e_image_rows"], "low", None, OLD_LOW)
    got = _fact(steps, CK_SMALL, DETAIL, s02e=old)
    assert got["fact"]["state"] == "unclear"          # the TADS-67322 false «ảnh chưa rõ»


# ── (b) a field not read: one reporter sentence naming it ────────────────────

def test_b_a_small_detail_without_its_amount_names_the_field_and_asks_the_original(pack):
    _wf, steps = pack
    got = _fact(steps, TRANSFER, D_SMALL_NO_AMOUNT)
    rows = got["rows"]
    assert rows["unconfirmed"] == [] and rows["details"] == []
    assert rows["unusable"] == [{
        "file": D_SMALL_NO_AMOUNT, "kind": "order_detail",
        "cause": f"Ảnh chi tiết đơn hàng {D_SMALL_NO_AMOUNT} chưa thấy số tiền",
        "why": f"gửi lại ảnh {D_SMALL_NO_AMOUNT} thấy rõ số tiền (gửi ảnh gốc, không cắt/thu "
               "nhỏ)"}]
    fact = got["fact"]
    assert fact["problems"] == ["unclear"]          # never also «thiếu ảnh chi tiết»
    assert fact["problem_text"] == f"Ảnh chi tiết đơn hàng {D_SMALL_NO_AMOUNT} chưa thấy số tiền."
    route = _ticket(steps, got)
    assert (route["check"], route["ticket"]) == ("image_unclear", "needs_requester")
    assert route["ran"] == {"s06i_handoff": False, "s06j_handoff": True}
    text = route["text"]
    assert text["reply_cause"] == (     # #2415 (R-10): «Đơn X:» then one «+» line per problem
        "Còn thiếu hoặc lệch bằng chứng của từng đơn:\n"
        f"Đơn {CODE}:\n+Ảnh chi tiết đơn hàng {D_SMALL_NO_AMOUNT} chưa thấy số tiền")
    assert text["reply_action"] == (
        f"Nhờ anh/chị gửi lại ảnh {D_SMALL_NO_AMOUNT} thấy rõ số tiền (gửi ảnh gốc, không "
        "cắt/thu nhỏ).")
    reply = " ".join((text["reply_result"], text["reply_cause"], text["reply_action"]))
    assert "chưa rõ nét" not in reply and "Thiếu ảnh" not in reply


@pytest.mark.parametrize(("files", "sentence", "ask"), [
    ((TRANSFER, D_BIG_NO_AMOUNT),
     f"Ảnh chi tiết đơn hàng {D_BIG_NO_AMOUNT} chưa thấy số tiền",
     f"gửi lại ảnh {D_BIG_NO_AMOUNT} thấy rõ số tiền"),         # big: no «ảnh gốc» hint
    ((TRANSFER, D_NO_NUMBER),
     f"Ảnh chi tiết đơn hàng {D_NO_NUMBER} chưa thấy số đơn và số tiền",
     f"gửi lại ảnh {D_NO_NUMBER} thấy rõ số đơn và số tiền (gửi ảnh gốc, không cắt/thu nhỏ)"),
    ((CK_SMALL_NO_AMOUNT, DETAIL),
     f"Ảnh chuyển khoản {CK_SMALL_NO_AMOUNT} chưa thấy số tiền",
     f"gửi lại ảnh {CK_SMALL_NO_AMOUNT} thấy rõ số tiền (gửi ảnh gốc, không cắt/thu nhỏ)"),
])
def test_b_each_kind_names_its_own_missing_field_once(pack, files, sentence, ask):
    _wf, steps = pack
    got = _fact(steps, *files)
    assert got["rows"]["unusable_text"] == ask
    assert got["fact"]["problems"] == ["unclear"]
    assert got["fact"]["problem_text"] == sentence + "."


def test_b_a_read_the_ocr_disagrees_with_still_goes_to_the_monitor(pack):
    """OQ-1 kept: only a field NOT READ is the reporter's; a read the OCR does not confirm is
    the Monitor's (TADS-67274). #2360: here without the system check (no ``pending`` wired);
    a read that ends the ticket code is confirmed in test_ams_2360_system_confirm."""
    _wf, steps = pack
    got = _fact(steps, TRANSFER, "e2e-chi-tiet-doc-nham-0305.png")
    assert got["rows"]["unusable"] == []
    assert [u["field"] for u in got["rows"]["unconfirmed"]] == ["order_number"]
    assert got["fact"]["state"] == "read_unconfirmed"


def test_b_red_when_the_missing_field_is_no_longer_named(pack):
    _wf, steps = pack
    gone = _with(steps["s02e_image_rows"], "missing", None, "[]")
    fact = _fact(steps, TRANSFER, D_SMALL_NO_AMOUNT, s02e=gone)["fact"]
    assert "chưa thấy số tiền" not in fact["problem_text"]


def test_b_red_when_the_size_hint_is_off(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "small", None, "[0 for f in col['fields_raw']]")
    rows = _s02e(steps, TRANSFER, D_SMALL_NO_AMOUNT, step=off)
    assert "ảnh gốc" not in rows["unusable_text"]


def test_b_red_when_the_generic_unclear_sentence_comes_back(pack):
    _wf, steps = pack
    old = _with(steps["s04i_order_facts"], "evid_text", "'unclear': col['u_sentence']",
                OLD_UNCLEAR)
    fact = _fact(steps, TRANSFER, D_SMALL_NO_AMOUNT, s04i=old)["fact"]
    assert "chưa rõ nét" in fact["problem_text"]       # the generic sentence again


# ── (c) an empty OCR text stays a low picture, whatever its size ─────────────

def test_c_a_big_picture_the_ocr_reads_blank_is_still_low(pack):
    _wf, steps = pack
    got = _fact(steps, TRANSFER, BLANK_BIG)
    assert ([i["low"] for i in got["rows"]["images"]], got["rows"]["small"]) == (
        [0, 1], [0, 0])
    assert [u["file"] for u in got["rows"]["unusable"]] == [BLANK_BIG]
    assert got["fact"]["problem_text"] == f"Ảnh {BLANK_BIG} chưa rõ nét — nhờ gửi lại ảnh rõ hơn."


def test_c_an_empty_ocr_text_is_low_even_when_the_image_read_found_fields(pack):
    _wf, steps = pack
    rows = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "rong.png", "text": ""}],
        "ex": [{"extraction": {"data": {"doc_type": "order_detail", "order_number": "0000335",
                                        "amount": "184.000 đ"},
                               "image": {"width": 1919, "height": 916}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    assert rows["images"][0]["low"] == 1 and rows["details"] == []
    assert [(u["file"], u["kind"]) for u in rows["unusable"]] == [("rong.png", "order_detail")]


def test_c_red_when_the_blank_rule_is_off(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "blank_pattern", None, "'(?!)'")
    assert _fact(steps, TRANSFER, BLANK_BIG, s02e=off)["fact"]["state"] != "unclear"


# ── (d) a failed / refused download is unchanged ─────────────────────────────

def test_d_a_failed_download_stays_fetch_failed(pack):
    _wf, steps = pack
    got = _fact(steps, TRANSFER, fetch_failed=[{"file": "loi.png", "why": "HTTP 502"}])
    assert got["rows"]["unusable"] == [] and got["rows"]["fetch_failed_count"] == 1
    assert got["fact"]["state"] == "fetch_failed"


def test_d_a_picture_not_delivered_is_asked_again_as_before(pack):
    _wf, steps = pack
    got = _fact(steps, TRANSFER, not_read=[{"file": "anh-qua-3mb.heic"}])
    assert got["rows"]["unusable_text"] == (
        "gửi lại ảnh anh-qua-3mb.heic rõ nét hơn (JPG/PNG, dưới 3 MB)")
    assert got["fact"]["problem_text"] == (
        "Ảnh anh-qua-3mb.heic chưa rõ nét — nhờ gửi lại ảnh rõ hơn.")


def test_d_red_when_a_picture_not_delivered_is_dropped(pack):
    _wf, steps = pack
    dropped = _with(steps["s02e_image_rows"], "unusable",
                    "(col['ocr_unread'] or []) + (col['not_read'] or [])",
                    "(col['ocr_unread'] or [])")
    got = _fact(steps, TRANSFER, s02e=dropped, not_read=[{"file": "anh-qua-3mb.heic"}])
    assert got["fact"]["state"] != "unclear"
