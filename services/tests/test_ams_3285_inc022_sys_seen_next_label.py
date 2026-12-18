"""#3285 vòng 5 (spec ams-inc-02-2-aegis; E2E CI run_b83fd285012c4baa / run_a3d3b2f41c3d4d28) — wf_ams_inc_02_2 1.7.8.

Defect: ``s02g2_case_class.sys_seen`` (picture branch) matched the BARE number «2» of the next row «Số khe cắm rời 2» against the system
value «16 GB (2 thanh 8 GB)» (bare numbers 16, 2, 8), so the empty «Dung lượng RAM» cell that the vision read correctly was demoted to
``empty_weak`` and the comment said «Chưa xác nhận bằng ảnh». Fix (generic, every empty cell): the window ends at the NEXT label (read from the
vision rows of the same picture) and a compound value is matched by number+unit pairs only.

Offline, no DB. The page text is the REAL OCR of the CI picture (public FPT Shop product page, no personal data), cut to the product block;
the expressions are the SHIPPED ones, run by the real ``ExprEngine`` / the real fake engine — nothing is re-implemented with ``re``.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_engine import ExprEngine

from services.tests import _w4_inc022_doubles as doubles
from services.tests import test_ams_3227_inc022_display as t22
from services.tests import test_ams_3285_inc02_display_format as t3285

# real s01f2 text of run_b83fd285012c4baa (same in run_a3d3b2f41c3d4d28), the «Xem thêm 2 ưu đãi» / «iPhone 16» menu noise kept
REAL_OCR = (
    "FPT Shop\nDanh mục\niPhone 17 laptop samsung iPhone 16 macbook ipad máy tính\nGiỏ hàng\n"
    "Laptop HP Pavilion 15-eg3112TU i7 1355U/16GB/512GB/15.6\"FHD/Win11\nXem thêm 2 ưu đãi >\n"
    "Thông số kỹ thuật\nX\nLaptop HP Pavilion 15-eg3112TU i7 1355U/16GB/512GB/15.6\"FHD/Win11\n"
    "Bộ xử lý RAM Lưu trữ Màn hình Giao tiếp và kết nối Hệ điều hành\nBộ xử lý\nHãng CPU Intel\nCông nghệ CPU Core i7\n"
    "Loại CPU 1335U\nTốc độ CPU tối thiểu 3.70 GHz\nTốc độ tối đa 5.00 GHz\nRAM\nDung lượng RAM\nLoại RAM DDR4\n"
    "Tốc độ RAM 3200 MHz\nSố khe cắm rời 2\nSố khe RAM còn lại 0\nSố RAM onboard 0\nHỗ trợ RAM tối đa 32 GB\nLưu trữ\n"
    "Kiểu ổ cứng SSD\nLoại SSD M.2 PCIe\nDung lượng SSD 512 GB\nMàn hình\nKích thước màn hình 15.6 inch")
REAL_ROWS = [("Hãng CPU", "Intel", "no"), ("Công nghệ CPU", "Core i7", "no"), ("Loại CPU", "1335U", "no"),
             ("Tốc độ CPU tối thiểu", "3.70 GHz", "no"), ("Tốc độ tối đa", "5.00 GHz", "no"),
             ("Dung lượng RAM", "", "yes"), ("Loại RAM", "DDR4", "no"), ("Tốc độ RAM", "3200 MHz", "no")]
NEXT = ["hang cpu", "cong nghe cpu", "loai cpu", "toc do cpu toi thieu", "toc do toi da", "loai ram", "toc do ram"]   # the other vision rows
SYS = "16 GB (2 thanh 8 GB)"
RAM = "Dung lượng RAM"
_CHAIN = t3285._SEEN_CHAIN


def _seen(ocr: str, sysv: str = SYS, next_labs: list | None = None, name: str = RAM) -> dict:
    return t3285._sys_seen(ocr, name, sysv, next_labs=next_labs)


# ── the expression (real ExprEngine, real OCR) ─────────────────────────────────────────────────────────────────────
def test_the_real_empty_ram_cell_is_not_seen_next_to_the_slot_row():
    col = _seen(REAL_OCR, next_labs=NEXT)
    assert col["sys_win"] == ["dung luong ram"], col["sys_win"]          # cut at «Loại RAM»: no neighbour row left in the window
    assert col["sys_seen"] is False                                      # before: True («so khe cam roi 2 so khe»)


def test_a_bare_number_of_the_next_row_does_not_count_even_without_a_next_label():
    """Half 2 of the fix alone: no next label known ⇒ the window still holds «… roi 2 so khe r», but a compound value needs number+unit."""
    col = _seen(REAL_OCR, next_labs=[])
    assert "2 so khe" in col["sys_win"][0] and col["sys_seen"] is False


def test_the_window_stops_at_the_next_label_so_a_neighbour_row_with_the_same_value_is_not_seen():
    """Half 1 of the fix alone: «Hỗ trợ RAM tối đa 16 GB» sits in the 60 chars after the empty cell and holds the system's «16 GB» pair."""
    page = "RAM Dung lượng RAM Loại RAM DDR4 Hỗ trợ RAM tối đa 16 GB Lưu trữ"
    assert _seen(page, next_labs=[])["sys_seen"] is True                  # no next label: the old reach
    assert _seen(page, next_labs=["loai ram"])["sys_seen"] is False       # cut at «Loại RAM»


