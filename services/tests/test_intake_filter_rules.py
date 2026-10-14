"""Tests for the no-expression filter builder (spec teams-new-filter-no-expression).

The structured ``{mode, match, conditions[]}`` form lets a user express "xóa dòng có
cột TenSP chứa CẢ 'vật phẩm' VÀ 'cục nóng'" from dropdowns — no hand-written regex and
no ``not(...)`` negation. These tests assert the composed transform rule AND that the
composed predicate evaluates correctly on the real hardened expr engine.
"""
from __future__ import annotations

import pytest

from services.runtime.ai._intake_filter_rules import filter_rules_or_issue
from services.runtime.operations._conditions import compose_conditions
from services.runtime.specs.expr_engine import ExprEngine


def _rule(params):
    rules, issue = filter_rules_or_issue(params)
    assert issue is None, issue
    assert len(rules) == 1
    return rules[0]


def _pred(rule):
    """Depth-2: the structured filter STORES conditions; the run-time predicate the
    executor evaluates is composed by the shared composer at eval time. Tests verify
    behaviour through that exact eval backend."""
    assert "predicate" not in rule, "structured filter must NOT carry a derived predicate"
    return compose_conditions(rule["conditions"], rule.get("match", "all"))


# ── the user's case: delete rows where TenSP contains BOTH strings ───────────

def test_drop_rows_contains_both_case_insensitive():
    rule = _rule({
        "mode": "drop", "match": "all",
        "conditions": [
            {"column": "TenSP", "op": "contains", "value": "vật phẩm", "ci": True},
            {"column": "TenSP", "op": "contains", "value": "cục nóng", "ci": True},
        ],
    })
    assert rule["type"] == "drop_rows" and rule["match"] == "all"  # xóa dòng khớp
    # Depth-2: conditions stored structured (no derived predicate); composed at eval time.
    assert rule["conditions"] == [
        {"column": "TenSP", "op": "contains", "value": "vật phẩm", "ci": True},
        {"column": "TenSP", "op": "contains", "value": "cục nóng", "ci": True},
    ]
    pred = _pred(rule)
    assert "regex_match" in pred and " and " in pred and "not" not in pred

    # The composed predicate is the MATCH (rows to drop); evaluate it on the engine.
    e = ExprEngine()
    drop = lambda s: e.evaluate_bool(pred, {"TenSP": s})  # noqa: E731
    assert drop("Vật phẩm cục nóng điều hòa") is True      # both → dropped
    assert drop("VẬT PHẨM CỤC NÓNG inverter") is True       # case-insensitive
    assert drop("Vật phẩm linh kiện") is False              # only one → kept
    assert drop("Cục nóng máy lạnh") is False
    assert drop("Remote điều khiển") is False


def test_keep_vs_drop_mode_flips_rule_type():
    cond = {"conditions": [{"column": "S", "op": "contains", "value": "x", "ci": True}]}
    assert _rule({**cond, "mode": "keep"})["type"] == "keep_rows"
    assert _rule({**cond, "mode": "drop"})["type"] == "drop_rows"
    assert _rule(cond)["type"] == "keep_rows"  # default keep (backward-compatible)


def test_match_any_joins_with_or():
    rule = _rule({
        "mode": "keep", "match": "any",
        "conditions": [
            {"column": "Trang_thai", "op": "==", "value": "Hủy"},
            {"column": "Trang_thai", "op": "==", "value": "Lỗi"},
        ],
    })
    assert rule["match"] == "any"
    assert " or " in _pred(rule) and " and " not in _pred(rule)


def test_contains_ci_defaults_on_when_absent():
    # ``ci`` ABSENT → case-insensitive (FilterPicker shows the checkbox checked by
    # default, ``ci !== false``, and R-3 "mặc định bật"). Composes to regex_match,
    # not the case-sensitive ``in`` form, so the UI never lies about folding.
    rule = _rule({"conditions": [{"column": "C", "op": "contains", "value": "ABC"}]})
    # ci ABSENT is preserved absent in storage; the composer defaults case-insensitive
    # (regex_match), so the executor never lies about folding.
    assert rule["conditions"] == [{"column": "C", "op": "contains", "value": "ABC"}]
    pred = _pred(rule)
    assert pred == "(regex_match(C, '(?i)ABC'))"
    e = ExprEngine()
    assert e.evaluate_bool(pred, {"C": "xabcy"}) is True   # case-folded match


def test_contains_explicit_ci_false_is_case_sensitive():
    # Only an EXPLICIT ci=false turns folding off → the literal-substring ``in`` form.
    rule = _rule({"conditions": [{"column": "C", "op": "contains", "value": "ABC", "ci": False}]})
    assert rule["conditions"] == [{"column": "C", "op": "contains", "value": "ABC", "ci": False}]
    pred = _pred(rule)
    assert pred == "('ABC' in C)"
    e = ExprEngine()
    assert e.evaluate_bool(pred, {"C": "xabcy"}) is False  # case-sensitive: no match
    assert e.evaluate_bool(pred, {"C": "xABCy"}) is True


