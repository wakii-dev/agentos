"""No-expression "Tạo cột" (derive) builder + spaced-column references.

Spec teams-new-derive-no-expression: a user creates a column by picking two columns +
an operation (Nối/+/−/×/÷) — no formula typing — and it works for real headers with
SPACES ("Ký hiệu HĐ", "Số HĐ Đỏ") via the per-row ``col`` dict the derive/predicate ops
bind. These tests assert the composed expr AND that it evaluates on the real engine.
"""
from __future__ import annotations

# Import the build helpers via _intake_build_parts (the sanctioned re-export — importing
# _intake_build_transforms directly trips its documented new→parts re-export cycle).
from services.runtime.ai._intake_build_parts import _normalize_derivations
from services.runtime.ai._intake_filter_rules import _col_ref, filter_rules_or_issue
from services.runtime.operations._conditions import compose_conditions
from services.runtime.specs.expr_engine import ExprEngine


def _eval(expr, row):
    # Mirror the derive/predicate op per-row context: bare names + a ``col`` dict alias.
    return ExprEngine().evaluate(expr, {**row, "col": row})


def _eval_bool(expr, row):
    return ExprEngine().evaluate_bool(expr, {**row, "col": row})


def _derive_expr(kind, left, right, sep=""):
    """Compose one structured derivation → its expr (exercises _compose_derive_expr)."""
    rules = _normalize_derivations({"as": "X", "kind": kind, "left": left, "right": right, "sep": sep})
    return rules[0]["expr"]


def test_col_ref_bare_for_clean_else_subscript():
    assert _col_ref("CL") == "CL"
    assert _col_ref("Tien_x") == "Tien_x"
    assert _col_ref("Ký hiệu HĐ") == 'col["Ký hiệu HĐ"]'
    assert _col_ref("123abc") == 'col["123abc"]'  # leading digit → not an identifier


def test_derive_concat_excel_amp_spaced_columns():
    # The user's case: cột MAP = Ký hiệu HĐ & Số HĐ Đỏ (Excel =AF&B).
    rules = _normalize_derivations({
        "as": "MAP", "kind": "concat", "left": "Ký hiệu HĐ", "right": "Số HĐ Đỏ",
    })
    assert len(rules) == 1 and rules[0]["as"] == "MAP"
    assert _eval(rules[0]["expr"], {"Ký hiệu HĐ": "AB/24E", "Số HĐ Đỏ": 12}) == "AB/24E12"


def test_derive_concat_with_separator():
    assert _eval(_derive_expr("concat", "A", "B", "-"), {"A": "X", "B": "Y"}) == "X-Y"
    assert _eval(_derive_expr("nối", "A", "B", ""), {"A": "X", "B": "Y"}) == "XY"


def test_derive_concat_null_safe_excel_semantics():
    # An unmatched outer-join cell is None — Excel `&` renders a blank as empty, so the
    # composed concat must NOT emit the literal "None" into a MAP/key (would poison a
    # later join). A null operand contributes "".
    assert _eval(_derive_expr("concat", "A", "B"), {"A": None, "B": "X"}) == "X"
    assert _eval(_derive_expr("concat", "A", "B"), {"A": "X", "B": None}) == "X"
    assert _eval(_derive_expr("concat", "A", "B"), {"A": None, "B": None}) == ""
    # With a separator the separator is still emitted (mirrors Excel ="A"&"-"&"B").
    assert _eval(_derive_expr("concat", "A", "B", "-"), {"A": None, "B": "Y"}) == "-Y"
    # Non-null numbers/strings are unaffected (regression guard).
    assert _eval(_derive_expr("concat", "A", "B"), {"A": "AB/24E", "B": 12}) == "AB/24E12"


def test_derive_concat_integral_float_no_dot_zero():
    # pandas upcasts an int column holding a NaN to float (12 → 12.0). Excel `&` renders
    # an integral number with no ".0", so the concat key matches the other file's plain
    # integer key — `12.0` must compose to "12", not "12.0".
    assert _eval(_derive_expr("concat", "A", "B"), {"A": "AB/24E", "B": 12.0}) == "AB/24E12"
    # A genuinely fractional number keeps its decimals.
    assert _eval(_derive_expr("concat", "A", "B"), {"A": "x", "B": 12.5}) == "x12.5"


def test_derive_concat_compose_is_static_safe():
    # The composed concat expr passes the spec validator's static safety gate (check_expr),
    # so an activated spec carrying it is never rejected at save/activate time.
    from services.runtime.specs.expr_engine import check_expr
    check_expr(_derive_expr("concat", "Ký hiệu HĐ", "Số HĐ Đỏ"))


