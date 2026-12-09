"""#2915 (VADS-35284): INC-11.1 image gate — an image of ANOTHER order than the ticket's SO asks the requester again and never
reaches RSA (class other_order). Split from test_ams_2700_inc11_image_gate.py (file-size budget); helpers live there."""
from __future__ import annotations

import copy
import json
import re

import pytest

from services.tests.test_ams_2700_inc11_image_gate import (  # noqa: F401
    FIX, M1_RAW, OTHER, OTHER_SENTENCE, R84, REAL, SO_35243, SO_LINE, _ENGINE, _PACKS, _HEAD, M1, SO, SO_3D11, SO_B9CB, _derivations, _ex, _pack, _real,
    _steps, _two_edits, run_gate,
)


# ── #2915: an image that is surely ANOTHER order than the ticket's SO asks again (class `other_order`, verdict clear) ──────


def _r84(which, so, *, vision=True, **kw) -> dict:
    """The gate on the real, PII-scrubbed read of VADS-35284 (0 = RSA order screen «7566770 Hoàn tất», 1 = POS payment screen)."""
    ex = [R84["vision"][i] for i in which] if vision else []
    return run_gate([R84["reads"][i]["raw"] for i in which], ex=ex, order_code=so, original_lookup=[{"order_code": so}],
                    summary="Lỗi hoàn tất", description="", **kw)


def test_vads_35284_run_b9cb_two_images_of_another_order_ask_again_and_never_reach_rsa():
    """Run b9cbfd43: SO …796747256982, the pictures are order …7566770 (RSA header read by both readers + POS screen)."""
    out = _r84((0, 1), SO_B9CB)
    assert out["classes"] == ["other_order", "other_order"] and out["verdict"] == "clear"
    assert out["lookup"] == [] and out["lookup_code"] == [] and out["note"] == ""
    assert out["other_code"] == "7566770"  # S1 (two readers) wins over the S2 run of the second image
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OTHER_SENTENCE.format(code="7566770", so=SO_B9CB)
    assert out["image_check"] == "Ảnh là của đơn khác ticket" and out["has_other"] == 1 and out["has_pass"] == 0


def test_vads_35284_run_3d11_header_one_digit_off_is_another_order_but_the_long_run_is_only_doubt():
    """Run 3d115e1d: SO …717566771; the screens say 7566770 (adjacent number) and …717566770. S1 has no tolerance (both readers
    agree); S2 is blocked by the 8-char piece the run shares with the SO ⇒ that image stays `weak` (error word), not other."""
    out = _r84((0, 1), SO_3D11)
    assert out["classes"] == ["other_order", "weak"] and out["verdict"] == "clear" and out["lookup"] == []
    assert out["t_so_near"] == [1, 0] and out["t_piece"] == [0, 1]
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OTHER_SENTENCE.format(code="7566770", so=SO_3D11)


def test_vads_35284_without_the_vision_read_only_doubt_is_left():
    """No vision (second reader missing) ⇒ S1 is not sure ⇒ NOT another order (no code is cited); #2927: doubt asks, never reaches RSA."""
    out = _r84((0, 1), SO_3D11, vision=False)
    assert "other_order" not in out["classes"] and out["verdict"] == "clear" and out["other_code"] == "" and out["lookup"] == []
    out = _r84((0,), SO_B9CB, vision=False)
    assert out["classes"] == ["unconfirmed"] and out["verdict"] == "clear" and out["lookup"] == []


def test_vads_35284_the_same_pictures_with_the_right_so_are_not_other_and_ask_for_the_error_image():
    """Typed SO = the order on the pictures (…566770): image 1 prints its suffix and image 2 its code ⇒ not other (rerun re-compares)."""
    out = _r84((0, 1), SO_35243)
    assert out["classes"] == ["so_noerr", "weak"] and out["verdict"] == "clear" and out["lookup"] == []  # #2927: no error image ⇒ asks, no RSA
    assert out["other_code"] == "" and out["has_pass"] == 0 and out["has_other"] == 0



