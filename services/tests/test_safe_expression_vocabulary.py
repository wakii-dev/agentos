from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations._derive_dates import MissingDateFormats, prepare_date_columns
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_datetime_rewrite import rewrite_datetime_idioms
from services.runtime.specs.expr_rewrite import rewrite_safe_idioms
from services.runtime.specs.expr_engine import ExprEngine, ExprSyntaxError, check_expr
from services.runtime.specs.validator import validate_expression_fields
from services.runtime.ai.activate_flow import _invalid_spec_expressions
from services.runtime.ai.intake_extractor import _normalize_intake
from services.runtime.ai.intake_schema import validate_intake


ENGINE = ExprEngine()


def _run(params: dict, frame: pd.DataFrame) -> pd.DataFrame:
    return asyncio.run(derive_column.execute(params, frame, OpContext(expr=ENGINE, workspace=Path("."))))


def test_null_contract_consumers_equality_and_short_circuit():
    assert ENGINE.evaluate("is_null(x)", {"x": None}) is True
    assert ENGINE.evaluate("not_null(x)", {"x": None}) is False
    assert ENGINE.evaluate("0 if is_null(x) else x", {"x": None}) == 0
    assert ENGINE.evaluate("x if true else y", {"x": 7, "y": None}) == 7
    assert ENGINE.evaluate("x <= y", {"x": None, "y": 3}) is None
    assert ENGINE.evaluate("x + y", {"x": None, "y": 3}) is None
    assert ENGINE.evaluate("x == y", {"x": None, "y": None}) is True
    assert ENGINE.evaluate("x != y", {"x": None, "y": 3}) is True


def test_null_consuming_builtins_propagate_null_by_construction():
    # R-5 / clause 2.6: null-consuming scalar builtins yield None on a null arg (SQL-like),
    # never raise — so correctness never depends on catching a TypeError.
    for expr in ("abs(x)", "round(x, 2)", "int(x)", "float(x)", "len(x)"):
        assert ENGINE.evaluate(expr, {"x": None}) is None
    # non-null behaviour is unchanged.
    assert ENGINE.evaluate("round(x, 2)", {"x": 3.14159}) == 3.14
    assert ENGINE.evaluate("abs(x)", {"x": -5}) == 5
    assert ENGINE.evaluate("int(x)", {"x": "10"}) == 10


def test_numeric_reducers_propagate_null_both_call_forms():
    # min/max/sum close clause 2.6 for the numeric reducers: any null operand → null
    # (SQL LEAST/GREATEST-standard propagate), in both the varargs and single-iterable forms.
    assert ENGINE.evaluate("min(a, b)", {"a": None, "b": 3}) is None
    assert ENGINE.evaluate("max(a, b)", {"a": 5, "b": None}) is None
    assert ENGINE.evaluate("sum(xs)", {"xs": [1, None, 2]}) is None
    assert ENGINE.evaluate("min(xs)", {"xs": [4, None]}) is None
    # non-null unchanged
    assert ENGINE.evaluate("min(a, b)", {"a": 2, "b": 3}) == 2
    assert ENGINE.evaluate("max(xs)", {"xs": [3, 9, 1]}) == 9
    assert ENGINE.evaluate("sum(xs)", {"xs": [1, 2, 3]}) == 6


def test_null_in_non_date_column_through_builtin_degrades_per_row_not_abort():
    # V-D (reviewer P1 repro): a valid null in a NON-date column flowing through a
    # null-consuming builtin degrades to null FOR THAT ROW; the op is NOT aborted. On the
    # pre-fix code date_columns_in_expr(...) is [] so this row raised → whole op aborted.
    frame = pd.DataFrame({"rev": [100.0, 200.0, 60.0], "qty": [4, None, 3]})
    out = _run({
        "derivations": [{"as": "kpi", "expr": "round(col['rev'] / col['qty'], 2)"}],
    }, frame)
    kpi = out["kpi"]
    assert kpi.iloc[0] == 25.0 and kpi.iloc[2] == 20.0
    assert pd.isna(kpi.iloc[1])  # null-for-that-row (pandas coerces None→NaN in a float col)


