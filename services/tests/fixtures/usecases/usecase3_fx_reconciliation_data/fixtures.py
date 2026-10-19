"""Slightly-dirty fixture data for usecase 3 — FX rate reconciliation.

Two FX-rate sources for the SAME set of currency pairs, captured the same value
date, that must be reconciled before the day's marks are booked:

* **System A — Treasury rate sheet** (the internal desk's agreed rates), and
* **System B — Market/bank feed** (the external reference quotes).

A ``rate`` is "how many QUOTE currency per 1 BASE currency" (e.g. USD/VND 25000 =
25 000 VND per 1 USD). The two sources rarely agree to the last digit; the team's
job is to reconcile them, quantify each disagreement in BASIS POINTS, aggregate by
base currency, and flag any pair whose disagreement breaches the desk's tolerance
band — exactly the cross-source compare → evaluate → report shape.

SINGLE SOURCE OF TRUTH: the dirty source records (the two feeds incl. their blank
footer rows, plus the exposure table) live in the runtime team module
(``services.runtime.ai.builtin_usecase3_data``, re-exported by
``builtin_usecase3_team``) so the LIVE seed can embed them for a one-click run. Here
we build the golden's DataFrames from the SAME records via the SAME
``records_to_frame`` the live run uses at fetch time — so the golden and the
one-click live run are byte-identical (no duplication, no drift). The tolerance /
bps constants are imported from that same SoT so the spec and the golden stay in
lock-step.

The data is deliberately DIRTY so the team's clean / dedupe / fill operations have
real work:

* a trailing all-blank row in EACH source (an export footer)  → ``drop_rows``;
* the market feed has the pair-key in MIXED CASE + stray whitespace
  (``" usd/vnd "`` vs treasury ``"USD/VND"``)                  → ``key_normalize``
  on the reconcile (trim + upper) collapses the cosmetic skew;
* one pair (``EUR/VND``) is DUPLICATED in the market feed (the bank sent it twice)
  → ``dedupe`` collapses it to one;
* the treasury sheet is missing the ``source`` tag on one row  → ``fill`` defaults
  it to ``"treasury"``;
* five pairs with hand-chosen rates so every delta / bps / breach is EXACT.

There is NO real PII: currency codes are public ISO 4217, rates are round synthetic
numbers, every tolerance is a fixed constant (no live quote, no clock). Every number
is hand-chosen so the golden assertions are EXACT (see ``EXPECTED_*`` constants),
and the data is static (no wall-clock / RNG) so the team's output is byte-stable.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase3_team import (
    BPS_PER_UNIT,
    DEFAULT_TREASURY_SOURCE,
    TOLERANCE_BPS,
    USECASE3_EXPOSURE_RECORDS,
    USECASE3_MARKET_RECORDS,
    USECASE3_TREASURY_RECORDS,
)
from services.runtime.specs.run_skill_spec_exec import records_to_frame


def treasury_df() -> pd.DataFrame:
    """Treasury sheet incl. the trailing all-blank footer row — from the SoT records."""
    return records_to_frame(USECASE3_TREASURY_RECORDS)


def market_df() -> pd.DataFrame:
    """Market feed incl. the trailing all-blank footer row — from the SoT records.

    The EUR/VND duplicate is already inline in the records (the bank double-sent it),
    so the dedupe rule has real work.
    """
    return records_to_frame(USECASE3_MARKET_RECORDS)


def exposure_df() -> pd.DataFrame:
    """Exposure table (notional per base currency) — from the SoT records."""
    return records_to_frame(USECASE3_EXPOSURE_RECORDS)


# ── Expected results (the golden contract) ────────────────────────────────────
#
# After clean + dedupe + key_normalize the canonical universe is 5 reconciled
# pairs (EUR/VND duplicate collapsed, blank footers dropped, case/whitespace
# folded):
#
#   pair      treasury   market    |delta|   delta_bps = |delta|/treasury*10000
#   USD/VND   25 000     25 050      50        50/25000*10000   =  20.000000
#   EUR/VND   27 000     27 000        0         0/27000*10000   =   0.000000
#   JPY/VND      170        175        5          5/170*10000    = 294.117647…
#   USD/SGD     1.35       1.36     0.01       0.01/1.35*10000   =  74.074074…
#   GBP/VND   31 000     31 100      100      100/31000*10000    =  32.258064…

EXPECTED_PAIRS = {"USD/VND", "EUR/VND", "JPY/VND", "USD/SGD", "GBP/VND"}

# Exact per-pair basis-point disagreement (treasury is the denominator).
EXPECTED_DELTA_BPS = {
    "USD/VND": 50.0 / 25_000.0 * BPS_PER_UNIT,
    "EUR/VND": 0.0,
    "JPY/VND": 5.0 / 170.0 * BPS_PER_UNIT,
    "USD/SGD": 0.01 / 1.35 * BPS_PER_UNIT,
    "GBP/VND": 100.0 / 31_000.0 * BPS_PER_UNIT,
}

# Absolute rate delta per pair (|market - treasury|).
EXPECTED_ABS_DELTA = {
    "USD/VND": 50.0,
    "EUR/VND": 0.0,
    "JPY/VND": 5.0,
    "USD/SGD": round(abs(1.36 - 1.35), 10),  # float-safe 0.01
    "GBP/VND": 100.0,
}

# Pairs whose bps disagreement exceeds TOLERANCE_BPS (50): JPY/VND (294), USD/SGD
# (74). USD/VND (20), EUR/VND (0), GBP/VND (32) are within band.
EXPECTED_BREACH_PAIRS = {"JPY/VND", "USD/SGD"}

# reconcile _match status per pair: a pair is "mismatch" when treasury rate !=
# market rate beyond the reconcile tolerance (0). EUR/VND alone ties exactly.
EXPECTED_RECON_MATCH = {
    "USD/VND": "mismatch",
    "EUR/VND": "match",
    "JPY/VND": "mismatch",
    "USD/SGD": "mismatch",
    "GBP/VND": "mismatch",
}

# Per-base-currency aggregate (group by base): pair count + worst (max) bps.
#   USD → {USD/VND 20.0, USD/SGD 74.074…}  count 2, max 74.074…
#   EUR → {EUR/VND 0.0}                     count 1, max 0.0
#   JPY → {JPY/VND 294.117…}                count 1, max 294.117…
#   GBP → {GBP/VND 32.258…}                 count 1, max 32.258…
EXPECTED_BASE_PAIR_COUNT = {"USD": 2, "EUR": 1, "JPY": 1, "GBP": 1}
EXPECTED_BASE_MAX_BPS = {
    "USD": max(EXPECTED_DELTA_BPS["USD/VND"], EXPECTED_DELTA_BPS["USD/SGD"]),
    "EUR": EXPECTED_DELTA_BPS["EUR/VND"],
    "JPY": EXPECTED_DELTA_BPS["JPY/VND"],
    "GBP": EXPECTED_DELTA_BPS["GBP/VND"],
}

# Exposure-weighted impact per pair = delta_bps * notional_m (base notional in $m).
#   USD/VND  20.000000 * 10 = 200.0
#   EUR/VND   0.000000 *  4 =   0.0
#   JPY/VND 294.117647 *  2 = 588.235294…
#   USD/SGD  74.074074 * 10 = 740.740740…
#   GBP/VND  32.258064 *  1 =  32.258064…
_EXPOSURE_BY_BASE = {r["base"]: r["notional_m"] for r in USECASE3_EXPOSURE_RECORDS}
EXPECTED_WEIGHTED_IMPACT = {
    pair: EXPECTED_DELTA_BPS[pair] * _EXPOSURE_BY_BASE[pair.split("/")[0]]
    for pair in EXPECTED_PAIRS
}

__all__ = [
    "TOLERANCE_BPS",
    "BPS_PER_UNIT",
    "DEFAULT_TREASURY_SOURCE",
    "treasury_df",
    "market_df",
    "exposure_df",
    "EXPECTED_PAIRS",
    "EXPECTED_DELTA_BPS",
    "EXPECTED_ABS_DELTA",
    "EXPECTED_BREACH_PAIRS",
    "EXPECTED_RECON_MATCH",
    "EXPECTED_BASE_PAIR_COUNT",
    "EXPECTED_BASE_MAX_BPS",
    "EXPECTED_WEIGHTED_IMPACT",
]
