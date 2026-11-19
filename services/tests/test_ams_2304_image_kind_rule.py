"""#2304 — INC-03.1 2.6.0 / INC-03.2 2.5.0: the picture's kind is a rule on the OCR text, the
detail number is matched as the END of the order code, and each problem is one sentence that
names its cause (spec ams-inc-03-1-aegis R-30…R-32 + AD-22, ams-inc-03-2-aegis T-21; B chốt
2026-11-19).

Failure (E2E TADS-67272 / 67273 / 67274 on 2.5.0): the three tickets got the same «thiếu cả 2
ảnh». Root: ``s02d`` asked the grounded extractor for ``image_kind`` — a LABEL that is nowhere
on the picture, so ``grounding.verify_span`` always demoted it to null and every picture became
«other». Why not caught: the doubles answered ``image_kind`` directly, past grounding.

Here the pack's OWN expressions (``s02e`` → ``s04i``, through ``specs.expr_engine`` as
``column_derive`` runs them, on the overlay AND the finished pack, both workflows) read the OCR
text of the three E2E screens (synthetic values, ``_w2_inc031_doubles``), and the extracted
fields go through the REAL grounding (``grounding.verify_span``):

(a) the bank transfer screen ⇒ transfer; the order code split over two lines ⇒ the 23 digits;
(b) a detail screen whose 8-digit number ends no ticket code ⇒ ``detail_code_mismatch`` with
    «Mã đơn trên ảnh chi tiết đơn (…) không khớp mã đơn trên ticket»; a detail of the order
    with another «Tổng cộng» ⇒ the amount sentence (amounts as 184.000đ);
(c) the OCR misreading the number as «000033đ» ⇒ unclear, asked again;
(d) a picture reading only «Trống» ⇒ unclear;
(e) the three cases give three different sentences, none opens a «(ảnh …» description;
(f) red when the patterns, the code clean-up or the suffix rule are reverted.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.ai.eval.grounding import verify_span
from services.tests._w2_inc031_doubles import (
    INC031_IMAGES,
    detail_screen,
    grounded_fields,
    ocr_text,
    transfer_screen,
)
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

CODE = "99001000000000000000335"          # synthetic (the mock alias of LC-MOCK-0305)
TRANSFER, DETAIL_8, MISREAD, BLANK = ("e2e-ck-0305.png", "e2e-chi-tiet-8-so-0305.png",
                                      "e2e-chi-tiet-doc-nham-0305.png", "e2e-trong-0305.png")
#: a detail of the ticket's order whose «Tổng cộng» differs from the transfer (184.000đ)
OFF = "e2e-chi-tiet-lech-tien-0305.png"
IMAGES = {**INC031_IMAGES,
          OFF: {"screen": "detail", "order_suffix": "0000335", "amount": "245,000 đ"}}
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


def _ids(params) -> str:
    path, wf = params
    return f"{path.parent.name}-{wf}"


@pytest.fixture(params=PACKS, ids=[_ids(p) for p in PACKS])
def steps(request) -> dict:
    path, wf = request.param
    return _wf_steps(path, wf)


def _spec(steps: dict) -> dict:
    """The extract op of ``s02d_image_fields`` as the grounded extractor receives it."""
    return {"operations": [{"kind": "extract",
                            "params": {"fields": steps["s02d_image_fields"]["params"]["fields"]}}]}


def _s02e(steps: dict, *files: str, step: dict | None = None, data: dict | None = None) -> dict:
    """``s02e_image_rows`` on these pictures: the OCR text of each screen and the fields the
    grounded extractor keeps (``data`` = file → extracted fields, overriding the double)."""
    read = [{"file": f, "text": ocr_text(IMAGES, f)} for f in files]
    ex = [{"extraction": {"data": data[r["file"]]}} if data and r["file"] in data
          else grounded_fields(IMAGES, {"img": r}, _spec(steps)) for r in read]
    return _derive(step or steps["s02e_image_rows"], {
        "read": read, "ex": ex, "not_read": [], "ocr_unread": [], "fetch_failed": []})


def _fact(steps: dict, *files: str, s02e_step: dict | None = None) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order (CODE, total 184.000đ) with these pictures."""
    rows = _s02e(steps, *files, step=s02e_step)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": "EW-MOCK-0305-1", "amounts": [184000]}]}
    got = _derive(steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "confirmed_codes": [], "fetch_failed_count": 0, "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example"})
    return {"rows": rows, "fact": got["facts"][0]}


