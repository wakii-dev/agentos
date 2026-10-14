"""ERP export transformer — load and normalize ERP/accounting ledger files."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def load(file_path: str | Path) -> pd.DataFrame:
    """Load an ERP export file and normalize columns.

    TBD: Finance confirm ERP export column schema.

    Expected output columns: post_date, amount, currency, reference,
    description, voucher_id, account_code.
    """
    raise NotImplementedError(
        "TBD: Finance confirm ERP export schema and column mapping"
    )
