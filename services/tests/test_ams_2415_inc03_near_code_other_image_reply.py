"""#2415 — INC-03.1 2.12.0 / INC-03.2 2.11.0 + WF-W1-04 1.12.0 (spec
ams-w1-monitor-label-uc-classify R-8, R-9, R-10, AD-6; ticket TADS-67440, run INC-03.1
run_0c0e8241a0564e79).

Failure 1 (R-8): the transfer's «Lời nhắn» was OCR'd as 22 digits (``8000623978179488242925``,
one repeated «8» merged) while the ticket's order code is ``80006239781794888242925``; the
image read left the code empty ⇒ no 23-digit code ⇒ ``transfer_unconfirmed`` ⇒ the reporter
was asked to send a picture with the code. Root: no second read when the OCR text holds a NEAR
miss of a ticket code — a read error became the requester's error. Now:

* ``s02c`` finds every 20–25 digit run of the picture's OCR text whose length is NOT 23
  (``code_near_run`` / ``code_near_bare``, ``code_near_strip`` removed) within
  ``code_near_edits`` (2) edits of a ticket code (common head and tail stripped, at most one
  edit at each end) on a picture with no 23-digit run ⇒ ``near_items``. A 23-digit run that is
  not a ticket code stays ``code_mismatch`` (AD-6 / Q3).
* ``s02d2_code_reread`` (document_image_extract@1.1.0, for_each ``near_items``) reads the order
  code again on the picture.
* ``s02e.reread``: the re-read, separators removed, EQUAL to the ticket code ⇒ the transfer
  takes the code (evidence source ``reread``); different / empty / the call failed ⇒
  ``near_unconfirmed`` ⇒ ``read_unconfirmed`` (the Monitor confirms, the reporter is not asked).
  Never taken for being near.

Failure 2 (R-9): the order-detail screen without an order code / number (``doc_type`` other)
fell out of every group of ``s02e`` ⇒ only «Thiếu ảnh chi tiết đơn hàng». Now ``s02e.others``
names it with its reason, in the requester lines, the ticket note and the Monitor's text.

Failure 3 (R-10): the requester comment is AMS's template — «Đơn X:» on its own line, one «+»
line per problem, no ask inside the cause, one blank line (WF-W1-04 1.12.0), then one ask
sentence joined by «và».

The pack's OWN expressions on the overlay AND the finished pack, both workflows, pictures through
the REAL deterministic checks of the extract op (``_w2_inc031_doubles.image_extraction``). Each
rule reverted must fail. The order code and the second file name are TADS-67440's (test only,
never in the pack).
"""
from __future__ import annotations

import copy

import pytest

from services.tests._w2_inc031_doubles import (
    OTHER_SCREEN,
    detail_screen,
    image_extraction,
    transfer_screen,
)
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
from services.tests.test_s3_w2_pack import _fires

#: TADS-67440: the ticket's order code and the 22 digits the OCR read in «Lời nhắn»
CODE = "80006239781794888242925"
OCR_22 = "8000623978179488242925"
TXN = "FT-MOCK-2415-1"
CK, CK_NOCODE, CK_VISION, CK_VISION_OTHER, CK_RUN = (
    "ck-loi-nhan-22-so-2415.png", "ck-khong-ma-2415.png", "ck-doc-tren-anh-2415.png",
    "ck-doc-tren-anh-khac-2415.png", "ck-run-2415.png")
OTHER_IMG = "pasted_image_161451_1_135KB.jpg"      # TADS-67440's order-detail screen, no code
DETAIL = "chi-tiet-2415.png"
OTHER_WHY = " chưa thấy mã đơn / số đơn nên chưa nhận là ảnh chuyển khoản hay ảnh chi tiết đơn hàng"
REREAD = "s02d2_code_reread"
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


def _transfer(**extra) -> dict:
    return {"screen": "transfer", "amount": "537.000 đ", "paid_at": "16:14 22/11/2026",
            "transaction_ref": TXN, **extra}


