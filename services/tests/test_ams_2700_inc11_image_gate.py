"""#2700 / #2842 — INC-11.1 2.4.0 image gate (spec ams-inc-11-1-aegis, design handoff/kiro-work/issue-2700-2026-12-08,
design-v5.md + v5.1 + pass-2 notes).

Owner rule (2026-12-08, VADS-35243): an error image is REQUIRED («bắt buộc có hình ảnh báo lỗi»). Only an image that
shows an error message / Pay_Core code (class ``err``) passes to the RSA lookup. A clearly read image without one is
blocked, even when it is the ticket's own order screen (``so_noerr``): W1-04 asks the requester for «hình ảnh báo lỗi»,
the Jira status is kept, no RSA / payment call. #2927 (owner 2026-12-09, VADS-35298): the SAME for every unsure image (unread,
refused, weak words, an SO only near-matched, no vision read), a clip, HEIC, too many images: they NEVER make the gate pass. Pass ⇔
≥1 image of class ``err`` (not ``other_order``); a ``pass`` may still carry a note for the Monitor (a ``result_steps`` row, never
``ticket_note``) about the OTHER images.

The gate is evaluated here through the REAL expression engine on the derivations of the GENERATED pack, so a
change to the gate turns these tests red (the mutation tests below prove each rule is pinned)."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH, ExprEngine
from services.tests.test_s3_w2_golden import _pack

_PACKS = Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"

INC11, INC03, GATE = "wf_ams_inc_11_1", "wf_ams_inc_03_1", "s00d_image_gate"
AGG = "s00d2_gate_all"  # #3018: the consumers read the AGGREGATED gate (one order ⇒ the s00d row itself)
FIX = json.loads((Path(__file__).parent / "fixtures" / "ams_2700" / "ocr_scrubbed.json").read_text("utf-8"))
SO = "58002025971796269622205"  # the ticket's order code (23 digits)
OTHER = "58002335501796624868436"  # the order code on the scrubbed M1 screenshot
SO_35243 = "58002100081796717566770"  # the ticket SO of VADS-35243 (its screens print «7566770 Hoàn tất»)
ASK = ("Nhờ anh/chị cung cấp thêm giúp AMS hình ảnh/video thao tác vấn đề đang gặp phải để thuận tiện cho việc kiểm tra và tái hiện lỗi lại trên hệ thống.")  # #2927: Bước 8 template (comment-templates.csv)
OWNER_SENTENCE = "Ảnh đính kèm chưa thấy thông báo lỗi của đơn {so}. " + ASK
SO_NOERR_SENTENCE = "Ảnh đính kèm đúng đơn {so} nhưng chưa thấy thông báo lỗi. " + ASK
REAL = json.loads((Path(__file__).parent / "fixtures" / "ams_2700" / "ocr_35243_scrubbed.json").read_text("utf-8"))
SO_LINE = f"\nMã đơn {SO}\n"  # a line that prints the ticket's full SO
INC03_SHA = "a6bda00ca3ed5ac31d630e43fddb7405614ea94403a937a2e31a17705c3d20ca"  # #3087: INC-03.1 2.21.0 (ams_agent_comments block + every non-bot comment); ci 2.20.0 (#3089) was the previous pin
# #2915: the scrubbed M1 list screen prints ANOTHER order's 23-digit code in its search box ⇒ for a ticket with a numeric SO it
# is now `other_order`. M1 below is the same screen with that run cut to 19 digits (not an order code): the plain «clear» list
# screen every older test is about.
M1_RAW = FIX["m1_clear_list"]
M1 = M1_RAW.replace(OTHER, OTHER[:19])
R84 = json.loads((Path(__file__).parent / "fixtures" / "ams_2700" / "ocr_35284_scrubbed.json").read_text("utf-8"))
SO_B9CB, SO_3D11 = R84["so_b9cb"], R84["so_3d11"]  # the ticket SOs of the two VADS-35284 runs
_OTHER_ASK = ("Nhờ anh/chị check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. Nếu vẫn tiếp tục có nhu "
              "cầu kiểm tra, Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh đính kèm cho chính xác ạ.")  # #2927: «thông tin chưa đúng»
OTHER_SENTENCE = "Ảnh đính kèm đang là đơn {code}, không phải đơn {so} ghi trên ticket. " + _OTHER_ASK
NO_CODE_SENTENCE = "Ảnh đính kèm không phải của đơn {so} ghi trên ticket. " + _OTHER_ASK
_ENGINE = ExprEngine()


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(pack: dict, wid: str = INC11) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, wid)["definition"]["steps"]}


def _derivations(pack: dict | None = None) -> list[dict]:
    return _steps(pack or _pack())[GATE]["params"]["derivations"]


def _ran(n: int) -> list[dict]:
    """The vision read of n pictures that ran and found nothing (every field ``empty``)."""
    empty = {"status": "empty", "source_span": None}
    return [{"extraction": {"data": {"order_code": None, "error_code": None, "error_message": None},
                            "evidence": {"order_code": empty, "error_code": empty, "error_message": empty},
                            "image": {"width": 1919, "height": 916}}} for _ in range(n)]


def run_gate(reads, ex="ran", *, pack=None, **kw) -> dict:
    """Evaluate the s00d derivations in order, like column_derive (``col[...]``). ``ex`` defaults to a vision read
    that ran on every picture and found nothing; pass ``[]`` / garbage for a vision that did not run."""
    if ex == "ran":
        ex = _ran(len(reads))
    row = {"go": 1, "order_code": SO, "original_lookup": [{"order_code": SO}], "original_lookup_code": [],  # #2848: the by-code list, own input of s00d
           "ticket_codes": [],  # #3228: the ticket's OTHER orders (s00d0); none ⇒ the one-order behaviour
           "summary": "Pay_Core.00908",
           "description": "Pay_core.00907", "reporter_name": "abc", "reporter": "abc@x.test",
           "reads": [{"file": f"{i}.png", "text": "", "raw": t} for i, t in enumerate(reads)],
           "ex": ex, "fetch_failed": [], "ocr_unread": [], "not_read": [], "images_over": 0, "clips": []}
    row.update(kw)
    col = dict(row)
    for d in _derivations(pack):
        col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    return col


def _verdict(*reads, **kw) -> str:
    return run_gate(list(reads), **kw)["verdict"]


# ── the classes of one image (real, scrubbed OCR) ─────────────────────────────────────────────────


def test_clear_list_screen_without_error_or_so_is_blocked_with_the_owner_sentence():
    out = run_gate([M1])
    assert out["classes"] == ["clear"] and out["verdict"] == "clear" and out["lookup"] == []
    assert out["other_code"] == "" and out["image_check"] == "Chưa có ảnh nào thấy thông báo lỗi của đơn"
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OWNER_SENTENCE.format(so=SO)  # #2915: no «Ảnh đang là đơn X» tail any more


def test_list_screen_that_prints_another_order_is_other_order_and_asks_again():
    """#2915 (VADS-35171): the scrubbed M1 prints ANOTHER order's 23-digit code (OTHER) ⇒ not the ticket's order ⇒ ask, no RSA."""
    out = run_gate([M1_RAW])
    assert out["classes"] == ["other_order"] and out["verdict"] == "clear" and out["lookup"] == [] and out["lookup_code"] == []
    assert out["other_code"] == OTHER and out["image_check"] == "Ảnh là của đơn khác ticket" and out["note"] == ""
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OTHER_SENTENCE.format(code=OTHER, so=SO)
    assert out["class_summary"] == "0.png: đơn khác với ticket"