def test_genuine_error_on_non_null_row_still_fails_loud():
    # The degrade net must not mask a real error when NO referenced column is null:
    # divide-by-zero on a fully-populated row aborts (fail-loud), never a silent null.
    frame = pd.DataFrame({"rev": [100.0], "qty": [0]})
    with pytest.raises(OperationError):
        _run({"derivations": [{"as": "kpi", "expr": "round(col['rev'] / col['qty'], 2)"}]}, frame)


def test_dt_of_is_literal_only_and_authoring_errors_fail_loud():
    result = ENGINE.evaluate("dt_of('12/08/2026', 'dd/MM/yyyy')")
    assert (result.year, result.month, result.day) == (2026, 8, 12)
    assert ENGINE.evaluate("dt_of(null, 'dd/MM/yyyy')") is None
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("dt_of('bad', 'dd/MM/yyyy')")
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("dt_of('12/08/2026', '')")
    with pytest.raises(Exception):
        check_expr("dt_of(col['ts'], 'dd/MM/yyyy')", strict_vocabulary=True)


def test_temporal_helpers_accept_natural_clock_literal_and_preserve_seconds():
    moment = pd.Timestamp("2026-07-23 22:00:31")
    assert ENGINE.evaluate("dt_at_time(x, '10:00:00')", {"x": moment}) == pd.Timestamp("2026-07-23 10:00:00")
    assert ENGINE.evaluate("dt_at_time(x, 10, 0, 0)", {"x": moment}) == pd.Timestamp("2026-07-23 10:00:00")
    assert ENGINE.evaluate(
        "dt_time_in_window(x, '22:00:01', '07:59:59', true, true)", {"x": moment}
    ) is True
    assert ENGINE.evaluate(
        "dt_time_in_window(x, '08:00:00', '22:00:00', true, true)", {"x": moment}
    ) is False


def test_temporal_helper_contract_fails_loud_before_runtime():
    for expr in (
        "dt_at_time(x, '10:00')",
        "dt_at_time(x, '10:00:00', 0, 0)",
        "dt_at_time(x, 10, 0, 0, 0)",
        "dt_time_in_window(x, '22:00', '07:59:59', true, true)",
        "dt_time_in_window(x, '22:00:01', '07:59:59', 1, true)",
    ):
        with pytest.raises(ExprSyntaxError):
            check_expr(expr, strict_vocabulary=True)


@pytest.mark.parametrize("expr", [
    "min(a, b)", "max(a, b)", "int(x)", "bool(x)", "str(x)",
    "set(xs)", "dict(xs)", "zip(a, b)",
])
def test_builtin_call_contracts_do_not_depend_on_python_reflection(expr):
    check_expr(expr, strict_vocabulary=True)


def test_boolean_literal_dialects_are_canonicalized_before_validation():
    assert rewrite_safe_idioms(
        "dt_time_in_window(x, '22:00:01', '07:59:59', True, False)"
    ) == "dt_time_in_window(x, '22:00:01', '07:59:59', true, false)"
    check_expr(
        rewrite_safe_idioms("dt_time_in_window(x, '22:00:01', '07:59:59', True, False)"),
        strict_vocabulary=True,
    )
    with pytest.raises(ExprSyntaxError, match="argument 4 must be literal true or false"):
        check_expr(
            "dt_time_in_window(x, '22:00:01', '07:59:59', start_inclusive, true)",
            strict_vocabulary=True,
        )


def test_reported_night_deadline_formula_runs_with_literal_clock():
    expr = (
        "dt_at_time(dt_add_days(col['Requested time'], 1), '10:00:00') "
        "if col['Ca'] == 'Đêm' and dt_hour(col['Requested time']) >= 22 else "
        "(dt_at_time(col['Requested time'], '10:00:00') if col['Ca'] == 'Đêm' else null)"
    )
    check_expr(expr, strict_vocabulary=True)
    row = {"Requested time": pd.Timestamp("2026-07-23 22:00:31"), "Ca": "Đêm"}
    assert ENGINE.evaluate(expr, {**row, "col": row}) == pd.Timestamp("2026-07-24 10:00:00")


