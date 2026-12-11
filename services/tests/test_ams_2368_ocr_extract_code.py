"""#2368 — INC-03.1 2.10.0 / INC-03.2 2.9.0: when the read on the picture (``s02d``, skill
document_image_extract) leaves the order code of a transfer EMPTY, ``s02e`` takes it from the
OCR text of the SAME picture, deterministically, with no model call (spec document-image-read
R-14).

Failure (E2E TADS-67352, run_b5d72072e36b43be): the OCR of the transfer reads «Nội dung:
<13 + 10 digits> / Mã đơn hàng: <14 + 9 digits>» (the same 23 digits twice) but ``s02d``
answered order_code = null ⇒ the transfer had no code ⇒ ``transfer_unconfirmed`` ⇒ the reporter
was asked needlessly. Root: ``s02e`` used the OCR text only to CONFIRM a value already read
(R-3 cross_check, R-10 system data), never to fill an empty one. Why not caught: every double
of a transfer without a code (#2266) was a picture whose OCR text prints no code either.

#2383 (R-15, INC-03.1 2.11.0 / INC-03.2 2.10.0) replaced the LABEL half of R-14: the code is
found by its SHAPE — every run of ≥ 23 digits on one line of the OCR text (``run_long``, spaces
/ . / - between digits allowed) and every line tail + next line head (``run_tail`` +
``run_head``), ``code_strip`` removed, exactly 23 digits (``code_pattern``); duplicates merge;
when some are codes of the ticket (input ``codes`` = s00b ``run_codes``) only those count; ONE
value ⇒ used (evidence source ``ocr_extract``), 0 or ≥ 2 ⇒ empty as before. The data
``order_code_labels`` / ``label_value`` are gone; the cases below that read «after a label» were
updated to the shape rule (the TADS-67352 picture is still taken). A read value (verified or
unverified) is never replaced. The code then follows the ticket rules unchanged (a code on no
ticket order ⇒ ``code_mismatch``). ``order_number`` of the detail picture is NOT taken.

The pack's OWN expressions on the overlay AND the finished pack, both workflows, on pictures
whose fields come from the REAL deterministic checks of the extract op (synthetic values). Each
rule is also reverted and the case must then fail. The #2383 cases (labels «Lời nhắn» /
«Tin nhắn» / «Diễn giải», a code split over two lines, account number + lettered transaction
code) are in test_ams_2383_inc03_code_epic_greeting.py.
"""
from __future__ import annotations

import copy

import pytest

from services.tests._w2_inc031_doubles import image_extraction, ocr_text
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_ams_2360_system_confirm import CODE, PAID, TXN, _route, _with

#: synthetic: CODE (99001000000000006875008) printed 14 + 9 and 13 + 10 digits, as TADS-67352
CODE_14_9, CODE_13_10 = "99001000000000 006875008", "9900100000000 0006875008"
OTHER = "99001000000000001111111"            # 23 digits, on no ticket order
CK_EMPTY, CK_LABEL, CK_22, CK_24, CK_TWO, CK_READ, CK_MISREAD, CK_OTHER = (
    "ck-ma-trong-2368.png", "ck-nhan-ma-don-2368.png", "ck-22-so-2368.png",
    "ck-24-so-2368.png", "ck-hai-ma-2368.png", "ck-da-doc-ma-2368.png",
    "ck-doc-nham-ma-2368.png", "ck-ma-khac-2368.png")
DETAIL = "chi-tiet-2368.png"
#: #2415 AD-6: 23 digits one digit off CODE (14 + 9) — a code on the picture, never a near miss
CK_23, CODE_23 = "ck-23-so-lech-2368.png", "99001000000000006875009"


def _ck(ocr: dict, **extra) -> dict:
    """A transfer the image read answers WITHOUT an order code unless ``extra`` gives one;
    ``ocr`` = what the OCR text prints («Nội dung» = content, «Mã đơn hàng» = order_code)."""
    return {"screen": "transfer", "amount": "184.000đ", "paid_at": "12:23 27/10/2026",
            "transaction_ref": TXN, "ocr": ocr, **extra}


