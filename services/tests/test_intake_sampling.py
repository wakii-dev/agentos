"""Column-sampling JSON-safety (routes_intake R-05).

Regression for the real ALEPAY đối-soát: customer sheets carry date columns →
``pandas.Timestamp`` cells, which are not JSON-serializable and are neither NaN nor a
numpy scalar with ``.item()``. The sample-columns response must coerce them (ISO
string) or the endpoint 500s ("Object of type Timestamp is not JSON serializable").
"""
from __future__ import annotations

import datetime
import json
import tempfile
from pathlib import Path

import pandas as pd
import pytest

from services.api._intake_sampling import _clean_row, _read_row_sample


def test_clean_row_coerces_timestamp_to_iso_string():
    row = {"ngay": pd.Timestamp("2026-05-19 08:30:00"), "so_tien": 1500}
    clean = _clean_row(row)
    assert clean["ngay"] == "2026-05-19T08:30:00"
    assert clean["so_tien"] == 1500
    json.dumps(clean)  # must not raise


def test_clean_row_coerces_python_datetime_and_date():
    row = {
        "dt": datetime.datetime(2026, 5, 19, 8, 30),
        "d": datetime.date(2026, 5, 19),
    }
    clean = _clean_row(row)
    assert clean["dt"] == "2026-05-19T08:30:00"
    assert clean["d"] == "2026-05-19"
    json.dumps(clean)


def test_clean_row_coerces_nan_and_nat_to_none():
    row = {"missing_num": float("nan"), "missing_date": pd.NaT, "ok": "x"}
    clean = _clean_row(row)
    assert clean["missing_num"] is None
    assert clean["missing_date"] is None
    assert clean["ok"] == "x"
    json.dumps(clean)


def test_read_row_sample_on_xlsx_with_date_column_is_json_serializable():
    # Reproduces the real ALEPAY failure: an .xlsx whose cells include real dates.
    df = pd.DataFrame(
        {
            "Ngày GD": pd.to_datetime(["2026-05-18", "2026-05-19"]),
            "Số tiền": [1000, 2000],
            "Mã": ["A1", "A2"],
        }
    )
    fd, name = tempfile.mkstemp(suffix=".xlsx", prefix="intake_test_")
    path = Path(name)
    try:
        with open(fd, "wb"):
            pass
        df.to_excel(path, index=False)
        # ``_read_row_sample`` returns ``(rows, column_meta)`` — it started doing so in the
        # derive-date-format work, but this test kept reading the 2-tuple AS the row list.
        # ``len(rows) == 2`` happened to hold (a 2-tuple), so the assertion went vacuous and
        # masked the change instead of failing loudly. Unpack it.
        rows, column_meta = _read_row_sample(path, ["Ngày GD", "Số tiền", "Mã"])
        assert rows is not None and len(rows) == 2
        # The whole sample must serialize cleanly (this is what the endpoint does).
        json.dumps(rows)
        assert rows[0]["Ngày GD"].startswith("2026-05-18")
        # A REAL date column is flagged so the derive picker can auto-fill its format.
        assert column_meta.get("Ngày GD", {}).get("is_datetime") is True
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
