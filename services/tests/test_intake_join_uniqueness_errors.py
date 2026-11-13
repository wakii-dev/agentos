"""TD-0209: the join-key uniqueness helpers swallow ONLY the expected "no finding" cases
(missing column, unhashable values, not a frame) — any other error is a bug and propagates
instead of being reported as "the keys are unique"."""
from __future__ import annotations

import pandas as pd
import pytest

from services.api._intake_join_uniqueness import _duplicates_in, _numeric_columns


def test_expected_misses_are_no_finding():
    frame = pd.DataFrame({"Mã": ["A", "A", "B"], "Tiền": [1, 2, 3]})
    assert _duplicates_in(frame, "Không có") == (0, 0, [])
    assert _duplicates_in(None, "Mã") == (0, 0, [])
    assert _numeric_columns(None) == []
    assert _duplicates_in(frame, "Mã") == (1, 1, ["A"])
    assert _numeric_columns(frame) == ["Tiền"]


class _Broken:
    columns = ["x"]

    def __getitem__(self, key):
        raise RuntimeError("bug in the frame adapter")


def test_an_unexpected_error_propagates_instead_of_reading_as_unique():
    with pytest.raises(RuntimeError):
        _duplicates_in(_Broken(), "x")
    with pytest.raises(RuntimeError):
        _numeric_columns(_Broken())
