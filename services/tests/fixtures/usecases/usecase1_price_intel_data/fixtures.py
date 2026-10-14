"""Slightly-dirty fixture data for usecase 1 — Retail price intelligence.

Two product-price source feeds (System A = the POS export, System B = the
marketplace scrape) plus a baseline price table (last-period's agreed prices).
The data is deliberately DIRTY so the team's clean/dedupe/fill operations have
real work:

* a blank row in each feed (all-null) → ``drop_rows`` removes it;
* one USD-priced row in feed B (currency != VND) → ``normalize_currency`` converts;
* SKU ``P002`` appears in BOTH feeds (same price) → ``dedupe`` collapses to one;
* SKU ``P005`` has a price SPIKE vs baseline (+60 %) → ``detect`` flags it;
* prices span three categories so the category aggregate is non-trivial.

There is NO real PII: SKUs are ``P00x``, names are generic product labels, prices
are round synthetic numbers, the FX rate is a fixed constant (no live quote).

Every number here is hand-chosen so the golden assertions are EXACT (see
``EXPECTED_*`` constants), and the data is static (no wall-clock / RNG) so the
team's output is byte-stable across runs.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase1_team import (
    USECASE1_BASELINE_RECORDS,
    USECASE1_PRIOR_RECORDS,
    USECASE1_SOURCE_A_RECORDS,
    USECASE1_SOURCE_B_RECORDS,
)
from services.runtime.ai.builtin_usecase_teams import USD_TO_VND
from services.runtime.specs.run_agent_spec_exec import records_to_frame

# SINGLE SOURCE OF TRUTH: the dirty source records (the two feeds incl. their blank
# footer rows, the baseline table, the prior-period aggregate) live in the runtime
# team module so the LIVE seed can embed them. Here we build the golden's DataFrames
# from the SAME records via the SAME ``records_to_frame`` the live run uses at fetch
# time — so the golden and the one-click live run are byte-identical (no duplication,
# no drift). ``USD_TO_VND`` is imported from that same SoT so the spec and the golden
# stay in lock-step.


def source_a_df() -> pd.DataFrame:
    """Feed A (POS) incl. the trailing all-blank footer row — from the SoT records."""
    return records_to_frame(USECASE1_SOURCE_A_RECORDS)


def source_b_df() -> pd.DataFrame:
    """Feed B (marketplace) incl. the trailing all-blank footer row — from the SoT records."""
    return records_to_frame(USECASE1_SOURCE_B_RECORDS)


def baseline_df() -> pd.DataFrame:
    return records_to_frame(USECASE1_BASELINE_RECORDS)


def prior_period_df() -> pd.DataFrame:
    return records_to_frame(USECASE1_PRIOR_RECORDS)


# ── Expected results (the golden contract) ────────────────────────────────────
#
# After clean + normalize + dedupe the canonical universe is 6 unique SKUs:
#   P001 phone     8,000,000
#   P002 accessory   200,000   (dup collapsed)
#   P003 tablet    6,000,000
#   P004 accessory 6,000,000   (240 USD * 25000)
#   P005 phone    16,000,000
#   P006 accessory 3,000,000
#
# Category mean prices (current period):
#   phone     = (8,000,000 + 16,000,000) / 2          = 12,000,000
#   tablet    = 6,000,000                              =  6,000,000
#   accessory = (200,000 + 6,000,000 + 3,000,000) / 3 =  3,066,666.666...

EXPECTED_UNIQUE_SKUS = {"P001", "P002", "P003", "P004", "P005", "P006"}

EXPECTED_CATEGORY_MEAN = {
    "phone": 12_000_000.0,
    "tablet": 6_000_000.0,
    "accessory": (200_000.0 + 6_000_000.0 + 3_000_000.0) / 3,
}

EXPECTED_CATEGORY_COUNT = {"phone": 2, "tablet": 1, "accessory": 3}

# Period-over-period mean delta per category (current_mean - prior_mean):
#   phone     12,000,000 - 11,000,000 = +1,000,000
#   tablet     6,000,000 -  6,000,000 =          0
#   accessory  3,066,666.67 - 1,000,000 = +2,066,666.67
EXPECTED_PERIOD_DELTA = {
    "phone": EXPECTED_CATEGORY_MEAN["phone"] - 11_000_000.0,
    "tablet": EXPECTED_CATEGORY_MEAN["tablet"] - 6_000_000.0,
    "accessory": EXPECTED_CATEGORY_MEAN["accessory"] - 1_000_000.0,
}

# Only SKU P005 is a price anomaly (current 16M vs baseline 10M = +60 % > +20 %).
EXPECTED_ANOMALY_SKUS = {"P005"}

__all__ = [
    "USD_TO_VND",
    "source_a_df",
    "source_b_df",
    "baseline_df",
    "prior_period_df",
    "EXPECTED_UNIQUE_SKUS",
    "EXPECTED_CATEGORY_MEAN",
    "EXPECTED_CATEGORY_COUNT",
    "EXPECTED_PERIOD_DELTA",
    "EXPECTED_ANOMALY_SKUS",
]