# ── the pack: no label field, the rule is data ────────────────────────────────

def test_the_kind_is_no_ocr_field_and_the_rule_is_data(steps):
    names = [f["name"] for f in steps["s02d_image_fields"]["params"]["fields"]]
    assert "image_kind" not in names and "order_suffix" in names
    data = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    assert {"detail_pattern", "transfer_pattern", "blank_pattern", "code_strip"} <= set(data)
    assert (data["suffix_min"], data["suffix_max"]) == ("6", "9")
    assert "suffix_len" not in data and "others" not in data
    assert "image_kind" not in json.dumps(steps, ensure_ascii=False)


# ── (a) the transfer screen ───────────────────────────────────────────────────

def test_a_the_transfer_screen_is_a_transfer_and_its_split_code_is_read(steps):
    text = ocr_text(IMAGES, TRANSFER)
    (image,) = _s02e(steps, TRANSFER)["images"]
    assert (image["kind"], image["code"], image["code_state"], image["amount"]) == (
        "transfer", CODE, "valid", 184000)
    assert image["order_code"] == "99001000000000 000000335"     # as printed, two lines
    # every value the extractor keeps passes the real grounding; a label never does (AD-22)
    for name, value in grounded_fields(IMAGES, {"img": {"file": TRANSFER, "text": text}},
                                       _spec(steps))["extraction"]["data"].items():
        if value is not None:
            assert verify_span(text, value, {"quote": value}, "string")["status"] == \
                "verified", name
    assert verify_span(text, "transfer", {"quote": "transfer"}, "string")["status"] == \
        "unverified"


def test_a_the_code_drops_line_breaks_dots_and_dashes(steps):
    for raw in ("99001000000000\n000000335", "9900.1000-0000 0000 0000 335"):
        got = _s02e(steps, TRANSFER, data={TRANSFER: {"order_code": raw, "amount": "184.000đ"}})
        assert got["images"][0]["code"] == CODE, raw


# ── (b) the 8-digit number of another order; another amount ───────────────────

def test_b_a_detail_number_that_ends_no_ticket_code_is_a_code_mismatch(steps):
    got = _fact(steps, TRANSFER, DETAIL_8)
    (detail,) = got["rows"]["details"]
    assert (detail["kind"], detail["suffix"]) == ("order_detail", "51730264")
    assert got["fact"]["state"] == "detail_code_mismatch"
    assert got["fact"]["problem_text"] == (
        "Mã đơn trên ảnh chi tiết đơn (51730264) không khớp mã đơn trên ticket.")


def test_b_a_detail_of_the_order_with_another_total_names_both_amounts(steps):
    got = _fact(steps, TRANSFER, OFF)
    assert got["fact"]["state"] == "detail_amount_mismatch"
    assert got["fact"]["problem_text"] == (
        "Số tiền trên ảnh chi tiết đơn (245.000đ) khác ảnh chuyển khoản (184.000đ).")


@pytest.mark.parametrize(("raw", "suffix"), [
    ("00335", ""), ("000335", "000335"), ("0000335", "0000335"), ("000 0335", "0000335"),
    ("000.033-5", "0000335"), ("000000335", "000000335"), ("0000000335", ""),
    ("ĐH0000335", ""), ("000033đ", ""), (None, "")])
def test_b_the_detail_number_is_6_to_9_digits_and_matches_the_end_of_the_code(steps, raw,
                                                                            suffix):
    data = {OFF: {"order_suffix": raw, "amount": "184,000 đ"}}
    rows = _s02e(steps, OFF, data=data)
    assert rows["images"][0]["suffix"] == suffix
    assert rows["details_count"] == (1 if suffix else 0)


# ── (c) / (d) unclear pictures ────────────────────────────────────────────────

def test_c_a_misread_detail_number_asks_for_a_clearer_picture(steps):
    got = _fact(steps, TRANSFER, MISREAD)
    assert got["rows"]["details_count"] == 0
    assert [u["kind"] for u in got["rows"]["unusable"]] == ["order_detail"]
    assert got["fact"]["state"] == "unclear"
    assert got["fact"]["problem_text"] == (
        f"Ảnh {MISREAD} chưa rõ nét — nhờ gửi lại ảnh rõ hơn.")


