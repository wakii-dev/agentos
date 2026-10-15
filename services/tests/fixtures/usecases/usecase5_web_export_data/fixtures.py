"""Slightly-dirty fixture data for usecase 5 — Web-export competitor price watch.

THE BUSINESS SCENARIO (record → fetch → replay, reproducibly)
-------------------------------------------------------------
A retail buyer runs a recorded browser session against a competitor's price
portal once; the recording exports a price table. Every day the team REPLAYS that
recording to pull the latest export, then cleans / enriches / reconciles / scores
it. This golden models that "recorded portal pull" as a deterministic fixture
SNAPSHOT injected into the team's real ``fetch`` op (see ``_harness`` →
``mock_recording_fetch`` for why a fixture snapshot, not a live headless browser,
is the reproducible choice for a unit golden). The skill_spec still declares a real
``fetch`` op, so the team graph + wiring are byte-identical to a live run — only
the fetched bytes are stubbed.

The exported table is deliberately DIRTY so the team's clean ops have real work:

* the portal emits PRICES AS STRINGS in ``comp_price_str`` → ``cast`` to float;
* the portal's raw column names (``prod_name``/``cat``) → ``rename`` to canonical;
* a trailing all-null EXPORT FOOTER row → ``drop_rows`` removes it;
* one row has a MISSING ``stock`` cell → ``fill`` defaults it to ``"unknown"``;
* a flash-sale SKU (P005) is DOUBLE-LISTED in the export → ``dedupe`` collapses it;
* prices span three categories so the category aggregate is non-trivial.

Two reference tables are pulled the same deterministic ``fetch`` way:

* an INTERNAL CATALOG (our SKU → our_price) → ``merge`` join enriches the export;
* a PRIOR SNAPSHOT (last pull's competitor prices) → ``reconcile`` flags changes.

SINGLE SOURCE OF TRUTH: the dirty source records (the dirty export incl. its
flash-sale duplicate + blank footer, the catalog, the prior snapshot) live in the
runtime team module ``services.runtime.ai.builtin_usecase5_team`` so the LIVE seed
can embed them. Here we build the golden's DataFrames from the SAME records via the
SAME ``records_to_frame`` the live run uses at fetch time — so the golden and the
one-click live run are byte-identical (no duplication, no drift). ``UNDERCUT_RATIO``
is imported from that same SoT so the spec and the golden stay in lock-step.

There is NO real PII: SKUs are ``P00x``, names are generic product labels, prices
are round synthetic numbers. Every number is hand-chosen so the golden assertions
are EXACT (see ``EXPECTED_*``), and the data is static (no wall-clock / RNG) so the
team's output is byte-stable across runs.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase5_team import (
    UNDERCUT_RATIO,
    USECASE5_CATALOG_RECORDS,
    USECASE5_EXPORT_RECORDS,
    USECASE5_PRIOR_SNAPSHOT_RECORDS,
)
from services.runtime.specs.run_skill_spec_exec import records_to_frame


def export_df() -> pd.DataFrame:
    """The replayed web export incl. the flash-sale duplicate (P005) and the
    trailing all-blank export-footer row, both of which the team must clean — built
    from the SoT records via the SAME ``records_to_frame`` the live run uses."""
    return records_to_frame(USECASE5_EXPORT_RECORDS)


def catalog_df() -> pd.DataFrame:
    return records_to_frame(USECASE5_CATALOG_RECORDS)


def prior_snapshot_df() -> pd.DataFrame:
    return records_to_frame(USECASE5_PRIOR_SNAPSHOT_RECORDS)


# ── Expected results (the golden contract) ────────────────────────────────────
#
# After parse + drop blanks + fill + dedupe the canonical export universe is 6
# unique SKUs, each with a float ``comp_price``:
#   P001 phone     7,500,000
#   P002 accessory   180,000
#   P003 tablet    5,400,000   (stock filled to "unknown")
#   P004 accessory   150,000
#   P005 phone    13,000,000   (flash-sale duplicate collapsed)
#   P006 accessory 2,700,000
#
# After the catalog merge join each row also carries ``our_price``; margin and the
# undercut flag follow:
#   sku   comp_price   our_price    margin       undercut? (comp < our*0.90)
#   P001   7,500,000   9,000,000   1,500,000     7.5M < 8.10M  → YES
#   P002     180,000     200,000      20,000      180k < 180k  → no (not strictly <)
#   P003   5,400,000   6,000,000     600,000     5.40M < 5.40M → no
#   P004     150,000     160,000      10,000      150k < 144k  → no
#   P005  13,000,000  16,000,000   3,000,000    13.0M < 14.40M → YES
#   P006   2,700,000   3,000,000     300,000     2.70M < 2.70M → no

EXPECTED_UNIQUE_SKUS = {"P001", "P002", "P003", "P004", "P005", "P006"}

EXPECTED_MARGIN = {
    "P001": 1_500_000.0,
    "P002": 20_000.0,
    "P003": 600_000.0,
    "P004": 10_000.0,
    "P005": 3_000_000.0,
    "P006": 300_000.0,
}

# Competitor undercuts us on exactly P001 and P005 (both in the ``phone`` category).
EXPECTED_UNDERCUT_SKUS = {"P001", "P005"}

# Reconcile vs the prior snapshot: three SKUs changed price (P001, P002, P005).
EXPECTED_PRICE_CHANGED_SKUS = {"P001", "P002", "P005"}

# Category aggregate over the 6 enriched rows (group_by ``category``):
#   phone     : P001(7.5M)  P005(13.0M)               count 2  mean 10,250,000  undercuts 2
#   accessory : P002(180k)  P004(150k)  P006(2.7M)    count 3  mean  1,010,000  undercuts 0
#   tablet    : P003(5.4M)                            count 1  mean  5,400,000  undercuts 0
EXPECTED_CATEGORY_COUNT = {"phone": 2, "accessory": 3, "tablet": 1}

EXPECTED_CATEGORY_MEAN_COMP = {
    "phone": (7_500_000.0 + 13_000_000.0) / 2,            # 10,250,000
    "accessory": (180_000.0 + 150_000.0 + 2_700_000.0) / 3,  # 1,010,000
    "tablet": 5_400_000.0,
}

EXPECTED_CATEGORY_UNDERCUTS = {"phone": 2, "accessory": 0, "tablet": 0}

# Pressure score per category = round(undercut_count / sku_count, 2):
#   phone     2 / 2 = 1.0
#   accessory 0 / 3 = 0.0
#   tablet    0 / 1 = 0.0
EXPECTED_CATEGORY_PRESSURE = {
    "phone": round(EXPECTED_CATEGORY_UNDERCUTS["phone"] / EXPECTED_CATEGORY_COUNT["phone"], 2),
    "accessory": round(EXPECTED_CATEGORY_UNDERCUTS["accessory"] / EXPECTED_CATEGORY_COUNT["accessory"], 2),
    "tablet": round(EXPECTED_CATEGORY_UNDERCUTS["tablet"] / EXPECTED_CATEGORY_COUNT["tablet"], 2),
}

__all__ = [
    "UNDERCUT_RATIO",
    "export_df",
    "catalog_df",
    "prior_snapshot_df",
    "EXPECTED_UNIQUE_SKUS",
    "EXPECTED_MARGIN",
    "EXPECTED_UNDERCUT_SKUS",
    "EXPECTED_PRICE_CHANGED_SKUS",
    "EXPECTED_CATEGORY_COUNT",
    "EXPECTED_CATEGORY_MEAN_COMP",
    "EXPECTED_CATEGORY_UNDERCUTS",
    "EXPECTED_CATEGORY_PRESSURE",
]
