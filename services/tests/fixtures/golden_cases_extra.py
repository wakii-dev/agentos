"""Golden cases (e)-(g) — report, multi-step chain, and a CAPTURE-only assembler
case. Split out of ``golden_cases`` to keep each module under the file-size
guardrail; shared types/helpers live in ``golden_base``.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .golden_base import (
    DirtyGuard,
    GoldenCase,
    ReportArtifact,
    _frame,
    _stamped,
)


# ── Case (e): a report after a clean ─────────────────────────────────────────


def _case_report_after_clean() -> GoldenCase:
    spec = {
        "skill_id": "an_bao",
        "name": "An Báo",
        "skill_type": "report",
        "mission": "Làm sạch dòng thiếu số tiền rồi xuất báo cáo CSV.",
        "inputs": [{"name": "raw", "type": "table", "source": "user"}],
        "outputs": [{"name": "report_out", "type": "table"}],
        "operations": [
            {
                "id": "op_clean",
                "kind": "transform",
                "input_ref": "raw",
                "params": {"rules": [{"type": "drop_rows", "predicate": "expr: amount == null"}]},
            },
            {
                "id": "op_report",
                "kind": "report",
                "input_ref": "op_clean.output",
                "params": {"format": "csv", "columns": ["txn_id", "amount"], "filename": "cqt_report.csv"},
            },
        ],
        "acceptance_criteria": [
            {"id": "AC-rows", "kind": "row_count", "expect": "expr: n_rows(txn_id) == 2"},
            {"id": "AC-nonnull", "kind": "no_nulls", "expect": "expr: nulls(amount) == 0"},
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
    }
    _stamped(spec)
    raw = pd.DataFrame({"txn_id": ["A", "B", "C"], "amount": [100.0, None, 300.0], "note": ["x", "y", "z"]})

    def _assert(out: Any) -> None:
        assert isinstance(out, ReportArtifact), f"report op must yield a ReportArtifact, got {type(out).__name__}"
        assert out.format == "csv", out.format
        assert out.filename == "cqt_report.csv", out.filename
        assert out.columns == ["txn_id", "amount"], out.columns
        assert out.row_count == 2, out.row_count
        df = out.frame
        assert df["amount"].notna().all(), "null amount survived the clean before report"

    return GoldenCase(
        case_id="e_report_after_clean",
        kind="spec",
        spec=spec,
        inputs={"raw": raw},
        expected_acceptance={"AC-rows": True, "AC-nonnull": True},
        expected_status="pass",
        assert_output=_assert,
        node_id="an_bao",
    )


# ── Case (f): a multi-step chain (merge -> clean -> report) ───────────────────


def _case_multistep_chain() -> GoldenCase:
    spec = {
        "skill_id": "an_thu",
        "name": "An Thu",
        "skill_type": "report",
        "mission": "Gộp các phần, khử trùng lặp, loại CANCELLED, rồi xuất báo cáo.",
        "inputs": [{"name": "parts", "type": "table[]", "source": "user"}],
        "outputs": [{"name": "final", "type": "table"}],
        "operations": [
            {
                "id": "op_merge",
                "kind": "merge",
                "input_ref": "parts",
                "params": {
                    "mode": "concat",
                    "expected_parts": 3,
                    "on_missing_part": "fail",
                    "dedupe_key": ["txn_id"],
                    "dedupe_strategy": "keep_first",
                },
            },
            {
                "id": "op_clean",
                "kind": "transform",
                "input_ref": "op_merge.output",
                "params": {"rules": [{"type": "drop_rows", "predicate": "expr: status == 'CANCELLED'"}]},
            },
            {
                "id": "op_report",
                "kind": "report",
                "input_ref": "op_clean.output",
                "params": {"format": "xlsx", "columns": ["txn_id", "amount"]},
            },
        ],
        "acceptance_criteria": [
            {"id": "AC-unique", "kind": "invariant", "expect": "expr: max_count(txn_id) == 1"},
            {"id": "AC-nonnull", "kind": "no_nulls", "expect": "expr: nulls(txn_id) == 0"},
            {"id": "AC-rows", "kind": "row_count", "expect": "expr: n_rows(txn_id) == 3"},
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "golden_author", "confidence": 0.9},
        "version": 1,
    }
    _stamped(spec)
    # parts: B duplicated across p1/p2; C is CANCELLED. After merge+dedupe+clean:
    # A, B, D survive (3 rows).
    p1 = pd.DataFrame({"txn_id": ["A", "B"], "amount": [1.0, 2.0], "status": ["OK", "OK"]})
    p2 = pd.DataFrame({"txn_id": ["B", "C"], "amount": [2.0, 3.0], "status": ["OK", "CANCELLED"]})
    p3 = pd.DataFrame({"txn_id": ["D"], "amount": [4.0], "status": ["OK"]})

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert out.format == "xlsx" if isinstance(out, ReportArtifact) else True
        assert df["txn_id"].tolist() == ["A", "B", "D"], df["txn_id"].tolist()
        assert df["amount"].tolist() == [1.0, 2.0, 4.0], df["amount"].tolist()
        assert list(df.columns) == ["txn_id", "amount"], list(df.columns)

    # Dirty guard: only 2 parts supplied -> merge expected_parts=3 fail-closes.
    return GoldenCase(
        case_id="f_multistep_chain",
        kind="spec",
        spec=spec,
        inputs={"parts": [p1, p2, p3]},
        expected_acceptance={"AC-unique": True, "AC-nonnull": True, "AC-rows": True},
        expected_status="pass",
        assert_output=_assert,
        dirty_guard=DirtyGuard(
            inputs={"parts": [p1, p2]},
            expect_status="error",
            reason="merge expected_parts=3 must fail-close on 2 parts, never silent-green",
        ),
        node_id="an_thu",
    )


# ── Case (g): merge via the mock assembler (CAPTURE-only, single source) ──────


def _case_assembler_join() -> GoldenCase:
    """A second CAPTURE case proving the deterministic assembler handles a
    transform-only requirement (rename + drop) with a covered BR, end-to-end."""
    analysis = {
        "domain": "finance",
        "summary": "Chuẩn hoá tên cột và loại bỏ dòng huỷ từ một bảng nguồn.",
        "data_sources": [{"name": "ledger", "type": "table"}],
        "business_rules": [{"id": "BR-21", "text": "không giữ dòng trạng thái VOID"}],
        "detailed_operations": [
            {
                "kind": "transform",
                "params_sketch": {
                    "rules": [
                        {"type": "drop_rows", "predicate": "expr: status == 'VOID'"},
                        {"type": "dedupe", "key": ["txn_id"], "strategy": "keep_first"},
                    ]
                },
            },
        ],
    }
    team_proposal = {"skills": [{"id": "an_lan", "name": "An Lan", "skill_type": "transform"}]}

    # Explicit DIRTY input: the sample-data generator only seeds CANCELLED/null
    # dirt behind a MERGE dedupe_key, so a transform-level VOID-drop + dedupe would
    # otherwise run on clean rows (a vacuous pass). We feed a VOID row + a
    # duplicated txn_id so both rules do real, observable work — the assert below
    # is load-bearing, not decorative.
    ledger = pd.DataFrame(
        {
            "txn_id": ["L01", "L02", "L02", "L03"],  # L02 duplicated
            "amount": [10.0, 20.0, 20.0, 30.0],
            "status": ["OK", "OK", "OK", "VOID"],     # L03 is VOID -> dropped
        }
    )

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert not (df["status"] == "VOID").any(), "VOID row survived the drop"
        assert df["txn_id"].value_counts().max() == 1, "duplicate txn_id survived dedupe"
        # 4 input rows -> drop the VOID L03, dedupe the duplicate L02 -> L01, L02.
        assert df["txn_id"].tolist() == ["L01", "L02"], df["txn_id"].tolist()

    return GoldenCase(
        case_id="g_assembler_transform",
        kind="analysis",
        analysis=analysis,
        team_proposal=team_proposal,
        analysis_inputs={"ledger": ledger},
        # No merge -> assembler emits only AC-schema (advisory) + AC-BR-21 (custom/advisory).
        expected_acceptance={"AC-schema": None, "AC-BR-21": None},
        expected_status="pass",
        assert_output=_assert,
    )


# ── Case (h): CAPTURE infers a load-bearing output schema (rename + cast) ─────


def _case_assembler_schema() -> GoldenCase:
    """A CAPTURE case proving the assembler INFERS a real, GUARANTEED
    ``outputs[0].schema`` from a transform's ``cast`` + (cast-pinned) ``rename``,
    so the always-present ``AC-schema`` (``output_schema``) criterion becomes
    LOAD-BEARING (a true PASS, not advisory ``None``).

    Soundness of inference: a declared column must be one the interpreter
    GUARANTEES on output, because the ``cast`` op fail-closes if its field is
    absent. Here we ``cast ma_gd -> string`` THEN ``rename ma_gd -> code``, so
    ``code`` is guaranteed (its source is cast-pinned) and ``amount`` is the cast
    field — yielding ``{code: string, amount: decimal(18,2)}``. A bare rename of
    an *un-pinned* source would NOT be declared (pandas ``rename`` silently no-ops
    on an absent key, so its target is not guaranteed — declaring it would
    false-fail a clean run).

    - Clean run (synthesized fixtures): ``ma_gd`` casts to string then renames to
      ``code``; ``amount`` casts to numeric -> both declared dtypes hold ->
      ``AC-schema`` PASSES (a real True, not advisory).
    - Dirty guard: the input is MISSING the ``amount`` column, so the ``cast``
      fail-closes (``OperationError``) -> status ``error``. The cast never silently
      proceeds on a missing column — an honest fail-close, never a silent green.
    """
    analysis = {
        "domain": "finance",
        "summary": "Ép kiểu mã giao dịch rồi đổi tên, ép kiểu số tiền — schema suy luận đảm bảo.",
        "data_sources": [{"name": "ledger_raw", "type": "table"}],
        "business_rules": [],
        "detailed_operations": [
            {
                "kind": "transform",
                "params_sketch": {
                    "rules": [
                        {"type": "cast", "field": "ma_gd", "to_type": "string"},
                        {"type": "rename", "map": {"ma_gd": "code"}},
                        {"type": "cast", "field": "amount", "to_type": "decimal(18,2)"},
                    ]
                },
            },
        ],
    }
    team_proposal = {"skills": [{"id": "an_so", "name": "An Sổ", "skill_type": "transform"}]}

    def _assert(out: Any) -> None:
        df = _frame(out)
        assert "code" in df.columns, list(df.columns)
        assert pd.api.types.is_numeric_dtype(df["amount"]), df["amount"].dtype

    # Explicit clean input: the synthesized fixtures pre-seed a passthrough ``code``
    # column for the declared schema key, which would COLLIDE with the
    # ``rename ma_gd -> code`` target (the rename op fail-closes on a duplicate
    # name). Supply a clean source frame with just ``ma_gd`` + ``amount`` so the
    # cast+rename pipeline runs and AC-schema is a real PASS.
    clean = pd.DataFrame(
        {
            "ma_gd": ["A001", "A002", "A003"],
            "amount": ["100.00", "200.50", "300.00"],
        }
    )

    # Dirty guard: the input lacks the ``amount`` column the cast targets, so the
    # cast op fail-closes (OperationError) -> status 'error'. (A wrong-dtype guard
    # is unreachable here by design: every declared column is cast-pinned, so the
    # interpreter FORCES its dtype — soundness means AC-schema cannot dtype-fail a
    # non-erroring run. The honest failure mode that remains is the fail-close.)
    missing_col = pd.DataFrame(
        {
            "ma_gd": [1001, 1002, 1003],   # present; cast ma_gd->string is fine
            # 'amount' deliberately absent -> cast 'amount' fail-closes
        }
    )

    return GoldenCase(
        case_id="h_assembler_inferred_schema",
        kind="analysis",
        analysis=analysis,
        team_proposal=team_proposal,
        analysis_inputs={"ledger_raw": clean},
        # AC-schema is a REAL pass on the clean input; AC-BR is absent (no
        # business_rules), so only AC-schema appears.
        expected_acceptance={"AC-schema": True},
        expected_status="pass",
        assert_output=_assert,
        dirty_guard=DirtyGuard(
            inputs={"ledger_raw": missing_col},
            expect_status="error",
            reason="cast targets absent 'amount' column -> op fail-closes, never silent-green",
        ),
    )


__all__ = [
    "_case_report_after_clean",
    "_case_multistep_chain",
    "_case_assembler_join",
    "_case_assembler_schema",
]
