"""Degenerate-OCR guard, every shape (issue #2823, spec ocr-core-quality R-4).

The measured failures (S1 baseline, ``tmp/ocr-core/baseline.md`` §2/§3 L4):

* ``008-1.png`` (TADS-68219/68375/68439): the vision model wrote 47.304 ``-`` back to back
  and stopped at ``max_tokens=3000``. That is ONE giant token without a letter, so the
  phrase/line detector of R-8/R-18 never saw a repeat: 1 call, out=3000, no retry.
* the same image at another budget repeated ``| |`` until 3.000 tokens — a run of empty
  table cells, which R-8 treats as a legitimate table skeleton.
* a page that reaches ``max_tokens`` without any repeat was never retried (AD-10).

Each group is RED when its part of R-4 is removed:

1. a single character run ≥ ``OCR_CHAR_RUN_MIN`` is a loop (detected + cut)
2. a run of ≥ ``OCR_EMPTY_CELL_RUN_MIN`` empty cells in one row is a loop (detected + cut)
3. page level: both loops are retried once (with the retry budget when the cap was hit)
   and cut when the retry still loops
4. page level: a cap-hit page without a loop is retried exactly once with the retry
   budget; the better read is kept WHOLE (no non-repeating text is cut)
5. a real table (rows that differ, empty cells below the constant) is not a loop: no
   retry, nothing cut

Pure functions + a counted retry double. Synthetic text, no image, no PII.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge.metrics_extra import OCR_SANITIZED
from services.runtime.knowledge.ocr_degenerate import (
    OCR_CHAR_RUN_MIN,
    OCR_EMPTY_CELL_RUN_MIN,
    cut_repeats,
    find_repeat_spans,
    resolve_degenerate,
)

HEAD = ("| Sản phẩm | Số lượng | Thành tiền |\n| --- | --- | --- |\n"
        "| Cáp sạc A | 1 | 150.000 |")
DASH_LOOP = HEAD + "\n" + "-" * 47304                 # S1: 008-1.png, O560
PIPE_LOOP = HEAD + "\n" + "| " * 3000                 # S1: 008-1.png, P280
CLEAN = HEAD + "\n| Tổng cộng | | 150.000 |"
RETRY_BUDGET = 1120
#: long, non-repeating page text that a real read can cut off at max_tokens
CAP_TEXT = HEAD + "\n" + "\n".join(
    f"| Dòng {k} | {k} | {k * 1000} |" for k in range(1, 200))


def _count(kind: str) -> float:
    return OCR_SANITIZED.labels(kind=kind)._value.get()


class _Retry:
    """Counted retry double; records the keyword arguments of every call."""

    def __init__(self, result):
        self.result = result
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


# ── Group 1: a single character run ──────────────────────────────────────────


def test_the_char_run_constant_is_named_and_documented():
    assert OCR_CHAR_RUN_MIN == 200


def test_a_dash_run_of_47k_is_detected_and_cut_to_one_character():
    assert find_repeat_spans(DASH_LOOP)
    cut = cut_repeats(DASH_LOOP)

    assert cut == HEAD + "\n-"
    assert len(cut) < 200


def test_the_char_run_must_reach_the_constant():
    assert find_repeat_spans(HEAD + "\n" + "-" * (OCR_CHAR_RUN_MIN - 1)) == []
    assert find_repeat_spans(HEAD + "\n" + "-" * OCR_CHAR_RUN_MIN)


def test_text_after_a_char_run_is_kept():
    text = HEAD + "\n" + "." * 5000 + " Tổng cộng: 150.000"

    assert cut_repeats(text) == HEAD + "\n. Tổng cộng: 150.000"


# ── Group 2: a run of empty cells in one row ─────────────────────────────────


def test_the_empty_cell_constant_starts_from_the_s1_measurement():
    assert OCR_EMPTY_CELL_RUN_MIN == 40                # S1: ">= 40 empty cells in a row"


def test_three_thousand_empty_cells_are_detected_and_cut_to_one_cell():
    assert find_repeat_spans(PIPE_LOOP)
    cut = cut_repeats(PIPE_LOOP)

    assert cut == HEAD + "\n| |"


def test_the_empty_cell_run_must_reach_the_constant():
    below = HEAD + "\n|" + " |" * (OCR_EMPTY_CELL_RUN_MIN - 1)
    at_min = HEAD + "\n|" + " |" * OCR_EMPTY_CELL_RUN_MIN

    assert find_repeat_spans(below) == []
    assert find_repeat_spans(at_min)


def test_cells_around_an_empty_cell_run_are_kept_with_their_borders():
    text = "| Mã đơn | 123 |" + " |" * 100 + " Tổng | 5 |"

    assert cut_repeats(text) == "| Mã đơn | 123 | | Tổng | 5 |"


# ── Group 3: page level — loops are retried once, then cut ───────────────────


@pytest.mark.parametrize("loop", [DASH_LOOP, PIPE_LOOP], ids=["dash", "pipe"])
def test_a_loop_that_hit_the_cap_is_retried_once_with_the_retry_budget_then_cut(loop):
    retry = _Retry((loop, 3100, True))
    detected, truncated = _count("degenerate_detected"), _count("degenerate_truncated")

    text, tokens = resolve_degenerate(loop, 3100, retry, page_no=1, total=1, cap_hit=True,
                                      retry_image_tokens=RETRY_BUDGET)

    assert retry.calls == [{"image_tokens": RETRY_BUDGET}]
    assert text == cut_repeats(loop) and len(text) < 200
    assert tokens == 6200
    assert _count("degenerate_detected") == detected + 1
    assert _count("degenerate_truncated") == truncated + 1


def test_a_loop_without_the_cap_is_retried_once_with_the_same_parameters():
    retry = _Retry((CLEAN, 50))

    text, tokens = resolve_degenerate(PIPE_LOOP, 120, retry, page_no=1, total=1)

    assert retry.calls == [{}]                         # unchanged R-8 retry, no budget
    assert (text, tokens) == (CLEAN, 170)


# ── Group 4: page level — cap hit without a loop ─────────────────────────────


def test_a_cap_hit_page_is_retried_exactly_once_with_the_retry_budget():
    retry = _Retry((CLEAN, 900, False))

    text, tokens = resolve_degenerate(CAP_TEXT, 3100, retry, page_no=1, total=1,
                                      cap_hit=True, retry_image_tokens=RETRY_BUDGET)

    assert retry.calls == [{"image_tokens": RETRY_BUDGET}]
    assert (text, tokens) == (CLEAN, 4000)             # a retry that finished replaces it


def test_still_at_the_cap_without_a_loop_keeps_the_better_read_whole():
    shorter = HEAD + "\n| Dòng 1 | 1 | 1000 |"
    retry = _Retry((shorter, 3100, True))
    detected, truncated = _count("degenerate_detected"), _count("degenerate_truncated")

    text, tokens = resolve_degenerate(CAP_TEXT, 3100, retry, page_no=1, total=1,
                                      cap_hit=True, retry_image_tokens=RETRY_BUDGET)

    assert len(retry.calls) == 1
    assert text == CAP_TEXT                            # not one character of it is cut
    assert tokens == 6200
    assert _count("degenerate_detected") == detected   # not a loop
    assert _count("degenerate_truncated") == truncated


def test_a_longer_retry_still_at_the_cap_is_kept_whole():
    longer = CAP_TEXT + "\n| Dòng 200 | 200 | 200000 |"
    retry = _Retry((longer, 3100, True))

    text, _ = resolve_degenerate(CAP_TEXT, 3100, retry, page_no=1, total=1, cap_hit=True,
                                 retry_image_tokens=RETRY_BUDGET)

    assert text == longer


def test_a_failed_cap_retry_keeps_the_first_read_whole():
    retry = _Retry(None)

    assert resolve_degenerate(CAP_TEXT, 3100, retry, page_no=1, total=1, cap_hit=True,
                              retry_image_tokens=RETRY_BUDGET) == (CAP_TEXT, 3100)
    assert len(retry.calls) == 1


def test_token_cap_hit_stays_counted_at_the_call_site_not_here():
    cap_hits = _count("token_cap_hit")

    resolve_degenerate(CAP_TEXT, 3100, _Retry((CAP_TEXT, 3100, True)), page_no=1,
                       total=1, cap_hit=True, retry_image_tokens=RETRY_BUDGET)

    assert _count("token_cap_hit") == cap_hits


def test_a_cap_hit_without_a_retry_budget_fails_loud():
    with pytest.raises(ValueError):
        resolve_degenerate(CAP_TEXT, 3100, _Retry(None), page_no=1, total=1, cap_hit=True)


# ── Group 5: a real table is not a loop ──────────────────────────────────────


def test_a_twelve_row_table_with_empty_cells_and_different_rows_costs_one_call():
    page = HEAD + "\n" + "\n".join(f"| Mục {k} | | |" for k in range(1, 13))
    retry = _Retry(None)
    detected = _count("degenerate_detected")

    assert find_repeat_spans(page) == []
    assert resolve_degenerate(page, 120, retry, page_no=1, total=1) == (page, 120)
    assert retry.calls == []
    assert _count("degenerate_detected") == detected


def test_a_wide_form_row_below_the_constant_and_long_separators_are_not_a_loop():
    wide = "| Ghi chú |" + " |" * (OCR_EMPTY_CELL_RUN_MIN - 2)
    separator = "|" + "-" * 120 + "|" + "-" * 120 + "|"
    text = HEAD + "\n" + wide + "\n" + separator + "\n" + "| | |\n" * 40

    assert find_repeat_spans(text) == []
    assert cut_repeats(text) == text.strip()