def test_comparison_rewrite_is_gated_and_idempotent():
    numeric = "gap_minutes <= 5"
    assert rewrite_datetime_idioms(numeric, {"ts_start"}) == numeric
    raw = "col['ts_start'] <= col['ts_end']"
    once = rewrite_datetime_idioms(raw, {"ts_start", "ts_end"})
    assert once == "dt_le(col['ts_start'], col['ts_end'])"
    assert rewrite_datetime_idioms(once, {"ts_start", "ts_end"}) == once


def test_declared_format_prepares_raw_comparison_and_restores_source_text():
    frame = pd.DataFrame({
        "ts_start": ["01/09/2026 00:10:00", "12/08/2026 09:00:00", None],
        "ts_end": ["12/08/2026 10:00:00", "12/08/2026 10:00:00", "12/08/2026 10:00:00"],
    })
    out = _run({
        "derivations": [{"as": "ok", "expr": "col['ts_start'] <= col['ts_end']"}],
        "column_formats": {"ts_start": "dd/MM/yyyy HH:mm:ss", "ts_end": "dd/MM/yyyy HH:mm:ss"},
    }, frame)
    assert out["ok"].tolist() == [False, True, None]
    assert out["ts_start"].tolist()[:2] == frame["ts_start"].tolist()[:2]


def test_type_mismatch_guard_reports_text_side_without_sniffing():
    frame = pd.DataFrame({
        "moment": pd.to_datetime(["2026-08-12"]),
        "text": pd.Series(["ordinary-label"], dtype="string"),
    })
    with pytest.raises(MissingDateFormats) as caught:
        prepare_date_columns(frame, ["moment <= text"], None)
    assert caught.value.columns == ["text"]
    plain = pd.DataFrame({"a": pd.Series(["12/08/2026"], dtype="string"),
                          "b": pd.Series(["label"], dtype="string")})
    assert prepare_date_columns(plain, ["a <= b"], None) is plain


def test_derive_expression_validator_is_actionable_and_fail_closed():
    spec = {"operations": [{"params": {"derivations": [
        {"as": "x", "expr": "col['a'].fillna(0)"}
    ]}}]}
    errors = validate_expression_fields(spec)
    assert errors and errors[0].code == "expr"
    assert "fillna" in errors[0].message and "chưa được hỗ trợ" in errors[0].message


@pytest.mark.parametrize("source, expected", [
    ("__import__('pandas').isnull(col['Requested time'])", "is_null(col['Requested time'])"),
    ("pandas.notna(col['x'])", "not_null(col['x'])"),
    ("col['code'].replace('-', '')", "text_replace(col['code'], '-', '')"),
    ("col['code'].replace('-', '', 1)", "text_replace(col['code'], '-', '', 1)"),
    ("row.get('gia_tri_ca') not in ['Off', '', null]",
     "row['gia_tri_ca'] not in ['Off', '', null]"),
    ("col.get('status') == 'done'", "col['status'] == 'done'"),
])
def test_authoring_compiler_rewrites_only_proven_closed_vocabulary_idioms(source, expected):
    assert rewrite_safe_idioms(source) == expected
    assert rewrite_safe_idioms(expected) == expected
    check_expr(expected, strict_vocabulary=True)


def test_dict_literal_get_lowers_to_closed_vocabulary_ternary():
    # A value-mapping an LLM writes as a dict-literal lookup must become a nested
    # ternary (closed vocabulary), not stay as the forbidden ``.get`` attribute.
    src = (
        "{'Ca 1': 'BO_0815', 'Ca 2': 'CA29', 'HC': 'BO_T'}"
        ".get(col['Giá trị ca'], None)"
    )
    out = rewrite_safe_idioms(src)
    assert ".get(" not in out and "{" not in out
    check_expr(out, strict_vocabulary=True)  # must validate
    assert rewrite_safe_idioms(out) == out   # idempotent
    # 1-arg form (no default) → trailing ``null``
    one_arg = rewrite_safe_idioms("{'Ca 1':'BO_0815'}.get(col['x'])")
    assert one_arg.endswith("null")
    check_expr(one_arg, strict_vocabulary=True)