@pytest.mark.parametrize("name,variant,other", [
    ("exact", SO_35243, False),
    ("one digit dropped", SO_35243[:9] + SO_35243[10:], False),
    ("one digit added", SO_35243[:9] + "7" + SO_35243[9:], False),
    ("one digit changed", _two_edits(SO_35243, 12, 12), False),
    ("two edits, an 8-char piece survives", _two_edits(SO_35243, 3, 20), False),
    # P2-2 (review): one reader, two far errors on the ticket's OWN run: its own last 7 digits survive ⇒ the same order ⇒ doubt
    ("two far errors (7,15), no piece, own suffix intact", _two_edits(SO_35243, 7, 15), False),
    ("two far errors (5,14)", _two_edits(SO_35243, 5, 14), False),
    ("two far errors (8,16), one in the suffix", _two_edits(SO_35243, 8, 16), False),
    ("two far errors (3,12)", _two_edits(SO_35243, 3, 12), False),
    ("two far errors (10,18), one in the suffix", _two_edits(SO_35243, 10, 18), False),
    ("an 8-char piece survives although two suffix digits differ (3,19,21)", _two_edits(SO_35243, 3, 19, 21), False),
    ("no piece, ONE suffix digit differs (7,15,18)", _two_edits(SO_35243, 7, 15, 18), False),
    ("no piece, two suffix digits differ (7,15,18,21)", _two_edits(SO_35243, 7, 15, 18, 21), True),
])
def test_s2_one_ocr_edit_is_the_same_order_and_a_surviving_piece_is_only_doubt(name, variant, other):
    """The tolerance absorbs OCR READ errors only: a run within 1 edit (replace / drop / add a digit) of the SO, or with ≥2 edits that
    still leave an 8-char piece of it, is doubt (#2927: asks again, no RSA). A run is another order ONLY if it leaves no 8-char piece AND its last
    7 digits differ from the SO's last 7 in ≥2 positions (P2-2: the order's own suffix surviving means the same order)."""
    img = R84["reads"][1]["raw"].replace("5800210081796717566770", variant)
    out = run_gate([img], ex=[R84["vision"][1]], order_code=SO_35243, original_lookup=[{"order_code": SO_35243}],
                   summary="Lỗi hoàn tất", description="")
    assert ("other_order" in out["classes"]) is other, (name, out["classes"])
    assert out["verdict"] == "clear"  # another order AND doubt both ask (#2927); only the first cites a code
    if other:
        assert out["other_code"] == variant and out["lookup"] == []
    else:  # the doubt cites no other code and asks for the error image (#2927: never an RSA lookup on a doubt)
        assert out["other_code"] == "" and out["lookup"] == [] and out["classes"] == ["weak"]


def test_vads_35243_real_images_against_a_wrong_ticket_so_ask_again_but_the_list_screen_is_not_other():
    """The 3 RSA order screens of VADS-35243 print «7566770 Hoàn tất» (header, vision verified); the screenshot lists «3758213» in a
    TABLE row and has no vision code ⇒ never other."""
    wrong = SO_35243[:-1] + "1"
    out = run_gate([REAL["reads"][i]["raw"] for i in range(4)], ex=list(REAL["vision"]), order_code=wrong,
                   original_lookup=[{"order_code": wrong}], summary="Lỗi hoàn tất", description="")
    assert out["classes"] == ["other_order", "other_order", "other_order", "clear"] and out["verdict"] == "clear"
    assert out["other_code"] == "7566770" and out["lookup"] == []
    assert run_gate([REAL["reads"][3]["raw"]], ex=[REAL["vision"][3]], order_code=wrong)["classes"] == ["clear"]
    # even when the vision read verifies 3758213 as the order code, the header sits in a table row ⇒ not S1
    shot = copy.deepcopy(REAL["vision"][3])
    shot["extraction"]["data"]["order_code"] = "3758213"
    shot["extraction"]["evidence"]["order_code"] = {"status": "verified", "source_span": {"quote": "3758213", "start": 0, "end": 7}}
    out = run_gate([REAL["reads"][3]["raw"]], ex=[shot], order_code=wrong)
    assert out["classes"] == ["clear"] and out["other_code"] == ""


def test_the_ticket_own_order_screens_stay_so_noerr_and_the_screenshot_clear():
    """VADS-35243 with its right SO is unchanged by #2915: [so_noerr ×3, clear], no other_code."""
    out = _real()
    assert out["classes"] == ["so_noerr", "so_noerr", "so_noerr", "clear"] and out["other_code"] == "" and out["has_other"] == 0


def test_error_popup_with_an_order_code_in_a_table_row_is_still_err():
    """m2 popup (Pay_Core.00907) prints «| Mã đơn | 8057804 |» in a table row: not an S1 header, so it keeps passing to RSA, even
    when the vision read verifies 8057804."""
    assert run_gate([FIX["m2_popup_error"]])["classes"] == ["err"]
    out = run_gate([FIX["m2_popup_error"]], ex=_ex(order_code=("8057804", "verified")))
    assert out["classes"] == ["err"] and out["verdict"] == "pass" and out["lookup"] == [{"order_code": SO}]