def test_popup_with_pay_core_code_passes_as_error():
    out = run_gate([FIX["m2_popup_error"]])
    assert out["classes"] == ["err"] and out["verdict"] == "pass" and out["lookup"] == [{"order_code": SO}]


def test_refusal_is_unsure_so_it_asks_again():
    """#2927: an image the AI refused to read never makes the gate pass; the requester is told the file could not be read."""
    out = run_gate([FIX["m3_refusal"]])
    assert out["classes"] == ["refused"] and out["verdict"] == "clear" and out["lookup"] == [] and out["note"] == ""
    assert out["reply_body"] == "Dear anh/chị [~abc], Ảnh 0.png chưa đọc được nội dung. " + ASK


def test_other_list_screen_without_so_is_also_clear():
    assert run_gate([FIX["m4_list_screen"]])["classes"] == ["clear"]


def test_ticket_so_on_the_image_without_an_error_message_is_blocked():
    """Owner rule 2026-12-08: the ticket's own order screen with no error message is NOT a reason to look up RSA."""
    out = run_gate([M1_RAW], order_code=OTHER, original_lookup=[{"order_code": OTHER}])
    assert out["classes"] == ["so_noerr"] and out["verdict"] == "clear" and out["lookup"] == []
    assert out["reply_body"] == "Dear anh/chị [~abc], " + SO_NOERR_SENTENCE.format(so=OTHER)
    assert out["other_code"] == "" and "Ảnh đang là đơn" not in out["reply_body"]  # only `clear` images name another order


def test_so_split_across_lines_is_unsure_so_it_asks_again():
    text = "Mã đơn\n5800202597\n1796269622205\n"
    out = run_gate([M1 + "\n" + text])
    assert out["classes"] == ["so_uncertain"] and out["verdict"] == "clear" and out["lookup"] == [] and out["note"] == ""
    assert out["class_summary"] == "0.png: dãy số gần mã đơn" and out["reply_body"].endswith(OWNER_SENTENCE.format(so=SO))


@pytest.mark.parametrize("token,cls", [
    ("9622205", "so_noerr"), ("69622205", "so_noerr"), ("269622205", "so_noerr"),  # the exact 7/8/9-digit suffix
    ("9622215", "so_uncertain"), ("622205", "so_uncertain"), ("9622305", "so_uncertain"),  # Hamming 1 / 6 digits ⇒ only near
    ("9633305", "clear")])
def test_suffix_token_exact_blocks_hamming_one_is_unsure(token, cls):
    text = M1.replace("4868436", token)
    out = run_gate([text], order_code=SO)
    assert out["classes"] == [cls]
    assert out["verdict"] == "clear" and out["lookup"] == []  # #2927: a near-match (so_uncertain) asks too


def test_nfd_text_is_unconfirmed_so_it_asks_again():
    nfd = unicodedata.normalize("NFD", M1)
    assert run_gate([nfd])["classes"] == ["unconfirmed"] and run_gate([nfd])["verdict"] == "clear"


def test_unreadable_images_ask_again_naming_the_file():
    out = run_gate(["<!-- page: 1 -->\n\nabc"])
    assert out["classes"] == ["unread"] and out["verdict"] == "clear" and out["note"] == ""
    assert out["reply_body"] == "Dear anh/chị [~abc], Ảnh 0.png chưa đọc được nội dung. " + ASK


# ── caps: never raise, never block a big input ────────────────────────────────────────────────────


@pytest.mark.parametrize("name,text", [
    ("300 numeric lines", "\n".join(f"{i} 123456789012 4567890123456 98765" for i in range(299))),
    ("301 lines", "\n".join(f"dòng {i} chữ" for i in range(301))),
    ("11k chars", "chữ " * 2800),
    ("long line", "x" * 2100),
])
def test_caps_never_raise_and_never_pass(name, text):
    """#2927: a big input is never an error image: it never raises, never reaches RSA, and the requester is asked."""
    out = run_gate([text])
    assert out["verdict"] == "clear" and out["lookup"] == []
    if name != "300 numeric lines":
        assert out["classes"] == ["unread"]


# ── several images, other media, prerequisite ─────────────────────────────────────────────────────


def test_one_passing_image_is_enough():
    assert _verdict(M1, FIX["m2_popup_error"]) == "pass"


def test_two_clear_images_block():
    assert _verdict(M1, FIX["m4_list_screen"]) == "clear"


def test_clear_plus_refused_asks_again_naming_the_refused_file():
    out = run_gate([M1, FIX["m3_refusal"]])
    assert out["verdict"] == "clear" and out["reply_body"] == "Dear anh/chị [~abc], " + OWNER_SENTENCE.format(so=SO).replace(
        ". " + ASK, ". Ảnh 1.png chưa đọc được nội dung. " + ASK)


@pytest.mark.parametrize("kw,needle", [
    ({"clips": ["a.mp4"]}, "Clip a.mp4 chưa xem được."),
    ({"not_read": [{"file": "x.heic", "why": "HEIC"}]}, "Ảnh x.heic chưa đọc được nội dung."),
    ({"fetch_failed": [{"file": "z.png", "why": "tải lỗi"}]}, "Ảnh z.png chưa đọc được nội dung."),
    ({"images_over": 1}, "chưa thấy thông báo lỗi của đơn"),
])
def test_other_media_problem_asks_again_naming_it(kw, needle):
    """#2927: a clip / HEIC / failed download / too many images next to a clear image: no RSA, the requester is told which file."""
    out = run_gate([M1], **kw)
    assert out["verdict"] == "clear" and out["lookup"] == [] and out["note"] == "" and needle in out["reply_body"]


def test_no_readable_image_asks_again():
    out = run_gate([])
    assert out["verdict"] == "clear" and out["lookup"] == [] and out["reply_body"] == "Dear anh/chị [~abc], " + OWNER_SENTENCE.format(so=SO)


def test_prerequisite_missing_never_blocks():
    out = run_gate([M1], go=0)
    assert out["verdict"] == "prerequisite" and out["image_check"] == ""


def test_error_image_with_other_pay_core_code_notes_the_difference():
    out = run_gate([FIX["m2_popup_error"]], summary="Pay_Core.00901", description="")
    assert out["verdict"] == "pass" and "mã lỗi trên ảnh khác mã lỗi trên ticket (PAY_CORE.00901)" in out["note"]


# ── vision fields can only ADD err / unsure, never clear ──────────────────────────────────────────