#: picture → (what the image read answers, the extra OCR words after the screen's text)
PICTURES: dict[str, tuple[dict, str]] = {
    CK: (_transfer(), f"Lời nhắn {OCR_22}"),
    CK_NOCODE: (_transfer(), "Lời nhắn thanh toan don hang"),
    # the image read gives a 23-digit code, the OCR text prints only the 22 digits of «Lời nhắn»
    # (``ocr`` hides the code from the OCR double, as on TADS-67440)
    # (ocr-core-quality R-5: the tile re-read sees what the picture prints, the 22 digits)
    CK_VISION: (_transfer(order_code=CODE, ocr={"order_code": None},
                          tiles={"order_code": OCR_22}), f"Lời nhắn {OCR_22}"),
    CK_VISION_OTHER: (_transfer(order_code=CODE[:-1] + "6", ocr={"order_code": None},
                                tiles={"order_code": OCR_22}), f"Lời nhắn {OCR_22}"),
    OTHER_IMG: ({"screen": "other"}, ""),
    DETAIL: ({"screen": "detail", "order_number": "8242925", "amount": "537,000 đ"}, ""),
}


def _ocr(pictures: dict, name: str) -> str:
    vision, extra = pictures[name]
    if vision["screen"] == "transfer":
        return transfer_screen(vision) + (f" {extra}" if extra else "")
    return detail_screen(vision) if vision["screen"] == "detail" else OTHER_SCREEN


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _with(step: dict, name: str, new: str) -> dict:
    """A copy of one step with derivation ``name`` replaced by ``new`` (the rule reverted)."""
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = new
    return step


def _patched(step: dict, name: str, old: str, new: str) -> dict:
    step = copy.deepcopy(step)
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)
    return step


def _rows(steps: dict, *files: str, codes=(CODE,), reread: dict | None = None,
          failed=(), pictures: dict | None = None, s02c: dict | None = None,
          s02e: dict | None = None) -> dict:
    """s02c (OCR text + near rule) → s02d (image read) → s02d2 (re-read of the near pictures,
    ``reread`` = file → value the re-read answers, ``failed`` = files whose call fails) → s02e,
    each wired as its own ``inputs`` declare."""
    pictures = pictures or PICTURES
    images = {name: vision for name, (vision, _extra) in pictures.items()}
    texts = [_ocr(pictures, f) for f in files]
    c = _derive(s02c or steps["s02c_image_text"], {
        "images": [{"id": str(k), "filename": f, "mime": "image/png", "size": 10}
                   for k, f in enumerate(files)],
        "shots": [{"base64": f"minio://agentos/tenants/t/x/{f}", "mime_type": "image/png"}
                  for f in files],
        "ocr": [{"document": {"text": t}} for t in texts],
        "fetch": [{"index": k, "status": "succeeded"} for k in range(len(files))],
        "ocr_report": [{"index": k, "status": "succeeded"} for k in range(len(files))],
        "codes": list(codes)})
    fields = steps["s02d_image_fields"]["params"]["fields"]
    ex = [{"extraction": image_extraction(images, r["file"], fields, r["text"])}
          for r in c["read_items"]]
    rfields = steps[REREAD]["params"]["fields"]
    rr, report = [], []
    for k, n in enumerate(c["near_items"]):
        if n["file"] in failed:
            rr.append(None)
            report.append({"index": k, "status": "failed", "error": "ocr_service_failed"})
            continue
        value = (reread or {}).get(n["file"])
        rr.append({"extraction": image_extraction({n["file"]: {"order_code": value}}, n["file"],
                                                  rfields, n["text"])})
        report.append({"index": k, "status": "succeeded"})
    rows = _derive(s02e or steps["s02e_image_rows"], {
        "read": c["read_items"], "ex": ex, "not_read": [], "ocr_unread": c["ocr_unread"],
        "fetch_failed": c["fetch_failed"], "codes": list(codes),
        "near_items": c["near_items"], "rr": rr, "rr_report": report})
    return {"s02c": c, **rows}


def _s04i(steps: dict, *files: str, s04i: dict | None = None, **kw) -> dict:
    """… → ``s04i`` for the ONE ticket order (537.000đ, paid), no reporter confirmation."""
    rows = _rows(steps, *files, **kw)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 537000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": TXN, "amounts": [537000]}]}
    got = _derive(s04i or steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example",
        "pending": rows["pending"], "others": rows["others"]})
    return {"rows": rows, "s04i": got, "fact": got["facts"][0]}


