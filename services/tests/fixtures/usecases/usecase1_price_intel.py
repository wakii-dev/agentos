"""Usecase 1 — Retail price intelligence (the REFERENCE >=10-agent golden team).

A self-contained, deterministic real-life usecase: a TEAM of 12 agents ingests two
slightly-dirty product-price feeds, MANIPULATES them (drop blank rows, cast,
concat-merge the two sources, derive a currency-normalized VND price, dedupe a
SKU that appears in both feeds, derive a price band), COMPARES them (reconcile the
current catalog against a baseline price table), EVALUATES (detect price
anomalies, aggregate by category, compare period-over-period, score each
category), and REPORTS. The whole team runs end-to-end through the in-process
Executor (NO LLM, NO web, NO Anthropic key) and the golden asserts the FINAL
report values are correct.

SINGLE SOURCE OF TRUTH (AC-4): the team's ``AGENT_SPECS`` + ``GRAPH`` are defined
ONCE in the runtime module ``services.runtime.ai.builtin_usecase_teams`` (so the
LIVE system can seed the very same team as an activatable workflow — see that
module's ``seed_usecase_teams``) and are RE-EXPORTED here. This golden layers the
DataFrame fixtures + value assertions on top, guaranteeing the team the live system
runs is byte-identical to the one this golden asserts (no duplication, no drift).

Team graph (producer → consumer):

    ingest_a ─┐
              ├─ clean ─ normalize_currency ─ dedupe ─ categorize ─┬─ aggregate_by_category ─ compare_period ─ score ─ report
    ingest_b ─┘                                                    └─ reconcile_vs_baseline ─ detect_price_spike ─┘
                                                                                                                (score depends on
                                                                                                                 compare_period AND
                                                                                                                 the anomaly count)

Operation-kind coverage (all 7): ``transform`` (drop/cast/fill/derive/dedupe),
``merge`` (concat + join), ``reconcile`` (price vs baseline), ``aggregate``
(group-by category), ``detect`` (anomaly predicates), ``report`` (column-select),
``fetch`` (the baseline table is pulled via a deterministic fixture-snapshot
``fetch`` op — exercising the I/O boundary kind without a live portal).

RESERVED-NAME FOOT-GUN (kept in the runtime module, repeated here for authors):
the Executor hard-codes three activity names (``detect_anomalies``,
``reconcile_bi_cqt``, ``write_reports``) as tax-pipeline LLM-narrative triggers; a
compiled step's ``activity`` is None so its ``activity_name`` falls through to the
node id. Naming the anomaly node ``detect_anomalies`` would re-arm the LLM path and
break the NO-LLM contract. This team uses ``detect_price_spike`` — do NOT rename it.

PIPING CONTRACT (see _harness): a consumer input ``name`` must EQUAL its producer
output ``name`` (the executor flattens step outputs into ctx.vars by name). Every
cross-agent name below is unique + matched.
"""

from __future__ import annotations

from services.runtime.ai.builtin_usecase_teams import (
    ANOMALY_RATIO,
    USD_TO_VND,
    USECASE1_AGENT_SPECS as AGENT_SPECS,
    USECASE1_GRAPH as GRAPH,
)

from ._harness import UsecaseGolden
from .usecase1_price_intel_data.fixtures import (
    EXPECTED_ANOMALY_SKUS,
    EXPECTED_CATEGORY_COUNT,
    EXPECTED_CATEGORY_MEAN,
    EXPECTED_PERIOD_DELTA,
    EXPECTED_UNIQUE_SKUS,
    baseline_df,
    prior_period_df,
    source_a_df,
    source_b_df,
)


# The fetch snapshots that make EVERY ``fetch`` op deterministic (no live portal,
# no upload), keyed (step_id -> {op_id -> DataFrame}). The two source feeds are now
# fetched too (op_src_a / op_src_b) — the team is a one-click run with empty inputs,
# exactly as the live seed embeds it (the seed injects the SAME records; here we
# build the frames via the SAME ``records_to_frame`` used at run time, so the golden
# and the live one-click run are byte-identical).
def _fetch_snapshots() -> dict:
    return {
        "ingest_a": {"op_src_a": source_a_df()},
        "ingest_b": {"op_src_b": source_b_df()},
        "reconcile_vs_baseline": {"op_fetch_baseline": baseline_df()},
        "compare_period": {"op_fetch_prior": prior_period_df()},
    }


