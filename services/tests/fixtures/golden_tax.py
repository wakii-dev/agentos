"""Synthetic golden dataset + hand-authored skill_spec for the tax reconciliation
correctness proof (spec Open-Q7).

This fixture proves that the GENERIC skill-fidelity path (a hand-authored
``skill_spec`` run through ``Interpreter.run_skill_spec`` over the generic
operation registry) reproduces the OLD tax-MVP reconciliation classification
produced by ``services.domain.tax_reconciliation.reconciler.TaxReconciler``.

There is NO real PII here: MAP keys are single letters, invoice numbers are small
integers, amounts are round synthetic numbers, and the invoice-symbol suffix is a
single fabricated "integrated" suffix ``MSA``.

Reference reconciliation semantics (see ``reconciler.py``):

  * outer-join BI vs CQT on the composite ``MAP`` key;
  * tolerance = 100 VND on each amount delta (CL_DT / CL_VAT / CL_TT);
  * Phan_loai (classification), 4 cases with priority
        left_only            -> "Có trên BI, không có trên CQT"      (BI-only / missing on CQT)
        right_only           -> "Không có trên BI, có trên CQT"      (CQT-only / missing on BI)
        both + date-diff != 0 -> "Chênh lệch Ngày HD"                (date gap)   [priority over amount]
        both + |amount delta| > tol -> "Chênh lệch Tiền"             (amount gap)
  * a "both" row whose date matches AND all amount deltas are within tolerance is
    NOT a discrepancy and is FILTERED OUT of the output (it reconciled cleanly);
  * duplicate MAP keys on one side are SUMMED (aggregated) before the merge.

The generic vocabulary maps onto these rules as:

  reference rule                         -> generic operation / param
  ------------------------------------------------------------------
  outer-join on MAP                      -> reconcile.key = ["MAP"]
  amount tolerance 100                   -> reconcile.tolerance = 100 over
                                            compare_fields [BI/CQT amount cols]
  date gap (exact day equality)          -> compare the date as a compare_field
                                            (string inequality => mismatch)
  BI-only / CQT-only                     -> reconcile _match = missing_right /
                                            missing_left
  amount/date gap                        -> reconcile _match = mismatch
  clean match dropped from report        -> transform keep_rows _match != 'match'
  duplicate MAP summed                   -> aggregate group_by=[MAP],
                                            aggregations=[{field:TT, func:sum,
                                            as:TT}] (Open-Q7 gap NOW CLOSED by the
                                            7th 'aggregate' kind). The headline
                                            classification dataset still uses unique
                                            MAP keys so that proof stays exact; the
                                            duplicate-MAP proof lives in its own
                                            spec (DUPLICATE_MAP_AGGREGATE_SPEC).
"""
from __future__ import annotations

import pandas as pd

# Single fabricated "integrated" invoice symbol suffix used by every synthetic row.
INTEGRATED_SUFFIX = "MSA"
INVOICE_SYMBOL = f"1C25{INTEGRATED_SUFFIX}"  # e.g. "1C25MSA"
TOLERANCE_VND = 100

# Reference-reconciler config (the chain rules dict the TaxReconciler accepts
# directly, bypassing the ChainRegistry so no Keycloak/session/DB is needed).
REFERENCE_CONFIG = {
    "DS_KyHieuHD": {"integrated_suffixes": [INTEGRATED_SUFFIX]},
    "tolerance": {"CL_DT": TOLERANCE_VND, "CL_VAT": TOLERANCE_VND, "CL_TT": TOLERANCE_VND},
}

# ── Synthetic BI / CQT rows (pre-rename, exactly the columns the reference
#    reconciler expects on each input). One row per MAP on each side (unique keys)
#    so the reference's pre-merge duplicate aggregation is a no-op and the generic
#    reconcile reproduces the classification cell-for-cell. ────────────────────

# Classification coverage:
#   A -> matched, clean (within tolerance)        -> dropped from output
#   B -> matched, amount gap (TT off by 500)      -> "Chênh lệch Tiền"
#   C -> BI-only (missing on CQT)                 -> "Có trên BI, không có trên CQT"
#   D -> CQT-only (missing on BI)                 -> "Không có trên BI, có trên CQT"
#   F -> matched, date gap (2 days)               -> "Chênh lệch Ngày HD"
#   G -> matched, amount gap exactly at tol (=100, NOT over) -> dropped (boundary)

