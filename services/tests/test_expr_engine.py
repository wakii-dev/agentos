"""Tests for the hardened expression engine (skill-fidelity spec, R-04).

Three concerns: (1) it correctly evaluates the kinds of expressions skill specs
need, (2) it blocks sandbox-escape / injection attempts, (3) it normalises every
failure into the typed ``ExprError`` hierarchy.
"""

import pytest

from services.runtime.specs.expr_engine import (
    ExprEngine,
    ExprError,
    ExprLimitError,
    ExprSecurityError,
    ExprSyntaxError,
    check_bool_expr,
    evaluate,
    evaluate_bool,
)


# --------------------------------------------------------------------------- #
# Functional — the expressions real skill operations / guards / derives use.
# --------------------------------------------------------------------------- #
class TestFunctional:
    def test_arithmetic(self):
        assert evaluate("round(total / count, 2)", {"total": 100.0, "count": 3}) == 33.33

    def test_filtered_sum_comprehension(self):
        assert evaluate("sum(x for x in amounts if x > 0)", {"amounts": [10, -5, 20, 3]}) == 33

    def test_string_methods_via_basic_attrs(self):
        assert evaluate("value.strip().upper()", {"value": "  hdbr t2604  "}) == "HDBR T2604"

    def test_split_and_index(self):
        assert evaluate("name.split('_')[0]", {"name": "skill_02_fetch"}) == "skill"

    def test_dict_get_default(self):
        assert evaluate("row.get('missing', 'n/a')", {"row": {"a": 1}}) == "n/a"

    def test_list_comprehension_filter_count(self):
        rows = [{"mst": "A"}, {"mst": "B"}, {"mst": "A"}]
        assert evaluate("len([r for r in rows if r['mst'] == target])", {"rows": rows, "target": "A"}) == 2

    def test_conditional_expression(self):
        assert evaluate("'valid' if amount > 0 else 'invalid'", {"amount": 5}) == "valid"
        assert evaluate("'valid' if amount > 0 else 'invalid'", {"amount": -1}) == "invalid"

    def test_whitelisted_builtins(self):
        assert evaluate("max(xs)", {"xs": [3, 9, 1]}) == 9
        assert evaluate("sorted(xs)", {"xs": [3, 1, 2]}) == [1, 2, 3]
        assert evaluate("any(x < 0 for x in xs)", {"xs": [1, -2, 3]}) is True
        assert evaluate("all(x > 0 for x in xs)", {"xs": [1, 2, 3]}) is True

    def test_boolean_guard(self):
        ctx = {"row": {"amount": 5, "status": "valid"}}
        assert evaluate_bool("row['amount'] > 0 and row['status'] == 'valid'", ctx) is True
        assert evaluate_bool("row['amount'] < 0", ctx) is False

    def test_evaluate_bool_coerces_truthy(self):
        assert evaluate_bool("xs", {"xs": [1]}) is True
        assert evaluate_bool("xs", {"xs": []}) is False

    def test_excel_concat_remains_valid_in_value_context(self):
        assert evaluate("code & suffix", {"code": "AB", "suffix": 12}) == "AB12"

    @pytest.mark.parametrize("expr", ["a & b", "ready and (a & b)", "not (a & b)"])
    def test_excel_concat_used_as_boolean_fails_loud(self, expr):
        with pytest.raises(ExprSyntaxError, match="not boolean AND"):
            check_bool_expr(expr)
        with pytest.raises(ExprSyntaxError, match="not boolean AND"):
            evaluate_bool(expr, {"a": "A", "b": "B", "ready": True})

    def test_explicit_comparison_of_excel_concat_is_valid_predicate(self):
        expr = "(code & suffix) == expected"
        check_bool_expr(expr)
        assert evaluate_bool(
            expr, {"code": "AB", "suffix": 12, "expected": "AB12"}
        ) is True

    def test_boolean_validator_preserves_typed_failure_for_non_string_input(self):
        with pytest.raises(ExprSyntaxError, match="expression must be str"):
            evaluate_bool([], {})  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Security — injection / sandbox-escape attempts must all raise (never return).