def _route(steps: dict, got: dict, *, s06e: dict | None = None,
           w1_04: dict | None = None) -> dict:
    """order rule → ticket rule → s06e line → s06f texts (not paid ⇒ no voucher read), then
    WF-W1-04's own reply gate on the hand-off fields."""
    fact = got["fact"]
    (check,) = _fires(steps["s06a_detect"]["params"]["rules"],
                      {**fact, "voucher_state": "not_checked"})
    facts = _derive(steps["s06b_ticket_facts"], {
        "n_codes": 1, "n_bad_codes": 0, "text_too_long": 0, "codes_over": 0, "has_monitor": 1,
        "n_images": 2, "images_over": 0, "decisions": [{"check_id": check}], "use_case": "x",
        "project": "TADS"})
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    (ticket,) = _fires(rules, facts)
    line = _derive(s06e or steps["s06e_order_lines"],
                   {**fact, "check_id": check, "voucher_text": None})
    text = _derive(steps["s06f_ticket_text"], {
        "note_lines": [line["note_line"]], "image_lines": [line["image_line"]],
        "fields": [line["requester_field"]], "decision": ticket,
        "decision_reason": next(r["reason"] for r in rules if r["id"] == ticket),
        "reporter_name": "nv.mau", "reporter": "nv.mau",
        "unusable_text": got["rows"]["unusable_text"],
        "fetch_failed_text": got["rows"]["fetch_failed_text"],
        "unconfirmed_text": got["s04i"]["unconfirmed_text"], "sys_note": got["s04i"]["sys_note"],
        "others_text": got["rows"]["others_text"],
        "requester_lines": [line["requester_line"]], "asks": [line["requester_ask"]],
        "has_monitor": 1, "codes_phrase": f"đơn {CODE}", "bad_codes_text": ""})
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": ticket}]},
             "s06f_ticket_text": {"rows_derived": [text]},
             "s06d_conclusion": {"rows_mapped": []}, "pl": None}
    reply = _derive(w1_04 or _steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": text["reply_result"], "cause": text["reply_cause"],
        "requester_action": text["reply_action"], "greeting": text["reply_greeting"],
        "keep_status": True})
    return {"check": check, "ticket": ticket, "line": line, "text": text, "reply": reply,
            "to_w1_04": _guard(steps["s06j_handoff"]["guard"], vars_) is True}


# ── wiring: one re-read step, the rules are data, both packs say the same ────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_expressions(wf):
    touched = {"s02c_image_text": {"code_near_edits", "code_near_min", "code_near_max",
                                   "code_len", "code_near_strip", "code_near_scan",
                                   "code_near_run", "code_near_bare", "ticket_codes", "near",
                                   "near_items", "near_count"},
               "s02e_image_rows": {"code_near_kinds", "reread", "fields_read", "images",
                                   "near_unconfirmed", "unconfirmed", "other_why", "others",
                                   "others_count", "others_text"},
               "s04i_order_facts": {"usable_all", "ask_labels", "u_items", "other_lines",
                                    "evid_items", "evid_text", "facts"},
               "s06e_order_lines": {"requester_line", "requester_ask"},
               "s06f_ticket_text": {"ticket_note", "detail_text", "reply_cause",
                                    "reply_action"}}
    for sid, names in touched.items():
        exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)[sid]["params"]["derivations"]
                  if d["as"] in names} for p in (W2, W2_OVERLAY)]
        assert set(exprs[0]) == names and exprs[0] == exprs[1], (wf, sid)
    for sid in ("s02c_image_text", "s02e_image_rows", "s04i_order_facts", "s06f_ticket_text"):
        assert _wf_steps(W2, wf)[sid]["inputs"] == _wf_steps(W2_OVERLAY, wf)[sid]["inputs"], sid
    finished, overlay = _wf_steps(W2, wf)[REREAD], _wf_steps(W2_OVERLAY, wf)[REREAD]
    for key in ("guard", "inputs", "params", "for_each", "skill_ref", "title"):
        assert finished[key] == overlay[key], key


