"""Usecase 2 — Dataset quality audit (a 14-agent deterministic golden team).

A self-contained, real-life finance scenario: an analyst drops a slightly-dirty
inventory-valuation extract on the team, and the team AUDITS its quality
end-to-end. It ingests the raw extract, PROFILES it, DETECTS defects
(nulls / duplicates / outliers), CLEANS it (the literal user example — "lấy cột
A+B, xoá cột D, làm sạch ô trống": derive ``col_ab = a + b``, drop the unneeded
column ``d``, fill blank cells), VALIDATES the schema, RECONCILES the cleaned
prices against a reference price list, SCORES the dataset's quality, COMPARES that
score against a threshold gate, and REPORTS. The whole team runs end-to-end through
the in-process Executor (NO LLM, NO web, NO Anthropic key) and the golden asserts
the FINAL values are correct.

SINGLE SOURCE OF TRUTH (AC-4): the team's ``AGENT_SPECS`` + ``GRAPH`` are defined
ONCE in the runtime module ``services.runtime.ai.builtin_usecase2_team`` (so the
LIVE system can seed the very same team as an activatable workflow — see
``services.runtime.ai.builtin_usecase_teams``) and are RE-EXPORTED here. This golden
layers the DataFrame fixtures + value assertions on top, guaranteeing the team the
live system runs is byte-identical to the one this golden asserts (no duplication,
no drift). The source ``ingest`` agent is a TRUE source (``inputs=[]``, leading
``fetch`` op) so a one-click run with EMPTY inputs feeds it from the embedded
snapshot — the golden injects the SAME records via ``records_to_frame``.

Team graph (producer → consumer):

    ingest ─┬─ detect_dups
            └─ dedupe ─ flag_quality ─┬─ detect_nulls
                                      ├─ profile_completeness
                                      └─ clean_fill ─ derive_ab ─┬─ detect_outliers
                                                                 └─ validate_schema ─┬─ reconcile_vs_reference
                                                                                     ├─ score_quality ─ compare_threshold
                                                                                     └─ report

Operation-kind coverage (transform / aggregate / detect / reconcile / fetch /
report). The literal "drop column D" is realized by the final ``report``'s column
select (the only column-projecting op); null/quality flags use the NaN
self-inequality test in ``derive`` ops (see the runtime module docstring).

PIPING CONTRACT (see _harness): a consumer input ``name`` must EQUAL its producer
output ``name`` (the executor flattens step outputs into ctx.vars by name). Every
cross-agent name is unique + matched.
"""

from __future__ import annotations

from services.runtime.ai.builtin_usecase2_team import (
    USECASE2_AGENT_SPECS as AGENT_SPECS,
    USECASE2_GRAPH as GRAPH,
)

from ._harness import UsecaseGolden
from .usecase2_quality_audit_data.fixtures import (
    EXPECTED_CATEGORY_NULL_COUNT,
    EXPECTED_CLEAN_ROWS,
    EXPECTED_COL_AB,
    EXPECTED_DUP_IDS,
    EXPECTED_NULL_IDS,
    EXPECTED_OUTLIER_IDS,
    EXPECTED_QUALITY_PASS,
    EXPECTED_QUALITY_SCORE,
    EXPECTED_RECON_MISMATCH_IDS,
    EXPECTED_REPORT_COLUMNS,
    EXPECTED_TOTAL_ROWS,
    EXPECTED_UNIQUE_IDS,
    FILL_NOTE,
    FILL_PRICE,
    FILL_QTY,
    raw_extract_df,
    reference_prices_df,
)


# The fetch snapshots that make EVERY ``fetch`` op deterministic (no live portal,
# no upload), keyed (step_id -> {op_id -> DataFrame}). The raw extract is now
# fetched too (op_src_extract) — the team is a one-click run with empty inputs,
# exactly as the live seed embeds it (the seed injects the SAME records; here we
# build the frames via the SAME ``records_to_frame`` used at run time, so the golden
# and the live one-click run are byte-identical).
def _fetch_snapshots() -> dict:
    return {
        "ingest": {"op_src_extract": raw_extract_df()},
        "reconcile_vs_reference": {"op_fetch_reference": reference_prices_df()},
    }


# ── golden assertion ──────────────────────────────────────────────────────────