@pytest.mark.parametrize("next_labs", [[], NEXT])
def test_control_a_cell_that_shows_the_system_value_is_still_seen(next_labs):
    page = "RAM Dung lượng RAM 16 GB (2 thanh 8 GB) Loại RAM DDR4 Tốc độ RAM 3200 MHz Số khe cắm rời 2"
    assert _seen(page, next_labs=next_labs)["sys_seen"] is True
    assert _seen("Dung lượng RAM 16GB Loại RAM DDR4", next_labs=next_labs)["sys_seen"] is True      # glued unit
    assert _seen("Dung lượng RAM 8 GB Loại RAM DDR4", next_labs=next_labs)["sys_seen"] is True      # one pair of the compound value


@pytest.mark.parametrize("next_labs", [[], ["loai ram"]])
def test_control_8gb_is_not_seen_inside_128gb(next_labs):
    page = "Dung lượng RAM 128 GB Loại RAM DDR4"
    assert _seen(page, "8 GB", next_labs=next_labs)["sys_seen"] is False
    assert _seen("Dung lượng RAM 8 GB Loại RAM DDR4", "8 GB", next_labs=next_labs)["sys_seen"] is True


def test_a_value_without_a_unit_is_still_matched_whole():
    assert _seen("Số khe cắm rời 2 Số khe RAM", "2", next_labs=["so khe ram"], name="Số khe cắm rời")["sys_seen"] is True
    assert _seen("Số khe cắm rời Số khe RAM còn lại 2", "2", next_labs=["so khe ram con lai"], name="Số khe cắm rời")["sys_seen"] is False


def test_the_claim_cases_and_the_old_rails_are_unchanged():
    assert ExprEngine().evaluate("1", {"col": {}}) == 1                  # engine sanity
    big = "dung luong ram 16 gb " + "trang san pham " * 800
    col = _seen(big, "16 GB")
    assert col["ocr_long"] is True and col["sys_win"] == [] and col["sys_seen"] is False   # the long-OCR rail of round 3
    assert _seen("Laptop LG Gram 16Z90S 16GB", "16 GB", name="RAM")["sys_win"] == []         # the word boundary of round 4


# ── the whole workflow (real fake engine, real OCR + real vision rows of the CI run) ─────────────────────────────────
def _run(monkeypatch, ocr: str, key: str) -> dict:
    t3285._real_ram_value(monkeypatch)
    monkeypatch.setitem(doubles.IMAGES_WEB, t3285.IMG, doubles._web(ocr, REAL_ROWS))
    return t22._run([t22._case("c", t22.RAM_CLAIM + ".", (t3285.IMG,), key=key)], t22._pack(True))["c"]


def test_the_ci_picture_is_picture_proof_and_the_comment_names_it(monkeypatch):
    got = _run(monkeypatch, REAL_OCR, "FADS-98201")
    assert got["check_id"] == "web_display_mismatch"
    disp = t22._derived(got, "s02g_display_check")
    assert disp["n_image_display"] == 1 and [x["cls"] for x in disp["img_keep"]] == ["empty_ok"], disp
    out = t22._derived(got, "s03d_ticket_note")
    note = out["ticket_note"]
    assert "Chưa xác nhận bằng ảnh" not in note and note.split("\n")[3].startswith("Bằng chứng: "), note
    assert out["evidence_ref"] and out["handoff_pl"] == "ICT2.1"          # the evidence picture is attached


def test_control_the_picture_that_shows_the_value_is_not_proof_of_an_empty_cell(monkeypatch):
    shown = REAL_OCR.replace("Dung lượng RAM\nLoại RAM", "Dung lượng RAM 16 GB (2 thanh 8 GB)\nLoại RAM")
    got = _run(monkeypatch, shown, "FADS-98202")
    disp = t22._derived(got, "s02g_display_check")
    assert disp["n_image_display"] == 0 and disp["img_keep"] == [], disp
    assert "Chưa xác nhận bằng ảnh" in t22._derived(got, "s03d_ticket_note")["ticket_note"]
