"""#3207: ``parse_iso8601_utc`` / ``parse_series`` with a bulk group where NO value is readable.

ICT answers an unknown promotion code with ``creationTime = "0001-01-01T00:00:00"`` (before the
datetime64[ns] range). That group came back all-NaT without the UTC tag, which turned the UTC
column into ``object`` and made ``.dt`` crash (INC-21.2 ``s05b_dates_vn`` on dev, FADS-53929).
"""

from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.datetime_util import parse_iso8601_utc, parse_series


@pytest.mark.parametrize("values", [
    ["0001-01-01T00:00:00"],
    ["0001-01-01T00:00:00", "0001-01-01T00:00:00"],
    ["0001-01-01T00:00:00+07:00"],  # the same value, in the offset-bearing group
])
def test_group_with_no_readable_value_stays_a_utc_datetime_column_of_nat(values):
    out = parse_iso8601_utc(pd.Series(values, dtype=object))
    assert str(out.dtype) == "datetime64[ns, UTC]"
    assert out.isna().all()
    assert len(out) == len(values)


def test_unreadable_group_next_to_readable_values_keeps_the_readable_ones():
    out = parse_iso8601_utc(pd.Series(
        ["0001-01-01T00:00:00", "2026-12-14T03:21:00+00:00", "2026-12-14T03:21:00"], dtype=object))
    assert str(out.dtype) == "datetime64[ns, UTC]"
    assert out.isna().tolist() == [True, False, False]
    assert list(out.dropna().dt.strftime("%H:%M")) == ["03:21", "03:21"]


def test_parse_series_all_unreadable_is_a_counted_failure_not_a_crash():
    """The caller (derive_column) gets NaT plus the fail-loud counters, never an AttributeError."""
    res = parse_series(pd.Series(["0001-01-01T00:00:00"], dtype=object), "ISO8601")
    assert res.series.isna().all()
    assert (res.failed, res.total) == (1, 1)


def test_parse_series_mixed_unreadable_and_readable_is_a_partial_failure():
    res = parse_series(pd.Series(["0001-01-01T00:00:00", "2026-12-14T03:21:00+00:00"],
                                 dtype=object), "ISO8601")
    assert res.series.isna().tolist() == [True, False]
    assert (res.failed, res.total) == (1, 2)
    assert not res.all_failed
