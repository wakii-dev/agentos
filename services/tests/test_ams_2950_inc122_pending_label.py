"""#2950 (spec ams-inc-12-ams-feedback; E2E 09/12 FADS-53397 / 53402 / 53403 / 53404) — wf_ams_inc_12_2 1.7.3.

INC-12.4 with a real PIM code answered ``need_info`` 4 times out of 4 on 1.7.1. The OCR text of the
screenshot (raw, from the CI runs) reads «Điện Lực Miền Nam • 25742351 ❐ **Chứa** hoàn tất» (no «Mã
giao dịch», the code is the 8 digits next to the service name). Two independent gaps in
``s02e_image_rows``:

* A. the extractor returned the label «Hoàn tất» (the «Chưa» dropped). «hoan tat» is only a substring
  of «chua hoan tat» in the text and is not a pending label ⇒ ``code = ""``, ``pend_ok = []``.
* B. the extractor returned a junk ``txn_code`` («CI v202612071652», null) ⇒ nothing matched the ticket
  code although the 8 digits are on the screen.

Offline: the shipped pack's own ``s02e_image_rows`` expression.
Red when reverted: every positive case (A: 25742351; B: junk / null code) and the version pin.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs"
W3 = "ams-w3-finance-reconciliation"
INC122 = "wf_ams_inc_12_2"
KEY = "3029822914070555941787125742351"           # the PIM code of FADS-53397 …53404; 8 last = 25742351
PENDING = "Chưa hoàn tất"
# the OCR text of the CI runs (s02c, phones already masked), two shapes: flat and with tables
FLAT = ("FPT shop.com.vn ☰ Trang chủ / Quản lý giao dịch / Chi tiết giao dịch ← ⚡ Điện | Điện Lực Miền Nam "
        "• 25742351 ❐ {status} ⓘ Nhà cung cấp chưa phản hồi kết quả. Vui lòng bấm nút đồng bộ để kiểm tra "
        "trạng thái giao dịch | Mã hoá đơn | Kỳ/tháng | | :--- | :--- | | 725 ❐ | 11/2026 | | | Tiền thanh toán "
        "| Phí thanh toán | |---|---|---| | | 1.026.000đ | 0đ | kiểm tra trạng thái giao dịch 106119 - Trịnh Bảo "
        "Khuyên CI v202612071652 Đồng bộ THANH TOÁN 1.026.000đ Tổng thanh toán 1.026.000đ THÔNG TIN THU HỘ "
        "Ngày giao dịch 19/08/2026 14:49 Nhân viên thu hộ 22914 Cửa hàng 30298 - HNI Ecom Online Số hợp đồng "
        "PB0200056235 Phương thức thanh toán Cổng thanh toán VNPAY 33°C Mưa nhỏ Search ch Online Số hợp đồng "
        "PB0200056235 ❐ THÔNG TIN KHÁCH HÀNG Họ tên Chị Phúc Số điện thoại *** ❐ ^ ENG 5:17 PM 07/12/2026")
TABLE = ("FPT shop.com.vn ☰ Trang chủ / Quản lý giao dịch / Chi tiết giao dịch ← ⚡ Điện | Điện Lực Miền Nam "
         "• 25742351 ❐ {status} ⓘ Nhà cung cấp chưa phản hồi kết quả. | Mã hoá đơn | Kỳ/tháng | | :--- | :--- | "
         "| 725 ❐ | 11/2026 | | | | | | |---|---|---|---| | | | 106119 - Trịnh Bảo Khuyên | CI v202612071652 | "
         "| | | | Đồng bộ | | | | |---|---| | | **THANH TOÁN** | **1.026.000đ** | | | Tổng thanh toán | 1.026.000đ | "
         "| | | Cửa hàng | 30298 - HNI Ecom Online | | | Số hợp đồng | PB0200056235 | | Số điện thoại *** ❐ ^ ENG")


def _step(rel: str = f"{W3}.json") -> dict:
    wf = next(w for w in json.loads((PACKS / rel).read_text(encoding="utf-8"))["workflows"]
              if w["id"] == INC122)
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_image_rows")


# The fallback (B) relies on s02c having already masked phone-like numbers in the OCR text (offline here).
def _image(txn, text: str, label: str, codes: list[str] | None = None, rel: str = f"{W3}.json") -> dict:
    ex = {"extraction": {"data": {"image_kind": "pending_status", "txn_code": txn, "ui_status_label": label}}}
    col = {"read": [{"file": "screenshot_ai_test.png", "text": text}], "ex": [ex], "not_read": [],
           "ocr_unread": [], "fetch_failed": [], "codes": codes or [KEY]}
    for d in _step(rel)["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col["images"][0]


@pytest.mark.parametrize("shape", [FLAT, TABLE], ids=["flat", "table"])
@pytest.mark.parametrize("txn, match", [
    ("25742351", "short8"),                  # FADS-53397 / 53403: the code is right, the label was cut (A)
    ("CI v202612071652", "ocr_digits"),      # FADS-53402: the extractor took the shop build number (A + B)
    (None, "ocr_digits"),                    # FADS-53404: no code at all (A + B)
])
def test_the_ci_screen_with_a_cut_label_and_any_extracted_code_matches(shape, txn, match):
    got = _image(txn, shape.format(status="Chứa hoàn tất"), "Hoàn tất")
    assert got["code_ok"] is True and got["code"] == KEY and got["code_match"] == match, got
    assert got["label"] == PENDING, got


def test_b_alone_the_label_is_right_and_the_code_is_junk():
    got = _image("CI v202612071652", FLAT.format(status="[Chưa hoàn tất]"), PENDING)
    assert got["code_ok"] is True and got["code_match"] == "ocr_digits", got


def test_the_run_that_passed_stays_the_same():                 # FADS-53374 (1.6.0)
    got = _image("25742351", FLAT.format(status="[Chưa hoàn tất]"), PENDING)
    assert got["code_ok"] is True and got["code_match"] == "short8" and got["label"] == PENDING, got


# ── A, negative: the label is only repaired when «chua hoan tat» is really on the screen ──────────
@pytest.mark.parametrize("status", [
    "Hoàn tất",                               # a finished transaction
    "Đã hoàn tất",
    "Hoàn tất ⓘ Chứa hoàn tất",               # both on the screen, either order
    "Chứa hoàn tất ⓘ Hoàn tất",
    "Chưa hoàn tất ⓘ Hoàn tất",
])
@pytest.mark.parametrize("txn", ["25742351", None])
def test_a_complete_label_is_not_turned_into_pending(status, txn):
    got = _image(txn, FLAT.format(status=status), "Hoàn tất")
    assert got["label"] == "Hoàn tất" and got["code_ok"] is False, got


def test_a_done_label_on_a_screen_without_the_pending_phrase_is_kept():
    got = _image("25742351", FLAT.format(status="Đã hoàn tất"), "Đã hoàn tất")
    assert got["label"] == "Đã hoàn tất" and got["code_ok"] is False, got


# ── B, negative: nothing else is loosened ──────────────────────────────────────────────────────────
def _text(snippet: str) -> str:
    return f"Chi tiết giao dịch {snippet} Chưa hoàn tất"


@pytest.mark.parametrize("snippet, codes", [
    ("Điện Lực 25742350", [KEY]),                                   # 8 digits, not the tail
    ("Điện Lực 5742350", [KEY]),                                    # 7 digits, not the tail
    ("Điện Lực 025742351", [KEY]),                                  # 9 digits: one run, no cut
    ("SĐT 0925742351", [KEY]),                                      # a 10-digit phone containing the tail
    ("Tổng 1.234.567đ", ["3029822914070551234567"]),                # an amount equal to the tail
    ("Tổng 1,234,567đ", ["3029822914070551234567"]),
    ("Tổng 12345678.50đ", ["30298229140705512345678"]),             # a decimal amount
    ("Điện Lực", [KEY]),                                            # no digits at all
    ("Điện Lực 25742351 và 00098765", [KEY, "30298" + "0" * 12 + "0098765"]),   # two tickets' tails
])
def test_nothing_else_matches_from_the_ocr_digits(snippet, codes):
    assert _image(None, _text(snippet), PENDING, codes)["code_ok"] is False


def test_two_tokens_of_one_code_still_match_and_two_codes_do_not():
    other = "3029822914070550000" + "5742351"                     # shares the 7 last digits of KEY
    assert _image(None, _text("Điện Lực 25742351"), PENDING, [KEY])["code_ok"] is True
    assert _image(None, _text("Điện Lực 25742351 • 25742351"), PENDING, [KEY])["code_ok"] is True
    assert _image(None, _text("Điện Lực 5742351"), PENDING, [KEY, other])["code_ok"] is False


@pytest.mark.parametrize("label", ["Hoàn tất", "Đã hoàn tất", "Thất bại", ""])
def test_b_needs_a_pending_label(label):
    text = f"Điện Lực 25742351 {label}"
    assert _image(None, text, label)["code_ok"] is False


def test_a_wrong_first_cluster_still_matches_through_the_tail_shown_on_the_screen():
    # was a negative of #2945 (the extractor «1234567 6098224»): the OCR text has the tail 6098224 itself,
    # so the code is matched from the screen (ocr_digits); the wrong first cluster is never used
    full = "31438" + "0" * 12 + "6098224"
    got = _image("1234567 6098224", "Mã giao dịch: 1234567 6098224\nChưa hoàn tất", PENDING, [full])
    assert got["code_ok"] is True and got["code_match"] == "ocr_digits", got
    assert _image("1234567 1111224", "Mã giao dịch: 1234567 1111224\nChưa hoàn tất", PENDING, [full])["code_ok"] is False


# ── the OCR-digits fallback must never break the step (regex_findall caps: 10,000 chars / 100 matches) ──
def test_a_clean_code_on_a_very_long_text_still_matches_without_the_fallback():
    long = FLAT.format(status=PENDING) + " x" * 6000                      # > 10,000 characters
    assert len(long) > 10_000
    got = _image("25742351", long, PENDING)
    assert got["code_ok"] is True and got["code_match"] == "short8", got


def test_a_junk_code_on_a_very_long_text_is_unmatched_not_an_error():
    long = FLAT.format(status=PENDING) + " x" * 6000
    got = _image("CI v202612071652", long, PENDING)
    assert got["code_ok"] is False, got


def test_more_than_100_digit_runs_do_not_raise_and_the_tail_is_still_found():
    noise = " ".join(str(10_000_000 + n) for n in range(150))               # 150 distinct 8-digit runs
    text = f"Điện Lực {noise} • 25742351 {PENDING}"
    assert len(text) < 10_000
    got = _image(None, text, PENDING)
    assert got["code_ok"] is True and got["code_match"] == "ocr_digits", got
    assert _image(None, f"Điện Lực {noise} {PENDING}", PENDING)["code_ok"] is False


def test_the_fallback_is_not_evaluated_when_an_earlier_match_succeeds():
    # a code already matched by the extractor: the OCR digits are never searched (no limit can fire)
    noise = " ".join(str(10_000_000 + n) for n in range(150))
    got = _image("25742351", f"{noise} {PENDING}", PENDING)
    assert got["code_ok"] is True and got["code_match"] == "short8", got


def test_the_previous_paths_keep_their_code_match():
    other = "11201MOCKTXN0000000BCDEFGH"
    assert _image(KEY, f"Mã {KEY} Chưa hoàn tất", PENDING)["code_match"] == "full"
    assert _image("???", f"Mã {KEY} Chưa hoàn tất", PENDING)["code_match"] == "ocr_text"
    assert _image("BCDEFGH", "Chưa hoàn tất BCDEFGH", PENDING, [other])["code_match"] == "short7"


def test_the_shipped_pack_and_the_overlay_carry_the_same_expression_and_version():
    ship = {d["as"]: d["expr"] for d in _step()["params"]["derivations"]}
    over = json.loads((PACKS / f"authoring/{W3}.json").read_text(encoding="utf-8"))
    assert "for lv0 in [" in ship["images"] and "for osk in [" in ship["images"]
    assert json.dumps(ship["images"], ensure_ascii=False)[1:-1] in json.dumps(over, ensure_ascii=False)
    assert over["workflows"][INC122]["version"] == "1.8.0"
