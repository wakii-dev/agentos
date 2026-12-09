"""#2360 — INC-03.1 2.9.0 / INC-03.2 2.8.0: a value read on a picture that the OCR does not
confirm can be confirmed by the SYSTEM data; the process's own evidence image is never read
again; the evidence image prints only its title, the drawn-at line and the table (spec
document-image-read R-10, R-11, R-12). The business rule is unchanged: the picture is still read,
a transfer and an order-detail picture are still both needed.

Failure (E2E TADS-67321 on INC-03.1 2.8.0): the detail number read on the image «6875008» is the
end of the ticket's 23-digit code and 184.000đ is the RSA order total, but the OCR re-read
«687500đ» ⇒ ``read_unconfirmed`` (Monitor). Root: ``s02e`` decided «unconfirmed» from the OCR
alone, before the ticket codes and the RSA read existed. Why not caught: every double of a
misread (#2305) ended a ticket code AND was expected to go to the Monitor.

R-10: ``s02e`` keeps the OCR-only lists and adds ``pending`` (the pictures whose only unconfirmed
fields are ``sys_fields`` with reason cross_check, values from ``evidence.read_value``); ``s04i``
confirms each field against the system — order_code = a ticket code, order_number = the end of a
ticket code, amount within tolerance of a found order's total or one of its transactions. Not
confirmed ⇒ unchanged. The value read is never replaced. R-11: ``s00b.evidence_file_pattern``
drops the platform's own evidence images before any read. R-12: ``s06g.source_note`` is empty
and a blank source line is no line (renderer).

The pack's OWN expressions on the overlay AND the finished pack, both workflows, on pictures whose
fields come from the REAL deterministic checks of the extract op (synthetic values). Each rule is
also reverted and the case must then fail.
"""
from __future__ import annotations

import asyncio
import copy
import json

import pandas as pd
import pymupdf
import pytest

from services.tests._w2_inc031_doubles import image_extraction, ocr_text
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _guard,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_s3_w2_pack import _fires

#: synthetic 23-digit ticket code ending in the E2E number (no real order)
CODE = "99001000000000006875008"
TXN = "EW-MOCK-2360-1"
CK, CK_PAID_AT = "ck-2360.png", "12:23 27/10/2026"
#: TADS-67321 shape: read 6875008 on the image, the OCR says «687500đ»
MISREAD, OTHER_NUMBER, DETAIL_OK = (
    "chi-tiet-2360.png", "chi-tiet-khac-2360.png", "chi-tiet-dung-2360.png")
CK_AMOUNT_OCR, CK_AMOUNT_OFF, CK_CODE_OCR, CK_CODE_OTHER = (
    "ck-tien-ocr-lech-2360.png", "ck-tien-lech-2360.png", "ck-ma-ocr-lech-2360.png",
    "ck-ma-khac-2360.png")


def _ck(**extra) -> dict:
    return {"screen": "transfer", "order_code": CODE, "amount": "184.000đ",
            "paid_at": CK_PAID_AT, "transaction_ref": TXN, **extra}


def _detail(number: str, **extra) -> dict:
    return {"screen": "detail", "order_number": number, "amount": "184,000 đ", **extra}


#: ocr-core-quality R-5: a code's second read is the tile re-read (``tiles``, the double's
#: source (b)), no longer the OCR text; the pictures below lose the same digit there too, so
#: the code stays unverified (reason code_crosscheck) and the system data decides (#2360).
IMAGES = {
    CK: _ck(),
    MISREAD: _detail("6875008", ocr={"order_number": "687500đ"},
                     tiles={"order_number": "687500"}),
    OTHER_NUMBER: _detail("6875009", ocr={"order_number": "687500đ"},   # ends no ticket code
                          tiles={"order_number": "687500"}),
    DETAIL_OK: _detail("6875008"),
    CK_AMOUNT_OCR: _ck(ocr={"amount": "164.000đ"}),     # the read 184.000đ = the RSA total
    CK_AMOUNT_OFF: _ck(amount="190.000đ", ocr={"amount": "160.000đ"}),   # 6.000đ off RSA
    CK_CODE_OCR: _ck(ocr={"order_code": "99001000000000006875000"},      # read = ticket code
                     tiles={"order_code": "99001000000000006875000"}),
    CK_CODE_OTHER: _ck(order_code="99001000000000001111111",
                       ocr={"order_code": "99001000000000001111112"},    # on no ticket
                       tiles={"order_code": "99001000000000001111112"}),
}
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]
#: the concluding order / ticket rule of each workflow for a matched, paid order
PAID = {"wf_ams_inc_03_1": ("not_checked", "paid"), "wf_ams_inc_03_2": ("used", "paid_voucher_used")}


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _with(step: dict, name: str, new: str) -> dict:
    """A copy of one step with derivation ``name`` replaced by ``new`` (the rule reverted)."""
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = new
    return step


