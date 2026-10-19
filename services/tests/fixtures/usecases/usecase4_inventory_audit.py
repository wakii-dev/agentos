"""Usecase 4 — Inventory / stock-movement audit (a >=10-skill golden team).

A self-contained, deterministic real-life usecase: a TEAM of 14 skills ingests two
slightly-dirty warehouse scan feeds, MANIPULATES them (drop blank rows, cast qty,
fill a missing movement_type, concat-merge the two feeds, derive a signed
quantity), AGGREGATES per SKU (net movement + line count), brings in the
opening/closing balance table via a deterministic ``fetch`` snapshot, joins it,
DERIVES the expected closing balance, DETECTS negative stock (oversell),
RECONCILES the expected vs the reported closing, COMPUTES the variance, SCORES a
per-SKU severity, REPORTS, and produces a final approval-style summary. The whole
team runs end-to-end through the in-process Executor (NO LLM, NO web, NO Anthropic
key) and the golden asserts the FINAL audit values are correct.

SINGLE SOURCE OF TRUTH (AC-4): the team's ``SKILL_SPECS`` + ``GRAPH`` are defined
ONCE in the runtime module ``services.runtime.ai.builtin_usecase4_team`` (so the
LIVE system can seed the very same team as an activatable workflow — see
``builtin_usecase_teams.seed_usecase_teams``) and are RE-EXPORTED here. This golden
layers the DataFrame fixtures + value assertions on top, guaranteeing the team the
live system runs is byte-identical to the one this golden asserts (no duplication,
no drift).

Team graph (producer → consumer):

    ingest_a ─┐
              ├─ merge_feeds ─ clean_movements ─ derive_sign ─ aggregate_by_sku ─┐
    ingest_b ─┘                                                                  │
                                                                                 ├─ derive_expected ─┬─ detect_negative
    ingest_balance ──────────────────────────────────────────────────────────  ┘                   │
                                                                                                     └─ reconcile_closing ─ compute_variance ─ score_severity ─┬─ report_audit
                                                                                                                                                               └─ approval_summary

Source skills are TRUE sources (no user upload): ``ingest_a`` / ``ingest_b`` each
lead with a real ``fetch`` op whose bytes come from an embedded snapshot (so a
one-click run with empty inputs feeds them), exactly as the live seed embeds it
(the seed injects the SAME records; here we build the frames via the SAME
``records_to_frame`` used at run time, so the golden and the live one-click run are
byte-identical).

Operation-kind coverage (7 distinct kinds): ``fetch`` (the two scan feeds + the
balance table via deterministic snapshots — the I/O boundary kind, no live portal),
``transform`` (drop_rows / fill / cast / derive / rename / keep_rows), ``merge``
(concat + join), ``aggregate`` (group-by SKU + a global approval roll-up),
``reconcile`` (expected vs reported closing), ``detect`` (negative-stock oversell),
``report`` (column-select).

PIPING CONTRACT (see _harness): a consumer input ``name`` must EQUAL its producer
output ``name`` (the executor flattens step outputs into ctx.vars by name). Every
cross-skill name is unique + matched.
"""

from __future__ import annotations

from services.runtime.ai.builtin_usecase4_team import (
    USECASE4_SKILL_SPECS as SKILL_SPECS,
    USECASE4_GRAPH as GRAPH,
)

from ._harness import UsecaseGolden
from .usecase4_inventory_audit_data.fixtures import (
    EXPECTED_CLOSING,
    EXPECTED_FLAGGED_SKUS,
    EXPECTED_MOVEMENT_LINES,
    EXPECTED_NEGATIVE_STOCK_SKUS,
    EXPECTED_NET_MOVEMENT,
    EXPECTED_SEVERITY,
    EXPECTED_TOTAL_SEVERITY,
    EXPECTED_TOTAL_SKUS,
    EXPECTED_VARIANCE,
    EXPECTED_VARIANCE_SKUS,
    balance_df,
    source_a_df,
    source_b_df,
)


# The fetch snapshots that make EVERY ``fetch`` op deterministic (no live portal,
# no upload), keyed (step_id -> {op_id -> DataFrame}). The two source feeds are now
# fetched too (op_src_a / op_src_b) — the team is a one-click run with empty inputs,
# exactly as the live seed embeds it. The frames are built via the SAME
# ``records_to_frame`` used at run time, so the golden and the live one-click run
# are byte-identical.
def _fetch_snapshots() -> dict:
    return {
        "ingest_a": {"op_src_a": source_a_df()},
        "ingest_b": {"op_src_b": source_b_df()},
        "ingest_balance": {"op_fetch_balance": balance_df()},
    }


# ── golden assertion ──────────────────────────────────────────────────────────