# --------------------------------------------------------------------------- #
class TestSecurity:
    @pytest.mark.parametrize(
        "expr",
        [
            '__import__("os").system("echo pwned")',
            "(1).__class__.__bases__",
            "value.__class__.__mro__",
            "().__class__.__subclasses__()",
            "open('/etc/passwd')",
            "globals()",
            "locals()",
            "eval('1+1')",
            "exec('x=1')",
            "getattr(value, '__class__')",
            "value.__dict__",
            "[].__class__",
            "''.join.__globals__",
        ],
    )
    def test_injection_blocked(self, expr):
        with pytest.raises(ExprError) as ei:
            evaluate(expr, {"value": "x"})
        # never a bare/unexpected exception type
        assert isinstance(ei.value, (ExprSecurityError, ExprSyntaxError, ExprLimitError))

    def test_import_is_security_error(self):
        with pytest.raises(ExprSecurityError):
            evaluate("__import__('os')")

    def test_unknown_name_is_security_error(self):
        with pytest.raises(ExprSecurityError):
            evaluate("os.getcwd()", {})

    def test_unknown_function_is_security_error(self):
        with pytest.raises(ExprSecurityError):
            evaluate("definitely_not_whitelisted(1)", {})

    def test_lambda_not_allowed(self):
        with pytest.raises(ExprError):
            evaluate("(lambda: 1)()", {})

    def test_method_outside_basic_attrs_blocked(self):
        # str.format_map is not in BASIC_ALLOWED_ATTRS
        with pytest.raises(ExprError):
            evaluate("value.format_map({})", {"value": "x"})

    def test_extra_function_underscore_rejected(self):
        with pytest.raises(ValueError):
            ExprEngine(extra_functions={"_evil": lambda: 1})

    def test_extra_function_non_callable_rejected(self):
        with pytest.raises(ValueError):
            ExprEngine(extra_functions={"bad": 123})


# --------------------------------------------------------------------------- #
# Resource limits.
# --------------------------------------------------------------------------- #
class TestLimits:
    def test_power_limit(self):
        with pytest.raises(ExprLimitError):
            evaluate("10 ** 999999", {})

    def test_string_repeat_limit(self):
        with pytest.raises(ExprLimitError):
            evaluate("'a' * 999999999", {})

    def test_range_limit(self):
        with pytest.raises(ExprLimitError):
            evaluate("range(99999999)", {})

    def test_expression_length_limit(self):
        long_expr = "1 + " * 2000 + "1"
        with pytest.raises(ExprLimitError):
            evaluate(long_expr, {})

    def test_shift_bomb_blocked(self):
        # `1 << n` builds an n-bit integer; without a guard this is a memory DoS.
        with pytest.raises(ExprLimitError):
            evaluate("1 << 999999999", {})

    # --- printf/`%` string-format memory bomb (regression for review P0) ----- #
    # simpleeval guards `*` and `+` against MAX_STRING_LENGTH but maps `%`
    # (ast.Mod) straight to operator.mod with NO guard, so `'%9999999d' % 1`
    # allocates a multi-MB/GB string. The engine overrides Mod to length-check.
    @pytest.mark.parametrize(
        "expr",
        [
            "'%9999999d' % 1",
            "'%.9999999f' % 1.0",
            "'%999999999s' % 'x'",
            "'%-9999999d' % 1",
            "'%*d' % (9999999, 1)",  # width via args tuple, caught by result backstop
            "'%" + "9" * 30 + "d' % 1",  # absurd width
        ],
    )
    def test_percent_format_bomb_blocked(self, expr):
        with pytest.raises(ExprLimitError):
            evaluate(expr, {})

    def test_legitimate_percent_format_still_works(self):
        assert evaluate("'%s=%d' % (k, v)", {"k": "a", "v": 3}) == "a=3"
        assert evaluate("'%.2f' % amount", {"amount": 3.14159}) == "3.14"
        assert evaluate("'%05d' % n", {"n": 42}) == "00042"