def _s02e(steps: dict, *files: str, step: dict | None = None) -> dict:
    fields = steps["s02d_image_fields"]["params"]["fields"]
    read = [{"file": f, "text": ocr_text(IMAGES, f)} for f in files]
    ex = [{"extraction": image_extraction(IMAGES, f, fields, r["text"])}
          for f, r in zip(files, read)]
    return _derive(step or steps["s02e_image_rows"], {
        "read": read, "ex": ex, "not_read": [], "ocr_unread": [], "fetch_failed": []})


def _s04i(steps: dict, *files: str, s02e: dict | None = None, s04i: dict | None = None,
          wire_pending: bool = True) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order (CODE, total 184.000đ, paid), wired as the
    step's own ``inputs`` declare (``pending`` included)."""
    rows = _s02e(steps, *files, step=s02e)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": TXN, "amounts": [184000]}]}
    got = _derive(s04i or steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example",
        **({"pending": rows["pending"]} if wire_pending else {})})
    return {"rows": rows, "s04i": got, "fact": got["facts"][0]}


def _route(wf: str, steps: dict, got: dict) -> dict:
    """The order rule, the ticket rule and the ticket note of that one order."""
    fact = got["fact"]
    voucher, _paid = PAID[wf]
    (check,) = _fires(steps["s06a_detect"]["params"]["rules"],
                      {**fact, "voucher_state": voucher if fact["state"] == "ok" else
                       "not_checked"})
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
        "unconfirmed_text": got["s04i"]["unconfirmed_text"], "sys_note": got["s04i"]["sys_note"],
        "requester_lines": [line["requester_line"]], "asks": [line["requester_ask"]],
        "has_monitor": 1, "codes_phrase": f"đơn {CODE}", "bad_codes_text": ""})
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": ticket}]},
             "s06f_ticket_text": {"rows_derived": [text]},
             "s06d_conclusion": {"rows_mapped": [{"pl": "PL1.2"}]}, "pl": None}
    return {"check": check, "ticket": ticket, "text": text,
            "to_w1_02": _guard(steps["s06i_handoff"]["guard"], vars_) is True}


# ── the rule is data and lives where the system data is ──────────────────────

def test_the_decision_step_reads_the_pending_pictures_and_the_text_follows_it(pack):
    _wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    assert data["sys_fields"] == "['order_code', 'order_number', 'amount']"
    row = steps["s04i_order_facts"]["inputs"]["rows"][0]
    assert row["pending"] == "${s02e_image_rows.rows_derived.0.pending?}"
    text = steps["s06f_ticket_text"]["inputs"]["rows"][0]
    assert text["unconfirmed_text"] == "${s04i_order_facts.rows_derived.0.unconfirmed_text?}"
    assert text["sys_note"] == "${s04i_order_facts.rows_derived.0.sys_note?}"
    # the image read takes the picture, its own OCR text and (ocr-core-quality R-5 source c,
    # #2823 T-5c) the ticket's own codes — never an RSA amount
    assert set(steps["s02d_image_fields"]["inputs"]) == {"image", "cross_text", "code_candidates"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_expressions(wf):
    touched = {"s00b_ticket_facts": {"evidence_file_pattern", "evidence_files", "images_all"},
               "s02e_image_rows": {"sys_fields", "pending"},
               "s04i_order_facts": {"sys_labels", "sys_ok", "sys_confirmed", "sys_files",
                                    "usable_all", "details_all", "unconfirmed_left",
                                    "unconfirmed_text", "sys_note", "nocode", "other",
                                    "order_details", "detail_other", "c_kinds", "c_list",
                                    "order_imgs"},
               "s06f_ticket_text": {"ticket_note", "detail_text"}}
    for sid, names in touched.items():
        exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)[sid]["params"]["derivations"]
                  if d["as"] in names} for p in (W2, W2_OVERLAY)]
        assert set(exprs[0]) == names and exprs[0] == exprs[1], (wf, sid)
    inputs = [{sid: _wf_steps(p, wf)[sid]["inputs"] for sid in
               ("s04i_order_facts", "s06f_ticket_text", "s06g_evidence")} for p in (W2, W2_OVERLAY)]
    assert inputs[0] == inputs[1]


# ── (1) TADS-67321: the misread number ends the ticket code ⇒ paid ───────────

