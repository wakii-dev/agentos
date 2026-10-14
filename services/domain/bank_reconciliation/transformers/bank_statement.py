"""Bank statement transformer — load and normalize bank statement files."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def load(file_path: str | Path) -> pd.DataFrame:
    """Load a bank statement file and normalize columns.

    TBD: Finance confirm bank statement column schema per bank format.

    Expected output columns: txn_date, amount, currency, reference,
    description, balance, txn_id.
    """
    raise NotImplementedError(
        "TBD: Finance confirm bank statement schema and supported formats"
    )
