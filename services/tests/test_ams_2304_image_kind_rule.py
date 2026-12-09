"""#2305 — INC-03.1 2.7.0 / INC-03.2 2.6.0: the pictures are READ ON THE IMAGE (spec
document-image-read T-2: R-5, R-6; B chốt 2026-11-19: OQ-1 = Monitor, ảnh kém = cạnh dài < 800 px
hoặc OCR không ra chữ). Replaces the #2304 keyword rule on the OCR text (this file's former
content); the business rules of ams-inc-03-1-aegis R-24…R-27 / R-31(2) / R-32 are unchanged.

Failure (E2E TADS-67272 / 67273 / 67274 on 2.6.0): the three tickets read the fields from the OCR
TEXT with a second model call, so 67272 lost the detail number (said «ảnh chưa rõ nét»), 67273
got «chưa rõ nét» + «thiếu ảnh chi tiết», 67274 had its number misread as «687500đ» (said «ảnh
chưa rõ nét»). Root: reading through intermediate text loses the position and adds errors; every
missed read was reported as an unclear picture. Why not caught: the doubles answered the fields
straight from a table, past any reading step.

Here the pack's OWN expressions (``s02c`` → ``s02e`` → ``s04i`` → ``s06a``/``s06c`` rules →
``s06e``/``s06f``, through ``specs.expr_engine`` as ``column_derive`` runs them and the rule
mask the detect op uses), on the overlay AND the finished pack, both workflows, read pictures
whose fields come from the REAL deterministic checks of the extract op
(``_w2_inc031_doubles.image_extraction``: field contract + ``validate_extraction_result`` with
``cross_text`` = the OCR text of the same picture; synthetic values):

(a) TADS-67272: a sure 8-digit detail number of no ticket code ⇒ the code sentence AND the
    amount sentence (the detail picture of a one-order ticket is still compared), reporter asked;
(b) TADS-67273: a picture with an OCR text of only «Trống …» is low ⇒
    ONE «gửi lại ảnh» sentence, never also «thiếu ảnh chi tiết» (#2354 R-7: the long edge
    < 800 px no longer makes a picture low — the threshold stays data, a hint only);
(c) TADS-67274: the two reads of the detail number disagree ⇒ ``read_unconfirmed`` ⇒ a note for
    the Monitor naming both values (no reporter, no «chưa rõ»); the OCR agreeing ⇒ the order is ok;
(d) the kind is the verified ``doc_type``: another screen, or a label outside the options, is not
    counted (that kind is missing); no keyword pattern is left;
(e) red when the pixel / blank rule, the unconfirmed problem, the «no duplicate» rule or the
    one-order detail comparison are reverted.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.tests._w2_inc031_doubles import (
    BLANK_SCREEN,
    INC031_IMAGES,
    image_extraction,
    ocr_text,
)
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
TRANSFER, DETAIL_8, MISREAD, AGREES, BLANK = (
    "e2e-ck-0305.png", "e2e-chi-tiet-8-so-0305.png", "e2e-chi-tiet-doc-nham-0305.png",
    "e2e-chi-tiet-0305.png", "e2e-trong-0305.png")
#: a clear detail picture shrunk below the threshold; a full-size picture the OCR reads «Trống»;
#: a screen the image read labels outside the options
SMALL, BLANK_BIG, LABEL = "chi-tiet-nho-0305.png", "trong-lon-0305.png", "nhan-la-0305.png"
IMAGES = {**INC031_IMAGES,
          SMALL: {"screen": "detail", "order_number": "0000335", "amount": "184,000 đ",
                  "size": (480, 229)},
          BLANK_BIG: {"screen": "blank"},
          LABEL: {"screen": "detail", "doc_type": "hóa đơn", "order_number": "0000335",
                  "amount": "184,000 đ"}}
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]
LIBRARY = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/library-text.json"


def _ids(params) -> str:
    path, wf = params
    return f"{path.parent.name}-{wf}"


@pytest.fixture(params=PACKS, ids=[_ids(p) for p in PACKS])
def steps(request) -> dict:
    path, wf = request.param
    return _wf_steps(path, wf)


def _with(step: dict, name: str, old: str | None, new: str) -> dict:
    """A copy of one step with derivation ``name`` reverted (``old`` → ``new``; ``old`` None:
    the whole expression)."""
    step = copy.deepcopy(step)
    d = next(d for d in step["params"]["derivations"] if d["as"] == name)
    if old is None:
        d["expr"] = new
    else:
        assert old in d["expr"], (name, old)
        d["expr"] = d["expr"].replace(old, new)
    return step


def _picture(steps: dict, file: str) -> tuple[dict, dict]:
    """(the s02c read item, the s02d item) of one picture: the OCR text, and what the extract op
    returns on the image with that text as ``cross_text``."""
    text = ocr_text(IMAGES, file)
    read = {"file": file, "text": text, "ref": f"minio://agentos/tenants/long_chau/x/{file}",
            "mime": "image/png"}
    fields = steps["s02d_image_fields"]["params"]["fields"]
    return read, {"extraction": image_extraction(IMAGES, file, fields, text)}


def _s02e(steps: dict, *files: str, step: dict | None = None) -> dict:
    pics = [_picture(steps, f) for f in files]
    return _derive(step or steps["s02e_image_rows"], {
        "read": [r for r, _x in pics], "ex": [x for _r, x in pics], "not_read": [],
        "ocr_unread": [], "fetch_failed": []})


def _fact(steps: dict, *files: str, s02e: dict | None = None, s04i: dict | None = None) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order (CODE, total 184.000đ, paid) with these pictures.
    #2360: no ``pending`` is wired, so these cases test the OCR-only path; the system
    confirmation of a misread (s02e.pending → s04i) is test_ams_2360_system_confirm."""
    rows = _s02e(steps, *files, step=s02e)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": "EW-MOCK-0305-1", "amounts": [184000]}]}
    got = _derive(s04i or steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [], "fetch_failed_count": 0,
        "multi": 0, "tolerance": 5000, "use_case": "x", "project": "TADS",
        "monitor": "m@mock.example"})
    return {"rows": rows, "fact": got["facts"][0]}


