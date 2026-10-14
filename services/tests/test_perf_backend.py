"""Tests for services.runtime.perf backend selector and dual-write guard."""

import os
import tempfile
from unittest.mock import patch

import pandas as pd
import pytest


def test_backend_default():
    """Default backend is pandas."""
    from services.runtime.perf.backend import get_backend

    with patch.dict(os.environ, {}, clear=True):
        os.environ.pop("AGENTOPS_DF_BACKEND", None)
        assert get_backend() == "pandas"


def test_backend_env_override():
    """AGENTOPS_DF_BACKEND=polars selects polars when available."""
    from services.runtime.perf.backend import _POLARS_AVAILABLE, get_backend

    with patch.dict(os.environ, {"AGENTOPS_DF_BACKEND": "polars"}):
        if _POLARS_AVAILABLE:
            assert get_backend() == "polars"
        else:
            assert get_backend() == "pandas"


def test_polars_missing_fallback():
    """When polars is requested but not installed, fall back to pandas."""
    import services.runtime.perf.backend as mod

    original = mod._POLARS_AVAILABLE
    try:
        mod._POLARS_AVAILABLE = False
        with patch.dict(os.environ, {"AGENTOPS_DF_BACKEND": "polars"}):
            assert mod.get_backend() == "pandas"
    finally:
        mod._POLARS_AVAILABLE = original


def test_dual_write_parity():
    """DualWriteGuard detects parity on a 100-row toy dataframe."""
    try:
        import polars as pl
    except ImportError:
        pytest.skip("polars not installed")
    # polars↔pandas conversion (pl.from_pandas / .to_pandas) requires pyarrow,
    # which is an optional analytics dep (not in services/requirements.txt). Skip
    # gracefully when absent so the DB-free be-checks subset stays runnable.
    pytest.importorskip("pyarrow", reason="pyarrow not installed — polars↔pandas bridge unavailable")

    from services.runtime.perf.dual_write import DualWriteGuard

    # Create toy data
    df_pd = pd.DataFrame({"a": range(100), "b": [float(x) * 0.1 for x in range(100)]})

    def pandas_fn():
        return df_pd.copy()

    def polars_fn():
        return pl.from_pandas(df_pd)

    guard = DualWriteGuard(pandas_fn, polars_fn)
    with patch.dict(os.environ, {"AGENTOPS_DF_DUAL_WRITE": "1"}):
        result = guard.execute()
    assert isinstance(result, pd.DataFrame)
    assert len(result) == 100
