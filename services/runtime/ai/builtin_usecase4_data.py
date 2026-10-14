"""Embedded demo data (records) for usecase-4 — Inventory / stock-movement audit.

The SINGLE source of truth for BOTH the golden (which builds frames via
``records_to_frame``) and the live seed (which embeds these records so a one-click
run needs NO upload). Plain ``list[dict]`` records only — this module stays
pandas-free (imported at app boot). Split from ``builtin_usecase4_team`` purely to
keep each file under the 500-LOC guardrail.

The data is deliberately DIRTY so the team's clean / fill / drop ops have real work:

* a blank footer row (all-null) in EACH movement feed → ``drop_rows`` removes it;
* one movement row with a MISSING ``movement_type`` (S004) → ``fill`` defaults it
  to ``"in"`` (a receipt) before the sign is derived;
* SKU ``S003`` issues are split across BOTH feeds (concat-merge must combine them);
* SKU ``S002`` goes NEGATIVE (opening 40, issues 60 → closing -20) → ``detect``
  flags an oversell;
* SKU ``S003`` has a reported-vs-expected closing VARIANCE (expected 200,
  reported 180) → ``reconcile`` flags a mismatch.

NO real PII: SKUs are ``S00x``, warehouses are codes ``WH1``/``WH2``, quantities
are round synthetic floats (``50.0`` not ``50`` so the cast/concat dtype is stable
and the golden's ``float(...)`` assertions are byte-exact). The blank footer row is
encoded explicitly as ``{col: None}`` (the same shape ``make_dirty_df`` produced).
"""

from __future__ import annotations

# Movement-feed columns (the blank footer carries every column as None, mirroring
# the all-null row ``make_dirty_df(..., add_blank_row=True)`` used to append).
_FEED_COLS = ["sku", "warehouse", "movement_type", "qty"]
_BLANK_FEED_ROW = {c: None for c in _FEED_COLS}

# ── Source A: handheld-scanner export ─────────────────────────────────────────
# One row (S004's receipt) has a MISSING movement_type → filled to "in" before sign
# derivation. Trailing all-blank row is the scanner export's empty footer.
USECASE4_SOURCE_A_RECORDS = [
    {"sku": "S001", "warehouse": "WH1", "movement_type": "in", "qty": 50.0},
    {"sku": "S001", "warehouse": "WH1", "movement_type": "out", "qty": 30.0},
    {"sku": "S002", "warehouse": "WH1", "movement_type": "out", "qty": 60.0},
    {"sku": "S003", "warehouse": "WH1", "movement_type": "in", "qty": 100.0},
    {"sku": "S003", "warehouse": "WH1", "movement_type": "out", "qty": 50.0},
    # S004 receipt with a MISSING movement_type (scanner didn't tag it) → fill "in".
    {"sku": "S004", "warehouse": "WH1", "movement_type": None, "qty": 75.0},
    dict(_BLANK_FEED_ROW),  # blank footer — drop_rows removes it
]

# ── Source B: WMS API dump ────────────────────────────────────────────────────
# S003's SECOND issue lives here (so concat-merge must combine both feeds), plus
# S005's issue. Trailing all-blank row is the WMS dump's empty tail.
USECASE4_SOURCE_B_RECORDS = [
    {"sku": "S003", "warehouse": "WH2", "movement_type": "out", "qty": 50.0},
    {"sku": "S005", "warehouse": "WH2", "movement_type": "out", "qty": 30.0},
    dict(_BLANK_FEED_ROW),  # blank footer — drop_rows removes it
]

# ── Opening / reported-closing balance table ──────────────────────────────────
# Per SKU: the start-of-period opening balance and the closing balance the
# warehouse team REPORTED. S003's reported closing (180) deliberately diverges from
# the expected (200) → a reconcile variance.
USECASE4_BALANCE_RECORDS = [
    {"sku": "S001", "opening_balance": 100.0, "reported_closing": 120.0},
    {"sku": "S002", "opening_balance": 40.0, "reported_closing": -20.0},
    {"sku": "S003", "opening_balance": 200.0, "reported_closing": 180.0},  # variance
    {"sku": "S004", "opening_balance": 0.0, "reported_closing": 75.0},
    {"sku": "S005", "opening_balance": 30.0, "reported_closing": 0.0},
]

__all__ = [
    "USECASE4_SOURCE_A_RECORDS",
    "USECASE4_SOURCE_B_RECORDS",
    "USECASE4_BALANCE_RECORDS",
]