def test_a_bare_header_line_of_another_order_in_a_non_table_line_is_s1_only_with_the_verified_vision_code():
    text = "<!-- page: 1 -->\n" + "9999999 Hoàn tất\nKHÁCH TIÊM\nChi tiết sản phẩm | Ghi chú đơn\n" + "Dòng chữ bình thường " * 5 + "\n"
    out = run_gate([text], ex=_ex(order_code=("9999999", "verified")))
    assert out["classes"] == ["other_order"] and out["other_code"] == "9999999"
    for code, st in (("9999999", "unverified"), ("9999998", "verified"), ("99999999999", "verified"), ("999999", "verified")):
        out = run_gate([text], ex=_ex(order_code=(code, st)))
        assert "other_order" not in out["classes"] and out["verdict"] == "clear" and out["other_code"] == "", (code, st)




@pytest.mark.parametrize("line", ["090830101", "090830101 Nguyen Van A", "090830101 Hoàn tất", "012345678 Hoàn tất"])
def test_a_phone_shape_9_digits_with_a_leading_zero_is_never_cited_even_when_vision_verifies_it(line):
    """P2-1 (review): a token of ≥9 digits that starts with 0 is a phone shape, never an order code (S1 needs a 7-9 digit code)."""
    code = line.split()[0]
    out = run_gate([_HEAD.format(line=line)], ex=_ex(order_code=(code, "verified")))
    assert "other_order" not in out["classes"] and out["verdict"] == "clear" and out["other_code"] == "", out["classes"]
    assert code not in out["reply_body"] and out["lookup"] == []  # #2927: unconfirmed ⇒ asks, no RSA


@pytest.mark.parametrize("code", ["0756677", "07566770", "7566770", "756677099"])
def test_7_and_8_digit_codes_with_a_leading_zero_stay_order_codes_because_the_rsa_suffix_can_start_with_0(code):
    """P2-1 keeps S1 for 7-8 digit tokens starting with 0 (and any 9-digit token that does not start with 0)."""
    out = run_gate([_HEAD.format(line=code + " Hoàn tất")], ex=_ex(order_code=(code, "verified")))
    assert out["classes"] == ["other_order"] and out["other_code"] == code and out["verdict"] == "clear" and out["lookup"] == []


def test_phone_numbers_and_bare_lines_are_never_an_order_code():
    """Phones (10-11 digits) are neither S1 (7-9 digits) nor S2 (≥20); a bare 9-digit line counts only as the verified vision code."""
    text = M1 + "\n09808301301\n09000000001\n0900000001\n090000001\n| Số điện thoại KH | 0900000001 |\n"
    out = run_gate([text])
    assert out["classes"] == ["clear"] and out["other_code"] == "" and out["verdict"] == "clear"
    for ph in ("09808301301", "09000000001", "090000001"):
        assert ph not in out["reply_body"]
    # the real scrubbed screens carry such lines (image 1: «090000001», image 2: «0900000001»)
    out = _r84((0, 1), SO_B9CB)
    assert "090000001" not in out["reply_body"] and out["other_code"] == "7566770"


def test_guards_a_so_on_the_image_an_empty_or_odd_so_or_a_run_of_another_family_is_never_other():
    assert run_gate([M1_RAW + SO_LINE])["classes"] == ["so_noerr"]  # the image prints the ticket's SO as well as another order
    for so in ("", "VAC-MOCK-1101", "ABC", "12345"):  # no numeric SO to compare with
        assert "other_order" not in run_gate([M1_RAW], order_code=so)["classes"], so
    assert "other_order" not in run_gate([M1_RAW], order_code="x" + SO)["classes"]  # an SO with a letter is not compared
    assert run_gate([M1_RAW.replace(OTHER, "69002335501796624868436")])["classes"] == ["clear"]  # another family (not 58…)
    assert run_gate([M1_RAW], order_code="68002025971796269622205")["classes"] == ["clear"]  # the SO of another family


@pytest.mark.parametrize("second", ["popup", "refusal", "unread", "so_noerr"])
def test_one_other_order_image_is_enough_whatever_the_other_image_is(second):
    imgs = {"popup": FIX["m2_popup_error"], "refusal": FIX["m3_refusal"], "unread": "<!-- page: 1 -->\n\nabc", "so_noerr": M1 + SO_LINE}
    out = run_gate([M1_RAW, imgs[second]])
    assert out["classes"][0] == "other_order" and out["verdict"] == "clear" and out["lookup"] == [] and out["note"] == ""
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OTHER_SENTENCE.format(code=OTHER, so=SO)


