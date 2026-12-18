"""#3285 vòng 6 (spec ams-inc-02-2-aegis; E2E CI run_638a151994434fcd FADS-54186) — wf_ams_inc_02_2 1.7.9.

Defect: the platform OCR writes «[không đọc được]» (``ocr_page.py``) at the exact spot of an EMPTY cell, so ``s01i2.pairs5.blank_sure`` saw «text» between
the label and the next label, demoted the cell to ``empty_weak`` and the comment said «Chưa xác nhận bằng ảnh». Fix (generic, every empty cell, STRICT): the
sentinel counts as «nothing there» only when it is the WHOLE text between the label and the next label; anything else next to it keeps ``blank_sure`` False.

Offline, no DB. The page text and the vision rows are the REAL ones of the CI runs (public FPT Shop product page, no personal data; promo lines cut), the
expressions are the SHIPPED ones, run by the real fake engine — nothing is re-implemented with ``re``.
"""
from __future__ import annotations

import pytest

from services.tests import _w4_inc022_doubles as doubles
from services.tests import test_ams_3227_inc022_display as t22
from services.tests import test_ams_3285_inc02_display_format as t3285

SENT = "[không đọc được]"
_HEAD = ("FPT Shop\nDanh mục\niPhone 17 laptop samsung iPhone 16 macbook ipad máy tính\nGiỏ hàng\nXem thêm 2 ưu đãi\n"
         "Thông số kỹ thuật X\nLaptop HP Pavilion 15-eg3112TU i7 1355U/16GB/512GB/15.6'FHD/Win11\n"
         "Bộ xử lý RAM Lưu trữ Màn hình Giao tiếp và kết nối Hệ điều hành\nBộ xử lý\nHãng CPU Intel\nCông nghệ CPU Core i7\n"
         "Loại CPU 1335U\nTốc độ CPU tối thiểu 3.70 GHz\nTốc độ tối đa 5.00 GHz\nRAM\n")
_TAIL = ("\nLoại RAM DDR4\nTốc độ RAM 3200 MHz\nSố khe cắm rời 2\nSố khe RAM còn lại 0\nSố RAM onboard 0\nHỗ trợ RAM tối đa 32 GB\nLưu trữ\n"
         "Kiểu ổ cứng SSD\nLoại SSD M2 PCIe\nDung lượng SSD 512 GB\nMàn hình\nKích thước màn hình 15.6 inch\nTấm nền IPS\n"
         "Giao tiếp và kết nối\nCổng giao tiếp 1 USB 3.2 Gen 2\n1 HDMI\nWiFi " + SENT)


def _ocr(cell: str) -> str:
    return _HEAD + "Dung lượng RAM" + cell + _TAIL


# case 3, real run_638a151994434fcd: the empty RAM cell is marked by the sentinel; case 1, real run_0c05c5e15c2045e5: the same cell is plain
OCR_SENTINEL = _ocr(" " + SENT)
OCR_PLAIN = _ocr("")
# the real vision rows are identical in both runs (Dung lượng RAM empty=yes)
ROWS = [("Hãng CPU", "Intel", "no"), ("Công nghệ CPU", "Core i7", "no"), ("Loại CPU", "1335U", "no"),
        ("Tốc độ CPU tối thiểu", "3.70 Ghz", "no"), ("Tốc độ tối đa", "5.00 GHz", "no"),
        ("Dung lượng RAM", "", "yes"), ("Loại RAM", "DDR4", "no"), ("Tốc độ RAM", "3200 MHz", "no")]
LONG_CLAIM = "Vào detail sku 00900043 => Click Xem tất cả thông số => Mục Dung lượng Ram bị trống."


def _run(monkeypatch, ocr: str, key: str, rows=ROWS, claim: str = LONG_CLAIM) -> dict:
    t3285._real_ram_value(monkeypatch)
    monkeypatch.setitem(doubles.IMAGES_WEB, t3285.IMG, doubles._web(ocr, rows))
    return t22._run([t22._case("c", claim, (t3285.IMG,), key=key)], t22._pack(True))["c"]


def _ram_pair(got: dict) -> dict:
    """The RAM row of ``s01i2.web_items`` (the shipped ``pairs5.blank_sure`` is carried into it)."""
    rec = t22._derived(got, "s01i2_web_specs")
    return next(p for p in rec["web_items"] if p["label"] == "Dung lượng RAM")


# ── the real picture of the failing run is picture proof ───────────────────────────────────────────────────────────
def test_the_sentinel_marked_empty_cell_of_run_638a_is_picture_proof_and_the_comment_names_it(monkeypatch):
    got = _run(monkeypatch, OCR_SENTINEL, "FADS-98301")
    p = _ram_pair(got)
    assert p["blank_sure"] is True, p                                           # before the fix: False («khong doc duoc» matched [a-z0-9])
    assert got["check_id"] == "web_display_mismatch"
    disp = t22._derived(got, "s02g_display_check")
    assert disp["n_image_display"] == 1 and [x["cls"] for x in disp["img_keep"]] == ["empty_ok"], disp
    out = t22._derived(got, "s03d_ticket_note")
    assert "Bằng chứng: Ảnh đính kèm xác nhận lỗi hiển thị" in out["ticket_note"], out["ticket_note"]
    assert "Chưa xác nhận bằng ảnh" not in out["ticket_note"] and out["evidence_ref"]


@pytest.mark.parametrize("claim", [LONG_CLAIM, "ô Dung lượng RAM bị trống."])
def test_the_claim_wording_does_not_change_the_picture_verdict(monkeypatch, claim):
    """Round-2 hypothesis «the long quote with '=>' breaks the picture» is wrong: short and long quote give the same proof."""
    got = _run(monkeypatch, OCR_SENTINEL, "FADS-98302", claim=claim)
    assert t22._derived(got, "s02g_display_check")["n_image_display"] == 1


# ── controls ───────────────────────────────────────────────────────────────────────────────────────────────────────
def test_control_a_the_plain_empty_cell_of_run_0c05_still_has_one_picture_proof(monkeypatch):
    got = _run(monkeypatch, OCR_PLAIN, "FADS-98303")
    assert _ram_pair(got)["blank_sure"] is True
    assert t22._derived(got, "s02g_display_check")["n_image_display"] == 1


@pytest.mark.parametrize("cell", [
    " " + SENT + " 8 GB",              # (b) sentinel next to a real value
    " 16 GB",                          # (c) vision says empty but the OCR reads a value right after the label
    " " + SENT + " " + SENT,           # (d) two sentinels in a row: not the WHOLE-sentinel shape
    " " + SENT + " x",                 # (d) sentinel + one letter
    " " + SENT + " 8",                 # sentinel + one digit
    " abc " + SENT,                    # a word before the sentinel
])
def test_control_b_anything_but_the_lone_sentinel_stays_not_sure(monkeypatch, cell):
    got = _run(monkeypatch, _ocr(cell), "FADS-98304")
    assert _ram_pair(got)["blank_sure"] is False
    disp = t22._derived(got, "s02g_display_check")
    assert disp["n_image_display"] == 0 and disp["img_keep"] == [], disp
    assert "Chưa xác nhận bằng ảnh" in t22._derived(got, "s03d_ticket_note")["ticket_note"]


def test_control_c_fewer_than_two_other_readable_rows_keeps_it_not_sure(monkeypatch):
    rows = [("Dung lượng RAM", "", "yes"), ("Loại RAM", "DDR4", "no")]
    got = _run(monkeypatch, OCR_SENTINEL, "FADS-98306", rows=rows)
    assert _ram_pair(got)["blank_sure"] is False
