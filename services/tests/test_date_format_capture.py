"""Standalone tests for RD-3 date-format capture (pure — no PG harness).

Run: PYTHONPATH=<repo> .venv/bin/python -m pytest services/tests/test_date_format_capture.py
"""
from __future__ import annotations

import pytest

from services.runtime.smart_detection import infer_date_format, detect_phases
from services.runtime.ai.spec_inputs import (
    extract_recording_param_formats,
    recording_param_inputs,
)


# ── infer_date_format ────────────────────────────────────────────────────────
@pytest.mark.parametrize("literal,expected", [
    ("08/07/2026", "dd/MM/yyyy"),   # VN day-first default
    ("8/7/2026", "d/M/yyyy"),       # non-padded
    ("08-07-2026", "dd-MM-yyyy"),
    ("08.07.2026", "dd.MM.yyyy"),
    ("2026-07-08", "yyyy-MM-dd"),   # ISO
    ("2026/07/08", "yyyy/MM/dd"),
    ("", ""),
    ("not a date", ""),
    ("08/07-2026", ""),             # mixed separators → no clean token
])
def test_infer_date_format(literal, expected):
    assert infer_date_format(literal) == expected


# ── detect_phases attaches date_format on a date_field step ──────────────────
def test_detect_phases_attaches_date_format():
    steps = [
        {"action": "input", "sensitive": False, "value": "08/07/2026",
         "selectors": [{"strategy": "css", "value": "#fromDate"}]},
    ]
    out = detect_phases(steps)
    df = [s for s in out if "date_field" in s.get("tags", [])]
    assert df, "no date_field detected"
    assert df[0].get("date_format") == "dd/MM/yyyy", df[0]


# ── format threading: step date_format → run-form input.format ───────────────
def test_extract_recording_param_formats():
    steps = [
        {"value": "{{runtime.from_Date}}", "date_format": "dd/MM/yyyy"},
        {"value": "{{runtime.to_Date}}", "date_format": "dd/MM/yyyy"},
        {"value": "static", "date_format": "yyyy-MM-dd"},  # no runtime placeholder → ignored
    ]
    fmts = extract_recording_param_formats(steps)
    assert fmts == {"from_Date": "dd/MM/yyyy", "to_Date": "dd/MM/yyyy"}


def test_recording_param_inputs_carries_format():
    inputs = recording_param_inputs(["from_Date", "note"], {"from_Date": "dd/MM/yyyy"})
    by_name = {i["name"]: i for i in inputs}
    assert by_name["from_Date"]["type"] == "date"
    assert by_name["from_Date"]["format"] == "dd/MM/yyyy"
    # A non-date param never gets a format; a date param without a captured format omits it.
    assert "format" not in by_name["note"]
    inputs2 = recording_param_inputs(["to_Date"])  # no formats supplied
    assert "format" not in inputs2[0]