def _ex(**fields):
    base = _ran(1)[0]["extraction"]
    data = {**base["data"], **{k: v[0] for k, v in fields.items()}}
    ev = {**base["evidence"], **{k: {"status": v[1]} for k, v in fields.items()}}
    return [{"extraction": {**base, "data": data, "evidence": ev}}]


def test_vision_verified_error_makes_err():
    out = run_gate([M1], ex=_ex(error_message=("Lỗi thanh toán", "verified")))
    assert out["classes"] == ["err"]


def test_vision_unverified_error_is_unsure_so_it_asks_again():
    out = run_gate([M1], ex=_ex(error_code=("X_Y.1234", "unverified")))
    assert out["classes"] == ["weak"] and out["verdict"] == "clear" and out["lookup"] == []


def test_vision_verified_order_code_is_the_ticket_so():
    """The OCR has no SO, the vision read verified the SO (or its exact 7-digit suffix) ⇒ the ticket's own screen."""
    out = run_gate([M1], ex=_ex(order_code=(SO, "verified")))
    assert out["classes"] == ["so_noerr"] and out["verdict"] == "clear"
    out = run_gate([M1], ex=_ex(order_code=("9622205", "verified")))
    assert out["classes"] == ["so_noerr"]
    for code, st in (("9622215", "verified"), ("9622205", "unverified"), ("622205", "verified")):
        assert run_gate([M1], ex=_ex(order_code=(code, st)))["classes"] == ["clear"], (code, st)


def test_vision_never_turns_a_refusal_into_a_pass():
    out = run_gate([FIX["m3_refusal"]], ex=_ex(order_code=("", "verified")))
    assert out["classes"] == ["refused"] and out["verdict"] == "clear"


# ── P1: clear needs the vision read of THAT picture (the second reader of a list screen) ──────────────


@pytest.mark.parametrize("ex", [[], None, ["x", None, 5], {"a": 1}, [{"extraction": {}}], [{"extraction": {"evidence": {}}}]])
def test_clear_needs_the_vision_read_of_the_picture(ex):
    out = run_gate([M1], ex=ex)
    assert out["classes"] == ["unconfirmed"] and out["verdict"] == "clear" and out["lookup"] == []  # #2927: asks, no RSA
    assert out["class_summary"] == "0.png: chưa nhận ra màn hình"


def test_vision_of_another_picture_does_not_clear_this_one():
    out = run_gate([M1, FIX["m4_list_screen"]], ex=_ran(1))  # second picture has no vision row
    assert out["classes"] == ["clear", "unconfirmed"] and out["verdict"] == "clear"


def test_list_screen_with_a_verified_vision_error_is_not_blocked():
    """The lexicon is blind to wording it does not know; the vision error fields are the second detector."""
    text = M1 + "\nKhông thực hiện được thao tác"
    assert run_gate([text])["classes"] == ["clear"]  # the lexicon alone cannot see it
    assert run_gate([text], ex=_ex(error_message=("Không thực hiện được thao tác", "verified")))["classes"] == ["err"]
    assert run_gate([text], ex=_ex(error_message=("Không thực hiện được thao tác", "unverified")))["classes"] == ["weak"]


@pytest.mark.parametrize("w,h,cls", [("600", "400", "unread"), ("abc", "xyz", "unread"), (None, None, "clear"),
                                     ("1920", "1080", "clear"), (1920.5, 700.2, "clear")])
def test_odd_image_size_never_raises(w, h, cls):
    ex = _ran(1)
    ex[0]["extraction"]["image"] = {"width": w, "height": h}
    assert run_gate([M1], ex=ex)["classes"] == [cls]


def test_odd_vision_shapes_never_raise():
    for ex in ("[]", 5, {"extraction": 1}, [[]], [1, 2], [{"extraction": [1]}], [{"extraction": {"image": 3}}],
               [{"extraction": {"data": "x", "evidence": "y"}}]):
        assert run_gate([M1], ex=ex)["verdict"] == "clear"  # #2927: unreadable vision ⇒ unconfirmed ⇒ asks


# ── #2842: an error image is REQUIRED (design v5 / v5.1 / pass-2) ──────────────────────────────────


def _real(*which) -> dict:
    """The gate on the real, PII-scrubbed OCR + vision read of VADS-35243 (images 0-2 = RSA order screen, 3 = screenshot)."""
    idx = which or range(4)
    return run_gate([REAL["reads"][i]["raw"] for i in idx], ex=[REAL["vision"][i] for i in idx], order_code=SO_35243,
                    original_lookup=[{"order_code": SO_35243}], summary="Lỗi hoàn tất", description="")


def test_vads_35243_real_images_ask_for_the_error_image_and_never_reach_rsa():
    """Incident run_9b3bcbba19aa488c: 3 order screens of the ticket's SO + 1 list screen, no error image ⇒ it was pushed to PL."""
    out = _real()
    assert out["classes"] == ["so_noerr", "so_noerr", "so_noerr", "clear"]
    assert out["verdict"] == "clear" and out["lookup"] == [] and out["note"] == ""
    assert out["other_code"] == ""  # the phone-shaped 11-digit cell of the screenshot is not an order code
    assert out["reply_body"] == "Dear anh/chị [~abc], " + SO_NOERR_SENTENCE.format(so=SO_35243)
    assert "Ảnh đang là đơn" not in out["reply_body"] and "09000000001" not in out["reply_body"]


def test_vads_35243_screenshot_header_short_code_is_never_cited():
    """B1 of the same ticket said «Ảnh đang là đơn 3758213» (a 7-digit short code): no 7-digit fallback any more."""
    out = _real(3)
    assert out["classes"] == ["clear"] and out["other_code"] == ""
    assert "3758213" not in out["reply_body"] and out["reply_body"].startswith("Dear anh/chị [~abc], Ảnh đính kèm chưa thấy")
    assert "Ảnh đang là đơn" not in out["reply_body"]


def test_vads_35243_one_order_screen_alone_is_so_noerr():
    out = _real(0)
    assert out["classes"] == ["so_noerr"] and out["verdict"] == "clear"
    assert out["t_weak_lex"] == [0] and out["t_piece"] == [0] and out["t_so_exact"] == [1] and out["t_so_near"] == [1]


def test_so_on_one_line_with_vision_is_so_noerr_not_weak():
    """P1-1: the 8-char SO piece sits in every line that prints the SO; it must not make the image `weak`."""
    out = run_gate([M1 + SO_LINE])
    assert out["classes"] == ["so_noerr"] and out["t_piece"] == [1] and out["t_weak_lex"] == [0] and out["verdict"] == "clear"


def test_so_image_plus_error_image_passes_to_rsa():
    out = run_gate([M1 + SO_LINE, FIX["m2_popup_error"]])
    assert out["classes"] == ["so_noerr", "err"] and out["verdict"] == "pass" and out["lookup"] == [{"order_code": SO}]


def test_error_and_so_on_the_same_image_is_err():
    out = run_gate([FIX["m2_popup_error"] + SO_LINE])
    assert out["classes"] == ["err"] and out["verdict"] == "pass"