# --------------------------------------------------------------------------- #
# Error normalisation — author logic errors surface as ExprSyntaxError, never
# as raw Python exceptions leaking out of the engine.
# --------------------------------------------------------------------------- #
class TestErrorNormalisation:
    def test_non_string_expr(self):
        with pytest.raises(ExprSyntaxError):
            evaluate(123, {})  # type: ignore[arg-type]

    def test_syntax_error(self):
        with pytest.raises(ExprSyntaxError):
            evaluate("1 +", {})

    def test_missing_key_is_logic_error(self):
        with pytest.raises(ExprSyntaxError):
            evaluate("row['nope']", {"row": {}})

    def test_division_by_zero_is_logic_error(self):
        with pytest.raises(ExprSyntaxError):
            evaluate("1 / 0", {})

    def test_bad_cast_is_logic_error(self):
        with pytest.raises(ExprSyntaxError):
            evaluate("int('not a number')", {})

    def test_assignment_is_normalised_not_silent(self):
        # simpleeval emits AssignmentAttempted as a UserWarning and silently
        # returns the rhs; the engine promotes it to a typed error so a runtime
        # eval is never a silent no-op.
        with pytest.raises(ExprSyntaxError):
            evaluate("a = 1", {"a": 1})

    def test_multiple_expressions_is_normalised(self):
        with pytest.raises(ExprSyntaxError):
            evaluate("1; 2", {})


# --------------------------------------------------------------------------- #
# JSON-literal aliases — skill specs are JSON; predicates use null/true/false.
# (regression for review P1: the An Khoa fixture predicate `txn_id == null`
# passes check_expr at save time but must also evaluate at runtime.)
# --------------------------------------------------------------------------- #
class TestJsonLiterals:
    def test_null_literal(self):
        assert evaluate("txn_id == null", {"txn_id": None}) is True
        assert evaluate("txn_id == null", {"txn_id": "x"}) is False

    def test_true_false_literals(self):
        assert evaluate("flag == true", {"flag": True}) is True
        assert evaluate("flag == false", {"flag": True}) is False

    def test_an_khoa_clean_predicates_evaluate(self):
        # The two drop_rows predicates from the golden fixture.
        ctx = {"txn_id": None, "amount": 5, "status": "OK"}
        assert evaluate_bool("txn_id == null or amount == null", ctx) is True
        assert evaluate_bool("status == 'CANCELLED'", {"status": "CANCELLED"}) is True

    def test_caller_context_overrides_literal_alias(self):
        # If a caller ever binds `null` explicitly, their value wins.
        assert evaluate("null", {"null": 7}) == 7


class TestEngineReuse:
    def test_context_does_not_leak_between_calls(self):
        eng = ExprEngine()
        assert eng.evaluate("a + 1", {"a": 1}) == 2
        # `a` from the previous call must not persist
        with pytest.raises(ExprSecurityError):
            eng.evaluate("a + 1", {})

    def test_extra_functions_available(self):
        eng = ExprEngine(extra_functions={"double": lambda x: x * 2})
        assert eng.evaluate("double(21)", {}) == 42


# --------------------------------------------------------------------------- #
# regex helpers (đối-soát: pull a code out of free-text / pattern-match a filter)
# --------------------------------------------------------------------------- #