# ── golden assertion ──────────────────────────────────────────────────────────


def _assert(outputs: dict) -> None:
    """Assert the FINAL report values (and key intermediates) are value-correct."""
    # The canonical catalog: 6 unique SKUs after clean + normalize + dedupe.
    catalog = outputs["catalog"]
    assert set(catalog["sku"]) == EXPECTED_UNIQUE_SKUS, set(catalog["sku"])
    assert catalog["sku"].is_unique, "dedupe did not collapse the duplicate SKU"
    # Currency normalization: P004 (240 USD) became 6,000,000 VND.
    p004 = catalog.set_index("sku").loc["P004"]
    assert float(p004["price_vnd"]) == 240.0 * USD_TO_VND == 6_000_000.0

    # Category aggregate: exact mean + count per category.
    cat_agg = outputs["cat_agg"].set_index("category")
    for cat, expected_mean in EXPECTED_CATEGORY_MEAN.items():
        assert abs(float(cat_agg.loc[cat, "mean_price"]) - expected_mean) < 1e-6, (
            f"category {cat}: mean {cat_agg.loc[cat, 'mean_price']} != {expected_mean}"
        )
        assert int(cat_agg.loc[cat, "sku_count"]) == EXPECTED_CATEGORY_COUNT[cat]
    # phone min/max bracket the two phone prices.
    assert float(cat_agg.loc["phone", "min_price"]) == 8_000_000.0
    assert float(cat_agg.loc["phone", "max_price"]) == 16_000_000.0

    # Anomaly detection: exactly P005 is a spike (+60 % > +20 %). The detect op
    # emits findings keyed by row_index into the recon frame; map back to sku.
    recon = outputs["recon"]
    anomalies = outputs["anomalies"]
    flagged_skus = {
        str(recon.iloc[int(r)]["sku"]) for r in anomalies["row_index"].tolist()
    }
    assert flagged_skus == EXPECTED_ANOMALY_SKUS, flagged_skus
    assert set(anomalies["check_id"]) == {"price_spike"}
    assert set(anomalies["severity"]) == {"error"}

    # Period comparison + score: exact delta and movement % per category.
    period = outputs["period_cmp"].set_index("category")
    scored = outputs["scored"].set_index("category")
    for cat, expected_delta in EXPECTED_PERIOD_DELTA.items():
        assert abs(float(period.loc[cat, "mean_delta"]) - expected_delta) < 1e-6, (
            f"category {cat}: delta {period.loc[cat, 'mean_delta']} != {expected_delta}"
        )
        prior_mean = float(period.loc[cat, "prior_mean_price"])
        expected_pct = round(expected_delta / prior_mean * 100, 2)
        assert float(scored.loc[cat, "movement_pct"]) == expected_pct, (
            f"category {cat}: movement_pct {scored.loc[cat, 'movement_pct']} != {expected_pct}"
        )

    # Final report artifact: a ReportArtifact carrying the selected columns.
    report = outputs["price_report"]
    frame = getattr(report, "frame", report)
    assert list(frame.columns) == ["category", "mean_price", "mean_delta", "movement_pct"]
    assert len(frame) == 3, f"expected 3 category rows in report, got {len(frame)}"
    assert getattr(report, "format", "csv") == "csv"
    assert getattr(report, "filename", None) == "price_intelligence_report.csv"


GOLDEN = UsecaseGolden(
    id="usecase1_price_intel",
    description="Retail price intelligence: 12-agent team ingests two dirty price "
    "feeds, normalizes currency, dedupes, aggregates by category, reconciles vs "
    "baseline, detects anomalies, compares period-over-period, scores, reports.",
    agent_specs=AGENT_SPECS,
    graph=GRAPH,
    inputs={},  # one-click: ALL data arrives via embedded fetch snapshots (no upload)
    assert_fn=_assert,
    min_agents=12,
    fetch_snapshots=_fetch_snapshots(),
)

# Re-exported so callers/tests can keep importing them from this module unchanged.
__all__ = ["AGENT_SPECS", "GRAPH", "GOLDEN", "USD_TO_VND", "ANOMALY_RATIO"]
