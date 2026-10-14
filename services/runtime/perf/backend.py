"""DataFrame backend selector. Routes read operations to pandas or polars."""

import logging

import pandas as pd

logger = logging.getLogger(__name__)

try:
    import polars as pl

    _POLARS_AVAILABLE = True
except ImportError:
    _POLARS_AVAILABLE = False


def get_backend(name: str | None = None) -> str:
    """Return active backend name ('pandas' or 'polars')."""
    if name is None:
        from services.api.config import get_df_backend
        name = get_df_backend()
    requested = name
    if requested == "polars":
        if _POLARS_AVAILABLE:
            return "polars"
        logger.warning("polars requested but not installed — falling back to pandas")
        return "pandas"
    return "pandas"


def read_csv(path: str, **kwargs):
    """Read CSV using the active backend.

    NOT an upload path: a pandas-vs-polars BENCHMARK selector run only over fixed local
    perf fixtures. csv_io.read_csv_robust is pandas-only (encoding/delimiter detection),
    so routing here would defeat the polars arm this bench exists to measure. Marked
    guardrail-ignore by design (D-1 is about untrusted uploads, not bench fixtures).
    """
    backend = get_backend()
    if backend == "polars":
        return pl.read_csv(path, **kwargs)
    return pd.read_csv(path, **kwargs)  # guardrail-ignore: perf bench, fixed local fixtures (not an upload path)


def read_excel(path: str, **kwargs):
    """Read Excel using the active backend.

    NOT an upload path: pandas-vs-polars BENCHMARK selector over fixed local perf
    fixtures (see ``read_csv`` above). Marked guardrail-ignore by design.
    """
    backend = get_backend()
    if backend == "polars":
        return pl.read_excel(path, **kwargs)
    return pd.read_excel(path, **kwargs)  # guardrail-ignore: perf bench, fixed local fixtures (not an upload path)
