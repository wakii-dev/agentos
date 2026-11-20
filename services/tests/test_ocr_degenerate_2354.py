"""Degenerate-OCR guard (issue #2354, spec document-image-read R-8).

The measured failure (TADS-67321): the vision model read the head of an order-detail table,
then repeated "[không đọc được]" hundreds of times until ``max_tokens`` — the amount line
after it was never written. The harness (not a better prompt) must catch it, in the ONE OCR
path every caller shares (``pdf_ocr._ocr_page``).

Each group is RED when its guard is removed:

1. pure detector: loop found, readable head / tail kept, one occurrence stays
2. ordinary text that merely repeats (empty table skeleton, digits, < N) is NOT a loop
3. page level: clean retry replaces the text, exactly 2 calls, same parameters
4. page level: still looping / retry failed ⇒ cut, never kept whole, never invented
5. ordinary page ⇒ exactly 1 call

Doubles only (gateway). Synthetic text, no image, no PII.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.knowledge import pdf_ocr
from services.runtime.knowledge.metrics_extra import OCR_SANITIZED
from services.runtime.knowledge.ocr_degenerate import (
    OCR_REPEAT_MIN,
    OCR_RETRY_HINT,
    cut_repeats,
    find_repeat_spans,
)

IMAGE_URL = "https://s3-sgn10.fptcloud.com/k.jpg"
UNREADABLE = "[không đọc được]"
HEAD = ("| Sản phẩm | Số lượng | Thành tiền |\n| --- | --- | --- |\n"
        "| Điện thoại A | 1 | 12.000.000 |")
LOOP_300 = (UNREADABLE + "\n") * 300
DEGENERATE = HEAD + "\n" + LOOP_300
HEAD_CUT = HEAD + "\n" + UNREADABLE
CLEAN = HEAD + "\n| Tổng cộng | | 12.000.000 |"


class _Gateway:
    """Canned page texts in call order; ``fail_at`` = call index (0-based) that raises."""

    def __init__(self, texts: list[str], *, fail_at: int | None = None) -> None:
        self.texts = texts
        self.fail_at = fail_at
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        index = len(self.calls)
        self.calls.append(kwargs)
        if self.fail_at == index:
            raise RuntimeError("vLLM 503")
        return SimpleNamespace(
            text=self.texts[min(index, len(self.texts) - 1)],
            usage={"input_tokens": 100, "output_tokens": 200})


def _ocr(gateway: _Gateway) -> tuple[str, int]:
    return pdf_ocr._ocr_page(gateway, IMAGE_URL, page_no=1, total=1, tenant_id="t")


def _count(kind: str) -> float:
    return OCR_SANITIZED.labels(kind=kind)._value.get()


# ── Group 1: the pure detector / cutter ──────────────────────────────────────


def test_loop_after_a_real_table_head_is_detected_and_cut_to_one_occurrence():
    assert find_repeat_spans(DEGENERATE)
    assert cut_repeats(DEGENERATE) == HEAD_CUT


def test_loop_inside_one_line_is_detected():
    text = HEAD + "\n" + ("| " + UNREADABLE + " ") * 300 + "|"
    assert find_repeat_spans(text)
    cut = cut_repeats(text)
    assert cut.startswith(HEAD) and cut.count(UNREADABLE) == 1
    assert len(cut) < 200


def test_text_after_the_loop_and_a_half_phrase_cut_by_max_tokens_are_handled():
    after = "Tổng cộng: 12.000.000"
    assert cut_repeats(HEAD + "\n" + (UNREADABLE + "\n") * 20 + after) == \
        HEAD + "\n" + UNREADABLE + "\n" + after
    # max_tokens cut the model mid-phrase: no dangling "[không đọc" is left behind
    assert cut_repeats(HEAD + "\n" + (UNREADABLE + " ") * 20 + "[không đọc") == HEAD_CUT


def test_threshold_is_exactly_the_named_constant():
    assert OCR_REPEAT_MIN == 8
    assert not find_repeat_spans((UNREADABLE + "\n") * (OCR_REPEAT_MIN - 1))
    assert find_repeat_spans((UNREADABLE + "\n") * OCR_REPEAT_MIN)


# ── Group 2: legitimate repetition is NOT a loop ─────────────────────────────


@pytest.mark.parametrize("text", [
    "| | |\n" * 40,                       # empty cells of a form table
    "|---|---|\n" * 40,                   # separator rows
    "| 0 | 0 |\n" * 40,                   # a column of zeros: no letter, never a loop
    HEAD + "\n" + "| | |\n" * 30 + "| Tổng | | 5 |",
    "Có " * (OCR_REPEAT_MIN - 1),
])
def test_ordinary_repetition_is_not_degenerate(text):
    assert find_repeat_spans(text) == []
    assert cut_repeats(text) == text.strip()


# ── Group 3: page level — a clean retry replaces the loop ────────────────────


def test_clean_retry_replaces_the_loop_with_exactly_two_calls():
    gateway = _Gateway([DEGENERATE, CLEAN])
    detected, recovered = _count("degenerate_detected"), _count("degenerate_recovered")

    text, tokens = _ocr(gateway)

    assert text == CLEAN
    assert len(gateway.calls) == 2
    first, retry = gateway.calls
    assert retry["user_prompt"] == first["user_prompt"] + " " + OCR_RETRY_HINT
    assert {k: v for k, v in retry.items() if k != "user_prompt"} == \
        {k: v for k, v in first.items() if k != "user_prompt"}   # same tier/params/image
    assert tokens == 2 * (100 + 200)                              # both calls are costed
    assert _count("degenerate_detected") == detected + 1
    assert _count("degenerate_recovered") == recovered + 1


# ── Group 4: still looping / retry failed ⇒ cut, nothing invented ────────────


def test_retry_still_looping_is_cut_and_keeps_the_readable_head():
    gateway = _Gateway([DEGENERATE, DEGENERATE])
    truncated = _count("degenerate_truncated")

    text, _ = _ocr(gateway)

    assert text == HEAD_CUT
    assert len(gateway.calls) == 2                                # one retry, never more
    assert _count("degenerate_truncated") == truncated + 1


def test_the_less_repetitive_of_two_looping_reads_is_kept():
    shorter = "| Mã đơn | 1234567 |\n" + (UNREADABLE + "\n") * 10
    text, _ = _ocr(_Gateway([DEGENERATE, shorter]))

    assert text == "| Mã đơn | 1234567 |\n" + UNREADABLE


def test_failed_retry_keeps_the_first_read_cut_instead_of_failing_the_page():
    gateway = _Gateway([DEGENERATE], fail_at=1)

    text, tokens = _ocr(gateway)

    assert text == HEAD_CUT
    assert len(gateway.calls) == 2
    assert tokens == 100 + 200


def test_empty_retry_does_not_wipe_the_readable_head():
    text, _ = _ocr(_Gateway([DEGENERATE, ""]))

    assert text == HEAD_CUT


def test_a_failing_first_call_still_raises_loud():
    with pytest.raises(pdf_ocr.OcrUnavailable):
        _ocr(_Gateway([DEGENERATE], fail_at=0))


# ── Group 5: ordinary page ⇒ one call, untouched ─────────────────────────────


def test_ordinary_table_with_empty_cells_costs_one_call():
    page = HEAD + "\n" + "| | |\n" * 12 + "| Tổng cộng | | 12.000.000 |"
    gateway = _Gateway([page])
    detected = _count("degenerate_detected")

    text, tokens = _ocr(gateway)

    assert text == page
    assert len(gateway.calls) == 1
    assert tokens == 300
    assert _count("degenerate_detected") == detected