def test_the_reread_step_is_wired_between_the_image_read_and_the_image_rows():
    for wf in WORKFLOWS:
        steps = _steps(W2, wf)
        ids = [s for s in steps]
        assert ids.index("s02d_image_fields") < ids.index(REREAD) < ids.index("s02e_image_rows")
        step = steps[REREAD]
        assert step["depends_on"] == ["s02d_image_fields"]
        # #2426: the detail re-read (s02d3 candidates → s02d4) sits between s02d2 and s02e
        assert steps["s02d3_detail_candidates"]["depends_on"] == [REREAD]
        assert steps["s02e_image_rows"]["depends_on"] == ["s02d4_detail_reread"]
        assert step["skill_ref"] == {"skill_id": "document_image_extract",
                                     "version": "1.2.0"}  # #2823 T-5c
        assert step["for_each"]["over"] == "${s02c_image_text.rows_derived.0.near_items}"
        assert step["for_each"]["on_item_error"] == "continue"
        assert "near_count or 0) > 0" in step["guard"]
        assert step["inputs"] == {"image": {"ref": "${near.ref}", "mime": "${near.mime}"},
                                  "cross_text": "${near.text}",
                                  "code_candidates": "${s00b_ticket_facts.rows_derived.0.run_codes}"}  # #2823 T-5c
        assert [(f["name"], f["type"], f["cross_check"]) for f in step["params"]["fields"]] == [
            ("order_code", "code", True)]
        row = steps["s02e_image_rows"]["inputs"]["rows"][0]
        assert (row["near_items"], row["rr"], row["rr_report"]) == (
            "${s02c_image_text.rows_derived.0.near_items?}", f"${{{REREAD}.items?}}",
            f"${{{REREAD}.report?}}")
        assert steps["s02c_image_text"]["inputs"]["rows"][0]["codes"] == (
            "${s00b_ticket_facts.rows_derived.0.run_codes}")


def test_the_thresholds_are_data_and_no_ticket_value_is_in_the_pack(pack):
    _wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s02c_image_text"]["params"]["derivations"]}
    assert (data["code_near_edits"], data["code_near_min"], data["code_near_max"],
            data["code_len"]) == ("2", "20", "25", "23")
    text = str(steps)
    assert CODE not in text and OCR_22 not in text and OTHER_IMG not in text


# ── R-8: the near picture is re-read; only the exact ticket code is taken ────

def test_r8_s02c_lists_the_tads_67440_picture_for_a_reread(pack):
    _wf, steps = pack
    c = _rows(steps, CK, OTHER_IMG)["s02c"]
    assert [(n["idx"], n["file"], n["run"], n["code"]) for n in c["near_items"]] == [
        (0, CK, OCR_22, CODE)]
    assert c["near_items"][0]["ref"].endswith(CK) and c["near_count"] == 1


def test_r8_a_reread_equal_to_the_ticket_code_is_taken(pack):
    """TADS-67440: the re-read gives the ticket's 23 digits ⇒ the transfer has its code; the
    order is no longer transfer_unconfirmed for a missing code (only the detail picture is
    missing, and the other picture is named)."""
    _wf, steps = pack
    got = _s04i(steps, CK, OTHER_IMG, reread={CK: CODE})
    rows = got["rows"]
    img = rows["images"][0]
    assert (img["code"], img["code_state"], img["code_source"]) == (CODE, "valid", "reread")
    assert rows["fields_raw"][0]["ev"]["order_code"]["source"] == "reread"
    assert [u["file"] for u in rows["usable"]] == [CK] and rows["unconfirmed"] == []
    assert [i["confirm"] for i in got["s04i"]["usable_all"]] == ["reread"]
    fact = got["fact"]
    assert fact["problems"] == ["detail_missing"] and fact["state"] == "detail_missing"
    assert fact["problem_lines"].split("\n") == ["+Thiếu ảnh chi tiết đơn hàng",
                                                 f"+Ảnh {OTHER_IMG}{OTHER_WHY}"]
    route = _route(steps, got)
    assert route["ticket"] == "needs_requester"
    assert route["text"]["reply_action"] == "Nhờ anh/chị gửi ảnh chi tiết đơn hàng trên hệ thống."