def _ticket(steps: dict, got: dict) -> dict:
    """The order rule, the ticket rule and the WF-W1-04 texts of that one order (s06a → s06b →
    s06c → s06e → s06f), the pack's own rules and expressions."""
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
        "unusable_text": got["rows"]["unusable_text"], "fetch_failed_text": "",
        "unconfirmed_text": got["rows"]["unconfirmed_text"],
        "requester_lines": [line["requester_line"]], "asks": [line["requester_ask"]],
        "has_monitor": 1, "codes_phrase": f"đơn {CODE}", "bad_codes_text": ""})
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": ticket}]},
             "s06f_ticket_text": {"rows_derived": [text]}, "s06d_conclusion": {"rows_mapped": []},
             "pl": None}
    ran = {sid: _guard(steps[sid]["guard"], vars_) is True
           for sid in ("s06i_handoff", "s06j_handoff")}
    return {"check": check, "ticket": ticket, "text": text, "ran": ran}


# ── the pack: the skill, the wiring, the fields; no keyword rule ─────────────

def test_s02d_reads_each_picture_on_the_image_against_its_own_ocr_text(steps):
    s02d = steps["s02d_image_fields"]
    assert s02d["skill_ref"] == {"skill_id": "document_image_extract", "version": "1.2.0"}  # #2323, #2823 T-5c
    assert s02d["inputs"] == {"image": {"ref": "${img.ref}", "mime": "${img.mime}"},
                              "cross_text": "${img.text}",
                              "code_candidates": "${s00b_ticket_facts.rows_derived.0.run_codes}"}  # #2823 T-5c
    assert s02d["for_each"]["over"] == "${s02c_image_text.rows_derived.0.read_items}"
    assert s02d["for_each"]["as"] == "img"
    fields = {f["name"]: f for f in s02d["params"]["fields"]}
    assert list(fields) == ["doc_type", "order_code", "order_number", "amount", "paid_at",
                            "transaction_ref", "wallet"]
    assert (fields["doc_type"]["type"], fields["doc_type"]["options"]) == (
        "enum", ["transfer", "order_detail", "other"])
    assert {n: (f["type"], f.get("cross_check")) for n, f in fields.items()
            if n in ("order_code", "order_number", "amount")} == {
        "order_code": ("code", True), "order_number": ("code", True),
        "amount": ("string", True)}
    assert "góc trên bên trái" in fields["order_number"]["instruction"]
    assert steps["s02c_image_text"]["inputs"]["rows"][0]["shots"] == \
        "${s02a_jira_get_attachment.items?}"


