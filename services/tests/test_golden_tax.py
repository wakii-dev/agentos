"""Golden correctness proof: the GENERIC agent-fidelity path reproduces the OLD
tax-MVP reconciliation output (agent-fidelity spec, Open-Q7).

This is the headline correctness signal for the whole architecture: a
HAND-AUTHORED ``agent_spec`` (using ONLY the generic operation vocabulary —
``reconcile`` + ``transform`` + ``expr`` predicates + acceptance criteria) is run
through the SAME generic interpreter the live executor uses
(``Interpreter.run_agent_spec``) and is asserted to produce the SAME reconciliation
classification as the reference domain reconciler
(``services.domain.tax_reconciliation.reconciler.TaxReconciler``).

Reference reconciler runs DIRECTLY in-test on synthetic DataFrames — it needs no
Keycloak session, no DB, no portal: ``TaxReconciler(config=...).reconcile(bi, cqt)``
takes the rules dict inline. So we assert the generic output EQUALS the reference
output cell-for-cell (per-MAP classification + counts), not merely against a
hand-computed expectation. The hand-computed expectation
(``golden_tax.EXPECTED_CLASSIFICATION``) is asserted too, as a third independent
oracle.

────────────────────────────────────────────────────────────────────────────────
RULE -> OPERATION / ACCEPTANCE MAPPING (the contract this test pins)
────────────────────────────────────────────────────────────────────────────────
  reference TaxReconciler rule                generic spec realization
  ----------------------------------------    ---------------------------------
  outer-join BI vs CQT on MAP                 reconcile.key = ["MAP"]
  amount tolerance 100 VND (CL_TT)            reconcile.tolerance = 100 over
                                              compare_fields ["TT", "NgayHD"]
  date-gap = day inequality                   "NgayHD" as a string compare_field
                                              (!= => mismatch)
  Phan_loai left_only  (BI-only)              reconcile _match = "missing_right"
  Phan_loai right_only (CQT-only)             reconcile _match = "missing_left"
  Phan_loai date/amount diff (both)           reconcile _match = "mismatch"
  drop rows that reconcile cleanly            transform keep_rows _match != 'match'
  report only discrepancies                   the surviving frame == DS_HD_Lech rows
  MAP uniqueness in report                    acceptance AC-NODUP-MAP
  partition (no clean match leaks)            acceptance AC-NO-CLEAN

The reference label -> generic status map is exact for the binary keep/drop
partition. The reference further SUB-classifies a "both" discrepancy into
date-gap vs amount-gap (with date priority); the generic ``reconcile`` collapses
both into ``mismatch``. We bridge that by re-deriving the reference sub-label from
the SAME tolerance + date-equality rule on the generic frame and asserting it
equals the reference Phan_loai (so the generic frame carries enough signal to
reproduce the reference label deterministically).

────────────────────────────────────────────────────────────────────────────────
DIVERGENCE (Open-Q7) — NOW CLOSED by the 7th ``aggregate`` operation kind
────────────────────────────────────────────────────────────────────────────────
Previously the generic operation vocabulary had NO group-by/SUM aggregation, so it
COULD NOT reproduce the reference's pre-merge duplicate-MAP aggregation
(``_aggregate_duplicate_maps`` sums duplicate keys); ``merge`` only offered dedupe
(drop), not sum. That gap is now closed: the first-class ``aggregate`` kind
(``group_by`` + ``aggregations`` with ``func=sum``) reproduces the duplicate-MAP
SUM exactly. ``test_duplicate_map_aggregation_now_reproduced`` proves it: the
generic ``aggregate`` op sums the duplicate-MAP TT to the SAME total the reference
computes, so the same tolerance check clears the MAP the old dedupe path would have
falsely flagged.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.domain.tax_reconciliation.reconciler import TaxReconciler
from services.runtime.specs.acceptance import evaluate_acceptance
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.trial import contract_trial_runner
from services.runtime.specs.validator import validate_agent_spec
from services.tests.fixtures import golden_tax as gt


# ── Reference oracle ──────────────────────────────────────────────────────────

def _reference_classification() -> dict[str, str]:
    """Run the OLD tax-MVP reconciler on the synthetic data; return MAP -> Phan_loai
    for every row it keeps in the DS_HD_Lech discrepancy report."""
    result = TaxReconciler(config=gt.REFERENCE_CONFIG).reconcile(
        gt.bi_dataframe(), gt.cqt_dataframe(), output_path=None
    )
    df = result.df
    return dict(zip(df["MAP"].tolist(), df["Phan_loai"].tolist()))


def _generic_status_to_reference_label(row: pd.Series) -> str:
    """Map a generic reconcile ``_match`` status (+ the row's compared values) to
    the reference ``Phan_loai`` label, applying the SAME tolerance + date rule and
    the SAME priority (BI-only > CQT-only > date-gap > amount-gap)."""
    status = row["match_status"]
    if status == "missing_right":   # present left (BI) only
        return gt.PL_ONLY_BI
    if status == "missing_left":    # present right (CQT) only
        return gt.PL_ONLY_CQT
    # status == "mismatch": both sides present, differ. Re-derive sub-label.
    bi_date, cqt_date = row["NgayHD_left"], row["NgayHD_right"]
    if bi_date != cqt_date:         # day inequality -> date gap (priority)
        return gt.PL_DIFF_DATE
    return gt.PL_DIFF_AMOUNT        # else an over-tolerance amount gap


async def _run_generic() -> pd.DataFrame:
    interp = Interpreter()
    res = await interp.run_agent_spec(
        gt.GOLDEN_TAX_AGENT_SPEC,
        {"bi_table": gt.generic_bi_input(), "cqt_table": gt.generic_cqt_input()},
    )
    return res.outputs["discrepancies"]


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_spec_is_valid() -> None:
    """The hand-authored spec passes the same fail-closed validator the live
    interpreter runs (structural + semantic + BR coverage)."""
    result = validate_agent_spec(gt.GOLDEN_TAX_AGENT_SPEC)
    assert result.ok, [str(e) for e in result.errors]


@pytest.mark.asyncio
async def test_generic_reproduces_reference_classification() -> None:
    """The generic interpreter output EQUALS the reference reconciler output:
    same set of MAP keys kept, same per-MAP Phan_loai classification."""
    generic = await _run_generic()

    # 1) Same set of MAP keys reported (clean match A + boundary G dropped on both).
    generic_maps = set(generic["MAP"].tolist())
    reference = _reference_classification()
    assert generic_maps == set(reference) == gt.expected_output_maps()

    # 2) Per-MAP classification matches the reference cell-for-cell.
    generic_labels = {
        row["MAP"]: _generic_status_to_reference_label(row)
        for _, row in generic.iterrows()
    }
    assert generic_labels == reference

    # 3) And matches the independent hand-computed expectation.
    hand = {m: pl for m, pl in gt.EXPECTED_CLASSIFICATION.items() if pl is not None}
    assert generic_labels == hand


@pytest.mark.asyncio
async def test_reconciliation_invariants_hold() -> None:
    """The partition invariant: every input MAP is classified into exactly one of
    {matched-clean (dropped), reported-discrepancy}; reported + dropped == total,
    and the reported set is exactly the discrepancies."""
    generic = await _run_generic()

    all_bi_maps = set(gt.bi_dataframe()["MAP"])
    all_cqt_maps = set(gt.cqt_dataframe()["MAP"])
    all_maps = all_bi_maps | all_cqt_maps

    reported = set(generic["MAP"])
    dropped = all_maps - reported

    # reported + dropped partition the universe (no overlap, full cover).
    assert reported.isdisjoint(dropped)
    assert reported | dropped == all_maps
    assert len(reported) + len(dropped) == len(all_maps)

    # Dropped rows are exactly the ones with NO discrepancy (A clean, G == tol).
    assert dropped == {m for m, pl in gt.EXPECTED_CLASSIFICATION.items() if pl is None}

    # No 'match' status leaks into the report; MAP is unique in the report.
    assert "match" not in set(generic["match_status"])
    assert generic["MAP"].is_unique


@pytest.mark.asyncio
async def test_acceptance_criteria_pass() -> None:
    """The spec's acceptance_criteria (the BR-traceable contract) all pass on the
    produced outputs — the trial would go green for the right reason."""
    interp = Interpreter()
    res = await interp.run_agent_spec(
        gt.GOLDEN_TAX_AGENT_SPEC,
        {"bi_table": gt.generic_bi_input(), "cqt_table": gt.generic_cqt_input()},
    )
    report = evaluate_acceptance(gt.GOLDEN_TAX_AGENT_SPEC, res.outputs)
    assert report.passed, report.summary
    # No criterion is merely advisory: each is machine-checked (True), none None/False.
    assert all(r.passed is True for r in report.results), report.summary


@pytest.mark.asyncio
async def test_pre_activation_trial_passes() -> None:
    """End-to-end through the REAL pre-activation entry point
    (``contract_trial_runner``): the trial must report ``status == "pass"`` with
    every acceptance criterion machine-checked True — the agent would activate for
    the right reason, not a false green."""
    out = await contract_trial_runner(
        gt.GOLDEN_TAX_AGENT_SPEC,
        {"bi_table": gt.generic_bi_input(), "cqt_table": gt.generic_cqt_input()},
    )
    assert out["status"] == "pass", out
    assert out["mode"] == "executed"
    assert out["acceptance"], "trial produced no acceptance results"
    assert all(c["passed"] is True for c in out["acceptance"]), out["acceptance"]


@pytest.mark.asyncio
async def test_amount_gap_at_exactly_tolerance_is_not_flagged() -> None:
    """Boundary fidelity: MAP G's TT differs by EXACTLY 100 (== tolerance, not
    over). The reference treats > tol as a gap, so G must reconcile cleanly and be
    DROPPED — the generic path must agree (no off-by-one on the threshold)."""
    generic = await _run_generic()
    assert "G" not in set(generic["MAP"])
    # And the reference agrees it is not a discrepancy.
    assert "G" not in _reference_classification()


@pytest.mark.asyncio
async def test_date_gap_takes_priority_over_amount_gap() -> None:
    """Priority fidelity (the date-gap > amount-gap tiebreak the docstring claims).

    The headline fixture has no row that is SIMULTANEOUSLY a date gap AND an amount
    gap, so the reference rule 'date-diff has priority over amount-diff'
    (reconciler ``_compute_differences``: ``date_diff_mask`` selected before
    ``amount_diff_mask``) and the matching priority in
    ``_generic_status_to_reference_label`` (date checked first) would go unexercised
    — an inverted priority would pass every other test. This regression pins it: a
    row 'H' whose date differs by 2 days AND whose TT differs by 700 (>> tol) must
    be labelled the DATE gap, not the amount gap, by BOTH paths.
    """
    bi = pd.concat(
        [gt.bi_dataframe(),
         pd.DataFrame([gt._bi_row("H", 108, "O8", "10/05/2026", 8000.0, 800.0, 8800.0)])],
        ignore_index=True,
    )
    cqt = pd.concat(
        [gt.cqt_dataframe(),
         pd.DataFrame([gt._cqt_row("H", 108, "12/05/2026", 8000.0, 800.0, 9500.0)])],
        ignore_index=True,
    )

    # Reference: H is both a date gap (10 vs 12) and an amount gap (8800 vs 9500,
    # |Δ|=700 > 100). The reference must pick the DATE label (priority).
    ref = TaxReconciler(config=gt.REFERENCE_CONFIG).reconcile(bi, cqt, output_path=None)
    ref_h = dict(zip(ref.df["MAP"], ref.df["Phan_loai"])).get("H")
    assert ref_h == gt.PL_DIFF_DATE, f"reference should pick date gap, got {ref_h!r}"

    # Generic: same inputs through the generic spec; the helper re-derives the label
    # from the generic frame and MUST agree it is the date gap, not the amount gap.
    bi_g = bi.rename(columns={"Ngày Cập Nhật Doanh Thu": gt.COL_DATE,
                              "Thành Tiền": gt.COL_TT})[["MAP", gt.COL_DATE, gt.COL_TT]]
    cqt_g = cqt.rename(columns={"Ngày lập": gt.COL_DATE,
                                "Tổng tiền thanh toán": gt.COL_TT})[["MAP", gt.COL_DATE, gt.COL_TT]]
    interp = Interpreter()
    res = await interp.run_agent_spec(
        gt.GOLDEN_TAX_AGENT_SPEC, {"bi_table": bi_g, "cqt_table": cqt_g}
    )
    h_row = res.outputs["discrepancies"].set_index("MAP").loc["H"]
    h_row["MAP"] = "H"  # _generic_status_to_reference_label reads only status + dates
    generic_h = _generic_status_to_reference_label(h_row)
    assert generic_h == gt.PL_DIFF_DATE, f"generic should pick date gap, got {generic_h!r}"
    # And the two paths agree on the priority tiebreak (the contract this test pins).
    assert generic_h == ref_h


@pytest.mark.asyncio
async def test_duplicate_map_aggregation_now_reproduced() -> None:
    """OPEN-Q7 GAP CLOSED: the generic ``aggregate`` kind reproduces the reference's
    pre-merge duplicate-MAP SUM.

    The reference reconciler SUMS duplicate MAP rows before the merge
    (``_aggregate_duplicate_maps``). The original 6-kind vocabulary could not — only
    dedupe-DROP. The new ``aggregate`` op (group_by=[MAP], sum TT) reproduces the
    summed total exactly, so the SAME tolerance check that the reference applies now
    CLEARS the MAP a dedupe-keep_first would have falsely flagged.

    BI has MAP 'E' twice: 1100 + 550 = 1650 TT. CQT 'E' single row = 1650 TT.
    """
    bi = gt.duplicate_map_bi_dataframe()
    cqt = gt.duplicate_map_cqt_dataframe()

    # Reference: sums BI 'E' to 1650 -> equals CQT 1650 -> CLEAN -> dropped (no row).
    ref = TaxReconciler(config=gt.REFERENCE_CONFIG).reconcile(bi, cqt, output_path=None)
    assert "E" not in set(ref.df["MAP"]), "reference should clear E after summing duplicates"

    # Generic aggregate: group_by=[MAP], sum TT -> 1650, matching the reference's
    # own summed total (no longer a dedupe-DROP that keeps only 1100).
    interp = Interpreter()
    res = await interp.run_agent_spec(
        gt.DUPLICATE_MAP_AGGREGATE_SPEC, {"bi_table": gt.duplicate_map_bi_input()}
    )
    aggregated = res.outputs["aggregated"]
    assert aggregated["MAP"].tolist() == ["E"]  # duplicates collapsed to one row
    summed_tt = float(aggregated.set_index("MAP").loc["E", gt.COL_TT])
    assert summed_tt == gt.reference_duplicate_map_total() == 1650.0

    # The gap is CLOSED: feeding the aggregated total into the SAME tolerance check
    # the reconcile op applies, the generic path now AGREES with the reference that
    # E reconciles cleanly (|1650 - 1650| = 0 <= tolerance), where the old
    # dedupe-keep_first would have seen 1100 vs 1650 -> a spurious 550 > tol gap.
    cqt_g = cqt.rename(columns={"Tổng tiền thanh toán": gt.COL_TT})[["MAP", gt.COL_TT]]
    cqt_total = float(cqt_g.set_index("MAP").loc["E", gt.COL_TT])
    assert abs(summed_tt - cqt_total) <= gt.TOLERANCE_VND  # clean -> reference agrees

    # And the spec itself is valid + its acceptance contract is machine-checked.
    assert validate_agent_spec(gt.DUPLICATE_MAP_AGGREGATE_SPEC).ok
    report = evaluate_acceptance(gt.DUPLICATE_MAP_AGGREGATE_SPEC, res.outputs)
    assert report.passed, report.summary