@pytest.mark.parametrize("kw", [{"clips": ["a.mp4"]}, {"not_read": [{"file": "x.heic", "why": "HEIC"}]}, {"images_over": 1}])
def test_other_order_plus_other_media_still_asks_again(kw):
    out = run_gate([M1_RAW], **kw)
    assert out["classes"] == ["other_order"] and out["verdict"] == "clear" and out["lookup"] == []


def test_other_order_never_beats_the_prerequisite():
    out = run_gate([M1_RAW], go=0)
    assert out["verdict"] == "prerequisite" and out["image_check"] == ""


def test_unread_and_refused_images_are_never_other_even_when_they_print_another_order():
    assert run_gate([M1_RAW + "\n" + "x" * 2100])["classes"] == ["unread"]
    assert run_gate([FIX["m3_refusal"] + "\n" + OTHER])["classes"] == ["refused"]


def test_an_error_on_the_screen_of_another_order_is_no_evidence_for_this_one():
    """other_order comes BEFORE err: the popup of order …7566770 with its Pay_Core code must not push the ticket's order to PL."""
    text = M1_RAW + "\nPay_Core.00907\n"
    out = run_gate([text])
    assert out["classes"] == ["other_order"] and out["verdict"] == "clear" and out["lookup"] == []
    out = run_gate([text], ex=_ex(error_message=("Lỗi thanh toán", "verified")))
    assert out["classes"] == ["other_order"] and out["verdict"] == "clear"


def test_the_so_is_compared_on_every_rerun_with_the_current_ticket_value():
    """Rerun after the requester fixed the SO: nothing is cached, the same pictures now match ⇒ not other, the RSA lookup runs."""
    assert run_gate([M1_RAW])["classes"] == ["other_order"]
    out = run_gate([M1_RAW + SO_LINE], order_code=SO)
    assert out["classes"] == ["so_noerr"]
    fixed = run_gate([M1_RAW], order_code=OTHER, original_lookup=[{"order_code": OTHER}])
    assert fixed["classes"] == ["so_noerr"] and fixed["verdict"] == "clear" and fixed["lookup"] == []  # its own screen, no error


def test_other_order_reply_is_ready_for_w1_04_and_names_no_phone():
    w1 = json.loads((_PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    step = next(s for s in next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_04")["definition"]["steps"]
                if s["id"] == "s01b_reply_check")
    handoff = _steps(_pack())["s00e_image_reply"]["params"]["handoff_inputs"]
    for gate in (run_gate([M1_RAW]), _r84((0, 1), SO_B9CB), run_gate([M1_RAW.replace(OTHER, "58002335501796624868436" + "9")])):
        row = {"issue_key": "VADS-1", "result": "", "cause": "", "requester_action": "", "greeting": "",
               "keep_status": handoff["keep_status"], "reply_body": gate["reply_body"]}
        col = dict(row)
        for d in step["params"]["derivations"]:
            col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
        assert col["ready"] == 1 and col["keep_status_run"] is True and col["leaks"] == [] and col["missing"] == [], gate["reply_body"]
        assert col["reply_text"] == gate["reply_body"]


def test_gate_other_order_derivations_use_only_existing_params():
    """One source: S1/S2 are built from so_compact / so_digits / suffix_exact_* / flat / f_long / t_piece / vision; no new lexicon."""
    names = [d["as"] for d in _derivations()]
    for n in ("so_num", "t_head", "f_long_other", "t_other_runs", "t_other", "has_other", "other_heads", "other_runs", "other_seen"):
        assert n in names
    assert not {"long_codes", "other_distinct"} & set(names)
    assert names.index("t_piece") < names.index("t_other_runs") < names.index("t_other") < names.index("classes")
    assert names.index("classes") < names.index("other_heads") < names.index("other_code") < names.index("has_other") < names.index("verdict")
    exprs = {d["as"]: d["expr"] for d in _derivations()}
    new = " ".join(exprs[n] for n in ("so_num", "t_head", "f_long_other", "t_other_runs", "t_other", "other_heads", "other_runs", "other_seen"))
    assert "regex_findall" not in new and "regex_extract" not in new and "col['flat'][s:e]" in exprs["t_head"]
    assert "col['f_long']" in exprs["f_long_other"] and "col['t_piece']" in exprs["t_other_runs"]
