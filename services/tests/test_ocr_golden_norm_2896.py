"""ocr-core-quality #2896 — OCR golden scorer matching defects (Validation component).

A miss analysis of golden v1 (82 images) found fields the OCR read correctly but the scorer
(:func:`.ocr_golden_norm.in_text` / :func:`.ocr_golden_norm.norm`) did not match. One test
per defect class, each red when its fix is reverted. All values are synthetic.
"""

from __future__ import annotations

import pytest

from services.runtime.ai.eval.ocr_golden_norm import (
    in_text,
    norm,
    norm_amount,
    norm_datetime,
    strip_markdown,
)


# ── 1. amount tokens never span a separator between two amounts ─────────────


def test_amount_tokens_do_not_merge_across_comma_space_pipe_or_line_break():
    text = "| Đơn | 120500, 75000 | 998877665544 |\n| Tổng | 1.250.000 đ |\n31000\n42000"
    for value in (120500, 75000, 998877665544, 1250000, 31000, 42000):
        assert in_text("amount", value, text), value
    assert not in_text("amount", 75000998877665544, text)  # across a table pipe
    assert not in_text("amount", 3100042000, text)  # across a line break


def test_amount_space_between_digit_groups_is_not_a_thousands_separator():
    # no golden amount is written "1 250 000": the groups stay separate numbers
    text = "Số tiền 1 250 000"
    assert not in_text("amount", 1250000, text)
    assert in_text("amount", 250, text)
    # a single "." / "," between groups is still a thousands separator
    assert in_text("amount", 1250000, "Số tiền 1,250,000đ")


# ── 2. a million unit scales the number on both sides ───────────────────────


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("3.75Tr", 3750000),
        ("3,5 triệu", 3500000),
        ("12tr", 12000000),
        ("2 Triệu", 2000000),
        ("3 triệu đồng", 3000000),  # a currency word after the unit
    ],
)
def test_amount_million_unit_label_side(raw, want):
    assert norm("amount", raw) == want
    assert norm_amount(raw) == want


def test_amount_million_unit_ocr_side_matches_label():
    label = norm("amount", "3.75Tr")
    assert in_text("amount", label, "Máy lọc nước từ 3.75Tr Gia dụng")
    assert not in_text("amount", 375, "Máy lọc nước từ 3.75Tr Gia dụng")
    # a word starting with "tr" after a number is not a unit
    assert not in_text("amount", 5000000, "5 trang")
    # the decimal-tail rule without a unit is unchanged
    assert norm_amount("150.000,00 đ") == 150000


# ── 3. AM/PM / SA/CH must be a whole word ────────────────────────────────────


def test_time_marker_needs_a_word_boundary():
    text = "08:41 \nChi tiết giao dịch"
    assert in_text("time", norm("time", "08:41"), text)
    assert not in_text("time", "20:41", text)
    assert in_text("time", "20:41", "08:41 CH\nChi tiết")
    assert in_text("time", "20:41", "08:41 PM")
    assert not in_text("time", "08:41", "08:41 PM")


# ── 4. HTML entities and <br> in table cells ─────────────────────────────────


def test_strip_markdown_unescapes_entities_and_br():
    assert (
        strip_markdown("| Nhân viên: 10001 - Trần &lt;br&gt; Văn Bình |")
        == "Nhân viên: 10001 - Trần Văn Bình"
    )
    assert strip_markdown("a<br>b<BR/>c<br />d &amp; e") == "a b c d & e"
    assert in_text(
        "person_name",
        norm("person_name", "10001 - Trần Văn Bình"),
        "| Nhân viên | 10001 - Trần <br> Văn Bình |",
    )
    assert in_text(
        "person_name",
        norm("person_name", "10001 - Trần Văn Bình"),
        "| Nhân viên | 10001 - Trần &lt;br&gt; Văn Bình |",
    )


# ── 5. month-first taskbar dates ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("3/21/2026", "2026-03-21"),  # second part > 12 ⇒ m/d/y
        ("21/3/2026", "2026-03-21"),  # first part > 12 ⇒ d/m/y
        ("4/5/2026", "2026-05-04"),  # ambiguous ⇒ d/m/y (default)
        ("7:05 PM 3/21/2026", "2026-03-21T19:05"),
        ("3-21-2026", "2026-03-21"),
    ],
)
def test_month_first_date_when_day_cannot_be_month(raw, want):
    assert norm_datetime(raw) == want
    assert norm("date" if "T" not in want else "datetime", raw) == want


def test_month_first_date_ocr_side_matches_label():
    label = norm("datetime", "7:05 PM 3/21/2026")
    assert in_text("datetime", label, "Taskbar 7:05 PM\n3/21/2026")
    assert in_text("date", norm("date", "3/21/2026"), "| Ngày | 21/03/2026 |")
    assert not in_text("date", "2026-21-03", "3/21/2026")


def test_amount_list_label_matches_the_same_list_in_the_text():
    # a list-valued amount label "a, b" normalises to one value; the text writing the same
    # list still matches it, and each member matches on its own
    label = norm("amount", "120500, 75000")
    text = "| Đơn | 120500, 75000 | 998877665544 |"
    assert in_text("amount", label, text)
    assert not in_text("amount", label, "| Đơn | 120500 | 75000 |")


# ── 6. agreed labels are scored with the CURRENT normaliser, not the stored one ──


def test_load_golden_renormalizes_agreed_fields_with_the_current_norm(tmp_path):
    import json

    from services.runtime.ai.eval.ocr_golden_data import load_golden

    stale = {"name": "f", "kind": "date", "value": "11/25/2026", "value_norm": "stale",
             "status": "agreed"}
    disputed = {"name": "g", "kind": "other", "value": "x", "value_norm": "kept",
                "status": "disputed"}
    rows = {
        "items.jsonl": [{"key": "k1"}],
        "labels.jsonl": [{"key": "k1", "fields": [stale, disputed]}],
        "disputed.jsonl": [],
        "review_queue.jsonl": [],
    }
    for name, recs in rows.items():
        (tmp_path / name).write_text("".join(json.dumps(r) + "\n" for r in recs))
    fields = load_golden(tmp_path, use_review=False).labels["k1"]["fields"]
    assert fields[0]["value_norm"] == norm("date", "11/25/2026") == "2026-11-25"
    assert fields[1]["value_norm"] == "kept"  # not agreed ⇒ untouched