def test_dict_literal_get_with_nonliteral_key_is_left_to_fail_loud():
    # A non-constant mapping key is NOT a provably equivalent ternary → untouched.
    src = "{col['y']: 'X'}.get(col['x'])"
    assert rewrite_safe_idioms(src) == src
    with pytest.raises(Exception):
        check_expr(src, strict_vocabulary=True)


def test_authoring_compiler_leaves_ambiguous_or_unknown_methods_to_fail_loud():
    for source in (
        "col['x'].replace(pattern='a', repl='b')",
        "col['x'].replace(old_value, new_value)",
        "col['x'].fillna(0)",
        "__import__('pandas').mystery(col['x'])",
        "row.get('x', 0) == 1",
    ):
        assert rewrite_safe_idioms(source) == source
        with pytest.raises(Exception):
            check_expr(source, strict_vocabulary=True)


def test_text_replace_closed_helper_is_null_safe_and_type_checked():
    assert ENGINE.evaluate("text_replace(x, '-', '')", {"x": "A-1"}) == "A1"
    assert ENGINE.evaluate("text_replace(x, '-', '')", {"x": None}) is None
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("text_replace(x, '-', '')", {"x": 12})


def test_lower_text_closed_helper_is_null_safe_and_type_checked():
    assert ENGINE.evaluate("lower_text(x)", {"x": "HỖ TRỢ KM-A1"}) == "hỗ trợ km-a1"
    assert ENGINE.evaluate("lower_text(x)", {"x": None}) is None
    with pytest.raises(Exception):
        ENGINE.evaluate("lower_text(x)", {"x": 12})


def test_upper_text_closed_helper_is_null_safe_and_type_checked():
    assert ENGINE.evaluate("upper_text(x)", {"x": "km-a1"}) == "KM-A1"
    assert ENGINE.evaluate("upper_text(x)", {"x": None}) is None
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("upper_text(x)", {"x": 12})


def test_fold_text_makes_every_vietnamese_spelling_one_key():
    """Review P1-2 (#2085): old / new tone placement, NFD and no accents compare equal."""
    import unicodedata

    texts = ["Hóa đơn ĐIỆN TỬ", "Hoá đơn điện tử", unicodedata.normalize("NFD", "Hoá đơn điện tử"),
             "hoa don dien tu"]
    assert {ENGINE.evaluate("fold_text(x)", {"x": t}) for t in texts} == {"hoa don dien tu"}
    assert ENGINE.evaluate("regex_match(fold_text(x), 'hoa\\\\s*don')", {"x": "Hóa  đơn"}) is True
    assert ENGINE.evaluate("fold_text(x)", {"x": None}) is None
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("fold_text(x)", {"x": 12})


def test_intake_boundary_canonicalizes_known_idioms_and_refuses_unknown_ones():
    base = {
        "goal": "test",
        "sources": [],
        "sessions": [],
        "output": [],
        "schedule": {"mode": "manual"},
    }
    known = {**base, "transforms": [{
        "op": "derive", "description": "clean", "params": {
            "field": "clean", "expr": "col['code'].replace('-', '')",
        },
    }]}
    normalized = _normalize_intake(known)
    assert normalized["transforms"][0]["params"]["expr"] == (
        "text_replace(col['code'], '-', '')"
    )
    assert not [e for e in validate_intake(normalized) if ".expr:" in e]

    unknown = {**base, "transforms": [{
        "op": "derive", "description": "fill", "params": {
            "field": "filled", "expr": "col['x'].fillna(0)",
        },
    }]}
    errors = validate_intake(_normalize_intake(unknown))
    assert any("fillna" in error and "expression vocabulary" in error for error in errors)