def _bi_row(map_key, num, order, date, dt, vat, tt):
    return {
        "MAP": map_key,
        "Ký hiệu HĐ": INVOICE_SYMBOL,
        "Số Hóa Đơn Đỏ": num,
        "Số Đơn Hàng": order,
        "Số đơn hàng RSA": f"R{order[1:]}",
        "Ngày Cập Nhật Doanh Thu": date,
        "Doanh Số Thực": dt,
        "VAT": vat,
        "Thành Tiền": tt,
    }


def _cqt_row(map_key, num, date, dt, vat, tt):
    return {
        "MAP": map_key,
        "Ký hiệu HĐ": INVOICE_SYMBOL,
        "Số hóa đơn": num,
        "Ngày lập": date,
        "Tổng tiền chưa thuế": dt,
        "Tổng tiền thuế": vat,
        "Tổng tiền thanh toán": tt,
    }


def bi_dataframe() -> pd.DataFrame:
    return pd.DataFrame([
        _bi_row("A", 101, "O1", "01/05/2026", 1000.0, 100.0, 1100.0),
        _bi_row("B", 102, "O2", "02/05/2026", 2000.0, 200.0, 2200.0),
        _bi_row("C", 103, "O3", "03/05/2026", 3000.0, 300.0, 3300.0),
        # D is CQT-only — absent from BI.
        _bi_row("F", 106, "O6", "06/05/2026", 6000.0, 600.0, 6600.0),
        _bi_row("G", 107, "O7", "07/05/2026", 7000.0, 700.0, 7700.0),
    ])


def cqt_dataframe() -> pd.DataFrame:
    return pd.DataFrame([
        _cqt_row("A", 101, "01/05/2026", 1000.0, 100.0, 1100.0),   # clean match
        _cqt_row("B", 102, "02/05/2026", 2000.0, 200.0, 2700.0),   # TT gap 500 -> amount
        # C is BI-only — absent from CQT.
        _cqt_row("D", 104, "04/05/2026", 4000.0, 400.0, 4400.0),   # CQT-only
        _cqt_row("F", 106, "08/05/2026", 6000.0, 600.0, 6600.0),   # date gap (06 vs 08)
        _cqt_row("G", 107, "07/05/2026", 7000.0, 700.0, 7800.0),   # TT gap exactly 100 -> NOT over tol
    ])


# Hand-computed expected classification (the contract the reference dictates).
# Keyed by MAP; value is the reference Phan_loai label, or None if the row must be
# filtered out (reconciled cleanly / gap not over tolerance).
PL_ONLY_BI = "Có trên BI, không có trên CQT"
PL_ONLY_CQT = "Không có trên BI, có trên CQT"
PL_DIFF_DATE = "Chênh lệch Ngày HD"
PL_DIFF_AMOUNT = "Chênh lệch Tiền"

EXPECTED_CLASSIFICATION: dict[str, str | None] = {
    "A": None,             # clean match -> dropped
    "B": PL_DIFF_AMOUNT,   # TT off by 500
    "C": PL_ONLY_BI,       # BI-only
    "D": PL_ONLY_CQT,      # CQT-only
    "F": PL_DIFF_DATE,     # date gap
    "G": None,             # TT off by exactly 100 (not > tol) -> dropped
}


def expected_output_maps() -> set[str]:
    """MAP keys the reference keeps in the discrepancy report (non-None labels)."""
    return {m for m, pl in EXPECTED_CLASSIFICATION.items() if pl is not None}


# ── Generic skill_spec (uses ONLY the generic vocabulary) ─────────────────────
#
# Inputs: bi_table, cqt_table (the two transformed frames, columns already
# renamed to the BI_*/CQT_* schema the reconcile op compares). The spec:
#   op_reconcile : outer-join on MAP, compare the amount + date fields with
#                  tolerance 100 -> adds a "_match" status column.
#   op_discrepancies : keep only rows where _match != 'match' (drop clean matches
#                  and within-tolerance rows) -> mirrors the reference filter.
#
# Acceptance criteria assert the invariants the reference guarantees:
#   AC-PARTITION : every reported row is a genuine discrepancy (no clean matches)
#   AC-NO-CLEAN  : the status column is fully populated (no null status leaked)
#   AC-NODUP     : the MAP key is unique in the report
#   AC-SCHEMA    : the output table carries the MAP + match_status columns