def test_derive_arithmetic():
    assert _eval(_derive_expr("sub", "Tien_x", "Tien_y"), {"Tien_x": 100, "Tien_y": 30}) == 70
    assert _eval(_derive_expr("cộng", "a", "b"), {"a": 6, "b": 7}) == 13
    assert _eval(_derive_expr("mul", "a", "b"), {"a": 6, "b": 7}) == 42
    assert _eval(_derive_expr("div", "a", "b"), {"a": 10, "b": 4}) == 2.5


def test_derive_unknown_kind_or_missing_column_refuses():
    assert _normalize_derivations({"as": "X", "kind": "concat", "left": "A"}) == []        # missing right
    assert _normalize_derivations({"as": "X", "kind": "bogus", "left": "A", "right": "B"}) == []
    assert _normalize_derivations({"kind": "concat", "left": "A", "right": "B"}) == []      # missing as


def test_derive_free_expression_escape_hatch_still_works():
    assert _normalize_derivations({"field": "CL", "expr": "Tien_x - Tien_y"}) == [{"as": "CL", "expr": "Tien_x - Tien_y"}]
    # kind='expr' bypasses the structured path → free expression
    assert _normalize_derivations({"as": "CL", "kind": "expr", "expr": "Tien_x - Tien_y"}) == [{"as": "CL", "expr": "Tien_x - Tien_y"}]


def test_derive_free_expr_col_wrapped_spaced_columns_evaluates():
    """P1-D: the free-expr ESCAPE HATCH the teaching allows for spaced/diacritic columns —
    every non-identifier header wrapped as col['<exact name>'] (the FAF001 MAP-key the LLM
    may emit as a free expr) — survives _normalize_derivations unchanged AND the engine
    EVALUATES it (no raise), unlike a BARE 'Ký hiệu HĐ & Số Hóa Đơn Đỏ' which is a
    SyntaxError. This is the free-form counterpart of the structured concat above."""
    from services.runtime.specs.expr_engine import ExprEngine, ExprError, check_expr

    rules = _normalize_derivations(
        {"field": "MAP", "expr": "col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']"}
    )
    assert rules == [{"as": "MAP", "expr": "col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']"}]
    expr = rules[0]["expr"]
    check_expr(expr)  # static gate accepts the col['…'] form
    # `&` is Excel string-concat in the engine (BitAnd override), so this joins the cells.
    assert _eval(expr, {"Ký hiệu HĐ": "AB/24E", "Số Hóa Đơn Đỏ": "12"}) == "AB/24E12"

    # Negative control: the BARE spaced free expr the teaching steers AWAY from RAISES —
    # the same engine-refusal class as the original filter prose bug (the P1-D exposure).
    with __import__("pytest").raises(ExprError):
        check_expr("Ký hiệu HĐ & Số Hóa Đơn Đỏ")


def test_filter_with_spaced_column_uses_col_subscript_and_evaluates():
    rules, issue = filter_rules_or_issue({
        "mode": "drop", "match": "all",
        "conditions": [{"column": "Ký hiệu HĐ", "op": "contains", "value": "VAT", "ci": True}],
    })
    assert issue is None
    rule = rules[0]
    # Depth-2: the structured filter STORES conditions (no derived predicate string).
    assert rule["type"] == "drop_rows" and rule["match"] == "all" and "predicate" not in rule
    assert rule["conditions"] == [{"column": "Ký hiệu HĐ", "op": "contains", "value": "VAT", "ci": True}]
    # The shared composer (the executor's eval backend) references the spaced header via
    # col[...] at run time and evaluates case-insensitive.
    pred = compose_conditions(rule["conditions"], rule["match"])
    assert "col[" in pred  # spaced header → subscript reference
    assert _eval_bool(pred, {"Ký hiệu HĐ": "hoa don vat tu"}) is True   # case-insensitive contains
    assert _eval_bool(pred, {"Ký hiệu HĐ": "khac"}) is False


def test_filter_clean_column_stays_bare():
    # Regression: a clean identifier column keeps the readable bare form when composed.
    rules, _ = filter_rules_or_issue({"conditions": [{"column": "CL", "op": "!=", "value": "0"}]})
    rule = rules[0]
    assert "predicate" not in rule
    assert rule["conditions"] == [{"column": "CL", "op": "!=", "value": "0"}]
    assert compose_conditions(rule["conditions"], rule["match"]) == "(CL != 0)"