def test_so_noerr_plus_a_refused_image_asks_again():
    out = run_gate([M1 + SO_LINE, FIX["m3_refusal"]])
    assert out["classes"] == ["so_noerr", "refused"] and out["verdict"] == "clear" and out["note"] == ""
    assert "Ảnh 1.png chưa đọc được nội dung." in out["reply_body"]


def test_so_noerr_plus_an_unconfirmed_image_asks_again():
    out = run_gate([M1 + SO_LINE, FIX["m4_list_screen"]], ex=_ran(1))  # no vision row for picture 2
    assert out["classes"] == ["so_noerr", "unconfirmed"] and out["verdict"] == "clear"
    assert out["class_summary"].endswith("1.png: chưa nhận ra màn hình")


def test_so_noerr_plus_an_unreadable_image_asks_again():
    out = run_gate([M1 + SO_LINE, "<!-- page: 1 -->\n\nabc"])
    assert out["classes"] == ["so_noerr", "unread"] and out["verdict"] == "clear" and "Ảnh 1.png chưa đọc được nội dung." in out["reply_body"]


@pytest.mark.parametrize("kw", [{"clips": ["a.mp4"]}, {"not_read": [{"file": "x.heic", "why": "HEIC"}]}, {"images_over": 1}])
def test_so_noerr_plus_other_media_asks_again(kw):
    out = run_gate([M1 + SO_LINE], **kw)
    assert out["classes"] == ["so_noerr"] and out["verdict"] == "clear" and out["lookup"] == []


@pytest.mark.parametrize("ex", [[], None, [{"extraction": {}}]])
def test_so_image_without_a_vision_read_is_unconfirmed_never_so_noerr(ex):
    out = run_gate([M1 + SO_LINE], ex=ex)
    assert out["classes"] == ["unconfirmed"] and out["verdict"] == "clear" and out["lookup"] == []  # #2927: asks, no RSA
    assert out["class_summary"] == "0.png: chưa nhận ra màn hình"


def test_so_image_with_a_verified_vision_error_is_err():
    out = run_gate([M1 + SO_LINE], ex=_ex(error_message=("Lỗi thanh toán", "verified")))
    assert out["classes"] == ["err"] and out["verdict"] == "pass"


def test_so_image_with_an_unverified_vision_error_or_a_warning_word_is_weak_and_asks_again():
    out = run_gate([M1 + SO_LINE], ex=_ex(error_code=("X_Y.1234", "unverified")))
    assert out["classes"] == ["weak"] and out["verdict"] == "clear"
    out = run_gate([M1 + SO_LINE + "Hết hạn\n"])
    assert out["classes"] == ["weak"] and out["verdict"] == "clear" and out["class_summary"] == "0.png: chữ giống thông báo lỗi"


def test_a_near_so_alone_asks_again():
    out = run_gate([M1.replace("4868436", "9622215")])
    assert out["classes"] == ["so_uncertain"] and out["verdict"] == "clear" and out["class_summary"] == "0.png: dãy số gần mã đơn"


def test_mixed_so_noerr_and_clear_uses_the_so_noerr_sentence():
    """Pass-2 P3: the two owner variants never mix (so_noerr wins over clear); a clear image names no other order any more (#2915)."""
    out = run_gate([M1, M1 + SO_LINE])
    assert out["classes"] == ["clear", "so_noerr"] and out["verdict"] == "clear" and out["other_code"] == ""
    assert out["reply_body"] == "Dear anh/chị [~abc], " + SO_NOERR_SENTENCE.format(so=SO)


def test_other_order_beats_so_noerr_in_the_same_ticket():
    """#2915 (owner decision): ONE image of another order is enough to ask, even when a second image is the ticket's own screen."""
    out = run_gate([M1_RAW, M1 + SO_LINE])
    assert out["classes"] == ["other_order", "so_noerr"] and out["verdict"] == "clear" and out["lookup"] == []
    assert out["reply_body"] == "Dear anh/chị [~abc], " + OTHER_SENTENCE.format(code=OTHER, so=SO)


def test_other_code_is_the_one_code_of_the_other_order_images():
    """`other_code` (one source, #2915): only `other_order` images feed it; S1 (RSA header) first, else the one S2 run; two ⇒ ''."""
    assert run_gate([M1_RAW])["other_code"] == OTHER
    assert run_gate([M1_RAW + "\n| Điện thoại | 09000000001 |\n| Mã | 3758213 |"])["other_code"] == OTHER  # phone / 7-digit cells are no code
    assert run_gate([M1_RAW.replace(OTHER, "58002335501796624868")])["other_code"] == "58002335501796624868"  # 20 digits is a run
    assert run_gate([M1_RAW.replace(OTHER, "5800233550179662486")])["classes"] == ["clear"]  # 19 digits is not
    out = run_gate([M1_RAW + "\n58002335501796624868999"])  # two distinct runs on one image
    assert out["classes"] == ["other_order"] and out["other_code"] == "" and out["reply_body"].endswith(NO_CODE_SENTENCE.format(so=SO))
    assert run_gate([M1_RAW + "\n" + OTHER])["other_code"] == OTHER  # the same twice is one
    assert run_gate([M1_RAW, M1_RAW])["other_code"] == OTHER  # the same code on two images is one
    assert run_gate([M1_RAW, M1_RAW.replace(OTHER, "58002335501796624868999")])["other_code"] == ""  # two orders ⇒ none


def test_gate_has_no_seven_digit_short_code_derivation():
    names = {d["as"] for d in _derivations()}
    assert not names & {"short_code_re", "f_short", "short_codes", "other_pool", "t_so", "t_weak"}
    assert {"t_so_exact", "t_so_near", "t_weak_lex", "t_piece", "so_suffix_re", "f_suffix"} <= names