def test_r8_with_the_detail_picture_the_tads_case_concludes(pack):
    _wf, steps = pack
    assert _s04i(steps, CK, DETAIL, reread={CK: CODE})["fact"]["state"] == "ok"


def test_r8_red_when_the_reread_is_no_longer_taken(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "reread",
                   "'match': 1 if v != '' and v == cell_text(q['code']) else 0", "'match': 0")
    got = _s04i(steps, CK, OTHER_IMG, reread={CK: CODE}, s02e=off)
    assert got["fact"]["state"] == "read_unconfirmed"


@pytest.mark.parametrize(("value", "shown"), [
    (OCR_22, OCR_22),                                  # the re-read sees the same 22 digits
    (CODE[:-1] + "6", CODE[:-1] + "6"),                # another 23-digit code: never near-taken
    (None, "chưa đọc được"),
])
def test_r8_a_reread_that_is_not_the_ticket_code_goes_to_the_monitor(pack, value, shown):
    _wf, steps = pack
    got = _s04i(steps, CK, OTHER_IMG, reread={CK: value})
    rows = got["rows"]
    assert rows["images"][0]["code"] == "" and rows["usable"] == [] and rows["pending"] == []
    (u,) = [u for u in rows["unconfirmed"] if u["file"] == CK]
    assert u["text"] == (f"Chưa đọc chắc mã đơn trên ảnh {CK} (chữ OCR: {OCR_22}; đọc lại trên "
                         f"ảnh: {shown}; gần giống mã đơn {CODE} của ticket nhưng không trùng) "
                         "— nhờ Monitor xem ảnh và xác nhận")
    fact = got["fact"]
    assert fact["state"] == "read_unconfirmed"
    assert "transfer_unconfirmed" not in fact["problems"]
    route = _route(steps, got)
    assert (route["check"], route["ticket"]) == ("image_read_unconfirmed", "read_unconfirmed")
    text = route["text"]
    assert text["stop_to_monitor"] == 1 and text["reply_greeting"] == ""
    assert text["reply_action"].startswith("Monitor kiểm tra")
    for said in ("Nhờ anh/chị", "đính kèm ảnh chuyển khoản", "gửi ảnh có mã đơn"):
        assert said not in text["reply_action"] + text["reply_cause"], said
    # #2489: the Monitor sees it in the «Cần xử lý» queue, no W1-04 comment any more
    assert route["to_w1_04"] is False


def test_r8_a_failed_reread_is_said_and_goes_to_the_monitor(pack):
    _wf, steps = pack
    got = _s04i(steps, CK, OTHER_IMG, failed=(CK,))
    (u,) = [u for u in got["rows"]["unconfirmed"] if u["file"] == CK]
    assert "đọc lại trên ảnh: lỗi khi đọc lại — lỗi hệ thống;" in u["text"]
    assert got["fact"]["state"] == "read_unconfirmed"


def test_r8_red_when_the_near_picture_is_dropped_again(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "near_unconfirmed", "[]")
    got = _s04i(steps, CK, OTHER_IMG, reread={CK: OCR_22}, s02e=off)
    assert got["fact"]["state"] == "transfer_unconfirmed"     # the TADS-67440 comment again


def test_r8_an_image_read_is_never_replaced_by_the_reread(pack):
    """The image read gives the ticket code, the OCR 22 digits: the double read disagrees and
    the system confirms the read code (#2360) — the re-read is not needed and changes nothing;
    an image read of another code stays the Monitor's even when the re-read says the ticket's."""
    _wf, steps = pack
    ok = _s04i(steps, CK_VISION, DETAIL, reread={CK_VISION: OCR_22})
    assert [n["file"] for n in ok["rows"]["s02c"]["near_items"]] == [CK_VISION]
    assert [p["file"] for p in ok["s04i"]["sys_confirmed"]] == [CK_VISION]      # #2360
    assert ok["rows"]["near_unconfirmed"] == [] and ok["fact"]["state"] == "ok"
    got = _s04i(steps, CK_VISION_OTHER, DETAIL, reread={CK_VISION_OTHER: CODE})
    rows = got["rows"]
    assert rows["images"][0]["code"] == "" and rows["fields_raw"][0]["reread"] == 0
    assert rows["usable"] == [] and got["s04i"]["sys_confirmed"] == []
    assert rows["near_unconfirmed"] == []
    (u,) = rows["unconfirmed"]
    assert (u["field"], u["read"]) == ("order_code", CODE[:-1] + "6")   # the image read's own
    assert got["fact"]["state"] == "read_unconfirmed"


