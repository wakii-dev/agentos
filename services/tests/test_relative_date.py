"""Standalone unit tests for the relative-date resolver (pure logic — no PG harness).

Run: PYTHONPATH=<repo> .venv/bin/python -m pytest services/tests/test_relative_date.py
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta

import pytest

from services.runtime.relative_date import (
    is_relative_descriptor,
    render_date,
    resolve_descriptor,
    resolve_relative,
    resolve_run_inputs,
)

# Fixed reference: Thursday 2026-07-09.
NOW = date(2026, 7, 9)


# ── resolve_relative: day / week offsets ─────────────────────────────────────
@pytest.mark.parametrize("token,expected", [
    ("D", date(2026, 7, 9)),
    ("D-0", date(2026, 7, 9)),
    ("D-1", date(2026, 7, 8)),
    ("D-2", date(2026, 7, 7)),
    ("D-7", date(2026, 7, 2)),
    ("D+1", date(2026, 7, 10)),
    ("W-1", date(2026, 7, 2)),
    ("W-2", date(2026, 6, 25)),
])
def test_day_week_offsets(token, expected):
    assert resolve_relative(token, NOW) == expected


# ── month / year offsets ─────────────────────────────────────────────────────
def test_month_year_offsets():
    assert resolve_relative("M-1", NOW) == date(2026, 6, 9)
    assert resolve_relative("M-12", NOW) == date(2025, 7, 9)
    assert resolve_relative("Y-1", NOW) == date(2025, 7, 9)
    assert resolve_relative("Y+1", NOW) == date(2027, 7, 9)


# ── month-end clamping (relativedelta) ───────────────────────────────────────
def test_month_offset_clamps_end_of_month():
    # 31 Mar minus 1 month → 28 Feb (2026 not a leap year).
    assert resolve_relative("M-1", date(2026, 3, 31)) == date(2026, 2, 28)
    # Leap year: 31 Mar 2024 minus 1 month → 29 Feb.
    assert resolve_relative("M-1", date(2024, 3, 31)) == date(2024, 2, 29)


# ── anchors ──────────────────────────────────────────────────────────────────
def test_month_year_anchors():
    assert resolve_relative("M-1:SOM", NOW) == date(2026, 6, 1)
    assert resolve_relative("M-1:EOM", NOW) == date(2026, 6, 30)
    assert resolve_relative("M0:SOM", NOW) == date(2026, 7, 1)
    assert resolve_relative("M0:EOM", NOW) == date(2026, 7, 31)
    assert resolve_relative("Y-1:SOY", NOW) == date(2025, 1, 1)
    assert resolve_relative("Y-1:EOY", NOW) == date(2025, 12, 31)


def test_week_anchors_monday_start():
    # 2026-07-09 is a Thursday. Monday of that week = 2026-07-06, Sunday = 2026-07-12.
    assert resolve_relative("W0:SOW", NOW) == date(2026, 7, 6)
    assert resolve_relative("W0:EOW", NOW) == date(2026, 7, 12)
    # Last week's Monday.
    assert resolve_relative("W-1:SOW", NOW) == date(2026, 6, 29)


def test_eom_february_leap():
    assert resolve_relative("M0:EOM", date(2024, 2, 10)) == date(2024, 2, 29)
    assert resolve_relative("M0:EOM", date(2026, 2, 10)) == date(2026, 2, 28)


# ── malformed tokens fail loud ───────────────────────────────────────────────
@pytest.mark.parametrize("bad", ["", "X-1", "DD-1", "D-1:XXX", "1D", "D-", "Dabc", "M-1:som"])
def test_malformed_tokens_raise(bad):
    with pytest.raises(ValueError):
        resolve_relative(bad, NOW)


def test_bare_unit_is_offset_zero():
    # A bare unit means offset 0 (today / this period), per the spec examples.
    assert resolve_relative("D", NOW) == NOW
    assert resolve_relative("D0", NOW) == NOW
    assert resolve_relative("M:SOM", NOW) == date(2026, 7, 1)


# ── render_date: format vocab + whitelist ────────────────────────────────────
def test_render_formats():
    d = date(2026, 7, 8)
    assert render_date(d, "dd/MM/yyyy") == "08/07/2026"
    assert render_date(d, "yyyy-MM-dd") == "2026-07-08"
    assert render_date(d, "dd-MM-yyyy") == "08-07-2026"
    assert render_date(d, "MM/dd/yyyy") == "07/08/2026"
    assert render_date(d, "d/M/yyyy") == "8/7/2026"
    assert render_date(d, "dd.MM.yyyy") == "08.07.2026"


def test_render_empty_and_unknown_fallback_iso():
    d = date(2026, 7, 8)
    assert render_date(d, None) == "2026-07-08"
    assert render_date(d, "") == "2026-07-08"
    # Unknown format → ISO fallback (not passed through to a formatter).
    assert render_date(d, "%d evil %Y") == "2026-07-08"


# ── descriptor detection ─────────────────────────────────────────────────────
def test_is_relative_descriptor():
    assert is_relative_descriptor({"relative": "D-1"})
    assert is_relative_descriptor({"relative": "M-1:EOM", "format": "dd/MM/yyyy"})
    assert not is_relative_descriptor({"relative": ""})
    assert not is_relative_descriptor({"relative": "   "})
    assert not is_relative_descriptor("08/07/2026")
    assert not is_relative_descriptor({"from": "x"})
    assert not is_relative_descriptor(None)
    assert not is_relative_descriptor(42)


def test_resolve_descriptor_with_format():
    assert resolve_descriptor({"relative": "D-1", "format": "dd/MM/yyyy"}, NOW) == "08/07/2026"
    assert resolve_descriptor({"relative": "M-1:SOM"}, NOW) == "2026-06-01"  # ISO fallback


# ── resolve_run_inputs: pass-through + backward-compat ───────────────────────
def test_resolve_run_inputs_mixed():
    inputs = {
        "from_Date": {"relative": "D-1", "format": "dd/MM/yyyy"},
        "to_Date": {"relative": "D-1", "format": "dd/MM/yyyy"},
        "region": "HCM",                 # plain literal — untouched
        "legacy_date": "01/01/2026",     # literal date — untouched (backward-compat)
        "chain": "longchau",             # wiring key — untouched
    }
    out = resolve_run_inputs(inputs, NOW)
    assert out["from_Date"] == "08/07/2026"
    assert out["to_Date"] == "08/07/2026"
    assert out["region"] == "HCM"
    assert out["legacy_date"] == "01/01/2026"
    assert out["chain"] == "longchau"
    # Original dict not mutated.
    assert inputs["from_Date"] == {"relative": "D-1", "format": "dd/MM/yyyy"}


def test_resolve_run_inputs_empty():
    assert resolve_run_inputs({}, NOW) == {}


def test_resolve_run_inputs_bad_descriptor_raises():
    with pytest.raises(ValueError):
        resolve_run_inputs({"d": {"relative": "NOPE"}}, NOW)


# ── timezone correctness (F6/RD-6): resolve against the localized 'now' ──────
def test_timezone_boundary_uses_local_calendar_day():
    # 00:30 on 2026-07-09 in Asia/Ho_Chi_Minh (UTC+7) is still 2026-07-08 17:30 UTC.
    # Resolving D-1 must use the ICT calendar day (2026-07-09) → 2026-07-08,
    # NOT the UTC day (2026-07-08) → 2026-07-07.
    ict = timezone(timedelta(hours=7))
    now_ict = datetime(2026, 7, 9, 0, 30, tzinfo=ict)
    assert resolve_relative("D-1", now_ict) == date(2026, 7, 8)
    # The same instant in UTC would be the previous calendar day — prove the caller's
    # localized datetime is what matters (we pass ICT here, as create_scheduled_run will).
    now_utc = now_ict.astimezone(timezone.utc)  # 2026-07-08 17:30 UTC
    assert resolve_relative("D-1", now_utc) == date(2026, 7, 7)
