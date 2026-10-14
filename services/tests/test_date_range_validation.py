"""Generic date-range validation guard (from > to) — services.runtime.date_range_validation.

Pins the fail-loud guard that rejects an inverted date range BEFORE a recording replay
dispatches. Without it, an inverted range is injected into the portal picker via
page.fill() (bypassing the widget's "to >= from" constraint), never commits, and the
replay hangs at export until timeout, failing with the opaque "downloaded no file".

The guard is GENERIC (detects from/to pairs by field name — no per-use-case hardcode),
STRICT (only from > to; from == to is a valid single-day range) and FAIL-OPEN (skips any
pair it cannot confidently parse/pair, so a legitimate run is never blocked).
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.date_range_validation import (
    DateRangeError,
    assert_valid_date_ranges,
    find_date_range_violations,
    parse_date,
)


# ── parse_date: multi-format + defensive ────────────────────────────────────────

@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-06-30", date(2026, 6, 30)),   # ISO
        ("30/06/2026", date(2026, 6, 30)),   # dd/mm/yyyy (VN portals)
        ("30-06-2026", date(2026, 6, 30)),   # dd-mm-yyyy
        ("2026/06/30", date(2026, 6, 30)),   # yyyy/mm/dd
        ("  30/06/2026  ", date(2026, 6, 30)),  # trimmed
    ],
)
def test_parse_date_known_formats(value, expected):
    assert parse_date(value) == expected


@pytest.mark.parametrize("value", ["", "   ", "not-a-date", "2026-13-01", "31/02/2026", None, 20260630, {"x": 1}])
def test_parse_date_unrecognized_returns_none(value):
    # Non-string / empty / unparseable / impossible dates → None (caller fails open).
    assert parse_date(value) is None


# ── find_date_range_violations: pairing + strictness ────────────────────────────

def test_from_after_to_is_a_violation():
    v = find_date_range_violations({"from_Date": "30/06/2026", "to_Date": "01/06/2026"})
    assert len(v) == 1
    assert v[0]["from_key"] == "from_Date" and v[0]["to_key"] == "to_Date"
    assert v[0]["from_value"] == "2026-06-30" and v[0]["to_value"] == "2026-06-01"


def test_from_before_to_is_valid():
    assert find_date_range_violations({"from_Date": "01/06/2026", "to_Date": "30/06/2026"}) == []


def test_from_equals_to_is_allowed_single_day():
    # STRICT: from == to is a valid single-day range, NOT a violation.
    assert find_date_range_violations({"date_from": "2026-06-01", "date_to": "2026-06-01"}) == []


@pytest.mark.parametrize(
    "from_key,to_key",
    [
        ("from_Date", "to_Date"),        # recording runtime params
        ("date_from", "date_to"),        # smart-detection suggestion names
        ("tu_ngay", "den_ngay"),         # Vietnamese tax portal
        ("startDate", "endDate"),        # camelCase start/end
    ],
)
def test_pairs_detected_across_naming_conventions(from_key, to_key):
    v = find_date_range_violations({from_key: "30/06/2026", to_key: "01/06/2026"})
    assert len(v) == 1 and v[0]["from_key"] == from_key and v[0]["to_key"] == to_key


def test_mixed_formats_across_the_pair_compare_correctly():
    # from ISO, to dd/mm/yyyy — both parse, and 30 Jun > 1 Jun is still caught.
    v = find_date_range_violations({"from_Date": "2026-06-30", "to_Date": "01/06/2026"})
    assert len(v) == 1


# ── fail-open guarantees ────────────────────────────────────────────────────────

def test_unparseable_side_is_skipped_not_blocked():
    # A value this guard cannot parse must NOT block the run (fail-open).
    assert find_date_range_violations({"from_Date": "sometime", "to_Date": "01/06/2026"}) == []


def test_missing_side_of_a_pair_is_skipped():
    assert find_date_range_violations({"from_Date": "30/06/2026"}) == []


def test_unrelated_single_date_field_is_not_a_range():
    # A lone date field with no from/to marker pairing must be ignored.
    assert find_date_range_violations({"birth_date": "01/01/2020"}) == []


def test_ambiguous_field_with_both_markers_is_skipped():
    # A name carrying BOTH a from and a to marker is not a clean endpoint → ignored.
    assert find_date_range_violations({"from_to_date": "30/06/2026", "to_Date": "01/06/2026"}) == []


@pytest.mark.parametrize("inputs", [None, {}, {"note": "hello"}, [1, 2, 3]])
def test_no_recognizable_range_returns_empty(inputs):
    assert find_date_range_violations(inputs) == []


# ── assert_valid_date_ranges: raise/no-raise contract ───────────────────────────

def test_assert_raises_on_inverted_range_with_actionable_message():
    with pytest.raises(DateRangeError) as exc:
        assert_valid_date_ranges({"from_Date": "30/06/2026", "to_Date": "01/06/2026"})
    msg = str(exc.value)
    assert "from_Date" in msg and "to_Date" in msg  # names the offending fields
    assert "2026-06-30" in msg and "2026-06-01" in msg  # and the values


def test_assert_is_noop_on_valid_inputs():
    # No exception for a valid range, an equal range, or inputs with no range at all.
    assert_valid_date_ranges({"from_Date": "01/06/2026", "to_Date": "30/06/2026"})
    assert_valid_date_ranges({"date_from": "2026-06-01", "date_to": "2026-06-01"})
    assert_valid_date_ranges({"note": "no dates here"})