def test_comparators_and_in_set():
    assert _pred(_rule({"conditions": [{"column": "CL", "op": "!=", "value": "0"}]})) == "(CL != 0)"
    assert _pred(_rule({"conditions": [{"column": "amt", "op": ">=", "value": "100"}]})) == "(amt >= 100)"
    rule = _rule({"conditions": [{"column": "k", "op": "in", "value": "a, b ; c"}]})
    assert _pred(rule) == "(k in ['a', 'b', 'c'])"


def test_not_contains_negates():
    rule = _rule({"conditions": [{"column": "S", "op": "not_contains", "value": "x", "ci": True}]})
    assert _pred(rule).startswith("(not (regex_match(")


def test_user_value_with_quote_is_escaped_safely():
    # A value containing a single quote must not break the expression literal.
    rule = _rule({"conditions": [{"column": "S", "op": "==", "value": "O'Brien"}]})
    pred = _pred(rule)
    # Evaluates without raising (escaped), and matches the literal.
    e = ExprEngine()
    assert e.evaluate_bool(pred, {"S": "O'Brien"}) is True
    assert e.evaluate_bool(pred, {"S": "Other"}) is False


def test_empty_conditions_refuses_with_issue():
    rules, issue = filter_rules_or_issue({"mode": "drop", "conditions": [{"op": "contains"}]})
    assert rules == [] and issue is not None


# ── backward compatibility (legacy shapes still build) ───────────────────────

def test_legacy_column_predicate_still_keeps():
    rule = _rule({"column": "CL", "predicate": "!= 0"})
    assert rule["type"] == "keep_rows" and rule["predicate"] == "CL != 0"


def test_legacy_expr_passthrough_and_mode_applies():
    assert _rule({"predicate": "expr: CL != 0"})["type"] == "keep_rows"
    # the Giữ/Xóa toggle now also works on a legacy expr filter
    assert _rule({"mode": "drop", "predicate": "expr: CL != 0"})["type"] == "drop_rows"


def test_legacy_rules_passthrough_unchanged():
    rules, issue = filter_rules_or_issue({"rules": [{"type": "keep_rows", "predicate": "X == 1"}]})
    assert issue is None and rules == [{"type": "keep_rows", "predicate": "X == 1"}]


# ── P0-B regression: the silent-data-wipe (live FAF001 filter) ───────────────
# These push the LLM-SHAPE predicate (not the picker shape) through the real composer
# + the real transform.execute on a real frame, asserting the row COUNT — the exact
# seam every prior filter test skipped (they all fed the structured conditions[] shape
# the composer already handled, so the prose-predicate fall-through was never exercised).

def test_complex_prose_predicate_refuses_not_silent_wipe():
    """The live FAF001 LLM predicate `NOT (contains('vật phẩm') AND contains('cục nóng'))`
    must REFUSE (route to the structured builder), NOT compile to a literal-equality
    `keep_rows` that silently keeps 0 of 48k rows."""
    rules, issue = filter_rules_or_issue(
        {"column": "TenSP", "predicate": "NOT (contains('vật phẩm') AND contains('cục nóng'))"}
    )
    assert rules == [] and issue, "complex boolean predicate must refuse, not silently wipe"


def test_plain_value_still_keeps_equal():
    """A genuine plain value must STILL compose to equality (no over-refusal)."""
    rules, issue = filter_rules_or_issue({"column": "Trang_thai", "predicate": "Hủy"})
    assert issue is None and rules == [{"type": "keep_rows", "predicate": "Trang_thai == 'Hủy'"}]


def test_structured_drop_both_runs_correct_rowcount_on_real_frame():
    """The CORRECT path (structured Giữ/Xóa + multi-condition) must DROP only the rows
    containing BOTH strings, executed for real (the FAF001 step-2.3 intent)."""
    import asyncio
    import pandas as pd
    from services.runtime.operations import transform
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    rules, issue = filter_rules_or_issue({
        "mode": "drop", "match": "all", "conditions": [
            {"column": "TenSP", "op": "contains", "value": "vật phẩm"},
            {"column": "TenSP", "op": "contains", "value": "cục nóng"},
        ],
    })
    assert issue is None
    df = pd.DataFrame({"TenSP": [
        "Tivi Sony", "vật phẩm cục nóng combo", "Tủ lạnh", "cục nóng điều hòa", "vật phẩm rời",
    ]})
    out = asyncio.run(transform.execute({"rules": rules}, df, OpContext(expr=ExprEngine())))
    assert list(out["TenSP"]) == ["Tivi Sony", "Tủ lạnh", "cục nóng điều hòa", "vật phẩm rời"], \
        "must drop ONLY the both-contains row, keep the other 4"