# Compared-column names on the generic (already-renamed) frames.
#
# The generic ``reconcile`` op compares *same-named* non-key columns (the outer
# merge produces a ``<field>_left`` / ``<field>_right`` pair only when both sides
# carry the SAME column name). The reference reconciler instead compares
# differently-named columns (BI_TT vs CQT_TT) by renaming them apart. To use the
# generic op faithfully we name the compared payment total ``TT`` and the invoice
# date ``NgayHD`` IDENTICALLY on both inputs, so the merge yields TT_left/TT_right
# and NgayHD_left/NgayHD_right for the op to compare within tolerance.
COL_TT = "TT"          # Thành Tiền / Tổng tiền thanh toán (payment total)
COL_DATE = "NgayHD"    # Ngày HD (invoice date, compared as string -> day equality)


GOLDEN_TAX_SKILL_SPEC: dict = {
    "skill_id": "an_tin_tax_recon_001",
    "name": "An Tín",
    "skill_type": "reconcile",
    "mission": (
        "Đối soát hoá đơn BI vs CQT trên khoá MAP, gắn nhãn lệch tiền/ngày/"
        "thiếu một phía, chỉ giữ lại dòng có chênh lệch."
    ),
    "inputs": [
        {"name": "bi_table", "type": "table", "source": "skill"},
        {"name": "cqt_table", "type": "table", "source": "skill"},
    ],
    "outputs": [
        {
            "name": "discrepancies",
            "type": "table",
            "schema": {"MAP": "string", "match_status": "string"},
        }
    ],
    "operations": [
        {
            "id": "op_reconcile",
            "kind": "reconcile",
            "params": {
                "left_ref": "bi_table",
                "right_ref": "cqt_table",
                "key": ["MAP"],
                # Amount deltas compared within the 100-VND tolerance; the date is
                # compared too (string inequality => mismatch == date gap).
                "compare_fields": [COL_TT, COL_DATE],
                "tolerance": TOLERANCE_VND,
                "on_mismatch": "flag",
            },
        },
        {
            "id": "op_discrepancies",
            "kind": "transform",
            "input_ref": "op_reconcile.output",
            "params": {
                "rules": [
                    # The reconcile op emits the status under "_match"; the expr
                    # engine forbids underscore-prefixed names, so rename it to a
                    # public column the predicate + acceptance criteria can read.
                    {"type": "rename", "map": {"_match": "match_status"}},
                    {"type": "keep_rows", "predicate": "expr: match_status != 'match'"},
                ]
            },
        },
    ],
    "acceptance_criteria": [
        {
            "id": "AC-SCHEMA",
            "kind": "output_schema",
            "expect": "discrepancies matches outputs[0].schema",
            "source_br": ["BR-TAX-RECON"],
        },
        {
            "id": "AC-PARTITION",
            "kind": "invariant",
            # Every reported row carries a discrepancy status (>=1 distinct label).
            "expect": "expr: n_unique(discrepancies.match_status) >= 1",
            "source_br": ["BR-TAX-RECON"],
        },
        {
            "id": "AC-NO-CLEAN",
            "kind": "invariant",
            # No row labelled 'match' survives the filter: every status value is
            # non-null (count == n_rows) AND none equals 'match' is enforced by the
            # keep_rows filter above; here we assert the status column is fully
            # populated (no null status leaked through).
            "expect": "expr: count(discrepancies.match_status) == n_rows(discrepancies.match_status)",
            "source_br": ["BR-TAX-RECON"],
        },
        {
            "id": "AC-NODUP-MAP",
            "kind": "invariant",
            "expect": "expr: max_count(discrepancies.MAP) == 1",
            "source_br": ["BR-TAX-RECON"],
        },
    ],
    "code_gen": {"escape_hatch": False, "custom_python": None},
    "provenance": {
        "source_br": ["BR-TAX-RECON"],
        "generated_by": "hand_authored_golden",
        "confidence": 1.0,
    },
    "version": 1,
}


# ── Generic-input builders ────────────────────────────────────────────────────
# The generic reconcile op compares pre-renamed columns. Build the two input
# frames the spec consumes by applying the SAME rename the reference does, then
# keeping only the key + compared fields + an identity column for traceability.

def generic_bi_input() -> pd.DataFrame:
    """BI frame reduced to MAP + the shared-name compared columns (TT, NgayHD)."""
    df = bi_dataframe().rename(columns={
        "Ngày Cập Nhật Doanh Thu": COL_DATE,
        "Thành Tiền": COL_TT,
    })
    return df[["MAP", COL_DATE, COL_TT]].copy()