def test_the_library_skill_takes_the_image_and_the_ocr_text():
    lib = json.loads(LIBRARY.read_text(encoding="utf-8"))
    skill = next(s for s in lib["skills"] if s["skill_id"] == "document_image_extract")
    assert skill["version"] == "1.0.0"
    assert [i["name"] for i in skill["spec"]["inputs"]] == ["image", "cross_text", "fields"]
    (op,) = skill["spec"]["operations"]
    assert (op["kind"], op["params"]["cross_text"]) == ("extract", "${cross_text}")


def test_no_keyword_rule_is_left_and_the_thresholds_are_data(steps):
    data = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    assert not {"detail_pattern", "transfer_pattern"} & set(data)
    assert "fold_text" not in data["kinds"] and "doc_type" in data["kinds"]
    assert (data["min_long_edge"], data["suffix_min"], data["suffix_max"]) == ("800", "6", "9")
    assert {"blank_pattern", "code_strip", "need", "checked"} <= set(data)
    assert "order_suffix" not in json.dumps(steps, ensure_ascii=False)


def test_s02c_carries_the_ref_and_the_ocr_text_of_the_same_picture(steps):
    images = [{"id": "1", "filename": "a.png", "mime": "image/png", "size": 10},
              {"id": "2", "filename": "b.png", "mime": "image/png", "size": 10},
              {"id": "3", "filename": "c.png", "mime": "image/png", "size": 10}]
    shots = [{"base64": "minio://agentos/tenants/t/x/a.png", "mime_type": "image/png"}, None,
             {"base64": "minio://agentos/tenants/t/x/c.png", "mime_type": "image/jpeg"}]
    got = _derive(steps["s02c_image_text"], {
        "images": images, "shots": shots,
        "ocr": [{"document": {"text": "chữ A"}}, None, {"document": {"text": "chữ C"}}],
        "fetch": [{"index": 0, "status": "succeeded"}, {"index": 1, "status": "failed"},
                  {"index": 2, "status": "succeeded"}], "ocr_report": None})
    assert [(r["file"], r["text"], r["ref"], r["mime"]) for r in got["read_items"]] == [
        ("a.png", "chữ A", "minio://agentos/tenants/t/x/a.png", "image/png"),
        ("c.png", "chữ C", "minio://agentos/tenants/t/x/c.png", "image/jpeg")]


# ── the double goes through the real checks ──────────────────────────────────

