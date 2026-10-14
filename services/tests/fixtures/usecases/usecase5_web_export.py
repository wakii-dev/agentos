"""Usecase 5 — Web-export competitor price watch (record → fetch → replay).

A self-contained, deterministic real-life usecase: a TEAM of 12 agents pulls a
competitor price table via a RECORDED browser session (replayed deterministically
— see below), parses the raw portal export (string prices, the portal's own column
names, a missing stock cell, a blank export-footer row, a double-listed flash-sale
SKU), cleans + dedupes it, MERGES it with our internal catalog, DERIVES margin +
an undercut flag, RECONCILES the pulled prices against the prior snapshot, DETECTS
where the competitor undercuts us, AGGREGATES competitive pressure by category,
scores each category, and REPORTS. The whole team runs end-to-end through the
in-process Executor (NO LLM, NO web, NO Anthropic key) and the golden asserts the
FINAL report values are correct.

SINGLE SOURCE OF TRUTH (AC-4): the team's ``AGENT_SPECS`` + ``GRAPH`` are defined
ONCE in the runtime module ``services.runtime.ai.builtin_usecase5_team`` (so the
LIVE system can seed the very same team as an activatable workflow — see
``builtin_usecase_teams.seed_usecase_teams``) and are RE-EXPORTED here. This golden
layers the DataFrame fixtures + value assertions on top, guaranteeing the team the
live system runs is byte-identical to the one this golden asserts (no duplication,
no drift).

THE record → fetch → replay PATH, REPRODUCIBLY
----------------------------------------------
The first agent (``fetch_export``) is a TRUE source (``inputs=[]``) that leads with
a real ``fetch`` op (``source="recording"``) — exactly the shape a live "replay the
recorded portal session" pull has. Its bytes are supplied deterministically by an
embedded snapshot injected through the SAME ``config.fetch["fetch_data"]`` hook the
live trial runner uses (``run_team(..., fetch_snapshots=...)`` →
``ctx.extra["fetch_data"][op_id]``). The two reference tables (internal catalog,
prior snapshot) are pulled the same deterministic ``fetch`` way, so the usecase
exercises the I/O boundary THREE times. We model the "recorded portal pull" as a
fixture snapshot rather than driving a real headless browser, because (a) the
``fetch`` op already returns ``ctx.extra["fetch_data"][op_id]`` directly — this is
the exact hook a real replay/upload fills — so NO browser, parser, or env var is
needed; and (b) it is byte-for-byte deterministic, which a DOM-scrape is not. The
team graph + wiring stay byte-identical to a live run; only the fetched bytes are
stubbed. (See ``_harness.mock_recording_fetch`` for strategy (B) over (A).)

Team graph (producer → consumer):

    fetch_export ─ parse_export ─ drop_blanks ─ fill_stock ─ dedupe_sku ─ merge_catalog ─ derive_margin ─┬─ reconcile_prices
                                                                                                          ├─ detect_undercut
                                                                                                          └─ aggregate_category ─ score_category ─ report

Operation-kind coverage (all 7): ``fetch`` (the recorded export + two reference
pulls), ``transform`` (rename / cast / drop_rows / fill / dedupe / derive),
``merge`` (join with the catalog), ``reconcile`` (current vs prior snapshot),
``detect`` (undercut predicate), ``aggregate`` (group-by category), ``report``
(column-select). Well over the required >=4 distinct kinds.

PIPING CONTRACT (see _harness): a consumer input ``name`` must EQUAL its producer
output ``name`` (the executor flattens step outputs into ctx.vars by name). Every
cross-agent name is unique + matched.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase5_team import (
    USECASE5_AGENT_SPECS as AGENT_SPECS,
    USECASE5_GRAPH as GRAPH,
)
from services.runtime.specs.run_agent_spec_exec import records_to_frame

from ._harness import UsecaseGolden
from .usecase5_web_export_data.fixtures import (
    UNDERCUT_RATIO,
    EXPECTED_CATEGORY_COUNT,
    EXPECTED_CATEGORY_MEAN_COMP,
    EXPECTED_CATEGORY_PRESSURE,
    EXPECTED_CATEGORY_UNDERCUTS,
    EXPECTED_MARGIN,
    EXPECTED_PRICE_CHANGED_SKUS,
    EXPECTED_UNDERCUT_SKUS,
    EXPECTED_UNIQUE_SKUS,
    catalog_df,
    export_df,
    prior_snapshot_df,
)


# The fetch snapshots that make EVERY ``fetch`` op deterministic (no live portal,
# no upload), keyed (step_id -> {op_id -> DataFrame}). The recorded export and the
# two reference tables are all fetched — the team is a one-click run with empty
# inputs, exactly as the live seed embeds it (the seed injects the SAME records;
# here we build the frames via the SAME ``records_to_frame`` used at run time, so
# the golden and the live one-click run are byte-identical).
def _fetch_snapshots() -> dict[str, dict[str, pd.DataFrame]]:
    return {
        "fetch_export": {"raw_export": export_df()},
        "merge_catalog": {"op_fetch_catalog": catalog_df()},
        "reconcile_prices": {"op_fetch_prior": prior_snapshot_df()},
    }


# ── golden assertion ──────────────────────────────────────────────────────────


def _assert(outputs: dict) -> None:
    """Assert the FINAL report values (and key intermediates) are value-correct."""
    # The cleaned export: 6 unique SKUs after parse + drop blanks + fill + dedupe.
    unique = outputs["unique_export"]
    assert set(unique["sku"]) == EXPECTED_UNIQUE_SKUS, set(unique["sku"])
    assert unique["sku"].is_unique, "dedupe did not collapse the flash-sale duplicate"
    # The portal's string price became a real float; the missing stock cell was
    # filled; the portal's raw column names were renamed to canonical.
    assert "comp_price" in unique.columns and "comp_price_str" not in unique.columns
    assert pd.api.types.is_float_dtype(unique["comp_price"]), unique["comp_price"].dtype
    assert set(unique["stock"]) >= {"unknown"}, "missing stock cell was not filled"
    p003 = unique.set_index("sku").loc["P003"]
    assert str(p003["stock"]) == "unknown"

    # The catalog merge enriched every row with our_price, and margin/undercut_flag
    # derived correctly (col A − col B + the >10 % rule).
    priced = outputs["priced"].set_index("sku")
    for sku, expected_margin in EXPECTED_MARGIN.items():
        assert float(priced.loc[sku, "margin"]) == expected_margin, (
            f"{sku}: margin {priced.loc[sku, 'margin']} != {expected_margin}"
        )
    flagged_by_col = {s for s in priced.index if int(priced.loc[s, "undercut_flag"]) == 1}
    assert flagged_by_col == EXPECTED_UNDERCUT_SKUS, flagged_by_col

    # detect_undercut: exactly P001 + P005 fire (map findings row_index back to sku).
    priced_rows = outputs["priced"].reset_index(drop=True)
    undercuts = outputs["undercuts"]
    flagged_by_detect = {
        str(priced_rows.iloc[int(r)]["sku"]) for r in undercuts["row_index"].tolist()
    }
    assert flagged_by_detect == EXPECTED_UNDERCUT_SKUS, flagged_by_detect
    assert set(undercuts["check_id"]) == {"competitor_undercut"}
    assert set(undercuts["severity"]) == {"warn"}

    # reconcile vs prior snapshot: exactly the changed-price SKUs are mismatches.
    recon = outputs["recon"]
    changed = {
        str(recon.iloc[i]["sku"])
        for i in range(len(recon))
        if recon.iloc[i]["_match"] == "mismatch"
    }
    assert changed == EXPECTED_PRICE_CHANGED_SKUS, changed

    # Category aggregate: exact count + mean competitor price + undercut count.
    cat_agg = outputs["cat_agg"].set_index("category")
    for cat, expected_count in EXPECTED_CATEGORY_COUNT.items():
        assert int(cat_agg.loc[cat, "sku_count"]) == expected_count, (
            f"{cat}: sku_count {cat_agg.loc[cat, 'sku_count']} != {expected_count}"
        )
        assert abs(
            float(cat_agg.loc[cat, "mean_comp_price"]) - EXPECTED_CATEGORY_MEAN_COMP[cat]
        ) < 1e-6, (
            f"{cat}: mean_comp_price {cat_agg.loc[cat, 'mean_comp_price']} "
            f"!= {EXPECTED_CATEGORY_MEAN_COMP[cat]}"
        )
        assert int(cat_agg.loc[cat, "undercut_count"]) == EXPECTED_CATEGORY_UNDERCUTS[cat], (
            f"{cat}: undercut_count {cat_agg.loc[cat, 'undercut_count']} "
            f"!= {EXPECTED_CATEGORY_UNDERCUTS[cat]}"
        )

    # Pressure score per category: exact share of undercut SKUs.
    scored = outputs["cat_scored"].set_index("category")
    for cat, expected_pressure in EXPECTED_CATEGORY_PRESSURE.items():
        assert float(scored.loc[cat, "pressure_score"]) == expected_pressure, (
            f"{cat}: pressure_score {scored.loc[cat, 'pressure_score']} != {expected_pressure}"
        )

    # Final report artifact: a ReportArtifact carrying the selected columns.
    report = outputs["pressure_report"]
    frame = getattr(report, "frame", report)
    assert list(frame.columns) == [
        "category", "mean_comp_price", "undercut_count", "pressure_score",
    ]
    assert len(frame) == 3, f"expected 3 category rows in report, got {len(frame)}"
    assert getattr(report, "format", "csv") == "csv"
    assert getattr(report, "filename", None) == "competitor_pressure_report.csv"


GOLDEN = UsecaseGolden(
    id="usecase5_web_export",
    description="Web-export competitor price watch: 12-agent team replays a recorded "
    "portal pull (record→fetch→replay), parses + cleans + dedupes the dirty export, "
    "merges our catalog, derives margin + undercut flags, reconciles vs the prior "
    "snapshot, detects undercuts, aggregates competitive pressure by category, "
    "scores, reports.",
    agent_specs=AGENT_SPECS,
    graph=GRAPH,
    inputs={},  # one-click: ALL data arrives via embedded fetch snapshots (no upload)
    assert_fn=_assert,
    min_agents=12,
    fetch_snapshots=_fetch_snapshots(),
)

# Re-exported so callers/tests can keep importing them from this module unchanged.
__all__ = ["AGENT_SPECS", "GRAPH", "GOLDEN", "UNDERCUT_RATIO"]