IMAGES = {
    CK_EMPTY: _ck({"content": CODE_13_10, "order_code": CODE_14_9}),       # TADS-67352
    CK_LABEL: _ck({"order_code": CODE_14_9}),                               # «Mã đơn hàng» only
    CK_22: _ck({"order_code": "9900100000000 006875008"}),                  # 13 + 9 = 22
    CK_24: _ck({"order_code": "99001000000000 0068750081"}),                # 14 + 10 = 24
    CK_TWO: _ck({"content": OTHER, "order_code": CODE_14_9}),               # two codes
    CK_READ: _ck({"content": OTHER}, order_code=CODE),                      # read on the image
    # R-5 (ocr-core-quality): the tile re-read sees what the picture prints (CODE)
    CK_MISREAD: _ck({"order_code": CODE_14_9}, order_code="99001000000000006875009",
                    tiles={"order_code": CODE}),
    CK_OTHER: _ck({"order_code": "99001000000000 001111111"}),             # = OTHER
    DETAIL: {"screen": "detail", "order_number": "6875008", "amount": "184,000 đ"},
    CK_23: _ck({"order_code": "99001000000000 006875009"}),
}
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _patched(step: dict, name: str, old: str, new: str) -> dict:
    """A copy of one step with ``old`` replaced by ``new`` in derivation ``name``."""
    step = copy.deepcopy(step)
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)
    return step


def _s02e(steps: dict, *files: str, step: dict | None = None, codes=(), near: bool = False) -> dict:
    """``s02e`` on the listed pictures; ``codes`` = the ticket's order codes (s00b run_codes,
    the step's input ``codes``) — empty by default (no ticket code to prefer). ``near``
    (#2415): the near pictures of ``s02c`` and an empty re-read of each (s02d2) are wired in."""
    fields = steps["s02d_image_fields"]["params"]["fields"]
    read = [{"file": f, "text": ocr_text(IMAGES, f)} for f in files]
    ex = [{"extraction": image_extraction(IMAGES, f, fields, r["text"])}
          for f, r in zip(files, read)]
    extra: dict = {}
    if near:
        c = _derive(steps["s02c_image_text"], {
            "images": [{"filename": f, "mime": "image/png"} for f in files],
            "shots": [{"base64": f"minio://agentos/tenants/t/x/{f}", "mime_type": "image/png"}
                      for f in files],
            "ocr": [{"document": {"text": r["text"]}} for r in read], "fetch": [],
            "ocr_report": [], "codes": list(codes)})
        rfields = steps["s02d2_code_reread"]["params"]["fields"]
        extra = {"near_items": c["near_items"],
                 "rr": [{"extraction": image_extraction({}, n["file"], rfields, n["text"])}
                        for n in c["near_items"]],
                 "rr_report": [{"index": k, "status": "succeeded"}
                               for k in range(len(c["near_items"]))]}
    got = _derive(step or steps["s02e_image_rows"], {
        "read": read, "ex": ex, "not_read": [], "ocr_unread": [], "fetch_failed": [],
        "codes": list(codes), **extra})
    return {**got, "near_items": extra.get("near_items", [])}


def _s04i(steps: dict, *files: str, s02e: dict | None = None, near: bool = False) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order (CODE, total 184.000đ, paid), no reporter
    confirmation, wired as the step's own ``inputs`` declare (s02e gets the ticket code)."""
    rows = _s02e(steps, *files, step=s02e, codes=[CODE], near=near)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": TXN, "amounts": [184000]}]}
    got = _derive(steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example",
        "pending": rows["pending"]})
    return {"rows": rows, "s04i": got, "fact": got["facts"][0]}


# ── the rule is data, reads the picture's own OCR text + the ticket codes ────