def test_r8_red_when_the_reread_may_replace_an_image_read(pack):
    _wf, steps = pack
    off = _patched(steps["s02e_image_rows"], "fields_read",
                   " and cell_text(map_value('status', map_value('order_code', v0, {}) or {}, ''))"
                   " != 'unverified'", "")
    got = _s04i(steps, CK_VISION_OTHER, DETAIL, reread={CK_VISION_OTHER: CODE}, s02e=off)
    assert [u["file"] for u in got["rows"]["usable"]] == [CK_VISION_OTHER]


def _run(text: str) -> dict:
    """A transfer whose image read has no code and whose OCR prints ``text`` («Lời nhắn»)."""
    return {**PICTURES, CK_RUN: (_transfer(), f"Lời nhắn {text}")}


_SUB2 = CODE[:3] + "9" + CODE[4:21] + "7" + CODE[22:]


@pytest.mark.parametrize(("text", "near", "state"), [
    (OCR_22, True, "read_unconfirmed"),                            # TADS-67440: one dropped
    (OCR_22[:13] + " " + OCR_22[13:], True, "read_unconfirmed"),   # split by a space
    (CODE[:5] + "1" + CODE[5:], True, "read_unconfirmed"),         # one digit added (24)
    (CODE + "11", True, "read_unconfirmed"),                       # two added (25)
    (OCR_22[:-1] + "6", True, "read_unconfirmed"),                 # dropped + misread (22)
    (CODE[:-1] + "6", False, "code_mismatch"),                     # 23 digits, one misread
    (_SUB2, False, "code_mismatch"),                               # 23 digits, two misread
    (CODE[3:], False, "transfer_unconfirmed"),                     # 20 digits, three dropped
    ("1234567890123456789012", False, "transfer_unconfirmed"),     # far from every code
])
def test_r8_the_near_rule(pack, text, near, state):
    _wf, steps = pack
    got = _s04i(steps, CK_RUN, DETAIL, pictures=_run(text), reread={CK_RUN: None})
    assert bool(got["rows"]["s02c"]["near_items"]) is near, text
    assert got["fact"]["state"] == state, text


def test_r8_a_23_digit_code_off_the_ticket_stays_a_code_mismatch(pack):
    """AD-6 (Q3): exactly 23 digits that are not a ticket code are a code on the picture —
    never re-read, never the Monitor's."""
    _wf, steps = pack
    got = _s04i(steps, CK_RUN, DETAIL, pictures=_run(CODE[:-1] + "6"))
    assert got["rows"]["s02c"]["near_items"] == []
    assert got["rows"]["images"][0]["code"] == CODE[:-1] + "6"
    assert (got["fact"]["state"], got["fact"]["mismatch_field"]) == ("code_mismatch", "mã đơn")


def test_r8_red_when_23_digit_runs_are_near_again(pack):
    _wf, steps = pack
    off = _patched(steps["s02c_image_text"], "near", "len(c) != col['code_len'] and ", "")
    off = _patched(off, "near", "len([c for c in cs if len(c) == col['code_len']]) == 0",
                   "True")
    c = _rows(steps, CK_RUN, pictures=_run(CODE[:-1] + "6"), s02c=off)["s02c"]
    assert [n["file"] for n in c["near_items"]] == [CK_RUN]


def test_r8_red_when_only_one_edit_is_allowed(pack):
    _wf, steps = pack
    off = _with(steps["s02c_image_text"], "code_near_edits", "1")
    c = _rows(steps, CK_RUN, pictures=_run(OCR_22[:-1] + "6"), s02c=off)["s02c"]
    assert c["near_items"] == []