def test_the_image_read_is_checked_by_the_extract_op_not_by_the_double(steps):
    fields = steps["s02d_image_fields"]["params"]["fields"]
    misread = image_extraction(IMAGES, MISREAD, fields, ocr_text(IMAGES, MISREAD))
    assert misread["data"]["order_number"] is None
    ev = misread["evidence"]["order_number"]
    # ocr-core-quality R-5: a code read on the image is checked against the tile re-read, not
    # the OCR text — reason code_crosscheck, the image read in offered_value, the tile read in
    # read_value (was: reason cross_check, read_value = the image read 0000335)
    assert (ev["status"], ev["reason"], ev["offered_value"], ev["read_value"]) == (
        "unverified", "code_crosscheck", "0000335", "000033")
    assert misread["data"]["doc_type"] == "order_detail"
    assert misread["data"]["amount"] == "184,000 đ"
    assert misread["image"] == {"width": 1919, "height": 916}
    split = image_extraction(IMAGES, TRANSFER, fields, ocr_text(IMAGES, TRANSFER))
    assert split["data"]["order_code"] == "99001000000000 000000335"   # verified across a gap
    label = image_extraction(IMAGES, LABEL, fields, ocr_text(IMAGES, LABEL))
    assert (label["data"]["doc_type"], label["evidence"]["doc_type"]["reason"]) == (None, "enum")


# ── (a) TADS-67272 ───────────────────────────────────────────────────────────

def test_a_67272_a_sure_number_of_no_ticket_code_names_the_code_and_the_amounts(steps):
    got = _fact(steps, TRANSFER, DETAIL_8)
    (detail,) = got["rows"]["details"]
    assert (detail["number"], detail["suffix"]) == ("51730264", "51730264")
    assert got["rows"]["unconfirmed"] == [] and got["rows"]["unusable"] == []
    fact = got["fact"]
    assert fact["problems"] == ["detail_code_mismatch", "detail_amount_mismatch"]
    assert (fact["state"], fact["mismatch_field"]) == ("detail_code_mismatch", "mã đơn")
    assert fact["problem_text"] == (
        "Mã đơn trên ảnh chi tiết đơn (51730264) không khớp mã đơn trên ticket. Số tiền trên "
        "ảnh chi tiết đơn (245.000đ) khác ảnh chuyển khoản (184.000đ).")
    route = _ticket(steps, got)
    assert (route["ticket"], route["ran"]) == (
        "needs_requester", {"s06i_handoff": False, "s06j_handoff": True})
    assert route["text"]["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert route["text"]["reply_action"] == (      # #2415 (R-10): the asks joined by «và»
        "Nhờ anh/chị kiểm tra lại mã đơn trên ảnh chi tiết đơn và kiểm tra lại số tiền trên ảnh "
        "chi tiết đơn và ảnh chuyển khoản.")


@pytest.mark.parametrize(("number", "suffix"), [
    ("00335", ""), ("000335", "000335"), ("0000335", "0000335"), ("000 0335", "0000335"),
    ("000.033-5", "0000335"), ("000000335", "000000335"), ("0000000335", "")])
def test_a_the_detail_number_drops_separators_and_is_6_to_9_digits(steps, number, suffix):
    """R-31(2) kept: a SURE number outside 6–9 digits is no order number (detail_code_mismatch),
    never «chưa rõ» — both reads agree, the picture is clear."""
    IMAGES["tmp-chi-tiet.png"] = {"screen": "detail", "order_number": number,
                                  "amount": "184,000 đ"}
    try:
        got = _fact(steps, TRANSFER, "tmp-chi-tiet.png")
    finally:
        del IMAGES["tmp-chi-tiet.png"]
    (detail,) = got["rows"]["details"]
    assert detail["suffix"] == suffix
    assert got["fact"]["state"] == ("ok" if suffix else "detail_code_mismatch")


def test_a_red_when_the_detail_picture_of_no_code_is_no_longer_compared(steps):
    one_side = _with(steps["s04i_order_facts"], "evid",
                     "ds if len(ds) > 0 else (col['detail_other'] if col['multi'] == 0 else [])",
                     "ds")
    assert _fact(steps, TRANSFER, DETAIL_8, s04i=one_side)["fact"]["problems"] == [
        "detail_code_mismatch"]


# ── (b) TADS-67273: a low picture, one sentence ──────────────────────────────

