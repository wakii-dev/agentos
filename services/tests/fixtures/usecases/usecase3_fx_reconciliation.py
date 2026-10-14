"""Usecase 3 — FX rate reconciliation (a >=10-agent deterministic golden team).

A self-contained, deterministic real-life usecase: a TEAM of 13 agents ingests two
slightly-dirty FX-rate sources for the same value date — the internal **Treasury
rate sheet** and the external **Market/bank feed** — and reconciles them before the
day's marks are booked. It MANIPULATES the data (drop blank footer rows, cast rates
to float, fill a missing source tag, normalize the pair key, dedupe a pair the bank
double-sent), COMPARES the two sources (``reconcile`` on the pair key with
``key_normalize`` folding the cosmetic case/whitespace skew), computes the
disagreement in basis points, AGGREGATES by base currency, DETECTS the pairs whose
disagreement BREACHES the desk's tolerance band, ENRICHES each pair with an
exposure-weighted impact (a ``merge`` join against a fetched exposure table),
NARRATES a per-pair summary, and REPORTS. The whole team runs end-to-end through the
in-process Executor (NO LLM, NO web, NO Anthropic key) and the golden asserts the
FINAL report values are correct.

SINGLE SOURCE OF TRUTH (AC-4): the team's ``AGENT_SPECS`` + ``GRAPH`` are defined
ONCE in the runtime module ``services.runtime.ai.builtin_usecase3_team`` (so the LIVE
system can seed the very same team as an activatable workflow — see
``builtin_usecase_teams``) and are RE-EXPORTED here. This golden layers the DataFrame
fixtures + value assertions on top, guaranteeing the team the live system runs is
byte-identical to the one this golden asserts (no duplication, no drift).

ONE-CLICK CONTRACT (mirrors usecase-1): the two source agents are TRUE sources
(``inputs=[]``) — each leads with a real ``fetch`` op whose bytes arrive from an
embedded snapshot. So the golden runs with ``inputs={}`` and feeds EVERY ``fetch``
op (the two source feeds + the exposure table) via ``fetch_snapshots`` built from the
SAME runtime records the live seed embeds (one ``records_to_frame`` construction).

Team graph (producer → consumer):

    ingest_treasury ─ fill_source ─ normalize_treasury ─┐
                                                         ├─ reconcile_rates ─ compute_deltas ─┬─ aggregate_by_base
    ingest_market ─ dedupe_market ─ normalize_market ───┘                                     ├─ detect_breaches
                                                                                              └─ enrich_exposure ─ narrate ─ report

PIPING CONTRACT (see _harness): a consumer input ``name`` must EQUAL its producer
output ``name`` (the executor flattens step outputs into ctx.vars by name). Every
cross-agent name is unique + matched.
"""

from __future__ import annotations

import pandas as pd

from services.runtime.ai.builtin_usecase3_team import (
    USECASE3_AGENT_SPECS as AGENT_SPECS,
    USECASE3_EXPOSURE_RECORDS,
    USECASE3_GRAPH as GRAPH,
    USECASE3_MARKET_RECORDS,
    USECASE3_TREASURY_RECORDS,
)
from services.runtime.specs.run_agent_spec_exec import records_to_frame

from ._harness import UsecaseGolden
from .usecase3_fx_reconciliation_data.fixtures import (
    DEFAULT_TREASURY_SOURCE,
    EXPECTED_ABS_DELTA,
    EXPECTED_BASE_MAX_BPS,
    EXPECTED_BASE_PAIR_COUNT,
    EXPECTED_BREACH_PAIRS,
    EXPECTED_DELTA_BPS,
    EXPECTED_PAIRS,
    EXPECTED_RECON_MATCH,
    EXPECTED_WEIGHTED_IMPACT,
)


# The fetch snapshots that make EVERY ``fetch`` op deterministic (no live portal, no
# upload), keyed (step_id -> {op_id -> DataFrame}). The two source feeds are now
# fetched too (op_src_treasury / op_src_market) — the team is a one-click run with
# empty inputs, exactly as the live seed embeds it (the seed injects the SAME records;
# here we build the frames via the SAME ``records_to_frame`` used at run time, so the
# golden and the live one-click run are byte-identical).
def _fetch_snapshots() -> dict[str, dict[str, pd.DataFrame]]:
    return {
        "ingest_treasury": {"op_src_treasury": records_to_frame(USECASE3_TREASURY_RECORDS)},
        "ingest_market": {"op_src_market": records_to_frame(USECASE3_MARKET_RECORDS)},
        "enrich_exposure": {"op_fetch_exposure": records_to_frame(USECASE3_EXPOSURE_RECORDS)},
    }


# ── golden assertion ──────────────────────────────────────────────────────────