def test_r8_without_a_ticket_code_nothing_is_near(pack):
    _wf, steps = pack
    assert _rows(steps, CK, codes=())["s02c"]["near_items"] == []


# ── R-9: every picture is in a group with a reason ───────────────────────────

def _grouped(rows: dict) -> set[str]:
    return {x["file"] for key in ("usable", "details", "unusable", "unconfirmed", "pending",
                                  "others") for x in rows[key]}


def test_r9_the_other_picture_is_named_with_its_reason(pack):
    _wf, steps = pack
    got = _s04i(steps, CK, OTHER_IMG)
    rows = got["rows"]
    assert rows["others"] == [{"file": OTHER_IMG, "kind": "other",
                               "text": f"Ảnh {OTHER_IMG}{OTHER_WHY}"}]
    assert rows["others_count"] == 1 and rows["others_text"] == f"Ảnh {OTHER_IMG}{OTHER_WHY}"
    assert _grouped(rows) == {CK, OTHER_IMG}
    assert f"+Ảnh {OTHER_IMG}{OTHER_WHY}" in got["fact"]["problem_lines"].split("\n")
    text = _route(steps, got)["text"]
    assert f"\nẢnh chưa xác định loại: Ảnh {OTHER_IMG}{OTHER_WHY}" in text["ticket_note"]
    assert f" · Ảnh chưa xác định loại: Ảnh {OTHER_IMG}{OTHER_WHY}" in text["reply_cause"]


def test_r9_every_picture_of_the_ticket_is_in_a_group(pack):
    _wf, steps = pack
    files = (CK, CK_NOCODE, CK_VISION, OTHER_IMG, DETAIL)
    assert _grouped(_rows(steps, *files, reread={CK: CODE})) == set(files)
    assert _grouped(_rows(steps, *files, reread={CK: OCR_22})) == set(files)


def test_r9_red_when_the_other_picture_is_dropped_again(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "others", "[]")
    assert OTHER_IMG not in _grouped(_rows(steps, CK, OTHER_IMG, s02e=off))


# ── R-10: the requester comment, line by line ────────────────────────────────

ASK_TRANSFER = ("đính kèm ảnh chuyển khoản có mã đơn, hoặc comment xác nhận ảnh chuyển khoản là "
                "của đơn nào (ghi đúng mã đơn 23 số trong comment; mỗi comment xác nhận chỉ áp "
                "cho đơn có mã trong comment đó)")
TEMPLATE = [
    "Dear anh/chị [~nv.mau],",
    f"Kết quả: Chưa xác nhận được thanh toán của đơn {CODE}.",
    "Nguyên nhân: Còn thiếu hoặc lệch bằng chứng của từng đơn:",
    f"Đơn {CODE}:",
    f"+Ảnh chuyển khoản {CK_NOCODE} chưa có mã đơn hàng",
    "+Thiếu ảnh chi tiết đơn hàng",
    "",
    f"Nhờ anh/chị {ASK_TRANSFER} và gửi ảnh chi tiết đơn hàng trên hệ thống.",
]
#: the #2266 / #2304 expression R-10 replaced (for the red test)
OLD_LINE = ("('Đơn ' + cell_text(col['orderCode']) + ': ' + cell_text(map_value('problem_text', "
            "col, ''))) if cell_text(map_value('problem_text', col, '')) != '' else ''")


def test_r10_the_reply_fields_are_the_template(pack):
    _wf, steps = pack
    got = _s04i(steps, CK_NOCODE)
    assert got["fact"]["problems"] == ["transfer_unconfirmed", "detail_missing"]
    route = _route(steps, got)
    assert (route["ticket"], route["to_w1_04"]) == ("needs_requester", True)
    text = route["text"]
    assert text["reply_greeting"] == TEMPLATE[0]
    assert "Kết quả: " + text["reply_result"] == TEMPLATE[1]
    assert "Nguyên nhân: " + text["reply_cause"] == "\n".join(TEMPLATE[2:6])
    assert text["reply_action"] == TEMPLATE[7]
    assert "— nhờ" not in text["reply_cause"] and "\n- " not in text["reply_cause"]