def test_1_the_e2e_misread_is_confirmed_by_the_ticket_code_and_the_order_concludes(pack):
    wf, steps = pack
    got = _s04i(steps, CK, MISREAD)
    rows = got["rows"]
    (u,) = rows["unconfirmed"]                 # s02e still says what the OCR saw
    assert (u["file"], u["field"], u["read"], u["ocr"]) == (
        MISREAD, "order_number", "6875008", "687500đ")
    assert rows["details"] == []
    (p,) = rows["pending"]
    assert (p["file"], p["uv"], p["number"], p["suffix"], p["amount"]) == (
        MISREAD, ["order_number"], "6875008", "6875008", 184000)
    s04i = got["s04i"]
    assert s04i["sys_files"] == [MISREAD] and s04i["unconfirmed_text"] == ""
    assert [d["confirm"] for d in s04i["details_all"]] == ["system"]
    assert [i["confirm"] for i in s04i["usable_all"]] == ["ocr"]
    assert s04i["sys_note"] == (f"Ảnh {MISREAD}: số đơn 6875008 trùng số cuối mã đơn trên "
                                "ticket (chữ OCR của ảnh đọc khác)")
    fact = got["fact"]
    assert (fact["state"], fact["pay_flag"], fact["detail_files"]) == ("ok", "yes", MISREAD)
    route = _route(wf, steps, got)
    assert (route["check"], route["ticket"]) == (PAID[wf][1], PAID[wf][1])
    assert route["to_w1_02"] is True
    note = route["text"]["ticket_note"]
    assert f"Xác nhận bằng dữ liệu hệ thống: {s04i['sys_note']}" in note
    assert "Cần Monitor xem ảnh" not in note


def test_1_red_when_no_field_may_be_confirmed_by_the_system(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "sys_fields", "[]")
    got = _s04i(steps, CK, MISREAD, s02e=off)
    assert got["rows"]["pending"] == [] and got["fact"]["state"] == "read_unconfirmed"


def test_1_red_when_the_system_check_is_off(pack):
    _wf, steps = pack
    off = _with(steps["s04i_order_facts"], "sys_ok",
                "[{**p, 'sys': []} for p in (map_value('pending', col, None) or [])]")
    assert _s04i(steps, CK, MISREAD, s04i=off)["fact"]["state"] == "read_unconfirmed"


def test_1_red_when_the_decision_step_does_not_get_the_pending_pictures(pack):
    _wf, steps = pack
    got = _s04i(steps, CK, MISREAD, wire_pending=False)
    assert got["fact"]["state"] == "read_unconfirmed"


# ── (2) neither the OCR nor the system confirms ⇒ unchanged (Monitor) ────────

def test_2_a_number_that_ends_no_ticket_code_still_goes_to_the_monitor(pack):
    wf, steps = pack
    got = _s04i(steps, CK, OTHER_NUMBER)
    s04i = got["s04i"]
    assert s04i["sys_files"] == [] and s04i["sys_note"] == ""
    assert s04i["unconfirmed_text"] == (
        f"Chưa đọc chắc số đơn trên ảnh {OTHER_NUMBER} (đọc trên ảnh: 6875009; OCR: 687500đ) "
        "— nhờ Monitor xem ảnh và xác nhận")
    assert got["fact"]["state"] == "read_unconfirmed"
    route = _route(wf, steps, got)
    assert (route["check"], route["ticket"]) == ("image_read_unconfirmed", "read_unconfirmed")
    assert f"Cần Monitor xem ảnh: {s04i['unconfirmed_text']}" in route["text"]["ticket_note"]


@pytest.mark.parametrize("ck", [CK_AMOUNT_OFF, CK_CODE_OTHER])
def test_2_an_amount_off_rsa_or_a_code_on_no_ticket_stays_unconfirmed(pack, ck):
    _wf, steps = pack
    got = _s04i(steps, ck, DETAIL_OK)
    assert [u["file"] for u in got["rows"]["unconfirmed"]] == [ck]
    assert got["s04i"]["sys_files"] == [] and got["fact"]["state"] == "read_unconfirmed"


# ── (3) the amount and the code the OCR misread, confirmed by the system ─────

@pytest.mark.parametrize(("ck", "field", "said"), [
    (CK_AMOUNT_OCR, "amount", "số tiền 184000 khớp tổng tiền đơn hoặc một giao dịch trên RSA"),
    (CK_CODE_OCR, "order_code", f"mã đơn {CODE} trùng mã đơn trên ticket")])