def test_operation_error_stamp_is_idempotent():
    exc = OperationError("boom", kind="derive_column")
    exc.stamp_op("op_derive", "derive_column")
    exc.stamp_op("op_derive", "derive_column")
    assert exc.op_id == "op_derive"
    assert str(exc) == "[op_derive:derive_column] boom"


def test_activate_expression_gate_rejects_static_vocabulary_violation():
    findings = _invalid_spec_expressions([{
        "id": "worker_derive",
        "operations": [{"params": {"derivations": [
            {"as": "x", "expr": "col['a'].fillna(0)"}
        ]}}],
    }])
    assert findings and findings[0][0] == "worker_derive"
    assert findings[0][1].code == "expr"


# --- join_text (spec T-14, AD-17) --------------------------------------------------------

_METHODS = [{"name": "VNPay", "createdDate": ["2026-11-01T10:00:00"]}, {"name": "Tiền mặt"}]


def test_join_text_joins_skips_blanks_renders_numbers_and_propagates_null():
    assert ENGINE.evaluate("join_text(xs, ' + ')", {"xs": ["a", None, "", float("nan"), 12.0, 1.5]}) == "a + 12 + 1.5"
    assert ENGINE.evaluate("join_text(xs)", {"xs": ["a", "b"]}) == "a, b"
    assert ENGINE.evaluate("join_text(xs, sep='/')", {"xs": ("a", ["b", "c"])}) == "a/b/c"
    assert ENGINE.evaluate("join_text(xs)", {"xs": None}) is None
    assert ENGINE.evaluate("join_text(xs)", {"xs": []}) == ""


def test_join_text_fails_loud_on_bad_input_and_length():
    from services.runtime.specs.expr_engine import ExprLimitError
    for ctx in ({"xs": [{"a": 1}]}, {"xs": [[["deep"]]]}, {"xs": "abc"}):
        with pytest.raises(ExprSyntaxError):
            ENGINE.evaluate("join_text(xs)", ctx)
    with pytest.raises(ExprSyntaxError):
        ENGINE.evaluate("join_text(xs, 1)", {"xs": ["a"]})
    with pytest.raises(ExprLimitError):
        ENGINE.evaluate("join_text(xs, '')", {"xs": ["x" * 30_000, "y" * 30_000]})
    check_expr("join_text([m['name'] for m in methods], ' + ')")


def test_join_text_through_derive_column_op():
    out = _run({"derivations": [
        {"as": "names", "expr": "join_text([m['name'] for m in methods], ' + ')"},
        {"as": "dates",
         "expr": "join_text([d for m in methods for d in map_value('createdDate', m, [])])"},
    ]}, pd.DataFrame({"methods": [_METHODS]}))
    assert out["names"].iloc[0] == "VNPay + Tiền mặt"
    assert out["dates"].iloc[0] == "2026-11-01T10:00:00"


# --- first_text (#1876: multi-valued log fields) -----------------------------------------

def test_first_text_reads_one_text_from_a_scalar_or_a_list():
    ev = ENGINE.evaluate
    assert ev("first_text(x)", {"x": ["c09a", "d1"]}) == "c09a"
    assert ev("first_text(x)", {"x": ["", None, float("nan"), 12.0]}) == "12"
    assert ev("first_text(x)", {"x": ("", "b")}) == "b"
    assert ev("first_text(x)", {"x": "t-1"}) == "t-1"
    assert ev("first_text(x)", {"x": 7}) == "7"
    for blank in (None, [], "", float("nan")):
        assert ev("first_text(x)", {"x": blank}) == ""


def test_first_text_fails_loud_on_a_shape_it_cannot_read():
    for ctx in ({"x": {"a": 1}}, {"x": [{"a": 1}]}, {"x": [["nested"]]}):
        with pytest.raises(ExprSyntaxError):
            ENGINE.evaluate("first_text(x)", ctx)
    check_expr("first_text(map_value('trace_id', col, ''))")