def test_r10_the_w1_04_comment_is_the_template_with_one_blank_line(pack):
    """WF-W1-04 1.12.0: exactly one blank line before the ask (requester_action)."""
    _wf, steps = pack
    reply = _route(steps, _s04i(steps, CK_NOCODE))["reply"]
    assert reply["ready"] == 1
    assert reply["reply_text"] == "\n".join(TEMPLATE)
    assert "\n\n\n" not in reply["reply_text"]


def test_r10_red_when_w1_04_drops_the_blank_line(pack):
    _wf, steps = pack
    off = _patched(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], "reply_text",
                   "(('\\n\\n' + col['action_text'])", "(('\\n' + col['action_text'])")
    reply = _route(steps, _s04i(steps, CK_NOCODE), w1_04=off)["reply"]
    assert reply["reply_text"] != "\n".join(TEMPLATE)
    assert [x for x in reply["reply_text"].split("\n")] == [x for x in TEMPLATE if x]


def test_w1_04_without_an_ask_has_no_blank_line():
    got = _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], {
        "issue_key": "TADS-1", "result": "r", "cause": "c", "requester_action": None})
    assert got["reply_text"] == "Kết quả: r\nNguyên nhân: c"


def test_w1_04_version_is_bumped():
    import json

    finished = json.loads(W1.read_text("utf-8"))
    overlay = json.loads((W1.parent / "authoring" / W1.name).read_text("utf-8"))
    assert next(w for w in finished["workflows"] if w["id"] == "wf_ams_w1_04")["version"] == \
        overlay["workflows"]["wf_ams_w1_04"]["version"] == "1.15.0"  # #2634


def test_r10_the_other_picture_is_one_more_line_and_no_more_ask(pack):
    _wf, steps = pack
    text = _route(steps, _s04i(steps, CK_NOCODE, OTHER_IMG))["text"]
    assert text["reply_cause"].split("\n")[1:] == [
        f"Đơn {CODE}:", f"+Ảnh chuyển khoản {CK_NOCODE} chưa có mã đơn hàng",
        "+Thiếu ảnh chi tiết đơn hàng", f"+Ảnh {OTHER_IMG}{OTHER_WHY}"]
    assert text["reply_action"] == TEMPLATE[7]


def test_r10_only_the_asks_of_the_real_problems(pack):
    _wf, steps = pack
    text = _route(steps, _s04i(steps, CK_NOCODE, DETAIL))["text"]
    assert text["reply_cause"].split("\n")[1:] == [
        f"Đơn {CODE}:", f"+Ảnh chuyển khoản {CK_NOCODE} chưa có mã đơn hàng"]
    assert text["reply_action"] == f"Nhờ anh/chị {ASK_TRANSFER}."


def test_r10_red_when_the_order_line_is_the_old_one(pack):
    _wf, steps = pack
    old = _with(steps["s06e_order_lines"], "requester_line", OLD_LINE)
    text = _route(steps, _s04i(steps, CK_NOCODE), s06e=old)["text"]
    assert "Nguyên nhân: " + text["reply_cause"] != "\n".join(TEMPLATE[2:6])


def test_r10_red_when_the_asks_are_not_joined_by_va(pack):
    _wf, steps = pack
    step = _patched(steps["s04i_order_facts"], "evid_text", "a not in al[:k]], ' và ')}",
                    "a not in al[:k]], ', ')}")
    text = _route(steps, _s04i(steps, CK_NOCODE, s04i=step))["text"]
    assert text["reply_action"] != TEMPLATE[7]


def test_r10_red_when_the_ask_labels_go_back_to_gui(pack):
    _wf, steps = pack
    step = _patched(steps["s04i_order_facts"], "ask_labels", "'đính kèm ảnh chuyển khoản",
                    "'gửi ảnh chuyển khoản")
    text = _route(steps, _s04i(steps, CK_NOCODE, s04i=step))["text"]
    assert text["reply_action"] != TEMPLATE[7]
    assert not text["reply_action"].startswith("Nhờ anh/chị đính kèm")
