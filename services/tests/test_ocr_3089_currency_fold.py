"""Spec document-image-read R-20 (#3089): the đồng sign is one glyph in the string check.

A ``string`` field with ``cross_check`` read on an image is verified when its value is in
the OCR text of the same image. The field read writes the sign as ``đ`` (U+0111) while the
OCR text of the same image has ``₫`` (U+20AB): the string comparison folds the two to one
character on BOTH sides. Nothing else is folded — digits, separators, the minus sign and
every other letter still have to match. Every value here is synthetic; the verdict is the
real one (``validate_extraction_result``, the function the ``extract`` op calls).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.extraction_validation import validate_extraction_result
from services.runtime.ai.extraction_contract import validate_field_config

LIMITS = SimpleNamespace(extract_max_fields=10, extract_max_field_name_chars=64,
                         extract_max_instruction_chars=200)
D, DONG = "đ", "₫"  # đ (letter, as the field read writes it) · ₫ (DONG SIGN)


def _read(value: str, ocr_text: str, *, name: str = "amount") -> dict:
    """The evidence of one string cross_check field read on an image."""
    fields = validate_field_config(
        [{"name": name, "type": "string", "cross_check": True, "instruction": ""}],
        limits=LIMITS)
    raw = {"data": {name: value}, "evidence": {name: {"source_span": None}}}
    out = validate_extraction_result(ocr_text, raw, fields, cross_text=ocr_text,
                                     image_input=True)
    return {"value": out["data"][name], **out["evidence"][name]}


def _assert_verified(got: dict, value: str, quote: str) -> None:
    assert got["status"] == "verified", got
    assert got["value"] == value  # the value stays as read, never rewritten
    assert got["source_span"] == {"quote": quote}  # the quote stays the OCR line, verbatim


def _assert_unverified(got: dict, value: str) -> None:
    assert got["status"] == "unverified", got
    assert got["value"] is None
    assert (got["reason"], got["offered_value"], got["read_value"]) == (
        "cross_check", value, value)


def test_letter_d_in_the_value_matches_the_dong_sign_in_the_ocr_text():
    got = _read(f"250,000 {D}", f"Chuyển khoản thành công\nSố tiền 250,000 {DONG}\nPhí 0")
    _assert_verified(got, f"250,000 {D}", f"Số tiền 250,000 {DONG}")


def test_dong_sign_in_the_value_matches_the_letter_d_in_the_ocr_text():
    got = _read(f"250,000 {DONG}", f"Số tiền 250,000 {D}\nPhí 0")
    _assert_verified(got, f"250,000 {DONG}", f"Số tiền 250,000 {D}")


def test_capital_d_with_stroke_matches_the_dong_sign():
    got = _read("250,000 Đ", f"Số tiền 250,000 {DONG}")
    _assert_verified(got, "250,000 Đ", f"Số tiền 250,000 {DONG}")


def test_a_different_amount_stays_unverified():
    _assert_unverified(_read(f"251,000 {D}", f"Số tiền 250,000 {DONG}"), f"251,000 {D}")


def test_a_signed_amount_written_the_same_way_is_still_verified():
    got = _read(f"-250.000{D}", f"Thanh toán\n-250.000{D}")
    _assert_verified(got, f"-250.000{D}", f"-250.000{D}")


def test_the_minus_sign_is_not_folded():
    # the OCR text has no minus anywhere: the sign of the value has no witness
    _assert_unverified(_read(f"-250.000{D}", f"Số tiền 250.000{DONG}"), f"-250.000{D}")


@pytest.mark.parametrize("value, ocr_text", [
    (f"250.000 {D}", f"Số tiền 250,000 {DONG}"),   # separators are not folded
    ("250,000 vnd", f"Số tiền 250,000 {DONG}"),     # the word VND is not the sign
    (f"250,000 {D}", "Số tiền 250,000 d"),          # a plain d is another letter
    (f"250,000 {D}", f"Số tiền 250,000{DONG}"),     # a space is not added or dropped
])
def test_nothing_but_the_sign_is_folded(value, ocr_text):
    _assert_unverified(_read(value, ocr_text), value)


def test_a_vietnamese_word_with_the_letter_d_matches_itself_only():
    ocr_text = "Người nhận: Đỗ Văn Đức\nNội dung: đặt cọc đơn hàng"
    got = _read("đặt cọc đơn hàng", ocr_text, name="content")
    _assert_verified(got, "đặt cọc đơn hàng", "Nội dung: đặt cọc đơn hàng")
    # another word, and the same word with a plain d, are not in the text
    _assert_unverified(_read("đặt cọc đơn khác", ocr_text, name="content"), "đặt cọc đơn khác")
    _assert_unverified(_read("dặt cọc dơn hàng", ocr_text, name="content"), "dặt cọc dơn hàng")


# ── the other caller of the string check: the KB FAQ gate (faq_gate → verify_span) ──

def test_kb_answer_span_must_still_be_the_source_verbatim():
    """The quote-in-source check is NOT folded: a KB answer span stays the source's own
    characters, sign included (``faq_gate.verify_spans``, unchanged by R-20)."""
    from services.runtime.knowledge import faq_gate

    section = f"Phí giao hàng 25.000 {DONG} mỗi đơn."
    assert faq_gate.verify_spans(section, [f"Phí giao hàng 25.000 {DONG}"]).ok
    assert not faq_gate.verify_spans(section, [f"Phí giao hàng 25.000 {D}"]).ok


def test_kb_text_fact_takes_the_sign_as_one_glyph_and_nothing_else():
    """A ``text`` fact value is compared inside its verbatim evidence span with the same
    string check: the sign is one glyph there too; another amount is still refused."""
    from services.runtime.knowledge import faq_gate

    section = f"Phí giao hàng 25.000 {DONG} mỗi đơn."
    span = f"Phí giao hàng 25.000 {DONG}"
    assert faq_gate.verify_fact(section, value=f"25.000 {D}", unit=None, value_type="text",
                                evidence_span=span).ok
    assert not faq_gate.verify_fact(section, value=f"26.000 {D}", unit=None,
                                    value_type="text", evidence_span=span).ok