def _assert(outputs: dict) -> None:
    """Assert the FINAL audit values (and key intermediates) are value-correct."""
    # ---- ingest + dedupe: 6 canonical unique ids (blank footer + dup collapsed).
    deduped = outputs["deduped"]
    assert set(deduped["id"]) == EXPECTED_UNIQUE_IDS, set(deduped["id"])
    assert deduped["id"].is_unique, "dedupe did not collapse the duplicate id"
    assert len(deduped) == EXPECTED_TOTAL_ROWS, len(deduped)

    # ---- detect_dups: exactly id Q002 flagged (it appears twice pre-dedupe). The
    # findings index into the per-id COUNTS frame (an intermediate op output, not a
    # declared spec output), so we assert the finding count + check id directly —
    # the dup-id identity is independently pinned by the deduped-universe assertion
    # above (only Q002 could have repeated to leave 6 unique from 7+footer rows).
    dup_findings = outputs["dup_findings"]
    assert set(dup_findings["check_id"]) == {"duplicate_id"}, set(dup_findings["check_id"])
    assert len(dup_findings) == len(EXPECTED_DUP_IDS), (
        f"expected {len(EXPECTED_DUP_IDS)} duplicate-id finding(s), got {len(dup_findings)}"
    )

    # ---- flag_quality: row_quality + is_clean carried on the flagged frame.
    flagged = outputs["flagged"].set_index("id")
    assert int(flagged.loc["Q001", "is_clean"]) == 1
    assert int(flagged.loc["Q002", "is_clean"]) == 0  # a was blank
    assert int(flagged.loc["Q004", "is_clean"]) == 0  # b was blank
    assert flagged.loc["Q002", "row_quality"] == "dirty"
    assert flagged.loc["Q001", "row_quality"] == "clean"

    # ---- detect_nulls: exactly Q002, Q004 still carry a blank in a/b. Map the
    # finding row_index back to id via the flagged frame the detect ran on.
    flagged_frame = outputs["flagged"].reset_index(drop=True)
    null_findings = outputs["null_findings"]
    null_ids = {
        str(flagged_frame.iloc[int(r)]["id"]) for r in null_findings["row_index"].tolist()
    }
    assert null_ids == EXPECTED_NULL_IDS, null_ids
    assert set(null_findings["severity"]) == {"error"}

    # ---- profile_completeness: per-category null-defect counts.
    profile = outputs["completeness_profile"].set_index("category")
    for cat, expected in EXPECTED_CATEGORY_NULL_COUNT.items():
        assert int(profile.loc[cat, "null_defect_count"]) == expected, (
            f"category {cat}: defect count {profile.loc[cat, 'null_defect_count']} != {expected}"
        )

    # ---- clean_fill: blanks replaced with the deterministic defaults.
    filled = outputs["filled"].set_index("id")
    assert float(filled.loc["Q002", "a"]) == FILL_QTY        # was blank -> 0
    assert float(filled.loc["Q004", "b"]) == FILL_PRICE      # was blank -> 0
    assert filled.loc["Q004", "c"] == FILL_NOTE              # was blank -> UNKNOWN
    assert filled["a"].notna().all() and filled["b"].notna().all()

    # ---- derive_ab: the literal col_ab = a + b, exact per id.
    derived = outputs["derived"].set_index("id")
    for the_id, expected_ab in EXPECTED_COL_AB.items():
        assert float(derived.loc[the_id, "col_ab"]) == expected_ab, (
            f"{the_id}: col_ab {derived.loc[the_id, 'col_ab']} != {expected_ab}"
        )

    # ---- detect_outliers: exactly Q005 (col_ab over the cap). Map index back.
    derived_frame = outputs["derived"].reset_index(drop=True)
    outlier_findings = outputs["outlier_findings"]
    outlier_ids = {
        str(derived_frame.iloc[int(r)]["id"]) for r in outlier_findings["row_index"].tolist()
    }
    assert outlier_ids == EXPECTED_OUTLIER_IDS, outlier_ids
    assert set(outlier_findings["check_id"]) == {"ab_outlier"}

    # ---- validate_schema: all 6 rows have id + category → all survive.
    validated = outputs["validated"]
    assert set(validated["id"]) == EXPECTED_UNIQUE_IDS, set(validated["id"])
    assert len(validated) == EXPECTED_TOTAL_ROWS

    # ---- reconcile_vs_reference: exactly Q004 mismatches (filled 0 vs ref 5000).
    recon = outputs["recon"]
    mismatch_ids = set(recon.loc[recon["_match"] == "mismatch", "id"].astype(str))
    assert mismatch_ids == EXPECTED_RECON_MISMATCH_IDS, mismatch_ids
    # Every other id reconciles clean (one row per id, no missing side).
    assert (recon["_match"] == "match").sum() == EXPECTED_TOTAL_ROWS - len(
        EXPECTED_RECON_MISMATCH_IDS
    )

    # ---- score_quality: the global clean-row fraction (exact).
    scored = outputs["scored"]
    assert int(scored.iloc[0]["clean_rows"]) == EXPECTED_CLEAN_ROWS
    assert int(scored.iloc[0]["total_rows"]) == EXPECTED_TOTAL_ROWS
    assert float(scored.iloc[0]["quality_score"]) == EXPECTED_QUALITY_SCORE, (
        f"quality_score {scored.iloc[0]['quality_score']} != {EXPECTED_QUALITY_SCORE}"
    )

    # ---- compare_threshold: the dataset FAILS the gate (0.6667 < 0.80).
    gated = outputs["gated"]
    assert bool(gated.iloc[0]["quality_pass"]) == EXPECTED_QUALITY_PASS
    assert bool(gated.iloc[0]["quality_pass"]) is False

    # ---- final report: column d DROPPED, the kept columns present, 6 rows.
    report = outputs["quality_report"]
    frame = getattr(report, "frame", report)
    assert "d" not in frame.columns, "column d was not dropped (xoá cột D failed)"
    assert list(frame.columns) == list(EXPECTED_REPORT_COLUMNS), list(frame.columns)
    assert len(frame) == EXPECTED_TOTAL_ROWS, f"expected {EXPECTED_TOTAL_ROWS} report rows"
    assert "col_ab" in frame.columns, "derived col_ab missing from the report"
    assert getattr(report, "format", "csv") == "csv"
    assert getattr(report, "filename", None) == "dataset_quality_report.csv"


GOLDEN = UsecaseGolden(
    id="usecase2_quality_audit",
    description="Dataset quality audit: 14-agent team ingests a slightly-dirty "
    "extract, profiles it, detects nulls/dups/outliers, cleans it (derive col A+B, "
    "drop column D, fill blanks), validates schema, reconciles vs a reference price "
    "list, scores quality, compares against a threshold, and reports.",
    agent_specs=AGENT_SPECS,
    graph=GRAPH,
    inputs={},  # one-click: ALL data arrives via embedded fetch snapshots (no upload)
    assert_fn=_assert,
    min_agents=14,
    fetch_snapshots=_fetch_snapshots(),
)

# Re-exported so callers/tests can keep importing them from this module unchanged.
__all__ = ["AGENT_SPECS", "GRAPH", "GOLDEN"]
