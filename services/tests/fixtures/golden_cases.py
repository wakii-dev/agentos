"""Hand-authored golden requirement cases for the end-to-end fidelity suite.

Each :class:`GoldenCase` is a realistic, human-authored requirement that exercises
the capture->execute->verify->activate loop on the skill-fidelity architecture
(spec ``docs/specs/worker-fidelity-capture-execute-verify.html``). Cases come in two
flavours, both run through the SAME interpreter + acceptance machinery:

- ``analysis`` cases — a requirement ``analysis`` dict (as ``job_analyzer`` would
  emit, carrying ``detailed_operations[]``) fed through
  ``generate_skill_specs(analysis, mock=True)``. These prove CAPTURE: the
  deterministic assembler turns a requirement into a validated, executable spec.
- ``spec`` cases — a hand-authored ``skill_spec`` dict for shapes the single-input
  mock assembler cannot express yet (true two-source reconcile, detect with a
  threshold, rename+cast+derive pipeline, a declared output schema). These prove
  EXECUTE+VERIFY across the full 6-kind vocabulary.

Every case carries its own fixtures, the ``expected`` acceptance outcomes, and an
``assert_output`` callable so the suite can assert the produced table is *correct*,
not merely structurally valid. A ``dirty_guard`` (where present) carries an input
crafted to VIOLATE the contract so the suite can prove a dirty input is NOT
silently passed (the false-green the architecture forbids).

Shared types/helpers live in ``golden_base``; cases (e)-(g) live in
``golden_cases_extra`` (file-size guardrail). ``all_golden_cases`` aggregates all
seven. All identifiers are English; Vietnamese appears only in mission/summary
strings (i18n-facing copy), matching the workspace rule.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .golden_base import (
    DirtyGuard,
    GoldenCase,
    _frame,
    _stamped,
    compute_spec_hash,
)
from .golden_cases_extra import (
    _case_assembler_join,
    _case_assembler_schema,
    _case_multistep_chain,
    _case_report_after_clean,
)


# ── Case (a): merge 6 files + dedupe + clean (the An Khoa case) ───────────────


def _case_merge_six() -> GoldenCase:
    analysis = {
        "domain": "finance",
        "summary": "Gộp 6 file CQT, làm sạch dòng rác, chuẩn hoá về schema chuẩn.",
        "data_sources": [{"name": "cqt_files", "type": "file"}],
        "business_rules": [{"id": "BR-03", "text": "txn_id phải duy nhất và không null"}],
        "detailed_operations": [
            {
                "kind": "merge",
                "params_sketch": {
                    "mode": "concat",
                    "expected_parts": 6,
                    "on_missing_part": "fail",
                    "dedupe_key": ["txn_id"],
                    "dedupe_strategy": "keep_first",
                },
            },
            {
                "kind": "transform",
                "params_sketch": {
                    "rules": [
                        {"type": "drop_rows", "predicate": "expr: txn_id == null or amount == null"},
                        {"type": "drop_rows", "predicate": "expr: status == 'CANCELLED'"},
                    ]
                },
            },
        ],
    }
    team_proposal = {"skills": [{"id": "an_khoa", "name": "An Khoa", "skill_type": "transform"}]}

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert df["txn_id"].notna().all(), "null txn_id survived the clean"
        assert df["txn_id"].value_counts().max() == 1, "duplicate txn_id survived dedupe"
        assert not (df["status"] == "CANCELLED").any(), "CANCELLED row survived the clean"

    # Dirty guard: only 5 parts supplied -> merge expected_parts=6 +
    # on_missing_part=fail must fail-close (status=error), never proceed silently.
    five_parts = [
        pd.DataFrame({"txn_id": [f"P{p}{i}" for i in range(2)], "amount": [1.0, 2.0], "status": ["OK", "OK"]})
        for p in range(5)
    ]

    return GoldenCase(
        case_id="a_merge_six_dedupe_clean",
        kind="analysis",
        analysis=analysis,
        team_proposal=team_proposal,
        expected_acceptance={
            "AC-nonnull-txn_id": True,
            "AC-unique-txn_id": True,
            # Item B / R-B1: the merge's dedupe_key (txn_id, dedupe_strategy !=
            # 'none') is now an INFERRED, GUARANTEED output column (merge fail-closes
            # if it is absent), so AC-schema is a REAL pass — no longer advisory.
            "AC-schema": True,
        },
        expected_status="pass",
        dirty_guard=DirtyGuard(
            inputs={"cqt_files": five_parts},
            expect_status="error",
            reason="merge expected_parts=6 must fail-close on 5 parts, never silent-green",
        ),
        assert_output=_assert,
    )


# ── Case (b): two-source reconcile with tolerance ────────────────────────────


def _case_reconcile_tolerance() -> GoldenCase:
    spec = {
        "skill_id": "an_doi",
        "name": "An Đối",
        "skill_type": "reconcile",
        "mission": "Đối chiếu sổ BI với CQT theo txn_id, dung sai 0.01.",
        "inputs": [
            {"name": "bi", "type": "table", "source": "user"},
            {"name": "cqt", "type": "table", "source": "user"},
        ],
        "outputs": [{"name": "recon", "type": "table"}],
        "operations": [
            {
                "id": "op_reconcile",
                "kind": "reconcile",
                "params": {
                    "left_ref": "bi",
                    "right_ref": "cqt",
                    "key": ["txn_id"],
                    "compare_fields": ["amount"],
                    "tolerance": 0.01,
                    "on_mismatch": "flag",
                },
            }
        ],
        "acceptance_criteria": [
            {"id": "AC-rows", "kind": "row_count", "expect": "expr: n_rows(txn_id) == 3", "source_br": ["BR-10"]},
            {"id": "AC-keys", "kind": "invariant", "expect": "expr: n_unique(txn_id) == 3"},
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": ["BR-10"], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
    }
    _stamped(spec)
    # A within-tolerance (0.005 <= 0.01) -> match; B exact -> match; C off by 50 -> mismatch.
    bi = pd.DataFrame({"txn_id": ["A", "B", "C"], "amount": [100.00, 200.00, 300.00]})
    cqt = pd.DataFrame({"txn_id": ["A", "B", "C"], "amount": [100.005, 200.00, 350.00]})

    def _assert(out: Any) -> None:
        df = _frame(out)
        by_key = dict(zip(df["txn_id"], df["_match"]))
        assert by_key == {"A": "match", "B": "match", "C": "mismatch"}, by_key

    # Dirty guard: the SAME mismatch data but on_mismatch=fail -> the op
    # fail-closes -> "error" (never a silent green on a real discrepancy).
    import copy

    fail_spec = _stamped(copy.deepcopy(spec))
    fail_spec["operations"][0]["params"]["on_mismatch"] = "fail"
    fail_spec["code_hash"] = compute_spec_hash(fail_spec)

    return GoldenCase(
        case_id="b_reconcile_tolerance",
        kind="spec",
        spec=spec,
        inputs={"bi": bi, "cqt": cqt},
        expected_acceptance={"AC-rows": True, "AC-keys": True},
        expected_status="pass",
        assert_output=_assert,
        dirty_guard=DirtyGuard(
            inputs={"bi": bi, "cqt": cqt},
            expect_status="error",
            reason="on_mismatch=fail must fail-close on the C mismatch, never silent-green",
            spec_override=fail_spec,
        ),
        node_id="an_doi",
    )


# ── Case (c): detect anomalies over a threshold ──────────────────────────────


def _case_detect_threshold() -> GoldenCase:
    spec = {
        "skill_id": "an_canh",
        "name": "An Cảnh",
        "skill_type": "detect",
        "mission": "Phát hiện giao dịch vượt ngưỡng 1,000,000.",
        "inputs": [{"name": "txns", "type": "table", "source": "user"}],
        "outputs": [{"name": "findings", "type": "table"}],
        "operations": [
            {
                "id": "op_detect",
                "kind": "detect",
                "input_ref": "txns",
                "params": {
                    "checks": [
                        {"id": "over_threshold", "predicate": "expr: amount > 1000000", "severity": "error"},
                        {"id": "negative", "predicate": "expr: amount < 0", "severity": "warn"},
                    ]
                },
            }
        ],
        "acceptance_criteria": [
            # Two over-threshold + one negative = 3 findings.
            {"id": "AC-found", "kind": "row_count", "expect": "expr: n_rows(check_id) == 3"},
            {"id": "AC-checks", "kind": "invariant", "expect": "expr: n_unique(check_id) == 2"},
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
    }
    _stamped(spec)
    txns = pd.DataFrame(
        {
            "txn_id": ["A", "B", "C", "D"],
            "amount": [500000, 1500000, 2000000, -10],
        }
    )

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert set(df.columns) == {"row_index", "check_id", "severity"}, list(df.columns)
        over = df[df["check_id"] == "over_threshold"]["row_index"].tolist()
        assert over == [1, 2], over  # rows B, C
        neg = df[df["check_id"] == "negative"]["row_index"].tolist()
        assert neg == [3], neg  # row D

    # Dirty guard: a spec that CLAIMS to find anomalies but the input has none.
    # The same spec on a clean input produces ZERO findings -> AC-found (==3) is
    # VIOLATED -> status fail. A silent-green would report "no anomalies = pass".
    clean = pd.DataFrame({"txn_id": ["X", "Y"], "amount": [10, 20]})

    return GoldenCase(
        case_id="c_detect_threshold",
        kind="spec",
        spec=spec,
        inputs={"txns": txns},
        expected_acceptance={"AC-found": True, "AC-checks": True},
        expected_status="pass",
        assert_output=_assert,
        dirty_guard=DirtyGuard(
            inputs={"txns": clean},
            expect_status="fail",
            reason="clean input yields 0 findings -> the 'found anomalies' contract is violated, not silent-green",
        ),
        node_id="an_canh",
    )


# ── Case (d): transform rename + cast + derive pipeline ──────────────────────


def _case_transform_pipeline() -> GoldenCase:
    spec = {
        "skill_id": "an_tin",
        "name": "An Tín",
        "skill_type": "transform",
        "mission": "Đổi tên cột, ép kiểu, tính cột phái sinh (net = amount * 0.9).",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [
            {
                "name": "clean",
                "type": "table",
                "schema": {
                    "txn_id": "string",
                    "amount": "decimal(18,2)",
                    "txn_date": "date",
                    "net": "decimal(18,2)",
                },
            }
        ],
        "operations": [
            {
                "id": "op_pipeline",
                "kind": "transform",
                "input_ref": "raw",
                "params": {
                    "rules": [
                        {"type": "rename", "map": {"Mã GD": "txn_id", "Số tiền": "amount", "Ngày": "txn_date"}},
                        {"type": "cast", "field": "amount", "to_type": "decimal(18,2)"},
                        {"type": "cast", "field": "txn_date", "to_type": "date", "format": "%d/%m/%Y"},
                        {"type": "derive", "field": "net", "value": "expr: amount * 0.9"},
                    ]
                },
            }
        ],
        "acceptance_criteria": [
            {"id": "AC-schema", "kind": "output_schema", "expect": "clean matches declared schema"},
            {"id": "AC-rows", "kind": "row_count", "expect": "expr: n_rows(txn_id) == 3"},
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
    }
    _stamped(spec)
    raw = pd.DataFrame(
        {
            "Mã GD": ["A", "B", "C"],
            "Số tiền": ["100.00", "200.50", "300.00"],
            "Ngày": ["01/02/2026", "02/02/2026", "03/02/2026"],
        }
    )

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert list(df.columns) == ["txn_id", "amount", "txn_date", "net"], list(df.columns)
        assert pd.api.types.is_numeric_dtype(df["amount"]), df["amount"].dtype
        assert pd.api.types.is_datetime64_any_dtype(df["txn_date"]), df["txn_date"].dtype
        assert df["net"].round(2).tolist() == [90.00, 180.45, 270.00], df["net"].tolist()

    # Dirty guard: an un-parseable date column would coerce to NaT, but the schema
    # check still passes on dtype family. The real false-green vector here is a
    # WRONG row count, so feed a fourth row -> AC-rows (==3) violated -> fail.
    raw_extra = pd.concat(
        [raw, pd.DataFrame({"Mã GD": ["D"], "Số tiền": ["9.99"], "Ngày": ["04/02/2026"]})],
        ignore_index=True,
    )

    return GoldenCase(
        case_id="d_transform_pipeline",
        kind="spec",
        spec=spec,
        inputs={"raw": raw},
        expected_acceptance={"AC-schema": True, "AC-rows": True},
        expected_status="pass",
        assert_output=_assert,
        dirty_guard=DirtyGuard(
            inputs={"raw": raw_extra},
            expect_status="fail",
            reason="a 4-row input violates the row_count==3 contract — must not silent-green",
        ),
        node_id="an_tin",
    )



# ── Aggregator ───────────────────────────────────────────────────────────────


def all_golden_cases() -> list[GoldenCase]:
    """The hand-authored golden cases (a)-(h)."""
    return [
        _case_merge_six(),            # (a)
        _case_reconcile_tolerance(),  # (b)
        _case_detect_threshold(),     # (c)
        _case_transform_pipeline(),   # (d)
        _case_report_after_clean(),   # (e)
        _case_multistep_chain(),      # (f)
        _case_assembler_join(),       # (g)
        _case_assembler_schema(),     # (h)
    ]


__all__ = ["GoldenCase", "DirtyGuard", "all_golden_cases"]