@pytest.mark.parametrize("file", [BLANK, BLANK_BIG])
def test_b_a_low_picture_is_asked_again_once_never_also_missing(steps, file):
    # #2354 (document-image-read R-7): SMALL left this list — a picture read in full is usable
    # whatever its size (test_b_a_small_picture_read_in_full_is_usable below)
    got = _fact(steps, TRANSFER, file)
    assert [i["low"] for i in got["rows"]["images"]] == [0, 1]
    assert [u["file"] for u in got["rows"]["unusable"]] == [file]
    assert got["rows"]["unconfirmed"] == [] and got["rows"]["details"] == []
    assert got["fact"]["problems"] == ["unclear"]
    assert got["fact"]["problem_text"] == f"Ảnh {file} chưa rõ nét — nhờ gửi lại ảnh rõ hơn."
    route = _ticket(steps, got)
    assert route["ticket"] == "needs_requester"
    assert "Thiếu ảnh chi tiết" not in route["text"]["reply_cause"]
    assert route["text"]["reply_action"] == (
        f"Nhờ anh/chị gửi lại ảnh {file} rõ nét hơn (JPG/PNG, dưới 3 MB).")


def test_b_the_67273_picture_is_low_by_both_rules():
    assert ocr_text(IMAGES, BLANK) == BLANK_SCREEN and IMAGES[BLANK]["size"] == (480, 229)


def test_b_a_small_picture_read_in_full_is_usable(steps):
    """#2354 (document-image-read R-7, reverses the pixel half of #2305 R-4): the size no longer
    makes a picture low — the 480 px detail read in full concludes the order; the threshold
    stays data and only marks the picture small (for the «gửi ảnh gốc» hint)."""
    got = _fact(steps, TRANSFER, SMALL)
    assert [(i["low"], s) for i, s in zip(got["rows"]["images"], got["rows"]["small"])] == [
        (0, 0), (0, 1)]
    assert got["fact"]["state"] == "ok" and got["rows"]["unusable"] == []


def test_b_red_when_the_blank_rule_is_off(steps):
    off = _with(steps["s02e_image_rows"], "blank_pattern", None, "'(?!)'")
    assert _fact(steps, TRANSFER, BLANK_BIG, s02e=off)["fact"]["state"] == "detail_missing"


def test_b_red_when_a_low_picture_of_no_known_kind_no_longer_holds_the_missing_one(steps):
    held = _with(steps["s04i_order_facts"], "d_held", " or '' in col['held']", "")
    got = _fact(steps, TRANSFER, BLANK, s04i=held)
    assert "Thiếu ảnh chi tiết đơn hàng" in got["fact"]["problem_text"]   # the duplicate again


