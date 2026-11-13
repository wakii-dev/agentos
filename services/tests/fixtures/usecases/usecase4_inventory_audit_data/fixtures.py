"""Slightly-dirty fixture data for usecase 4 — Inventory / stock-movement audit.

A real-life warehouse stock-movement audit. Two scan feeds (System A = the
handheld-scanner export, System B = the WMS API dump) record per-SKU stock
movements (receipts ``in`` / issues ``out``); an opening-balance table holds each
SKU's start-of-period quantity and the *reported* closing balance the warehouse
team keyed in. The audit team must derive the EXPECTED closing balance
(``opening + net_movement``), reconcile it against the reported closing, flag
negative-stock and variance anomalies, score severity, and report.

SINGLE SOURCE OF TRUTH: the dirty source records (the two feeds incl. their blank
footer rows + the balance table) live in the runtime team module
(``services.runtime.ai.builtin_usecase4_data``) so the LIVE seed can embed them.
Here we build the golden's DataFrames from the SAME records via the SAME
``records_to_frame`` the live run uses at fetch time — so the golden and the
one-click live run are byte-identical (no duplication, no drift). ``DEFAULT_MOVEMENT_TYPE``
is imported from that same SoT so the spec and the golden stay in lock-step.

The data is deliberately DIRTY so the team's clean / fill / drop operations have
real work:

* a blank row (all-null) in EACH movement feed → ``drop_rows`` removes it;
* one movement row with a MISSING ``movement_type`` → ``fill`` defaults it to
  ``"in"`` (a receipt) before the sign is derived;
* SKU ``S003`` issues are split across BOTH feeds (concat-merge must combine them);
* SKU ``S002`` goes NEGATIVE (opening 40, issues 60 → closing -20) → ``detect``
  flags an oversell;
* SKU ``S003`` has a reported-vs-expected closing VARIANCE (expected 200,
  reported 180) → ``reconcile`` flags a mismatch.

There is NO real PII: SKUs are ``S00x``, warehouses are codes ``WH1``/``WH2``,
quantities are round synthetic numbers. Every number is hand-chosen so the golden
assertions are EXACT (see the ``EXPECTED_*`` constants), and the data is static
(no wall-clock / RNG) so the team's output is byte-stable across runs.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase4_data import (
    USECASE4_BALANCE_RECORDS,
    USECASE4_SOURCE_A_RECORDS,
    USECASE4_SOURCE_B_RECORDS,
)
from services.runtime.ai.builtin_usecase4_team import DEFAULT_MOVEMENT_TYPE
from services.runtime.specs.run_skill_spec_exec import records_to_frame


def source_a_df() -> pd.DataFrame:
    """Feed A (handheld scanner) incl. the trailing all-blank footer — from the SoT records."""
    return records_to_frame(USECASE4_SOURCE_A_RECORDS)


def source_b_df() -> pd.DataFrame:
    """Feed B (WMS dump) incl. the trailing all-blank footer — from the SoT records."""
    return records_to_frame(USECASE4_SOURCE_B_RECORDS)


def balance_df() -> pd.DataFrame:
    return records_to_frame(USECASE4_BALANCE_RECORDS)


# ── Expected results (the golden contract) ────────────────────────────────────
#
# After clean + fill + sign-derivation + concat-merge, the per-SKU NET movement
# (sum of signed qty; in = +, out = -):
#   S001:  +50 - 30                 = +20
#   S002:        - 60               = -60
#   S003:  +100 - 50 (A) - 50 (B)   =   0
#   S004:  +75 (filled "in")        = +75
#   S005:        - 30               = -30
EXPECTED_NET_MOVEMENT = {
    "S001": 20.0,
    "S002": -60.0,
    "S003": 0.0,
    "S004": 75.0,
    "S005": -30.0,
}

# Per-SKU number of movement lines that survived the clean (used by the aggregate
# count + the approval summary). Blank rows are dropped first.
EXPECTED_MOVEMENT_LINES = {
    "S001": 2,
    "S002": 1,
    "S003": 3,   # 2 from feed A + 1 from feed B
    "S004": 1,
    "S005": 1,
}

# Expected closing = opening + net_movement:
#   S001: 100 + 20 = 120
#   S002:  40 - 60 = -20   (NEGATIVE STOCK → oversell anomaly)
#   S003: 200 +  0 = 200
#   S004:   0 + 75 =  75
#   S005:  30 - 30 =   0
EXPECTED_CLOSING = {
    "S001": 120.0,
    "S002": -20.0,
    "S003": 200.0,
    "S004": 75.0,
    "S005": 0.0,
}

# Reconcile variance = expected_closing - reported_closing:
#   S001: 120 - 120 =   0   (match)
#   S002: -20 - -20 =   0   (match — the value is negative but RECONCILES)
#   S003: 200 - 180 = +20   (MISMATCH → variance flagged)
#   S004:  75 -  75 =   0   (match)
#   S005:   0 -   0 =   0   (match)
EXPECTED_VARIANCE = {
    "S001": 0.0,
    "S002": 0.0,
    "S003": 20.0,
    "S004": 0.0,
    "S005": 0.0,
}

# Only S002 ends with NEGATIVE stock (closing < 0 → oversell).
EXPECTED_NEGATIVE_STOCK_SKUS = {"S002"}

# Only S003's reported closing diverges from expected (a reconcile mismatch).
EXPECTED_VARIANCE_SKUS = {"S003"}

# Severity score per SKU (the scorer's contract):
#   score = (2 if closing < 0 else 0) + (1 if abs(variance) > 0 else 0)
#   S001: 0 + 0 = 0
#   S002: 2 + 0 = 2   (negative stock)
#   S003: 0 + 1 = 1   (variance)
#   S004: 0 + 0 = 0
#   S005: 0 + 0 = 0
EXPECTED_SEVERITY = {
    "S001": 0,
    "S002": 2,
    "S003": 1,
    "S004": 0,
    "S005": 0,
}

# Approval summary (a single global-aggregate row): how many SKUs were audited,
# how many have a non-zero severity (i.e. need attention), and the total severity.
EXPECTED_TOTAL_SKUS = 5
EXPECTED_FLAGGED_SKUS = 2          # S002 + S003
EXPECTED_TOTAL_SEVERITY = sum(EXPECTED_SEVERITY.values())  # 0+2+1+0+0 = 3

__all__ = [
    "DEFAULT_MOVEMENT_TYPE",
    "source_a_df",
    "source_b_df",
    "balance_df",
    "EXPECTED_NET_MOVEMENT",
    "EXPECTED_MOVEMENT_LINES",
    "EXPECTED_CLOSING",
    "EXPECTED_VARIANCE",
    "EXPECTED_NEGATIVE_STOCK_SKUS",
    "EXPECTED_VARIANCE_SKUS",
    "EXPECTED_SEVERITY",
    "EXPECTED_TOTAL_SKUS",
    "EXPECTED_FLAGGED_SKUS",
    "EXPECTED_TOTAL_SEVERITY",
]