def _assert(outputs: dict) -> None:
    """Assert the FINAL audit values (and key intermediates) are value-correct."""
    # Net movement + line count per SKU (after clean + fill + sign + concat-merge).
    sku_net = outputs["sku_net"].set_index("sku")
    assert set(sku_net.index) == set(EXPECTED_NET_MOVEMENT), set(sku_net.index)
    for sku, expected_net in EXPECTED_NET_MOVEMENT.items():
        assert float(sku_net.loc[sku, "net_movement"]) == expected_net, (
            f"{sku}: net_movement {sku_net.loc[sku, 'net_movement']} != {expected_net}"
        )
        assert int(sku_net.loc[sku, "line_count"]) == EXPECTED_MOVEMENT_LINES[sku], (
            f"{sku}: line_count {sku_net.loc[sku, 'line_count']} != "
            f"{EXPECTED_MOVEMENT_LINES[sku]}"
        )
    # The missing movement_type on S004 was filled to a receipt (+75), proving the
    # fill ran BEFORE the sign derivation.
    assert float(sku_net.loc["S004", "net_movement"]) == 75.0

    # Expected closing balance = opening + net_movement.
    expected_tbl = outputs["expected_table"].set_index("sku")
    for sku, expected_closing in EXPECTED_CLOSING.items():
        assert float(expected_tbl.loc[sku, "expected_closing"]) == expected_closing, (
            f"{sku}: expected_closing {expected_tbl.loc[sku, 'expected_closing']} "
            f"!= {expected_closing}"
        )

    # Negative-stock detection: exactly S002 ends negative (oversell). The detect op
    # emits findings keyed by row_index into the expected_table frame; map back to sku.
    expected_frame = outputs["expected_table"].reset_index(drop=True)
    negatives = outputs["negative_findings"]
    flagged_negative = {
        str(expected_frame.iloc[int(r)]["sku"]) for r in negatives["row_index"].tolist()
    }
    assert flagged_negative == EXPECTED_NEGATIVE_STOCK_SKUS, flagged_negative
    assert set(negatives["check_id"]) == {"negative_stock"}
    assert set(negatives["severity"]) == {"error"}

    # Reconcile: only S003's reported closing diverges from expected (mismatch).
    recon = outputs["recon"].set_index("sku")
    mismatched = {str(s) for s in recon.index[recon["_match"] != "match"].tolist()}
    assert mismatched == EXPECTED_VARIANCE_SKUS, mismatched

    # Variance = expected (closing_left) - reported (closing_right), per SKU.
    variance_tbl = outputs["variance_table"].set_index("sku")
    for sku, expected_var in EXPECTED_VARIANCE.items():
        assert float(variance_tbl.loc[sku, "variance"]) == expected_var, (
            f"{sku}: variance {variance_tbl.loc[sku, 'variance']} != {expected_var}"
        )

    # Severity score per SKU.
    scored = outputs["scored"].set_index("sku")
    for sku, expected_sev in EXPECTED_SEVERITY.items():
        assert int(scored.loc[sku, "severity"]) == expected_sev, (
            f"{sku}: severity {scored.loc[sku, 'severity']} != {expected_sev}"
        )

    # Final report artifact: a ReportArtifact carrying the selected audit columns.
    report = outputs["audit_report"]
    frame = getattr(report, "frame", report)
    assert list(frame.columns) == [
        "sku", "closing_left", "closing_right", "variance", "severity",
    ]
    assert len(frame) == EXPECTED_TOTAL_SKUS, (
        f"expected {EXPECTED_TOTAL_SKUS} SKU rows in report, got {len(frame)}"
    )
    assert getattr(report, "format", "csv") == "csv"
    assert getattr(report, "filename", None) == "inventory_audit_report.csv"

    # Approval summary: a single global-aggregate roll-up row.
    summary = outputs["summary"]
    assert len(summary) == 1, f"approval summary must be one row, got {len(summary)}"
    row = summary.iloc[0]
    assert int(row["total_skus"]) == EXPECTED_TOTAL_SKUS, int(row["total_skus"])
    assert int(row["flagged_skus"]) == EXPECTED_FLAGGED_SKUS, int(row["flagged_skus"])
    assert int(row["total_severity"]) == EXPECTED_TOTAL_SEVERITY, int(row["total_severity"])


GOLDEN = UsecaseGolden(
    id="usecase4_inventory_audit",
    description="Inventory / stock-movement audit: 14-skill team ingests two dirty "
    "warehouse scan feeds, fills a missing movement type, concat-merges, derives "
    "signed quantities, aggregates net movement per SKU, joins opening balances, "
    "derives expected closing, detects negative stock, reconciles vs reported "
    "closing, computes variance, scores severity, reports, and rolls up an "
    "approval summary.",
    skill_specs=SKILL_SPECS,
    graph=GRAPH,
    inputs={},  # one-click: ALL data arrives via embedded fetch snapshots (no upload)
    assert_fn=_assert,
    min_skills=10,
    fetch_snapshots=_fetch_snapshots(),
)

__all__ = ["SKILL_SPECS", "GRAPH", "GOLDEN"]
