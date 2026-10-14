"""Dual-write parity guard: run pandas + polars, assert results match."""

import logging
import sys
from typing import Any, Callable

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import polars as pl  # noqa: F401 — presence probe; `pl` is intentionally unused

    _POLARS_AVAILABLE = True
except ImportError:
    _POLARS_AVAILABLE = False


def compare_frames(
    pdf: pd.DataFrame, plf: Any, atol: float = 1e-6, rtol: float = 1e-6
) -> bool:
    """Compare a pandas DataFrame with a polars DataFrame (converted to pandas)."""
    if not _POLARS_AVAILABLE:
        logger.warning("polars not available — cannot compare frames")
        return True
    plf_pd = plf.to_pandas() if hasattr(plf, "to_pandas") else plf
    if list(pdf.columns) != list(plf_pd.columns):
        logger.error("Column mismatch: %s vs %s", list(pdf.columns), list(plf_pd.columns))
        print("DUAL_WRITE MISMATCH: columns differ", file=sys.stderr)
        return False
    if len(pdf) != len(plf_pd):
        logger.error("Row count mismatch: %d vs %d", len(pdf), len(plf_pd))
        print(f"DUAL_WRITE MISMATCH: row count {len(pdf)} vs {len(plf_pd)}", file=sys.stderr)
        return False
    for col in pdf.columns:
        if pdf[col].dtype.kind in ("f", "i"):
            if not np.allclose(
                pdf[col].fillna(0).values,
                plf_pd[col].fillna(0).values,
                atol=atol,
                rtol=rtol,
            ):
                print(f"DUAL_WRITE MISMATCH: column '{col}' values differ", file=sys.stderr)
                return False
        else:
            if not pdf[col].fillna("").equals(plf_pd[col].fillna("")):
                print(f"DUAL_WRITE MISMATCH: column '{col}' values differ", file=sys.stderr)
                return False
    return True


class DualWriteGuard:
    """Run pandas_fn and polars_fn, compare results within tolerance."""

    def __init__(
        self,
        pandas_fn: Callable,
        polars_fn: Callable,
        comparator: Callable = compare_frames,
        atol: float = 1e-6,
        rtol: float = 1e-6,
    ):
        self.pandas_fn = pandas_fn
        self.polars_fn = polars_fn
        self.comparator = comparator
        self.atol = atol
        self.rtol = rtol

    @property
    def enabled(self) -> bool:
        from services.api.config import get_df_dual_write
        return get_df_dual_write()

    def execute(self, *args, **kwargs) -> Any:
        """Run pandas_fn. If dual-write enabled and polars available, also run polars_fn and compare."""
        pdf_result = self.pandas_fn(*args, **kwargs)
        if not self.enabled or not _POLARS_AVAILABLE:
            return pdf_result
        plf_result = self.polars_fn(*args, **kwargs)
        match = self.comparator(pdf_result, plf_result, atol=self.atol, rtol=self.rtol)
        if not match:
            logger.warning("DualWriteGuard: parity mismatch detected")
        return pdf_result
