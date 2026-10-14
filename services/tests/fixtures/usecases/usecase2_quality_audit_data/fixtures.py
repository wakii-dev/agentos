"""Slightly-dirty fixture data for usecase 2 — Dataset quality audit.

SINGLE SOURCE OF TRUTH: the dirty raw records (the inventory extract incl. its
blank footer + the Q002 duplicate) and the reference price list live in the runtime
team module ``services.runtime.ai.builtin_usecase2_data`` so the LIVE seed can embed
them. Here we build the golden's DataFrames from the SAME records via the SAME
``records_to_frame`` the live run uses at fetch time — so the golden and the
one-click live run are byte-identical (no duplication, no drift). The blank-fill
defaults / threshold / outlier constants are imported from that same runtime SoT so
the spec and the golden stay in lock-step.

ONE raw inventory-valuation extract (the kind a finance analyst pastes from a
spreadsheet) that is deliberately DIRTY so the team's profile / detect / CLEAN /
derive operations have real, assertable work:

* a trailing all-blank row (the spreadsheet's empty footer) → ``drop_rows`` removes
  it on ingest;
* blank cells in column ``a`` (quantity) and column ``b`` (unit_price) and the
  text column ``c`` (note) → ``fill`` replaces them with a deterministic default;
* an UNNEEDED column ``d`` (a stray internal scratch column) → the literal
  "xoá cột D": the final cleaned report selects columns that EXCLUDE ``d``;
* a DUPLICATE row (``id`` ``Q002`` appears twice, byte-identical) → ``dedupe``
  collapses it AND a ``detect`` check flags the duplicate id;
* an OUTLIER: ``id`` ``Q005`` has ``a + b`` far above the rest (a fat-finger qty) →
  a ``detect`` predicate flags it.

The literal user example — "lấy cột A+B, xoá cột D, làm sạch ô trống" — maps to:
derive ``col_ab = a + b`` (TRANSFORM derive), drop column ``d`` (report
column-select), fill blank cells (TRANSFORM fill).

There is NO real PII: ids are ``Q00x``, names are generic SKU labels, numbers are
round synthetic values, no wall-clock / RNG anywhere — so every ``EXPECTED_*``
constant below is EXACT and the team's output is byte-stable across runs.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase2_data import (
    USECASE2_RAW_EXTRACT_RECORDS,
    USECASE2_REFERENCE_RECORDS,
)
from services.runtime.ai.builtin_usecase2_team import (
    FILL_NOTE,
    FILL_PRICE,
    FILL_QTY,
    OUTLIER_AB,
    QUALITY_THRESHOLD,
    REPORT_COLUMNS,
)
from services.runtime.specs.run_agent_spec_exec import records_to_frame


def raw_extract_df() -> pd.DataFrame:
    """The slightly-dirty raw extract incl. the trailing all-blank footer row and
    the Q002 verbatim duplicate — built from the SoT records the live seed embeds."""
    return records_to_frame(USECASE2_RAW_EXTRACT_RECORDS)


def reference_prices_df() -> pd.DataFrame:
    """The reference unit_price per id (last agreed price list) — from the SoT records."""
    return records_to_frame(USECASE2_REFERENCE_RECORDS)


# ── Expected results (the golden contract) ────────────────────────────────────
#
# After ingest (drop blank footer) + dedupe (collapse the Q002 twin) the canonical
# universe is 6 unique ids: Q001..Q006.
#
# clean_fill replaces blanks with the FILL_* defaults:
#   Q002 a: None -> 0.0
#   Q004 b: None -> 0.0,  c: None -> "UNKNOWN"
#
# derive col_ab = a + b (the literal cột A + cột B):
#   Q001 100 + 1500     = 1_600
#   Q002   0 +  800     =   800   (a was blank-filled to 0)
#   Q003  50 +  200     =   250
#   Q004  30 +    0     =    30   (b was blank-filled to 0)
#   Q005 999000 + 6000  = 1_005_000   (OUTLIER, > 1_000_000)
#   Q006  10 + 4000     = 4_010

EXPECTED_UNIQUE_IDS = {"Q001", "Q002", "Q003", "Q004", "Q005", "Q006"}

EXPECTED_COL_AB = {
    "Q001": 1_600.0,
    "Q002": 800.0,
    "Q003": 250.0,
    "Q004": 30.0,
    "Q005": 1_005_000.0,
    "Q006": 4_010.0,
}

# detect_nulls fires on rows that carried a blank in a OR b BEFORE the fill —
# the audit detects the RAW null defects (run on the deduped-but-not-yet-filled
# frame): Q002 (a null) and Q004 (b null). Two distinct ids.
EXPECTED_NULL_IDS = {"Q002", "Q004"}

# detect_dups: exactly one duplicate id (Q002) appears twice in the deduped-source
# audit view — the duplicate-id check fires on the pre-dedupe frame.
EXPECTED_DUP_IDS = {"Q002"}

# detect_outliers: exactly Q005 (col_ab 1_005_000 > 1_000_000).
EXPECTED_OUTLIER_IDS = {"Q005"}

# reconcile_vs_reference: cleaned unit_price (b) vs ref_price. Q004's filled 0.0
# != ref 5_000 → the ONLY mismatch. Every other id matches.
EXPECTED_RECON_MISMATCH_IDS = {"Q004"}

# Quality score: fraction of the 6 canonical rows with NO quality defect. A row is
# "clean" iff it had no null in a/b (so Q002, Q004 are dirty) — 4 of 6 clean.
# Q005's outlier is a value anomaly, not a completeness defect, so it does NOT
# reduce the completeness score (it is surfaced separately by detect_outliers).
EXPECTED_CLEAN_ROWS = 4
EXPECTED_TOTAL_ROWS = 6
EXPECTED_QUALITY_SCORE = round(EXPECTED_CLEAN_ROWS / EXPECTED_TOTAL_ROWS, 4)  # 0.6667

# 0.6667 < 0.80 threshold → the dataset FAILS the quality gate.
EXPECTED_QUALITY_PASS = EXPECTED_QUALITY_SCORE >= QUALITY_THRESHOLD  # False

# Per-category null-defect counts (completeness profile): fastener has 1 null row
# (Q002), bracket has 1 null row (Q004).
EXPECTED_CATEGORY_NULL_COUNT = {"fastener": 1, "bracket": 1}

# The final report columns (column "d" is DROPPED — the literal xoá cột D).
EXPECTED_REPORT_COLUMNS = list(REPORT_COLUMNS)

__all__ = [
    "FILL_QTY",
    "FILL_PRICE",
    "FILL_NOTE",
    "QUALITY_THRESHOLD",
    "OUTLIER_AB",
    "raw_extract_df",
    "reference_prices_df",
    "EXPECTED_UNIQUE_IDS",
    "EXPECTED_COL_AB",
    "EXPECTED_NULL_IDS",
    "EXPECTED_DUP_IDS",
    "EXPECTED_OUTLIER_IDS",
    "EXPECTED_RECON_MISMATCH_IDS",
    "EXPECTED_CLEAN_ROWS",
    "EXPECTED_TOTAL_ROWS",
    "EXPECTED_QUALITY_SCORE",
    "EXPECTED_QUALITY_PASS",
    "EXPECTED_CATEGORY_NULL_COUNT",
    "EXPECTED_REPORT_COLUMNS",
]
