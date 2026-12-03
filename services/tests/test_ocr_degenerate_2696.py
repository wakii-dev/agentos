"""Degenerate-OCR guard, long in-line phrase (issue #2696, spec document-image-read R-18).

The measured failure (TADS-68137): the vision model read the head of an order-detail table,
then repeated one 8-token phrase INSIDE a single table cell until ``max_tokens`` (the text
stops mid-word). No LINE repeated and R-8 only looked for phrases of <= 6 tokens inside a
line, so the page was neither retried nor cut and the amount line after it was lost.

Each group is RED when ``OCR_REPEAT_MAX_PERIOD_TOKENS`` goes back to 6:

1. an 8-token phrase repeated in one line is detected and cut to one occurrence
2. the ceiling itself: 16 tokens caught, 17 tokens (one line) not caught, 17 per LINE caught
3. page level: ``resolve_degenerate`` retries exactly once and uses a clean retry
4. legitimate repetition (digits / table characters only) is still NOT a loop

Pure functions + a counted retry double. Synthetic text, no image, no PII.
"""
from __future__ import annotations

from services.runtime.knowledge.metrics_extra import OCR_SANITIZED
from services.runtime.knowledge.ocr_degenerate import (
    OCR_REPEAT_MAX_PERIOD_TOKENS,
    OCR_REPEAT_MIN,
    cut_repeats,
    find_repeat_spans,
    resolve_degenerate,
)

HEAD = ("| Sản phẩm | Số lượng | Thành tiền |\n| --- | --- | --- |\n"
        "| Cáp sạc A | 1 | 150.000 |")
PHRASE_8 = "Cáp sạc nhanh 20W Type-C dài 1m trắng"  # 8 whitespace-separated tokens
#: the loop of the real failure: one table cell, same phrase over and over, cut mid-word
CELL_LOOP = "| Chi tiết | " + (PHRASE_8 + " ") * 9 + "Cáp sạc nhanh 20W Type-C dài 1m trắ"
DEGENERATE = HEAD + "\n" + CELL_LOOP
CLEAN = HEAD + "\n| Tổng cộng | | 150.000 |"


def _phrase(tokens: int) -> str:
    """``tokens`` distinct whitespace-separated tokens, each holding a letter."""
    return " ".join(f"tu{k}" for k in range(1, tokens + 1))


def _count(kind: str) -> float:
    return OCR_SANITIZED.labels(kind=kind)._value.get()


# ── Group 1: an 8-token phrase repeated inside ONE line ──────────────────────


def test_the_ceiling_is_sixteen_tokens():
    assert OCR_REPEAT_MAX_PERIOD_TOKENS == 16
    assert len(PHRASE_8.split()) == 8 and OCR_REPEAT_MIN == 8


def test_an_eight_token_phrase_looping_inside_one_cell_is_detected():
    assert len(DEGENERATE.splitlines()) == 4          # the loop is NOT a repeated line
    assert find_repeat_spans(DEGENERATE)


def test_the_cut_keeps_the_table_head_and_exactly_one_occurrence_of_the_phrase():
    cut = cut_repeats(DEGENERATE)

    assert cut.startswith(HEAD)
    assert cut.count(PHRASE_8) == 1
    assert len(cut) < len(DEGENERATE) // 2            # the loop is gone, not just flagged


def test_the_phrase_must_repeat_the_minimum_number_of_times():
    below = "| Chi tiết | " + (PHRASE_8 + " ") * (OCR_REPEAT_MIN - 1) + "|"
    at_min = "| Chi tiết | " + (PHRASE_8 + " ") * OCR_REPEAT_MIN + "|"

    assert find_repeat_spans(HEAD + "\n" + below) == []
    assert find_repeat_spans(HEAD + "\n" + at_min)


# ── Group 2: the ceiling is 16 tokens, no more ───────────────────────────────


def test_a_sixteen_token_phrase_repeated_in_one_line_is_caught():
    text = HEAD + "\n| " + (_phrase(16) + " ") * OCR_REPEAT_MIN + "|"

    assert find_repeat_spans(text)
    assert cut_repeats(text).count(_phrase(16)) == 1


def test_a_seventeen_token_phrase_repeated_in_one_line_is_not_caught():
    text = HEAD + "\n| " + (_phrase(17) + " ") * (OCR_REPEAT_MIN + 4) + "|"

    assert find_repeat_spans(text) == []
    assert cut_repeats(text) == text.strip()


def test_a_seventeen_token_phrase_repeated_as_whole_lines_is_still_caught():
    text = HEAD + "\n" + "\n".join([_phrase(17)] * OCR_REPEAT_MIN)

    assert find_repeat_spans(text)


# ── Group 3: page level — retry once, a clean retry replaces the loop ────────


def test_a_clean_retry_is_used_and_the_retry_runs_exactly_once():
    calls: list[int] = []

    def retry() -> tuple[str, int]:
        calls.append(1)
        return CLEAN, 50

    detected, recovered = _count("degenerate_detected"), _count("degenerate_recovered")

    text, tokens = resolve_degenerate(DEGENERATE, 120, retry, page_no=1, total=1)

    assert text == CLEAN
    assert len(calls) == 1
    assert tokens == 170                               # both reads are costed
    assert _count("degenerate_detected") == detected + 1
    assert _count("degenerate_recovered") == recovered + 1


def test_a_page_without_a_loop_never_calls_the_retry():
    def retry() -> tuple[str, int]:
        raise AssertionError("a clean page must not be retried")

    assert resolve_degenerate(CLEAN, 120, retry, page_no=1, total=1) == (CLEAN, 120)


# ── Group 4: legitimate repetition is NOT a loop ─────────────────────────────


def test_identical_table_rows_of_digits_and_table_characters_are_not_a_loop():
    rows = "| 12 | 345 | 6 |\n" * (OCR_REPEAT_MIN + 2)
    text = HEAD + "\n" + rows

    assert find_repeat_spans(rows) == []
    assert find_repeat_spans(text) == []
    assert cut_repeats(text) == text.strip()
