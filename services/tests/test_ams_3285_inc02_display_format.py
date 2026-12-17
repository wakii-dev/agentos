"""#3285 (spec ams-inc-02-2-aegis + ams-inc-02-1-aegis; E2E CI FADS-54099 / FADS-54048) — wf_ams_inc_02_2 1.7.4, wf_ams_inc_02_1 1.8.2.

Three defects of the ``web_display_mismatch`` conclusion, pinned on the SHIPPED expressions (real fake engine / real ``column_derive``):

1. the comment for the project team was ONE paragraph glued with spaces; it is now the owner's multi-line template
   (``Kết quả`` / ``Requester báo`` or ``Ảnh Requester gửi`` / ``Dữ liệu hệ thống`` / ``Bằng chứng`` / ``Kết luận`` / blank line /
   the transfer sentence), joined with ``\\n``, in both use cases;
2. INC-02.2 ``s02g2_case_class.sys_seen`` matched loose numbers of the WHOLE page («iPhone 16», «Xem thêm 2 ưu đãi») against the
   system value «16 GB (2 thanh 8 GB)», so a picture whose RAM cell the vision read as empty was demoted to ``empty_weak`` and the
   comment said «Chưa xác nhận bằng ảnh»; a picture now sees the system value only as the whole value or next to ITS label;
3. INC-02.1 no longer writes «Chưa đối chiếu được số tiền thanh toán với cổng thanh toán.» into the display comment.

Offline, no DB. The page text is the one read from CI run_a12c990a8c1d46ef (menu «iPhone 16», «Xem thêm 2 ưu đãi», RAM label with no value).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

from services.tests import _w4_inc022_doubles as doubles
from services.tests import test_ams_3227_inc022_display as t22
from services.tests import test_ams_3254_inc022_truncated_label as t3254
from services.tests import test_ams_3204_inc021_display as t21
from services.tests._golden_fake_engine import GoldenMocks
from services.tests.test_ams_2389_inc022_v129_comment_evidence import W102_STEPS, _render_w102

REAL_RAM = "16 GB (2 thanh 8 GB)"   # FADS-54099: the system value holds the digits of «iPhone 16» and «2 ưu đãi»
PAGE = ("Trang chủ iPhone 16 Samsung Galaxy Laptop Xem thêm 2 ưu đãi Tặng quà Chính sách bảo hành Đổi trả miễn phí "
        "Giao hàng toàn quốc Mô tả sản phẩm Đánh giá Thông số kỹ thuật Dung lượng RAM Dung lượng ổ cứng 512 GB "
        "Màn hình 14 inch Chip Apple M3 Pro")
IMG = "web-ram-trong-trang-that.png"
HEAD = "Kết quả: Màn hình Web/App hiển thị khác dữ liệu hệ thống."
CLOSING = "Nhờ team dự án {assignee} kiểm tra và xử lý giúp case này ạ."
CLOSING_AMS = CLOSING.replace("giúp case", "giúp AMS case")   # the owner wording, only in team_comment (R-6 bans «AMS + việc» in ticket_note)
CONCLUSION = "Kết luận: Lỗi hiển thị Web/App, chuyển đội dự án kiểm tra."


def _real_ram_value(monkeypatch) -> None:
    """The mock PIM says «36 GB»; the real value of FADS-54099 is «16 GB (2 thanh 8 GB)»: rewrite it in every tool answer."""
    t3254._real_template_labels(monkeypatch)
    prev = GoldenMocks.run

    def rename(o):
        if isinstance(o, dict):
            return {k: rename(v) for k, v in o.items()}
        if isinstance(o, list):
            return [rename(x) for x in o]
        return REAL_RAM if o == "36 GB" else o

    monkeypatch.setattr(GoldenMocks, "run", lambda self, server, tool, arguments, **kw: rename(prev(self, server, tool, arguments, **kw)))
    monkeypatch.setitem(doubles.IMAGES_WEB, IMG, doubles._web(PAGE, [("Dung lượng RAM", "", "yes"), *doubles._REST]))


def _case_022(monkeypatch, description: str, key: str) -> dict:
    _real_ram_value(monkeypatch)
    return t22._run([t22._case("c", description, (IMG,), key=key)], t22._pack(True))["c"]


# ── INC-02.2 ────────────────────────────────────────────────────────────────────────────────────────────────
def test_022_a_picture_with_an_empty_cell_is_proof_even_when_the_page_has_loose_numbers(monkeypatch):
    got = _case_022(monkeypatch, t22.RAM_CLAIM + ".", "FADS-98101")
    assert got["check_id"] == "web_display_mismatch"
    disp = t22._derived(got, "s02g_display_check")
    assert disp["n_image_display"] == 1, disp           # before #3285: 0 (the case was demoted to empty_weak)
    assert [x["cls"] for x in disp["img_keep"]] == ["empty_ok"]


def test_022_the_comment_is_the_multi_line_template_and_names_the_picture_as_proof(monkeypatch):
    got = _case_022(monkeypatch, t22.RAM_CLAIM + ".", "FADS-98102")
    note = t22._derived(got, "s03d_ticket_note")["ticket_note"]
    lines = note.split("\n")
    assert lines[0] == HEAD
    assert lines[1] == "Ảnh Requester gửi: ô «Dung lượng RAM» trống trên trang."
    assert lines[2].startswith("Dữ liệu hệ thống: Dung lượng RAM = " + REAL_RAM) and "(SKU " in lines[2]
    assert lines[3].startswith("Bằng chứng: ") and "Chưa xác nhận bằng ảnh" not in note
    assert lines[4:] == [CONCLUSION, "", CLOSING]
    assert " Chuyển đội dự án kiểm tra hiển thị." not in note


def test_022_a_claim_without_proof_is_the_same_template_with_its_own_words(monkeypatch):
    _real_ram_value(monkeypatch)
    case = t22._case("c", t22.RAM_CLAIM + ".", ("anh-chat-khac.png",), key="FADS-98103")
    note = t22._derived(t22._run([case], t22._pack(True))["c"], "s03d_ticket_note")["ticket_note"]
    lines = note.split("\n")
    assert lines[0] == HEAD and lines[1] == "Requester báo: ô «Dung lượng RAM» trống trên trang."
    assert lines[3] == "Bằng chứng: Chưa xác nhận bằng ảnh." and lines[-1] == CLOSING


def test_022_the_comment_keeps_its_lines_through_w1_02(monkeypatch):
    got = _case_022(monkeypatch, t22.RAM_CLAIM + ".", "FADS-98104")
    body = _render_w102(t22._derived(got, "s03d_ticket_note")["ticket_note"])
    assert body.count("\n") >= 6 and HEAD in body and CLOSING in body


# ── INC-02.1 ────────────────────────────────────────────────────────────────────────────────────────────────
def _note_021(rows_in: dict, **over) -> dict:
    facts = t21._facts(t21.REAL, **rows_in)
    args = {"display_label": facts["display_label"], "display_detail": facts["display_detail"],
            "display_block": facts["display_block"], "display_mismatch": facts["display_mismatch"],
            "display_has_image": facts["display_has_image"], "payment_unverified": facts["payment_unverified"], **over}
    return t21._note("web_display_mismatch", **args)


def test_021_the_claim_comment_is_the_multi_line_template():
    note = _note_021({"claim_rows": [t21._c("cod", 882000.0)]}, evidence_ref="")["ticket_note"]
    assert note.split("\n") == [
        HEAD,
        "Requester báo: màn hình hiện «Thanh toán khi nhận hàng 882.000đ».",
        "Dữ liệu hệ thống: Thanh toán khi nhận hàng = 0đ, đơn không thu hộ (mã đơn O-1).",
        "Bằng chứng: Chưa xác nhận bằng ảnh.", CONCLUSION, "", CLOSING]


def test_021_every_wrong_row_has_its_own_lines_and_a_picture_is_named_as_proof():
    rows = {"claim_rows": [t21._c("dep_label", True)], "image_rows": [t21._c("cod", 777000.0, "image")]}
    note = _note_021(rows, evidence_ref="evidence-ref")["ticket_note"]
    lines = note.split("\n")
    assert lines[0] == HEAD and lines[-1] == CLOSING
    assert sum(x.startswith("Dữ liệu hệ thống: ") for x in lines) == 2
    assert any(x.startswith("Ảnh Requester gửi: ") for x in lines) and any(x.startswith("Requester báo: ") for x in lines)
    assert "Bằng chứng: Ảnh đính kèm xác nhận lỗi hiển thị." in lines
    assert "777" not in note                                 # R-6 (#2335): the vision value stays in the evidence picture


def test_021_the_unrelated_payment_gateway_sentence_is_gone_from_the_display_comment():
    note = _note_021({"claim_rows": [t21._c("cod", 882000.0)]}, evidence_ref="")
    assert note["handoff_skip_narrative"] is True
    for unverified in (False, True):
        text = _note_021({"claim_rows": [t21._c("cod", 882000.0)]}, evidence_ref="", payment_unverified=unverified)["ticket_note"]
        assert "cổng thanh toán" not in text and "Chưa đối chiếu được số tiền thanh toán" not in text


def test_021_other_conclusions_keep_their_words_and_the_narrative():
    for cid in ("payment_error_logged", "promo_not_found", "config_ok"):
        got = t21._note(cid)
        assert got["handoff_skip_narrative"] is False
        assert HEAD not in got["ticket_note"]


def test_021_the_handoff_to_w1_02_skips_the_narrative_only_through_its_own_column():
    step = t21.STEPS["s08e_handoff"]["params"]["handoff_inputs"]
    assert step["skip_narrative"] == "${s08d_ticket_note.rows_derived.0.handoff_skip_narrative?}"


@pytest.mark.parametrize("row", [{"claim_rows": [t21._c("cod", 882000.0)]}])
def test_021_the_template_survives_w1_02(row):
    body = _render_w102(_note_021(row, evidence_ref="")["ticket_note"])
    assert HEAD in body and CLOSING in body and body.count("\n") >= 5


# ── round 2: the closing sentence names the assignee through W1-02's placeholder (INC-12.1 way, #3198) ───────────
def _team_body(team_comment: str, assignee: str) -> str:
    """The comment WF-W1-02 writes when the use case hands over ``team_comment`` (real ``s04e_comment_text``)."""
    s4e = W102_STEPS["s04e_comment_text"]
    row = {"assignee": assignee, "assignee_placeholder": "{assignee}", "old_body": "", "team_comment": team_comment,
           "uc_note": "", "nc_text": ""}
    out = asyncio.run(derive_column.execute(s4e["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).iloc[0]
    return str(out["comment_body"])


def test_closing_names_the_assignee_and_the_handoff_carries_the_same_text_as_team_comment():
    note = _note_021({"claim_rows": [t21._c("cod", 882000.0)]}, evidence_ref="")
    assert note["team_comment"] == note["ticket_note"].replace("giúp case", "giúp AMS case") and note["ticket_note"].endswith(CLOSING)
    assert note["team_comment"].endswith(CLOSING_AMS)
    assert t21._note("config_ok")["team_comment"] in ("", None)       # every other conclusion sends no team_comment
    assert t21.STEPS["s08e_handoff"]["params"]["handoff_inputs"]["team_comment"] == "${s08d_ticket_note.rows_derived.0.team_comment?}"
    h22 = t22.STEPS["s03f_handoff"]["params"]["handoff_inputs"]["team_comment"]
    assert h22 == "${s03d_ticket_note.rows_derived.0.team_comment?}"


def test_w1_02_replaces_the_placeholder_with_the_person_it_assigned(monkeypatch):
    got = _case_022(monkeypatch, t22.RAM_CLAIM + ".", "FADS-98105")
    team = t22._derived(got, "s03d_ticket_note")["team_comment"]
    assert team == t22._derived(got, "s03d_ticket_note")["ticket_note"].replace("giúp case", "giúp AMS case")
    body = _team_body(team, "VanLTB8")
    assert body.endswith("Nhờ team dự án [~VanLTB8] kiểm tra và xử lý giúp AMS case này ạ.") and "{assignee}" not in body
    assert body.split("\n")[0] == HEAD


def test_the_closing_sentence_passes_the_ticket_note_lint():
    """R-6 (#2335) forbids «AMS + việc» in ticket_note, so «AMS» lives only in ``team_comment`` (design-3285.md)."""
    from scripts._pack_lint_ticket_note import note_hits
    from services.runtime.workforce_seed import load_pack

    pack = load_pack(t22.PACK_ID)
    for wf in ("wf_ams_inc_02_1", "wf_ams_inc_02_2"):
        w = next(x for x in pack["workflows"] if x["id"] == wf)
        assert note_hits(w) == []


# ── round 2: INC-02.1 picture whose OCR is laid out in columns (FADS-54048, run_7f4bf2afcbd349ac) ─────────────
#: the OCR the run read from screenshot_A.png, cut to the order summary: the labels come first, the numbers later, and the
#: last words of every label («nhận hàng») stay next to its number. The vision read of the small frame answered nothing.
COLUMN_OCR = ("Thông tin đơn hàng Tổng tiền Tổng khuyến mãi Cần thanh toán Số tiền cần đặt cọc Thanh toán khi nhận hàng "
              "Điểm thưởng Huỷ giao dịch Giỏ hàng Giao dịch kết thúc trong 12 : 20 Phút Giây ơn hàng 882.000đ ải 0đ 882.000đ "
              "cọc 882.000đ nhận hàng 882.000đ 🪙+220 Huỷ giao dịch Số tiền thanh toán 882.000đ")


def _cod_of(got: dict) -> list:
    rows = got["image_rows"]
    rows = rows["records"] if isinstance(rows, dict) else rows
    return [r["v"] for r in (rows or []) if r["f"] == "cod"]


def test_021_a_column_laid_out_summary_gives_the_cod_picture_proof_when_vision_read_nothing():
    got = t21._image(t21._pic(ocr=COLUMN_OCR, cod_value=None, need_value=None, dep_label_seen=None))
    assert _cod_of(got) == [882000.0]                     # before #3285: [] ⇒ «Chưa xác nhận bằng ảnh»
    assert t21._facts(t21.REAL, image_rows=got["image_rows"])["display_has_image"] is True


def test_021_a_loose_number_elsewhere_on_the_page_is_not_a_cod_value():
    """No «nhận hàng» next to a number, or no full label: no value from the OCR; the case stays claim-only."""
    page = "Thanh toán khi nhận hàng Tổng tiền Cần thanh toán Giá 882.000đ Xem thêm 2 ưu đãi iPhone 16"
    assert _cod_of(t21._image(t21._pic(ocr=page, cod_value=None, need_value=None, dep_label_seen=None))) == []
    cut_only = "Tổng tiền Cần thanh toán Giao nhận hàng 882.000đ"            # a tail without the full label
    assert _cod_of(t21._image(t21._pic(ocr=cut_only, cod_value=None, need_value=None, dep_label_seen=None))) == []
    no_number = "Thanh toán Thanh toán khi nhận hàng Cần thanh toán Đặt hàng"
    assert _cod_of(t21._image(t21._pic(ocr=no_number, cod_value=None, need_value=None, dep_label_seen=None))) == []


def test_021_the_vision_value_still_has_to_sit_at_the_label_in_the_ocr():
    wrong = t21._image(t21._pic(ocr=COLUMN_OCR, cod_value="777.000đ", need_value=None, dep_label_seen=None))
    assert _cod_of(wrong) == []                                         # vision says 777.000đ, the label's number is 882.000đ
    agree = t21._image(t21._pic(ocr=COLUMN_OCR, cod_value="882.000đ", need_value=None, dep_label_seen=None))
    assert _cod_of(agree) == [882000.0]


# ── round 3 (Opus review): P0 long OCR · P1 glued label · P1 8 GB / 128 GB · P2 «giao nhận hàng» · P2 no assignee ──────
_SEEN_CHAIN = ["sysf", "ocr_flat", "sys_flat", "sys_nums", "ocr_long", "ocr_norm", "sys_norm", "sys_toks", "sys_lab", "sys_pat", "sys_pair_pats", "sys_win", "sys_seen"]


def _sys_seen(ocr: str, name: str, sysv: str, basis: str = "image", next_labs: list | None = None) -> dict:
    """Evaluate the real ``s02g2_case_class`` derivations that decide ``sys_seen`` for one row."""
    exprs = {x["as"]: x["expr"] for x in t22.STEPS["s02g2_case_class"]["params"]["derivations"]}
    col = {"ocr": ocr, "row": {"name": name}, "sysv": [sysv], "basis": basis, "next_labs": next_labs or []}
    eng = ExprEngine()
    for k in _SEEN_CHAIN:
        col[k] = eng.evaluate(exprs[k], {"col": col})
    return col


def test_022_long_ocr_or_a_very_long_label_does_not_break_the_run():
    """P0: ``regex_findall`` raises above 10 000 chars (text) / 200 chars (pattern): the window degrades to «none»."""
    page = "dung luong ram 16 gb " + "trang san pham " * 800            # > 10 000 characters
    col = _sys_seen(page, "Dung lượng RAM", "16 GB")
    assert len(page) > 10000 and col["ocr_long"] is True and col["sys_win"] == [] and col["sys_seen"] is False
    long_name = " ".join(f"w{i}" for i in range(40))                # 40 distinct short words: the joined pattern is > 200 characters
    col = _sys_seen("trang " * 50, long_name, "16 GB")
    assert len(col["sys_pat"]) > 190 and col["sys_win"] == []


def test_022_a_run_with_an_over_long_page_still_finishes_and_keeps_the_picture_proof(monkeypatch):
    _real_ram_value(monkeypatch)
    big = PAGE + " Chính sách " * 1200
    monkeypatch.setitem(doubles.IMAGES_WEB, IMG, doubles._web(big, [("Dung lượng RAM", "", "yes"), *doubles._REST]))
    got = t22._run([t22._case("c", t22.RAM_CLAIM + ".", (IMG,), key="FADS-98106")], t22._pack(True))["c"]
    assert got["check_id"] == "web_display_mismatch"                     # before the guard: OperationError in s02g2_case_class


def test_022_8gb_ram_is_not_seen_in_a_128gb_storage_value_elsewhere_on_the_page():
    """P1: the whole-string branch matched «8gb» inside «128gb» anywhere on the page."""
    page = "Dung lượng RAM Bộ nhớ trong 128 GB Pin 5000 mAh"
    col = _sys_seen(page, "Dung lượng RAM", "8 GB")
    assert col["sys_seen"] is False
    assert _sys_seen("Dung lượng RAM 8 GB Bộ nhớ trong 128 GB", "Dung lượng RAM", "8 GB")["sys_seen"] is True


def test_022_the_window_is_the_text_after_the_label_not_the_row_above():
    page = "Thời lượng pin 16 giờ Dung lượng RAM Bộ nhớ trong 512 GB Màn hình 14 inch"
    assert _sys_seen(page, "Dung lượng RAM", "16 GB")["sys_seen"] is False          # «16» belongs to the row above
    assert _sys_seen("Dung lượng RAM 16 GB Pin", "Dung lượng RAM", "16 GB")["sys_seen"] is True


def test_021_a_vision_value_is_kept_when_the_label_is_glued_to_punctuation():
    """P1: precedence bug dropped the vision value unless the OCR held « thanh toan khi nhan hang » with spaces."""
    for ocr in ("Thanh toán khi nhận hàng: 882.000đ", "Cần thanh toán 882.000đ Thanh toán khi nhận hàng882.000đ"):
        got = t21._image(t21._pic(ocr=ocr, cod_value="882.000đ", need_value=None, dep_label_seen=None))
        assert _cod_of(got) == [882000.0], ocr


def test_021_a_delivery_fee_next_to_the_word_nhan_hang_is_not_the_cod_value():
    page = "Phương thức Thanh toán khi nhận hàng Phí giao nhận hàng 30.000đ Tổng tiền 882.000đ"
    assert _cod_of(t21._image(t21._pic(ocr=page, cod_value=None, need_value=None, dep_label_seen=None))) == []


@pytest.mark.parametrize("assignee", ["", "   ", "not a user!"])
def test_closing_reads_naturally_when_nobody_was_assigned(assignee):
    note = _note_021({"claim_rows": [t21._c("cod", 882000.0)]}, evidence_ref="")
    body = _team_body(note["team_comment"], assignee)
    assert "{assignee}" not in body and "của kiểm tra" not in body
    assert body.endswith("Nhờ team dự án kiểm tra và xử lý giúp AMS case này ạ."), body[-80:]


# ── round 4: the label needs a word boundary on the left (and right) ───────────────────────────────────────────
def test_022_a_one_word_label_does_not_open_a_window_inside_another_word():
    """«RAM» sits inside «LG Gram» / «program»: the number after it (16 GB, 8) is not the value of an empty RAM cell."""
    for page in ("Laptop LG Gram 16Z90S 16GB 512GB Bộ nhớ trong 512 GB", "Chạy program 8 nhân Bộ nhớ trong 512 GB"):
        col = _sys_seen(page, "RAM", "16 GB" if "Gram" in page else "8 GB")
        assert col["sys_win"] == [] and col["sys_seen"] is False, page
    assert _sys_seen("Laptop LG Gram 16Z90S RAM 16 GB Bộ nhớ trong", "RAM", "16 GB")["sys_seen"] is True   # the real label still works


def test_021_a_handling_fee_next_to_nhan_hang_is_not_the_cod_value():
    page = "Phương thức Thanh toán khi nhận hàng Phí nhận hàng 30.000đ Tổng tiền 882.000đ"
    assert _cod_of(t21._image(t21._pic(ocr=page, cod_value=None, need_value=None, dep_label_seen=None))) == []