def test_b_an_unknown_pixel_size_is_never_low(steps):
    rows = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "p.png", "text": "x"}], "ex": [{"extraction": {
            "data": {"doc_type": "transfer", "amount": "1.000đ"},
            "image": {"width": None, "height": None}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    assert rows["images"][0]["low"] == 0 and rows["usable_count"] == 1


# ── (c) TADS-67274: the two reads disagree ⇒ the Monitor ─────────────────────

def test_c_67274_a_disagreeing_read_goes_to_the_monitor_with_both_values(steps):
    got = _fact(steps, TRANSFER, MISREAD)
    sentence = (f"Chưa đọc chắc số đơn trên ảnh {MISREAD} (đọc trên ảnh: 0000335; OCR: "
                "000033đ) — nhờ Monitor xem ảnh và xác nhận")
    assert got["rows"]["unconfirmed"] == [
        {"file": MISREAD, "kind": "order_detail", "field": "order_number", "read": "0000335",
         "ocr": "000033đ", "text": sentence}]
    assert got["rows"]["unconfirmed_text"] == sentence
    assert got["rows"]["unusable"] == [] and got["rows"]["details"] == []
    assert (got["fact"]["state"], got["fact"]["mismatch_field"]) == ("read_unconfirmed", None)
    route = _ticket(steps, got)
    assert (route["check"], route["ticket"]) == ("image_read_unconfirmed", "read_unconfirmed")
    text = route["text"]
    assert text["stop_to_monitor"] == 1 and text["reply_greeting"] == ""
    assert route["ran"] == {"s06i_handoff": False, "s06j_handoff": False}
    assert f"Cần Monitor xem ảnh: {sentence}" in text["reply_cause"]
    assert text["reply_result"] == f"Quy trình kiểm tra thanh toán chưa kết luận được đơn {CODE}."
    reply = " ".join((text["reply_result"], text["reply_cause"], text["reply_action"]))
    assert "chưa rõ nét" not in reply and "[~" not in reply


def test_c_the_ocr_agreeing_concludes_the_order(steps):
    got = _fact(steps, TRANSFER, AGREES)
    assert got["rows"]["unconfirmed"] == []
    assert (got["fact"]["state"], got["fact"]["detail_files"]) == ("ok", AGREES)


def test_c_the_monitor_comes_before_the_requester_on_the_ticket(steps):
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    ids = [r["id"] for r in rules]
    assert ids.index("fetch_failed") < ids.index("read_unconfirmed") < ids.index(
        "needs_requester")
    stop_ids = next(d["expr"] for d in steps["s06f_ticket_text"]["params"]["derivations"]
                    if d["as"] == "stop_ids")
    assert "'read_unconfirmed'" in stop_ids
    when = steps["s06j_handoff"]["degrade_when_skipped"]["cases"][0]["when"]
    assert "s06c_ticket_decision.decisions.0.check_id == 'text_too_long'" == when


def test_c_red_when_the_unconfirmed_read_is_no_problem(steps):
    """Without the problem the held detail is not «missing» either: the order would be ok —
    a misread picture silently concluding the ticket."""
    gone = _with(steps["s04i_order_facts"], "evid", " or (len(ds) == 0 and col['d_unc'] == 1)",
                 "")
    assert _fact(steps, TRANSFER, MISREAD, s04i=gone)["fact"]["state"] == "ok"


# ── (d) the kind is the verified doc_type ────────────────────────────────────

@pytest.mark.parametrize("file", ["anh-khac-0330.png", LABEL])
def test_d_another_screen_or_a_label_outside_the_options_is_not_counted(steps, file):
    got = _fact(steps, TRANSFER, file)
    assert [i["kind"] for i in got["rows"]["images"]] == ["transfer", "other"]
    assert got["rows"]["unusable"] == [] and got["rows"]["unconfirmed"] == []
    assert got["fact"]["problems"] == ["detail_missing"]


def test_d_the_three_e2e_cases_say_three_different_causes(steps):
    states = [_fact(steps, TRANSFER, f)["fact"]["state"] for f in (DETAIL_8, BLANK, MISREAD)]
    assert states == ["detail_code_mismatch", "unclear", "read_unconfirmed"]


def test_d_no_sentence_of_the_steps_opens_a_picture_description(steps):
    for sid in ("s04i_order_facts", "s06e_order_lines", "s06f_ticket_text"):
        text = json.dumps(steps[sid], ensure_ascii=False)
        assert "(ảnh" not in text and "thấy mã đơn ở góc" not in text, sid


def test_d_red_when_the_code_keeps_its_line_break(steps):
    IMAGES["tmp-ck.png"] = {"screen": "transfer", "order_code": "99001000000000\n000000335",
                            "amount": "184.000đ"}
    try:
        kept = _s02e(steps, "tmp-ck.png")
        spaces_only = _with(steps["s02e_image_rows"], "code_strip", None, "' '")
        reverted = _s02e(steps, "tmp-ck.png", step=spaces_only)
    finally:
        del IMAGES["tmp-ck.png"]
    assert kept["images"][0]["code"] == CODE
    assert reverted["images"][0]["code"] == ""