def test_3_a_transfer_field_the_ocr_misread_is_confirmed_by_rsa_or_the_ticket(
        pack, ck, field, said):
    _wf, steps = pack
    got = _s04i(steps, ck, DETAIL_OK)
    assert [(u["file"], u["field"]) for u in got["rows"]["unconfirmed"]] == [(ck, field)]
    assert got["rows"]["usable"] == []                 # the OCR alone does not confirm it
    s04i = got["s04i"]
    assert s04i["sys_files"] == [ck]
    assert s04i["sys_note"] == f"Ảnh {ck}: {said} (chữ OCR của ảnh đọc khác)"
    fact = got["fact"]
    assert (fact["state"], fact["image_files"], fact["image_amounts"]) == ("ok", ck, "184000")


@pytest.mark.parametrize("ck", [CK_AMOUNT_OCR, CK_CODE_OCR])
def test_3_red_when_the_system_confirmation_is_off(pack, ck):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "sys_fields", "[]")
    assert _s04i(steps, ck, DETAIL_OK, s02e=off)["fact"]["state"] == "read_unconfirmed"


# ── (4) the process's own evidence image is never read ───────────────────────

def _s00b(steps: dict, files: list[str], step: dict | None = None) -> dict:
    return _derive(step or steps["s00b_ticket_facts"], {
        "reporter": "nv.mau", "description": f"Đơn {CODE} đã chuyển khoản (mẫu).",
        "comments": [], "monitor_email": "m@mock.example", "typed": None, "single": None,
        "attachments": [{"id": str(k), "filename": f, "mime_type": "image/png", "size": 2048}
                        for k, f in enumerate(files)]})


BOT = ["payment-check-run_0123456789abcdef.png", "voucher-evidence-run_fedcba9876543210.png"]


def test_4_the_bot_evidence_images_are_dropped_before_any_read(pack):
    _wf, steps = pack
    got = _s00b(steps, [*BOT, CK, "payment-check.png"])
    assert got["evidence_files"] == BOT
    assert [i["filename"] for i in got["images_all"]] == [CK, "payment-check.png"]
    assert [i["filename"] for i in got["image_items"]] == [CK, "payment-check.png"]
    assert got["image_count"] == 2
    only_bot = _s00b(steps, BOT[:1])
    assert (only_bot["image_count"], only_bot["go"]) == (0, 0)   # no picture of the customer


def test_4_red_when_the_evidence_pattern_is_off(pack):
    _wf, steps = pack
    off = _with(steps["s00b_ticket_facts"], "evidence_file_pattern", "'(?!)'")
    assert _s00b(steps, [*BOT, CK], step=off)["image_count"] == 3


# ── (5) the evidence image: title, «Ảnh tạo lúc …», the table ────────────────

def _drawn_text(monkeypatch, source_note: str) -> str:
    from services.runtime.operations import report
    from services.runtime.operations.base import OpContext
    from services.runtime.report_delivery import renderers
    from services.runtime.specs.expr_engine import ExprEngine

    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    frame = pd.DataFrame([{"Mã đơn": CODE, "Kết luận": "Khớp ảnh, đã ghi nhận thanh toán"}])
    params = {"deliverables": [{"channel": "download", "format": "png",
                                "filename": "payment-check-run_0123456789abcdef.png",
                                "title": f"Kết quả kiểm tra thanh toán đơn {CODE}",
                                "source_note": source_note}]}
    asyncio.run(report.execute(params, frame, OpContext(expr=ExprEngine())))
    with pymupdf.open(stream=captured[0], filetype="pdf") as doc:
        return " ".join(page.get_text() for page in doc)


def test_5_the_evidence_step_carries_no_source_line(pack):
    _wf, steps = pack
    inputs = steps["s06g_evidence"]["inputs"]
    assert inputs["source_note"] == ""
    assert inputs["title"].startswith("Kết quả kiểm tra thanh toán ")
    assert "không phải ảnh chụp màn hình" not in json.dumps(steps["s06g_evidence"],
                                                            ensure_ascii=False)


def test_5_the_image_prints_the_title_the_drawn_at_line_and_the_table(monkeypatch):
    text = " ".join(_drawn_text(monkeypatch, "").split())
    assert f"Kết quả kiểm tra thanh toán đơn {CODE}" in text
    assert "Thời gian kiểm tra hệ thống" in text and "Mã đơn" in text and "Kết luận" in text
    assert "Dữ liệu đọc từ" not in text


def test_5_red_when_a_source_line_is_given_it_is_printed(monkeypatch):
    note = "Dữ liệu đọc từ RSA Long Châu qua API aegis (mẫu)"
    assert "Dữ liệu đọc từ" in " ".join(_drawn_text(monkeypatch, note).split())