def test_the_rule_is_data_and_reads_only_the_ocr_text_and_the_ticket_codes(pack):
    _wf, steps = pack
    step = steps["s02e_image_rows"]
    data = {d["as"]: d["expr"] for d in step["params"]["derivations"]}
    # #2383 (R-15): no label list any more — the shape rule
    assert "order_code_labels" not in data and "label_value" not in data
    # #3089 (R-24): + the short-code row, tried only when the 23-digit row filled nothing
    assert data["ocr_extract"] == (
        "[{'field': 'order_code', 'kinds': ['transfer'], 'pattern': col['code_pattern']}, "
        "{'field': 'order_code', 'kinds': ['transfer'], 'pattern': col['short_pattern'], "
        "'tail': 1}]")
    assert "order_number" not in data["ocr_extract"]      # no label on the detail screen
    assert data["code_pattern"] == "'(?<![0-9])[0-9]{23}(?![0-9])'"
    # the step's inputs: the OCR texts, the image reads and the ticket's codes — no RSA read;
    # #2415 (R-8, AD-6): + the near pictures of s02c and their re-read (s02d2_code_reread)
    row = step["inputs"]["rows"][0]
    assert set(row) == {"read", "ex", "not_read", "ocr_unread", "fetch_failed", "codes",
                        "near_items", "rr", "rr_report", "dr", "dr_items", "dr_report"}
    assert row["codes"] == "${s00b_ticket_facts.rows_derived.0.run_codes}"
    assert "s03" not in data["fields_raw"] and "s04" not in data["fields_raw"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_expressions(wf):
    touched = {"s02e_image_rows": {"run_long", "run_tail", "run_head", "scan_chars",
                                   "ticket_codes", "ocr_extract", "fields_read", "fields_raw",
                                   "images"},
               "s04i_order_facts": {"usable_all"}}
    for sid, names in touched.items():
        exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)[sid]["params"]["derivations"]
                  if d["as"] in names} for p in (W2, W2_OVERLAY)]
        assert set(exprs[0]) == names and exprs[0] == exprs[1], (wf, sid)
    inputs = [_wf_steps(p, wf)["s02e_image_rows"]["inputs"] for p in (W2, W2_OVERLAY)]
    assert inputs[0] == inputs[1]


# ── (a) TADS-67352: the code is empty on the image, printed in the OCR ⇒ paid ─

@pytest.mark.parametrize("ck", [CK_EMPTY, CK_LABEL])
def test_a_an_empty_code_is_taken_from_the_ocr_text_of_the_same_picture(pack, ck):
    _wf, steps = pack
    rows = _s02e(steps, ck)
    (f,) = rows["fields_raw"]
    assert f["extracted"] == ["order_code"]
    assert f["d"]["order_code"] == CODE
    assert (f["ev"]["order_code"]["status"], f["ev"]["order_code"]["source"]) == (
        "verified", "ocr_extract")
    (img,) = rows["images"]
    assert (img["code"], img["code_state"], img["code_source"]) == (CODE, "valid",
                                                                     "ocr_extract")
    assert rows["unconfirmed"] == [] and [u["file"] for u in rows["usable"]] == [ck]


def test_a_the_tads_67352_case_concludes_paid(pack):
    wf, steps = pack
    got = _s04i(steps, CK_EMPTY, DETAIL)
    assert [i["confirm"] for i in got["s04i"]["usable_all"]] == ["ocr_extract"]
    fact = got["fact"]
    assert (fact["state"], fact["pay_flag"], fact["detail_files"]) == ("ok", "yes", DETAIL)
    route = _route(wf, steps, got)
    assert (route["check"], route["ticket"]) == (PAID[wf][1], PAID[wf][1])
    assert route["to_w1_02"] is True


def test_a_red_when_no_field_may_be_taken_from_the_ocr(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "ocr_extract", "[]")
    got = _s04i(steps, CK_EMPTY, DETAIL, s02e=off)
    assert got["rows"]["images"][0]["code"] == ""
    assert got["fact"]["state"] == "transfer_unconfirmed"


# ── (b) 22 / 24 digits ⇒ not taken ───────────────────────────────────────────

@pytest.mark.parametrize("ck", [CK_22, CK_24])
def test_b_digits_that_are_not_23_are_not_taken(pack, ck):
    _wf, steps = pack
    rows = _s02e(steps, ck)
    assert rows["fields_raw"][0]["extracted"] == []
    assert rows["images"][0]["code"] == "" and rows["images"][0]["code_source"] == ""
    # #2415 (R-8, AD-6): 22 / 24 digits within two edits of the ticket's code are re-read on
    # the picture (s02d2); a re-read that is not the ticket's code ⇒ the Monitor
    # (read_unconfirmed), never taken, never asked of the reporter (was transfer_unconfirmed)
    assert _s04i(steps, ck, DETAIL, near=True)["fact"]["state"] == "read_unconfirmed"