class TestRegexHelpers:
    def test_regex_extract_code_from_freetext(self):
        # A reconciliation BRD: a 23-char '58…' reference inside a Description cell.
        ctx = {"Desc": "thanh toan 58123456789012345678901 cho don hang"}
        assert evaluate("regex_extract(Desc, '58[0-9]{21}')", ctx) == "58123456789012345678901"

    def test_regex_extract_capture_group(self):
        assert evaluate("regex_extract('INV-2026-0042', 'INV-([0-9]{4})', 1)", {}) == "2026"

    def test_regex_extract_no_match_is_empty(self):
        assert evaluate("regex_extract('abc', '58[0-9]+')", {}) == ""

    def test_regex_extract_bad_pattern_is_empty(self):
        # A malformed pattern degrades to "" — never raises into the op chain.
        assert evaluate("regex_extract('abc', '([')", {}) == ""

    def test_regex_extract_redos_guard(self):
        # An over-long pattern is rejected before the search (ReDoS bound) → "".
        assert evaluate("regex_extract('abc', '" + "a" * 300 + "')", {}) == ""

    def test_regex_match_predicate(self):
        assert evaluate_bool("regex_match(Desc, '58[0-9]{21}')",
                             {"Desc": "x 58123456789012345678901 y"}) is True
        assert evaluate_bool("regex_match('no code here', '58[0-9]{21}')", {}) is False


class TestExcelAmpersandConcat:
    """`&` evaluates as EXCEL string-concat (=AF&B), not Python bitwise-AND (#7).

    The LLM extractor copies BRD formulas verbatim, so a free derive expr arrives with a
    raw `&`; Python's default rejects it on str operands (the headline MAP-derive crash).
    """

    def test_ampersand_concatenates_strings(self):
        from services.runtime.specs.expr_engine import ExprEngine
        e = ExprEngine()
        ctx = {"col": {"Ký hiệu HĐ": "AB/2026", "Số Hóa Đơn Đỏ": "00011058"}}
        assert e.evaluate("col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']", ctx) == "AB/202600011058"

    def test_ampersand_is_null_and_integral_float_safe(self):
        from services.runtime.specs.expr_engine import ExprEngine
        e = ExprEngine()
        assert e.evaluate("a & b", {"a": None, "b": "X"}) == "X"      # no "None" poisoning
        assert e.evaluate("a & b", {"a": 12.0, "b": "X"}) == "12X"     # no "12.0" poisoning

    def test_arithmetic_and_comparison_unaffected(self):
        from services.runtime.specs.expr_engine import ExprEngine
        e = ExprEngine()
        assert e.evaluate("a + b", {"a": 3, "b": 4}) == 7
        assert e.evaluate("a != 0", {"a": 5}) is True


# --------------------------------------------------------------------------- #
# clock_span_hours — a "start-end" clock-range cell → decimal hours (no guessing).
# --------------------------------------------------------------------------- #
class TestClockSpanHours:
    @pytest.mark.parametrize("text,hours", [
        ("15h-19h30", 4.5), ("15h-19h", 4.0), ("15h-19h00", 4.0), ("15h-20h00", 5.0),
        ("15h-21h00", 6.0), ("16h30-20h30", 4.0), ("15:30 - 19:00", 3.5), ("08H15–12H45", 4.5),
    ])
    def test_spans_from_the_requirement_examples(self, text, hours):
        assert evaluate("clock_span_hours(col['Khung giờ'])", {"col": {"Khung giờ": text}}) == hours

    @pytest.mark.parametrize("text", [
        "19h-15h00",            # end before start → a human must look (never negative hours)
        "15h-15h",              # zero-length
        "2026-09-01 00:00:00",  # a date, not a clock range
        "15h", "abc", "", None, "25h-26h", "15h70-16h",
    ])
    def test_unreadable_or_non_positive_span_is_null(self, text):
        assert evaluate("clock_span_hours(col['Khung giờ'])", {"col": {"Khung giờ": text}}) is None

    def test_not_treated_as_a_date_column(self):
        # A ``dt_*`` name would force the text column through the date-format gate.
        from services.runtime.operations._derive_dates import date_columns_in_expr
        assert date_columns_in_expr("clock_span_hours(col['Khung giờ'])") == []