def _assert(outputs: dict) -> None:
    """Assert the FINAL FX reconciliation report values (and key intermediates)."""
    # 1. The canonical reconciled universe: 5 pairs (EUR/VND dup collapsed, blank
    #    footers dropped, case/whitespace folded by key_normalize).
    recon = outputs["recon"].set_index("pair")
    assert set(recon.index) == EXPECTED_PAIRS, set(recon.index)
    assert recon.index.is_unique, "key_normalize/dedupe did not collapse the dup"
    # reconcile _match status per pair (EUR/VND ties exactly → match; rest mismatch).
    for pair, expected_match in EXPECTED_RECON_MATCH.items():
        assert recon.loc[pair, "_match"] == expected_match, (
            f"{pair}: _match {recon.loc[pair, '_match']!r} != {expected_match!r}"
        )

    # 2. Deltas: exact abs_delta + delta_bps per pair.
    deltas = outputs["deltas"].set_index("pair")
    for pair in EXPECTED_PAIRS:
        assert abs(float(deltas.loc[pair, "abs_delta"]) - EXPECTED_ABS_DELTA[pair]) < 1e-9, (
            f"{pair}: abs_delta {deltas.loc[pair, 'abs_delta']} != {EXPECTED_ABS_DELTA[pair]}"
        )
        assert abs(float(deltas.loc[pair, "delta_bps"]) - EXPECTED_DELTA_BPS[pair]) < 1e-9, (
            f"{pair}: delta_bps {deltas.loc[pair, 'delta_bps']} != {EXPECTED_DELTA_BPS[pair]}"
        )
    # over_tolerance boolean column agrees with the expected breach set.
    over_pairs = {p for p in EXPECTED_PAIRS if bool(deltas.loc[p, "over_tolerance"])}
    assert over_pairs == EXPECTED_BREACH_PAIRS, over_pairs

    # 3. fill_source: the un-tagged EUR/VND treasury row was stamped "treasury"
    #    (assert via the deltas frame's source column — survives the reconcile).
    assert deltas.loc["EUR/VND", "source"] == DEFAULT_TREASURY_SOURCE

    # 4. Per-base aggregate: exact pair count + worst (max) bps per base currency.
    base_agg = outputs["base_agg"].set_index("base")
    assert set(base_agg.index) == set(EXPECTED_BASE_PAIR_COUNT), set(base_agg.index)
    for base, expected_count in EXPECTED_BASE_PAIR_COUNT.items():
        assert int(base_agg.loc[base, "pair_count"]) == expected_count, (
            f"{base}: pair_count {base_agg.loc[base, 'pair_count']} != {expected_count}"
        )
        assert abs(float(base_agg.loc[base, "max_bps"]) - EXPECTED_BASE_MAX_BPS[base]) < 1e-9, (
            f"{base}: max_bps {base_agg.loc[base, 'max_bps']} != {EXPECTED_BASE_MAX_BPS[base]}"
        )
    # USD total_abs_delta = 50 (USD/VND) + 0.01 (USD/SGD) = 50.01.
    assert abs(float(base_agg.loc["USD", "total_abs_delta"]) - 50.01) < 1e-9

    # 5. Breach detection: exactly JPY/VND + USD/SGD breach the tolerance band.
    #    detect emits findings keyed by row_index into the deltas frame.
    deltas_indexed = outputs["deltas"]
    breaches = outputs["breaches"]
    breach_pairs = {
        str(deltas_indexed.iloc[int(r)]["pair"]) for r in breaches["row_index"].tolist()
    }
    assert breach_pairs == EXPECTED_BREACH_PAIRS, breach_pairs
    assert set(breaches["check_id"]) == {"tolerance_breach"}
    assert set(breaches["severity"]) == {"error"}

    # 6. Exposure enrichment (the merge join + weighting): exact weighted impact.
    enriched = outputs["enriched"].set_index("pair")
    for pair in EXPECTED_PAIRS:
        assert abs(
            float(enriched.loc[pair, "weighted_impact"]) - EXPECTED_WEIGHTED_IMPACT[pair]
        ) < 1e-9, (
            f"{pair}: weighted_impact {enriched.loc[pair, 'weighted_impact']} "
            f"!= {EXPECTED_WEIGHTED_IMPACT[pair]}"
        )

    # 7. Narration: per-pair status + summary string are value-correct.
    narrated = outputs["narrated"].set_index("pair")
    assert narrated.loc["EUR/VND", "status"] == "OK"          # delta_bps == 0
    assert narrated.loc["JPY/VND", "status"] == "BREACH"      # > tolerance
    assert narrated.loc["USD/VND", "status"] == "WITHIN"      # 0 < bps <= tol
    expected_jpy = f"JPY/VND: BREACH ({round(EXPECTED_DELTA_BPS['JPY/VND'], 2)} bps)"
    assert narrated.loc["JPY/VND", "summary"] == expected_jpy, (
        f"summary {narrated.loc['JPY/VND', 'summary']!r} != {expected_jpy!r}"
    )

    # 8. Final report artifact: a ReportArtifact carrying the selected columns.
    report = outputs["fx_report"]
    frame = getattr(report, "frame", report)
    assert list(frame.columns) == [
        "pair", "rate_left", "rate_right", "abs_delta",
        "delta_bps", "weighted_impact", "status", "summary",
    ]
    assert len(frame) == 5, f"expected 5 pair rows in report, got {len(frame)}"
    assert getattr(report, "format", "csv") == "csv"
    assert getattr(report, "filename", None) == "fx_reconciliation_report.csv"


GOLDEN = UsecaseGolden(
    id="usecase3_fx_reconciliation",
    description="FX rate reconciliation: 13-agent team ingests two dirty FX-rate "
    "sources (treasury + market), folds cosmetic key skew, dedupes, reconciles "
    "rates, computes basis-point deltas, aggregates by base currency, detects "
    "tolerance breaches, weights by exposure, narrates, and reports.",
    agent_specs=AGENT_SPECS,
    graph=GRAPH,
    inputs={},  # one-click: ALL data arrives via embedded fetch snapshots (no upload)
    assert_fn=_assert,
    min_agents=10,
    fetch_snapshots=_fetch_snapshots(),
)

__all__ = ["AGENT_SPECS", "GRAPH", "GOLDEN"]