@pytest.mark.parametrize("text", ["Trống", "  trống ", "TRỐNG", "", "Ảnh chụp khác (mẫu)"])
def test_d_a_blank_or_unknown_screen_is_unclear(steps, text):
    rows = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "p.png", "text": text}], "ex": [{"extraction": {"data": {}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    assert rows["images"][0]["kind"] == "unclear"
    assert [u["kind"] for u in rows["unusable"]] == ["unclear"]


def test_d_the_trong_picture_is_asked_again_and_the_detail_is_missing(steps):
    got = _fact(steps, TRANSFER, BLANK)
    assert got["fact"]["state"] == "unclear"
    assert got["fact"]["problem_text"] == (
        f"Ảnh {BLANK} chưa rõ nét — nhờ gửi lại ảnh rõ hơn. Thiếu ảnh chi tiết đơn hàng.")


@pytest.mark.parametrize(("text", "kind"), [
    (transfer_screen({"amount": "1.000đ"}), "transfer"),
    (detail_screen({"order_suffix": "0000335", "amount": "1.000 đ"}), "order_detail"),
    ("Chuyển tiền thành công 1.000đ", "transfer"),
    ("CHUYEN KHOAN 1.000d", "transfer"),                      # OCR without accents
    ("Tong cong 1.000d | Kenh ban hang | Web", "order_detail"),
    ("Tổng cộng 1.000đ", "unclear"),                          # «Tổng cộng» alone is no screen
])
def test_the_kind_follows_the_patterns(steps, text, kind):
    rows = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "p.png", "text": text}], "ex": [{"extraction": {"data": {}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    assert rows["images"][0]["kind"] == kind


# ── (e) three cases, three sentences, no picture description ─────────────────

def test_e_the_three_e2e_cases_say_three_different_causes(steps):
    texts = [_fact(steps, TRANSFER, f)["fact"]["problem_text"] for f in (DETAIL_8, MISREAD,
                                                                        BLANK)]
    assert len(set(texts)) == 3
    assert all(t and "(ảnh" not in t for t in texts)


def test_e_no_sentence_of_the_steps_opens_a_picture_description(steps):
    for sid in ("s04i_order_facts", "s06e_order_lines", "s06f_ticket_text"):
        text = json.dumps(steps[sid], ensure_ascii=False)
        assert "(ảnh" not in text and "thấy mã đơn ở góc" not in text, sid


# ── (f) red when reverted ─────────────────────────────────────────────────────

def _with(step: dict, name: str, expr: str) -> dict:
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = expr
    return step


@pytest.mark.parametrize("name", ["detail_pattern", "transfer_pattern"])
def test_f_red_when_a_pattern_is_removed(steps, name):
    assert _fact(steps, TRANSFER, DETAIL_8)["fact"]["problems"] == ["detail_code_mismatch"]
    never = _with(steps["s02e_image_rows"], name, "'(?!)'")
    got = _fact(steps, TRANSFER, DETAIL_8, s02e_step=never)
    assert got["fact"]["problems"] != ["detail_code_mismatch"]
    kinds = [i["kind"] for i in got["rows"]["images"]]
    assert kinds != ["transfer", "order_detail"], kinds


def test_f_red_when_the_code_keeps_its_line_break(steps):
    spaces_only = _with(steps["s02e_image_rows"], "code_strip", "' '")
    got = _s02e(steps, TRANSFER, step=spaces_only,
                data={TRANSFER: {"order_code": "99001000000000\n000000335", "amount": "1đ"}})
    assert got["images"][0]["code"] == ""


def test_f_red_when_the_suffix_is_seven_digits_again(steps):
    step = copy.deepcopy(steps["s02e_image_rows"])
    d = next(d for d in step["params"]["derivations"] if d["as"] == "images")
    old = "len(sx) >= col['suffix_min'] and len(sx) <= col['suffix_max']"
    assert old in d["expr"]
    d["expr"] = d["expr"].replace(old, "len(sx) == 7")
    got = _fact(steps, TRANSFER, DETAIL_8, s02e_step=step)
    assert got["fact"]["problems"] == ["unclear"]            # the 8 digits are lost