def test_b_23_digits_one_off_the_ticket_code_stay_a_code_mismatch(pack):
    """#2415 AD-6 (Q3): exactly 23 digits that are not a ticket code are no near miss — the
    code is taken from the OCR text and the order is code_mismatch, as before."""
    _wf, steps = pack
    got = _s04i(steps, CK_23, DETAIL, near=True)
    assert got["rows"]["near_items"] == []
    assert got["rows"]["images"][0]["code"] == CODE_23
    assert (got["fact"]["state"], got["fact"]["mismatch_field"]) == ("code_mismatch", "mã đơn")


@pytest.mark.parametrize("ck", [CK_22, CK_24])
def test_b_red_when_the_shape_is_not_the_23_digit_one(pack, ck):
    _wf, steps = pack
    # #2383: the run scan (≥ 23 digits) is a gate too, so both rules are loosened
    off = _patched(steps["s02e_image_rows"], "ocr_extract", "'pattern': col['code_pattern']",
                   "'pattern': '^[0-9]{22,24}$'")
    off = _patched(off, "run_long", "{22,}", "{21,}")
    assert _s02e(steps, ck, step=off)["fields_raw"][0]["extracted"] == ["order_code"]


# ── (c) two different 23-digit codes ─────────────────────────────────────────

def test_c_two_different_codes_and_no_ticket_code_are_not_taken(pack):
    _wf, steps = pack
    rows = _s02e(steps, CK_TWO)
    assert rows["fields_raw"][0]["extracted"] == [] and rows["images"][0]["code"] == ""


def test_c_of_two_codes_the_one_of_the_ticket_is_taken(pack):
    # #2383 (R-15): «Nội dung» carries another 23-digit number, «Mã đơn hàng» the ticket's
    # code ⇒ the ticket's (was: not taken, transfer_unconfirmed under the label rule)
    _wf, steps = pack
    got = _s04i(steps, CK_TWO, DETAIL)
    assert got["rows"]["images"][0]["code"] == CODE
    assert got["fact"]["state"] == "ok"


def test_c_red_when_any_number_of_values_is_accepted(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "fields_raw", "if len(vs) == 1",
                   "if len(vs) >= 1")
    # the first code in the text («Nội dung») is the other one
    assert _s02e(steps, CK_TWO, step=off)["images"][0]["code"] == OTHER


# ── (d) a code read on the image is never replaced ───────────────────────────

def test_d_a_code_read_on_the_image_is_unchanged(pack):
    _wf, steps = pack
    got = _s04i(steps, CK_READ, DETAIL)
    assert got["rows"]["fields_raw"][0]["extracted"] == []
    img = got["rows"]["images"][0]
    assert (img["code"], img["code_source"]) == (CODE, "image")
    assert [i["confirm"] for i in got["s04i"]["usable_all"]] == ["ocr"]
    assert got["fact"]["state"] == "ok"


def test_d_a_read_the_ocr_does_not_confirm_is_not_replaced_by_the_ocr(pack):
    _wf, steps = pack
    got = _s04i(steps, CK_MISREAD, DETAIL)
    rows = got["rows"]
    assert rows["fields_raw"][0]["extracted"] == [] and rows["images"][0]["code"] == ""
    assert [(u["file"], u["field"]) for u in rows["unconfirmed"]] == [(CK_MISREAD,
                                                                      "order_code")]
    assert got["fact"]["state"] == "read_unconfirmed"      # the Monitor, as before


# ── (e) the code taken is on no ticket order ⇒ code_mismatch ─────────────────

def test_e_a_code_taken_from_the_ocr_on_no_ticket_order_is_a_code_mismatch(pack):
    _wf, steps = pack
    got = _s04i(steps, CK_OTHER, DETAIL)
    assert got["rows"]["images"][0]["code"] == OTHER
    fact = got["fact"]
    assert (fact["state"], fact["mismatch_field"], fact["image_order_codes"]) == (
        "code_mismatch", "mã đơn", OTHER)


def test_e_red_when_no_field_may_be_taken_from_the_ocr(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "ocr_extract", "[]")
    assert _s04i(steps, CK_OTHER, DETAIL, s02e=off)["fact"]["state"] == "transfer_unconfirmed"