def test_epic_vads_8214_on_the_two_inc111_vads_rows():
    """Part B (design-v5-epic): the Epic Link comes from ams_w2_conclusions (W2), one source, overlay AND finished pack."""
    ov = json.loads((_PACKS / "authoring" / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    fin = _pack()
    tables = [next(t for t in ov["pack"]["tables"] if t["name"] == "ams_w2_conclusions"),
              next(t for t in fin["tables"] if t["name"] == "ams_w2_conclusions")]
    for t in tables:
        assert t["version"] == "1.59.0"
        rows = [r for r in t["rows"] if r["use_case"] == "INC-11.1" and r["project"] == "VADS"]
        assert {r["conclusion"] for r in rows} == {"payment_recorded", "payment_not_recorded"}
        assert [r["epic"] for r in rows] == ["VADS-8214", "VADS-8214"]
        assert all(r["epic"] == "" for r in t["rows"] if r["use_case"] == "INC-11.1" and r["project"] != "VADS")
    hand = next(s for s in _wf(fin, INC11)["definition"]["steps"] if s["id"] == "s03c_handoff")
    assert hand["params"]["handoff_inputs"]["epic"] == "${s03b_conclusion.rows_mapped.0.epic?}"


# ── #2915 helpers shared with test_ams_2915_inc11_other_order.py and the mutation matrix below
def _two_edits(so: str, *idx: int) -> str:
    """The SO with the digits at the given positions misread (a repeated / single position = one edit)."""
    sub = {c: str((int(c) + 3) % 10) for c in "0123456789"}
    return "".join(sub[ch] if k in idx else ch for k, ch in enumerate(so))

_HEAD = "<!-- page: 1 -->\n{line}\nKHÁCH TIÊM\nChi tiết sản phẩm | Ghi chú đơn\n" + "Dòng chữ bình thường " * 5 + "\n"


# ── regex patterns stay under the engine's 200-char pattern cap (above it regex_match is silently False) ──


@pytest.mark.parametrize("so", [SO, "A" * 64, "VAC-MOCK-1101", "9" * 40, "x1" * 40])
def test_every_gate_regex_pattern_fits_the_200_char_cap(so):
    out = run_gate([M1], order_code=so)
    patterns = [v for k, v in out.items() if k.endswith("_re") and isinstance(v, str)]
    patterns += [p for k in ("piece_res", "near_res") for p in out[k]]
    assert len(patterns) >= 10
    assert max(len(p) for p in patterns) <= 200, sorted(len(p) for p in patterns)[-3:]


# ── W1-04 accepts the gate's reply_body as is ─────────────────────────────────────────────────────


def test_w1_04_reply_check_is_ready_on_the_gate_reply_body():
    w1 = json.loads((_PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    step = next(s for s in next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_04")["definition"]["steps"]
                if s["id"] == "s01b_reply_check")
    gate = run_gate([M1])
    handoff = _steps(_pack())["s00e_image_reply"]["params"]["handoff_inputs"]
    row = {"issue_key": "VADS-1", "result": "", "cause": "", "requester_action": "", "greeting": "", "keep_status": handoff["keep_status"], "reply_body": gate["reply_body"]}
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    assert col["ready"] == 1 and col["keep_status_run"] is True and col["leaks"] == [] and col["missing"] == []
    assert col["reply_text"] == gate["reply_body"]


# ── structure of the pack: one reader, one SO source, one place for the lexicons ──────────────────


def test_versions_and_strategy():
    pack = _pack()
    assert _wf(pack, INC11)["version"] == "2.14.0" and pack["pack_version"] == "0.7.111"  # 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.59: INC-11.1 many orders (#3018); 0.7.53: SR-23.2 promo log (#2912)
    assert _wf(pack, INC11)["definition"]["mcp_server_strategies"]["jira-files"] == "skill_owner_secret"


def test_inc031_is_byte_identical():
    wf = _wf(_pack(), INC03)
    assert hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode()).hexdigest() == INC03_SHA


def test_every_gate_expression_fits_the_engine_limit():
    assert all(len(d["expr"]) < MAX_EXPRESSION_LENGTH for d in _derivations())


def test_gate_has_no_so_regex_and_uses_the_input_order_code():
    steps = _steps(_pack())  # #3018: s00d0 hands the gate one row per order; the codes are s00b's `codes` (one source)
    assert steps[GATE]["inputs"] == {"rows": "${s00d0_gate_rows.rows_derived.0.orders}"}
    assert steps["s00d0_gate_rows"]["inputs"]["rows"][0]["codes"] == "${s00b_ticket_facts.rows_derived.0.codes}"
    exprs = " ".join(d["expr"] for d in _derivations())
    assert "\\d{23}" not in exprs and "regex_findall(col['raw']" not in exprs


def test_caps_come_before_any_regex():
    names = [d["as"] for d in _derivations()]
    for cap in ("min_content", "min_long_edge", "max_chars", "max_lines", "max_line_chars", "max_ticket_chars"):
        assert cap in names
    first_use = next(i for i, d in enumerate(_derivations()) if "col['reads']" in d["expr"])
    assert all(names.index(c) < first_use for c in ("max_chars", "max_lines", "max_line_chars"))
    # the per-image size test precedes every regex_match over the OCR text of that image
    big = next(d for d in _derivations() if d["as"] == "big")["expr"]
    assert big.index("len(c['raw']) > col['max_chars']") < big.index("regex_match")


def test_lexicons_live_only_in_the_gate():
    steps = _steps(_pack())
    for sid, st in steps.items():
        if sid == GATE:
            continue
        assert "thất bại" not in json.dumps(st, ensure_ascii=False), sid


def test_block_is_a_w1_04_handoff_that_keeps_the_status():
    steps = _steps(_pack())
    s = steps["s00e_image_reply"]
    assert s["guard"] == f"({AGG}.rows_derived.0.verdict == 'clear' or {AGG}.rows_derived.0.verdict == 'mismatch') and {AGG}.rows_derived.0.same_ask != 1"  # #3152, #3352
    assert s["params"]["target_workflow"] == "wf_ams_w1_04" and s["params"]["allowed_targets"] == ["wf_ams_w1_04"]
    hi = s["params"]["handoff_inputs"]
    assert hi["keep_status"] is True and hi["reply_body"] == "${" + AGG + ".rows_derived.0.reply_body}"
    assert steps["s01a_get_vaccine_order_by_ticket"]["for_each"]["over"] == "${" + AGG + ".rows_derived.0.lookup}"
    assert AGG in steps["s01a_get_vaccine_order_by_ticket"]["depends_on"]


def test_note_goes_only_to_a_result_steps_row_never_to_ticket_note():
    wf = _wf(_pack(), INC11)["definition"]
    row = next(r for r in wf["result_steps"] if r["step"] == AGG)
    assert row["columns_only"] is True  # no raw OCR / regex / helper column on the Monitor card
    assert row["columns"] == ["verdict", "image_check", "class_summary", "other_code", "note"]
    derived = {d["as"] for d in _steps(_pack())[AGG]["params"]["derivations"]}
    assert set(row["columns"]) <= derived and set(row["labels"]) == set(row["columns"])
    note = f"{AGG}.rows_derived.0.note"
    for sid, st in _steps(_pack()).items():
        if sid != AGG:
            assert note not in json.dumps(st, ensure_ascii=False), sid


def test_run_summary_table_of_the_gate_has_exactly_the_declared_columns():
    from services.runtime.run_result_tables import _ordered_columns

    wf = _wf(_pack(), INC11)["definition"]
    from services.tests._ams_3018_gate import aggregate, gate_rows

    row = next(r for r in wf["result_steps"] if r["step"] == AGG)
    out = aggregate(gate_rows([M1], [SO]))
    assert _ordered_columns(AGG, list(out), row["columns"], True) == row["columns"]
    assert "f0" in out and "f0" not in row["columns"]


def test_reader_steps_are_copies_of_inc031():
    """ONE reader: s02a/s02b are INC-03.1's with only the upstream step renamed; s02c differs by the listed deltas."""
    pack = _pack()
    a, b = _steps(pack, INC11), _steps(pack, INC03)

    def norm(step):
        return json.loads(json.dumps(step, ensure_ascii=False).replace("s00b_ticket_facts", "s00c_image_candidates"))

    for sid in ("s02a_jira_get_attachment", "s02b_image_ocr"):
        x, y = norm(a[sid]), norm(b[sid])
        x.pop("depends_on", None), y.pop("depends_on", None), x.pop("source_ref", None), y.pop("source_ref", None)
        assert x == y, sid
    x, y = norm(a["s02c_image_text"]), norm(b["s02c_image_text"])
    dx = {d["as"]: d["expr"] for d in x["params"]["derivations"]}
    dy = {d["as"]: d["expr"] for d in y["params"]["derivations"]}
    assert set(dy) - set(dx) == {"code_near_edits", "code_near_min", "code_near_max", "code_len", "code_near_strip",
                                 "code_near_scan", "code_near_run", "code_near_bare", "ticket_codes", "near",
                                 "near_items", "near_count"} & set(dy)
    assert not set(dx) - set(dy)
    changed = {k for k in dx if dx[k] != dy[k]}
    assert changed == {"image_texts"} and "'raw':" in dx["image_texts"] and "'raw':" not in dy["image_texts"]


def test_vision_fields_are_cross_checked():
    fields = {f["name"]: f for f in _steps(_pack())["s02d_image_fields"]["params"]["fields"]}
    assert {"order_code", "error_code", "error_message"} <= set(fields)
    assert all(f["cross_check"] is True for f in fields.values())


# ── mutations: every rule of the gate is pinned (each must turn the matrix red) ───────────────────


def _mutated(name: str, old: str, new: str) -> dict:
    pack = copy.deepcopy(_pack())
    for d in _derivations(pack):
        if d["as"] == name:
            assert old in d["expr"], (name, old)
            d["expr"] = d["expr"].replace(old, new)
            return pack
    raise AssertionError(name)


def _matrix(pack: dict) -> list:
    m1, m2, m3, m1_raw = M1, FIX["m2_popup_error"], FIX["m3_refusal"], M1_RAW
    runs = [run_gate([t], pack=pack) for t in (m1, m2, m3, FIX["m4_list_screen"], unicodedata.normalize("NFD", m1))]
    runs.append(run_gate([m1_raw], order_code=OTHER, pack=pack))
    for tok in ("622205", "9622215", "9622305", "9622205", "69622205"):
        runs.append(run_gate([m1.replace("4868436", tok)], pack=pack))
    runs.append(run_gate([m1], ex=_ex(error_message=("Lỗi", "verified")), pack=pack))
    runs.append(run_gate([m1], ex=_ex(error_code=("A_B.1234", "unverified")), pack=pack))
    runs.append(run_gate([m1], ex=_ex(order_code=(SO, "verified")), pack=pack))
    runs.append(run_gate([m1], ex=_ex(order_code=("9622205", "verified")), pack=pack))
    runs.append(run_gate([m1, m3], pack=pack))
    runs.append(run_gate([m1, FIX["m4_list_screen"]], pack=pack))
    runs.append(run_gate([m1 + "\nPay Core"], pack=pack))
    runs.append(run_gate([m1 + "\nCó lỗi xảy ra"], pack=pack))
    runs.append(run_gate([m1.replace("Mã phiếu", "Ma p")], pack=pack))
    runs.append(run_gate([m1.replace("Mã đơn", "Ma d").replace("Danh sách đơn hàng", "Xx")], pack=pack))
    runs.append(run_gate([m1], clips=["a.mp4"], pack=pack))
    runs.append(run_gate([m1], ex=[], pack=pack))
    # #2842: the ticket's own screen, the error-image requirement, the SO-without-vision / piece-split / short-code rules
    runs.append(run_gate([m1 + SO_LINE], pack=pack))
    runs.append(run_gate([m1 + SO_LINE], ex=[], pack=pack))
    runs.append(run_gate([m1 + SO_LINE, m2], pack=pack))
    runs.append(run_gate([m1, m1 + SO_LINE], pack=pack))
    runs.append(run_gate([m1 + SO_LINE + "Hết hạn\n"], pack=pack))
    runs.append(run_gate([m2 + "\nHết hạn"], pack=pack))
    runs.append(run_gate([m1 + "\nMã đơn\n5800202597\n1796269622205\n"], pack=pack))
    runs.append(run_gate([m1 + "\n| Điện thoại | 09000000001 |"], pack=pack))
    runs.append(run_gate([REAL["reads"][i]["raw"] for i in range(4)], ex=list(REAL["vision"]), order_code=SO_35243, pack=pack))
    runs.append(run_gate([REAL["reads"][3]["raw"]], ex=[REAL["vision"][3]], order_code=SO_35243, pack=pack))
    # #2915: another order's screens (S1 header read by both readers, S2 long run), the tolerance edges, the guards
    so_b, so_c = SO_B9CB, SO_3D11
    runs.append(run_gate([m1_raw], pack=pack))
    runs.append(run_gate([m1_raw, m2], pack=pack))
    runs.append(run_gate([m1_raw + "\nPay_Core.00907\n"], pack=pack))
    runs.append(run_gate([m1_raw, m1 + SO_LINE], pack=pack))
    runs.append(run_gate([m1_raw], go=1, order_code="VAC-MOCK-1101", pack=pack))
    runs.append(run_gate([m1_raw], order_code="x" + SO, pack=pack))
    runs.append(run_gate([m1_raw.replace(OTHER, "69002335501796624868436")], pack=pack))
    runs.append(run_gate([m1_raw, m1_raw.replace(OTHER, "58002335501796624868999")], pack=pack))
    runs.append(run_gate([m1_raw + "\n58002335501796624868999"], pack=pack))
    runs.append(run_gate([m1_raw], clips=["a.mp4"], pack=pack))
    for so in (so_b, so_c, SO_35243):
        runs.append(run_gate([R84["reads"][i]["raw"] for i in (0, 1)], ex=list(R84["vision"]), order_code=so, pack=pack))
        runs.append(run_gate([R84["reads"][i]["raw"] for i in (0, 1)], ex=[], order_code=so, pack=pack))
    for variant in (SO_35243[:9] + SO_35243[10:], SO_35243[:9] + "7" + SO_35243[9:], _two_edits(SO_35243, 12, 12),
                    _two_edits(SO_35243, 3, 20), _two_edits(SO_35243, 7, 15), _two_edits(SO_35243, 7, 7)):
        img = R84["reads"][1]["raw"].replace("5800210081796717566770", variant)
        runs.append(run_gate([img], ex=[R84["vision"][1]], order_code=SO_35243, pack=pack))
    wrong = SO_35243[:-1] + "1"
    runs.append(run_gate([REAL["reads"][i]["raw"] for i in range(4)], ex=list(REAL["vision"]), order_code=wrong, pack=pack))
    shot = copy.deepcopy(REAL["vision"][3])
    shot["extraction"]["data"]["order_code"] = "3758213"
    shot["extraction"]["evidence"]["order_code"] = {"status": "verified", "source_span": {"quote": "3758213", "start": 0, "end": 7}}
    runs.append(run_gate([REAL["reads"][3]["raw"]], ex=[shot], order_code=wrong, pack=pack))
    runs.append(run_gate([m2], ex=_ex(order_code=("8057804", "verified")), pack=pack))
    # P2-2: two far OCR errors on the ticket's own run (last 7 digits intact) / one suffix digit differs / two suffix digits differ
    for variant in (_two_edits(SO_35243, 5, 14), _two_edits(SO_35243, 8, 16), _two_edits(SO_35243, 3, 12), _two_edits(SO_35243, 10, 18),
                    _two_edits(SO_35243, 7, 15, 18), _two_edits(SO_35243, 7, 15, 18, 21), _two_edits(SO_35243, 3, 19, 21)):
        img = R84["reads"][1]["raw"].replace("5800210081796717566770", variant)
        runs.append(run_gate([img], ex=[R84["vision"][1]], order_code=SO_35243, pack=pack))
    # P2-1: a phone shape verified as the order code is not cited; 7-8 digit codes with a leading 0 are still S1
    for code in ("090830101", "012345678", "0756677", "07566770", "756677099"):
        runs.append(run_gate([_HEAD.format(line=code + " Hoàn tất")], ex=_ex(order_code=(code, "verified")), pack=pack))
    runs.append(run_gate([m1 + "\n09808301301\n09000000001\n090000001\n"], pack=pack))
    # S1/S2 edge runs: «prints the SO» only by the vision read, unverified / phone / short-SO header, a refused or unread image of another order
    head = "<!-- page: 1 -->\n9999999 Hoàn tất\nKHÁCH TIÊM\nChi tiết sản phẩm | Ghi chú đơn\n"
    runs.append(run_gate([head], ex=_ex(order_code=("9999999", "verified")), pack=pack))
    runs.append(run_gate([head], ex=_ex(order_code=("9999999", "unverified")), pack=pack))
    runs.append(run_gate([head.replace("9999999", "09808301301")], ex=_ex(order_code=("09808301301", "verified")), pack=pack))
    runs.append(run_gate([head.replace("9999999", "75667709912")], ex=_ex(order_code=("75667709912", "verified")), pack=pack))  # >9 digits, no leading 0: the length cap alone
    runs.append(run_gate([head.replace("9999999 Hoàn tất", "| Mã đơn | 9999999 |")], ex=_ex(order_code=("9999999", "verified")), pack=pack))
    runs.append(run_gate([head], ex=_ex(order_code=("9999999", "verified")), order_code="123456", pack=pack))
    runs.append(run_gate([m1_raw], ex=_ex(order_code=("9622205", "verified")), pack=pack))  # the vision read alone proves the SO
    runs.append(run_gate([m1_raw + "\n" + "x" * 2100], pack=pack))
    runs.append(run_gate([m3 + "\n" + OTHER], pack=pack))
    runs.append(run_gate([m3 + "\n7566770 Hoàn tất\n", m1_raw], ex=[_ex(order_code=("7566770", "verified"))[0], _ran(1)[0]], pack=pack))
    # #2927: files we could not read are named; «chưa thấy thông báo lỗi» only about an image we read; the fallback sentence
    blurry = [{"file": "b.png", "why": "mờ"}]
    runs.append(run_gate([m1], ocr_unread=blurry, pack=pack))
    runs.append(run_gate([m1 + SO_LINE], ocr_unread=blurry, pack=pack))
    runs.append(run_gate([], ocr_unread=blurry, pack=pack))
    runs.append(run_gate([], clips=["a.mp4"], pack=pack))
    runs.append(run_gate([], pack=pack))
    runs.append(run_gate([m3], pack=pack))
    runs.append(run_gate(["<!-- page: 1 -->\n\nabc"], pack=pack))
    runs.append(run_gate([m2], ocr_unread=blurry, clips=["a.mp4"], pack=pack))  # an error image next to unread files still passes
    runs.append(run_gate([m1 + SO_LINE, m2], ex=[], pack=pack))  # pass + a note about the OTHER (unconfirmed, SO printed) image
    return [(r["classes"], r["verdict"], r["note"], r["reply_body"], r["other_code"], r["class_summary"], r["image_check"]) for r in runs]


_MUTATIONS = [
    ("strong_a_re", r"pay[ _.\\-]*core", "zzzz"),
    ("strong_a_re", "(?<!xin )lỗi", "zzzz"),
    ("screen_re", "danh sách đơn hàng", "zzzz"),
    ("refusal_re", "(tôi|i)", "(zzzz)"),
    ("f_near_0", "regex_match(l, col['near_res'][0])", "0"),
    ("f_near_1", "regex_match(l, col['near_res'][1])", "0"),
    ("f_suf_m", "regex_match(l, sre)", "0"),  # #3228: one matcher for the own order and the siblings
    ("m_suf", "range(col['suffix_exact_min'], col['suffix_exact_max'] + 1)", "range(col['suffix_exact_min'], col['suffix_exact_min'])"),
    ("t_hit_m", "or any(fs[s:e])", ""),
    ("t_hit_m", "1 if any(fm[s:e]) or", "1 if"),
    ("t_hit_m", "or (v['code_st'] == 'verified'", "or (0 and v['code_st'] == 'verified'"),
    ("t_so_near", "or any(col['f_near_1'][s:e])", ""),
    ("t_err", "or v['err_ver'] == 1", ""),
    ("t_weak_lex", "or v['err_unv'] == 1", ""),
    ("t_piece", "any(col['f_piece_0'][s:e]) or any(col['f_piece_1'][s:e])", "0"),
    ("classes", "('so_noerr' if v['ran'] == 1 else 'unconfirmed')", "'so_noerr'"),
    ("classes", "'clear' if s and v['ran'] == 1 else 'unconfirmed'", "'clear'"),
    ("classes", "'clear' if s and v['ran'] == 1 else", "'clear' if s else"),
    ("classes", "'err' if e else 'weak' if w else", "'weak' if w else 'err' if e else"),
    ("classes", "'so_uncertain' if (n or p)", "'so_uncertain' if n"),
    ("vision", "'ran': 1 if", "'ran': 1 if 1 or"),
    ("has_pass", "'err' in col['classes']", "all([k == 'err' for k in col['classes']])"),
    ("review_parts", "if k not in ['so_noerr', 'err', 'clear', 'other_order', 'sibling_order']]", "if k not in ['err', 'clear', 'other_order', 'sibling_order']]"),
    ("review_parts", "'unconfirmed_so' if k == 'unconfirmed' and x == 1 else k", "k"),
    # #2927: pass ⇔ ≥1 err image (not other_order); nothing else — each rule of the verdict and of the requester sentence is pinned
    ("verdict", " or col['has_pass'] == 0 else 'pass'", " else 'pass'"),  # an image-less / unsure-only ticket passes again
    ("verdict", "'clear' if col['has_other'] == 1 or", "'clear' if 0 or"),  # other_order is not part of the verdict
    ("unread_names", "if k in ['unread', 'refused']", "if k in ['unread']"),
    ("unread_names", "(col['ocr_unread'] or []) + ", ""),
    ("fact_text", "if 'so_noerr' in col['classes']", "if 0"),
    ("fact_text", "if k not in ['unread', 'refused']", "if k not in ['unread']"),
    ("fact_text", "' chưa xem được.'", "''"),
    ("fact_text", "' ') or col['no_error_text']", "' ')"),
    ("long_code_re", "{20,}", "{10,}"),
    ("image_check", "chưa thấy thông báo lỗi", "x"),
    # #2915: every rule of `other_order` is pinned
    ("classes", "'other_order' if o else ", ""),  # drop the branch
    ("classes", "'refused' if b else 'sibling_order' if sb else 'other_order' if o else 'err' if e else", "'refused' if b else 'sibling_order' if sb else 'err' if e else 'other_order' if o else"),  # after err
    ("classes", "'unread' if a else 'refused' if b else 'sibling_order' if sb else 'other_order' if o else", "'other_order' if o else 'unread' if a else 'refused' if b else 'sibling_order' if sb else"),  # before unread / refused
    ("t_head", "if x == 0 and col['so_num'] == 1", "if col['so_num'] == 1"),  # S1 without «the image does not print the SO»
    ("t_other_runs", "if x == 0 and p == 0 else []", "if p == 0 else []"),  # S2 without «not print the SO»
    ("t_other_runs", "if x == 0 and p == 0 else []", "if x == 0 else []"),  # S2 without the 8-char piece guard (= the OCR tolerance)
    ("t_other_runs", "if x == 0 and p == 0 else []", "if x == 0 and p == 0 and 0 else []"),  # S2 never
    ("f_long_other", "c[:2] == col['so_digits'][:2]", "c[:2] == c[:2]"),  # (family) pinned below too
    # P2-2: S2 is sure only if the run's last 7 digits differ from the SO's in ≥2 positions
    ("f_long_other", " and sum([1 if p != q else 0 for p, q in zip(c[-n:], col['so_digits'][-n:])]) >= 2", ""),  # drop the suffix rule
    ("f_long_other", ") >= 2 else ''", ") >= 1 else ''"),  # one suffix digit is enough
    ("f_long_other", ") >= 2 else ''", ") >= 3 else ''"),  # three are needed
    ("f_long_other", "zip(c[-n:], col['so_digits'][-n:])", "zip(c[:n], col['so_digits'][:n])"),  # the FIRST 7 digits (the family prefix is shared)
    ("f_long_other", "for n in [col['suffix_exact_min']]", "for n in [col['suffix_exact_min'] - 3]"),  # a 4-digit suffix
    # P2-1: a token of ≥9 digits with a leading 0 is a phone shape, never an order code
    ("t_head", "(len(vc) < 9 or vc[:1] != '0') and ", ""),  # drop the rule
    ("t_head", "(len(vc) < 9 or vc[:1] != '0')", "(len(vc) < 8 or vc[:1] != '0')"),  # 8-digit codes with a leading 0 are lost
    ("t_head", "(len(vc) < 9 or vc[:1] != '0')", "(len(vc) < 10 or vc[:1] != '0')"),  # 9-digit phone shapes pass again
    ("t_head", "(len(vc) < 9 or vc[:1] != '0')", "(vc[:1] != '0')"),  # 7-8 digit codes with a leading 0 are lost
    ("t_head", "v['code_st'] == 'verified' and ", ""),  # one reader is enough
    ("t_head", "len(vc) <= col['suffix_exact_max'] and ", "len(vc) <= 11 and "),  # phones (10-11 digits) become codes
    ("t_head", "any([regex_match(l, '^\\\\s*' + vc + '(?!\\\\d)(\\\\s|$)')", "any([regex_match(l, '(?<!\\\\d)' + vc + '(?!\\\\d)')"),  # not the head of the line
    ("t_head", "col['t_so_exact']) for vc in", "[a + b - a * b for a, b in zip(col['t_so_exact'], col['t_so_near'])]) for vc in"),  # Hamming-1 = same order
    ("f_long_other", "c != '' and col['so_num'] == 1 and ", "c != '' and "),  # no numeric SO needed
    ("so_num", "col['so_compact'] == col['so_digits'] and ", ""),  # letters in the SO are compared
    ("so_num", "len(col['so_digits']) >= col['suffix_exact_max']", "len(col['so_digits']) >= 0"),  # an empty SO is compared
    ("t_other", "1 if h != '' or len(r) > 0 else 0", "1 if h != '' else 0"),  # S2 never counts
    ("t_other", "1 if h != '' or len(r) > 0 else 0", "1 if len(r) > 0 else 0"),  # S1 never counts
    ("other_seen", "col['other_heads'] if len(col['other_heads']) > 0 else col['other_runs']", "col['other_runs'] if len(col['other_runs']) > 0 else col['other_heads']"),  # S2 before S1
    ("other_code", "if len(set(col['other_seen'])) == 1 else ''", "if len(col['other_seen']) > 0 else ''"),  # two codes name the first
    ("other_heads", "if k == 'other_order' and h != ''", "if h != ''"),  # a code of a non-other image is cited
    ("has_other", "1 if 'other_order' in col['classes'] else 0", "1 if all([k == 'other_order' for k in col['classes']]) else 0"),  # all images, not one
    ("reply_body", "if col['has_other'] == 1 else col['fact_text']", "if 0 else col['fact_text']"),  # not in the reply
    ("reply_body", "Nhờ anh/chị check lại thông tin báo lỗi", "Nhờ anh/chị kiểm tra lại mã đơn trên ticket"),  # the Bước 8 sentence changed
    ("reply_body", "Nhờ anh/chị cung cấp thêm giúp AMS hình ảnh/video", "Nhờ anh/chị gửi hình ảnh"),  # the Bước 8 ask changed
    ("class_labels", "'other_order': 'đơn khác với ticket'", "'x': 'y'"),
]


@pytest.mark.parametrize("name,old,new", _MUTATIONS)
def test_mutation_turns_the_matrix_red(name, old, new):
    base = _matrix(_pack())
    if name == "image_check":  # the text is not part of the matrix: pin it directly
        assert run_gate([M1])["image_check"] == "Chưa có ảnh nào thấy thông báo lỗi của đơn"
        return
    assert _matrix(_mutated(name, old, new)) != base, (name, old)


def test_reverting_the_weak_piece_split_makes_the_so_image_weak_again():
    """P1-1 mutation: counting the 8-char SO piece as `weak` BEFORE the so_noerr test sends every SO image to pass again."""
    pack = _mutated("t_weak_lex", "or v['err_unv'] == 1",
                    "or any(col['f_piece_0'][s:e]) or any(col['f_piece_1'][s:e]) or v['err_unv'] == 1")
    out = run_gate([M1 + SO_LINE], pack=pack)
    assert out["classes"] == ["weak"]  # (#2927: weak and so_noerr both ask now; the class still names the reason in class_summary)
    assert run_gate([M1 + SO_LINE])["classes"] == ["so_noerr"]


def test_dropping_the_any_err_rule_lets_an_err_image_hide_behind_so_noerr():
    pack = _mutated("has_pass", "'err' in col['classes']", "all([k == 'err' for k in col['classes']])")
    assert run_gate([M1 + SO_LINE, FIX["m2_popup_error"]], pack=pack)["verdict"] == "clear"
