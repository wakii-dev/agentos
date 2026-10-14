"""Embedded demo data (records) for the usecase-3 FX-reconciliation team.

The SINGLE SOURCE OF TRUTH for the two slightly-dirty FX-rate sources (the internal
**Treasury rate sheet** + the external **Market/bank feed**) and the exposure table,
as plain JSON-serializable ``list[dict]`` records (NO pandas, NO test imports — safe
to import at app boot). The live seed embeds these so a one-click run needs NO
upload; the golden builds its DataFrames from the SAME records via
``records_to_frame`` — so the live one-click run and the in-process golden converge
byte-for-byte (one construction, no duplication, no drift).

Deliberately DIRTY so the team's clean / fill / dedupe ops have real work:

* a trailing all-blank row in EACH source (an export footer)   → ``drop_rows``;
* the market feed has the pair key in MIXED CASE + stray whitespace
  (``" usd/vnd "`` vs treasury ``"USD/VND"``)                   → ``key_normalize``
  (trim + upper) on the reconcile folds the cosmetic skew;
* one pair (``EUR/VND``) is DUPLICATED in the market feed (the bank double-sent it)
  → ``dedupe`` collapses it to one;
* the treasury sheet omits the ``source`` tag on one row        → ``fill`` defaults
  it to ``"treasury"``;
* five pairs with hand-chosen rates so every delta / bps / breach is EXACT.

BYTE-STABILITY: every numeric literal is a float (``25_000.0`` not ``25_000``) and
each blank footer row is encoded EXPLICITLY as ``{col: None}`` over the full column
set — so ``pd.DataFrame.from_records`` yields the SAME dtypes the golden asserts on.
No PII: ISO-4217 currency codes, round synthetic rates, a fixed tolerance constant
(no live quote, no clock).
"""

from __future__ import annotations

# ── Source A: Treasury rate sheet (internal agreed rates) ─────────────────────
# Columns: pair, base, quote, rate (treasury), source. Pair keys are clean
# upper-case. The EUR/VND row intentionally omits a ``source`` value (``None``) →
# the ``fill`` rule stamps the default tag later. A trailing all-blank footer row
# is appended explicitly (the export footer ``drop_rows`` removes).
_TREASURY_COLS = ["pair", "base", "quote", "rate", "source"]
_BLANK_TREASURY_ROW = {c: None for c in _TREASURY_COLS}

USECASE3_TREASURY_RECORDS: list[dict] = [
    {"pair": "USD/VND", "base": "USD", "quote": "VND", "rate": 25_000.0, "source": "treasury"},
    {"pair": "EUR/VND", "base": "EUR", "quote": "VND", "rate": 27_000.0, "source": None},
    {"pair": "JPY/VND", "base": "JPY", "quote": "VND", "rate": 170.0, "source": "treasury"},
    {"pair": "USD/SGD", "base": "USD", "quote": "SGD", "rate": 1.35, "source": "treasury"},
    {"pair": "GBP/VND", "base": "GBP", "quote": "VND", "rate": 31_000.0, "source": "treasury"},
    dict(_BLANK_TREASURY_ROW),  # blank footer — drop_rows removes it
]

# ── Source B: Market/bank feed (external reference quotes) ─────────────────────
# Same pairs, but the pair key arrives in MIXED CASE + padding (cosmetic skew the
# reconcile's key_normalize must absorb), and EUR/VND is sent TWICE (a duplicate the
# dedupe must collapse). Rates differ from treasury by hand-chosen amounts. A
# trailing all-blank footer row is appended explicitly (the feed's empty tail).
_MARKET_COLS = ["pair", "market_rate"]
_BLANK_MARKET_ROW = {c: None for c in _MARKET_COLS}

USECASE3_MARKET_RECORDS: list[dict] = [
    {"pair": " usd/vnd ", "market_rate": 25_050.0},   # +50    → 20.0 bps    (within)
    {"pair": "Eur/Vnd", "market_rate": 27_000.0},      #   0    →  0.0 bps    (within)
    {"pair": "Eur/Vnd", "market_rate": 27_000.0},      # DUPLICATE → deduped away
    {"pair": "jpy/vnd", "market_rate": 175.0},         #  +5    → 294.117… bps (BREACH)
    {"pair": "USD/SGD", "market_rate": 1.36},          # +0.01  →  74.074… bps (BREACH)
    {"pair": "gbp/vnd", "market_rate": 31_100.0},      # +100   → 32.258… bps  (within)
    dict(_BLANK_MARKET_ROW),  # blank footer — drop_rows removes it
]

# ── Exposure table (notional the desk holds per base currency) ────────────────
# Pulled via a deterministic fixture-snapshot ``fetch`` op (the I/O-boundary kind)
# and joined so each pair's bps disagreement can be weighted by exposure. Notional
# is in millions of base currency. Hand-chosen for an exact weighting.
USECASE3_EXPOSURE_RECORDS: list[dict] = [
    {"base": "USD", "notional_m": 10.0},
    {"base": "EUR", "notional_m": 4.0},
    {"base": "JPY", "notional_m": 2.0},
    {"base": "GBP", "notional_m": 1.0},
]

__all__ = [
    "USECASE3_TREASURY_RECORDS",
    "USECASE3_MARKET_RECORDS",
    "USECASE3_EXPOSURE_RECORDS",
]
