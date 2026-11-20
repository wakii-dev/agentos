"""#1997 hr-07a T-3d: a pandas date cell must not cross the activity wire as ``{}``.

Root cause: ``jsonsafe_outputs._coerce`` sends a value ``json.dumps`` rejects to
``vars(value)`` when it has a ``__dict__``. A ``pd.Timestamp`` / ``pd.Timedelta`` / ``pd.NaT``
has an empty one, so every date cell of a plain-records frame became ``{}`` (silent data
loss), while a frame-envelope (lineage) kept the ``default=str`` text: two answers for one
cell. Ruling: Timestamp / Timedelta → ``str(value)`` (the text ``default=str`` and a plain
``datetime`` give); NaT → ``None``. Every other value keeps its wire form (pinned below).
"""
from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np
import pandas as pd

from services.runtime.perf import table_transport as tt
from services.runtime.specs import formula_lineage as fl
from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

TS = pd.Timestamp("2026-12-15")


def _with_lineage(frame: pd.DataFrame) -> pd.DataFrame:
    fl.attach_lineage(frame, fl.ColumnLineage(
        {"n": fl.FormulaSpec(kind="binary", op="+", operands=("n", "n"))}))
    return frame


def test_a_datetime_column_crosses_as_text_and_nat_as_none():
    got = jsonsafe_outputs({"rows": pd.DataFrame({"a": [TS, None], "b": ["x", "y"]})})
    assert got == {"rows": [{"a": "2026-12-15 00:00:00", "b": "x"}, {"a": None, "b": "y"}]}


def test_an_object_column_mixing_dates_and_text_keeps_both():
    frame = pd.DataFrame({"m": [pd.Timestamp("2026-01-02"), "15/12/2026", float("nan")]})
    rows = jsonsafe_outputs({"t": frame})["t"]
    assert [r["m"] for r in rows[:2]] == ["2026-01-02 00:00:00", "15/12/2026"]
    assert math.isnan(rows[2]["m"]), "a NaN float cell keeps its current form"


def test_bare_timestamp_timedelta_and_nat():
    got = jsonsafe_outputs({"v": pd.Timestamp("2026-01-01"), "tz": pd.Timestamp("2026-01-01", tz="UTC"),
                            "td": pd.Timedelta("1D 2h"), "nat": pd.NaT,
                            "dt": dt.datetime(2026, 1, 1)})
    assert got == {"v": "2026-01-01 00:00:00", "tz": "2026-01-01 00:00:00+00:00",
                   "td": "1 days 02:00:00", "nat": None, "dt": "2026-01-01 00:00:00"}


def test_a_timedelta_column_crosses_as_text():
    rows = jsonsafe_outputs({"t": pd.DataFrame({"d": pd.to_timedelta(["1D", None])})})["t"]
    assert rows == [{"d": "1 days 00:00:00"}, {"d": None}]


def test_plain_records_and_envelope_give_the_same_date_text():
    """A lineage table crosses as an envelope (``default=str``); a plain one through
    ``_coerce``. One date cell, one text, whichever path it takes."""
    plain = jsonsafe_outputs({"t": pd.DataFrame([{"n": 1, "ts": TS, "td": pd.Timedelta("3h")}])})
    env = jsonsafe_outputs({"t": _with_lineage(pd.DataFrame(
        [{"n": 1, "ts": TS, "td": pd.Timedelta("3h")}]))})
    assert env["t"]["__kind__"] == tt.FRAME_ENVELOPE_KIND
    assert plain["t"] == env["t"]["records"]
    assert plain["t"][0]["ts"] == json.loads(json.dumps(TS, default=str))


def test_other_values_keep_their_wire_form():
    got = jsonsafe_outputs({"i": np.int64(3), "f": np.float64(1.5), "l": [1, "a", None],
                            "arr": np.array([1, 2]), "n": float("nan"),
                            "dt64": np.datetime64("2026-11-03T03:00:00.000000000")})
    assert math.isnan(got.pop("n"))
    assert got == {"i": "3", "f": 1.5, "l": [1, "a", None], "arr": [1, 2],
                   "dt64": "2026-11-03T03:00:00.000000000"}


# Fix round 1 (ruling Stage 2): NaT is ``None`` on EVERY path. ``"NaT"`` text is a silent-wrong:
# ``cell_text("NaT")`` is non-blank, so a blank date would read as filled downstream.
_WHEN = "2026-11-03T03:00:00.000000000"


def test_a_nat_cell_of_an_envelope_is_none_and_its_timestamps_keep_their_text():
    frame = _with_lineage(pd.DataFrame({"n": [1, 2], "ts": [TS, None],
                                        "td": pd.to_timedelta(["3h", None])}))
    got = jsonsafe_outputs({"t": frame})["t"]
    assert got["__kind__"] == tt.FRAME_ENVELOPE_KIND
    assert got["records"] == [{"n": 1, "ts": "2026-12-15 00:00:00", "td": "0 days 03:00:00"},
                              {"n": 2, "ts": None, "td": None}]


def test_a_datetime_array_with_nat_crosses_as_text_and_none():
    arr = np.array([_WHEN, "NaT"], dtype="datetime64[ns]")
    tds = np.array([1, "NaT"], dtype="timedelta64[s]")
    got = jsonsafe_outputs({"arr": arr, "td": tds, "nat64": np.datetime64("NaT")})
    assert got == {"arr": [_WHEN, None], "td": ["1 seconds", None], "nat64": None}


def test_list_cells_of_an_envelope_carry_nat_as_none():
    frame = _with_lineage(pd.DataFrame([{
        "n": 1, "when": np.array([_WHEN, "NaT"], dtype="datetime64[ns]"),
        "mixed": [TS, pd.NaT]}]))
    row = jsonsafe_outputs({"t": frame})["t"]["records"][0]
    assert row["when"] == [_WHEN, None]
    assert row["mixed"] == ["2026-12-15 00:00:00", None]