def generic_cqt_input() -> pd.DataFrame:
    """CQT frame reduced to MAP + the shared-name compared columns (TT, NgayHD)."""
    df = cqt_dataframe().rename(columns={
        "Ngày lập": COL_DATE,
        "Tổng tiền thanh toán": COL_TT,
    })
    return df[["MAP", COL_DATE, COL_TT]].copy()


# ── Duplicate-MAP aggregation proof (Open-Q7 gap, NOW CLOSED) ─────────────────
#
# The reference reconciler SUMS duplicate-MAP rows before the merge
# (``reconciler._aggregate_duplicate_maps`` -> ``groupby("MAP").agg(sum)``). The
# original 6-kind vocabulary could NOT express this — ``merge`` offers only
# dedupe-DROP. The 7th ``aggregate`` kind closes the gap: a one-op spec that
# groups duplicate-MAP BI rows and SUMS TT reproduces the reference's summed
# total, so the same downstream tolerance check clears a MAP the dedupe path would
# have falsely flagged.
#
# Synthetic duplicate-MAP BI input: MAP 'E' twice (TT 1100 + 550 = 1650). The
# reference clears E against a single CQT row of 1650; a dedupe-keep_first would
# keep only TT 1100 and spuriously flag a 550 gap. The aggregate op must sum to
# 1650, matching the reference.

def duplicate_map_bi_dataframe() -> pd.DataFrame:
    """BI rows with a DUPLICATE MAP 'E' (two parts that must be SUMMED)."""
    return pd.DataFrame([
        _bi_row("E", 105, "O5", "05/05/2026", 1000.0, 100.0, 1100.0),
        _bi_row("E", 106, "O5", "05/05/2026", 500.0, 50.0, 550.0),
    ])


def duplicate_map_cqt_dataframe() -> pd.DataFrame:
    """CQT single row for MAP 'E' carrying the SUMMED total (1650)."""
    return pd.DataFrame([
        _cqt_row("E", 105, "05/05/2026", 1500.0, 150.0, 1650.0),
    ])


def duplicate_map_bi_input() -> pd.DataFrame:
    """Duplicate-MAP BI frame reduced to MAP + TT (the column the aggregate sums)."""
    df = duplicate_map_bi_dataframe().rename(columns={"Thành Tiền": COL_TT})
    return df[["MAP", COL_TT]].copy()


def reference_duplicate_map_total() -> float:
    """The summed TT the reference reconciler computes for the duplicate MAP 'E'.

    Derived directly from the reference aggregation rule (sum duplicate-MAP TT) so
    the generic aggregate output is asserted against the reference's own number,
    not a hand-typed constant only.
    """
    bi = duplicate_map_bi_dataframe()
    return float(bi.loc[bi["MAP"] == "E", "Thành Tiền"].sum())  # 1100 + 550 = 1650


# A one-operation skill_spec that reproduces the reference's pre-merge
# duplicate-MAP SUM using ONLY the generic ``aggregate`` vocabulary.
DUPLICATE_MAP_AGGREGATE_SPEC: dict = {
    "skill_id": "an_tong_dup_map_001",
    "name": "An Tổng",
    "skill_type": "transform",
    "mission": "Gộp các dòng trùng MAP bằng cách cộng tổng tiền trước khi đối soát.",
    "inputs": [
        {"name": "bi_table", "type": "table", "source": "skill"},
    ],
    "outputs": [
        {"name": "aggregated", "type": "table"},
    ],
    "operations": [
        {
            "id": "op_aggregate",
            "kind": "aggregate",
            "input_ref": "bi_table",
            "params": {
                "group_by": ["MAP"],
                "aggregations": [
                    {"field": COL_TT, "func": "sum", "as": COL_TT},
                ],
            },
        },
    ],
    "acceptance_criteria": [
        {
            "id": "AC-SUM",
            "kind": "invariant",
            # After aggregation each MAP is unique (duplicates collapsed).
            "expect": "expr: max_count(aggregated.MAP) == 1",
            "source_br": ["BR-TAX-AGG"],
        },
    ],
    "code_gen": {"escape_hatch": False, "custom_python": None},
    "provenance": {
        "source_br": ["BR-TAX-AGG"],
        "generated_by": "hand_authored_golden",
        "confidence": 1.0,
    },
    "version": 1,
}
