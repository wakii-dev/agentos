"""B1 — user-parameter scalar substitution seam (interpreter).

Proves ``_substitute_scalar_params`` binds a user-supplied SCALAR run-input (``${name}``)
into an op's params — type-coerced, fail-loud — and that a real ``keep_rows`` filter
parameterised on a user value runs correctly end-to-end. Backward-compat: a spec with no
declared scalar user-param is an identity no-op.
"""

import asyncio

import pandas as pd
import pytest

from services.runtime.specs.interpreter import (
    Interpreter,
    InterpreterError,
    _coerce_param_value,
    _substitute_scalar_params,
)


def _run(spec, inputs, **kw):
    return asyncio.run(Interpreter().run_skill_spec(spec, inputs, **kw))


def _filter_spec(value="${nam_sinh}", ptype="int"):
    return {
        "skill_id": "flt", "name": "flt", "skill_type": "transform",
        "mission": "lọc theo năm sinh", "version": 1,
        "inputs": [
            {"name": "raw", "type": "table", "source": "user"},
            {"name": "nam_sinh", "type": ptype, "source": "user"},
        ],
        "outputs": [{"name": "out", "type": "table"}],
        "operations": [{
            "id": "op_filter", "kind": "transform", "input_ref": "raw",
            "params": {"rules": [{"type": "keep_rows", "match": "all",
                       "conditions": [{"column": "Năm sinh", "op": ">=", "value": value}]}]},
        }],
    }


# ── Unit: the substitution helper ────────────────────────────────────────────────
class TestSubstituteScalarParams:
    def _ops(self, value):
        return [{"id": "o", "kind": "transform",
                 "params": {"rules": [{"conditions": [{"column": "c", "op": ">=", "value": value}]}]}}]

    def _inputs(self, ptype="int"):
        return [{"name": "raw", "type": "table", "source": "user"},
                {"name": "nam_sinh", "type": ptype, "source": "user"}]

    def _val(self, ops):
        return ops[0]["params"]["rules"][0]["conditions"][0]["value"]

    def test_whole_token_int_becomes_native_int(self):
        out = _substitute_scalar_params(self._ops("${nam_sinh}"), {"nam_sinh": "1990"}, self._inputs())
        assert self._val(out) == 1990 and isinstance(self._val(out), int)

    def test_decimal_param_becomes_float(self):
        out = _substitute_scalar_params(self._ops("${nam_sinh}"), {"nam_sinh": "12.5"}, self._inputs("decimal"))
        assert self._val(out) == 12.5

    def test_string_param_passes_through_as_string(self):
        out = _substitute_scalar_params(self._ops("${nam_sinh}"), {"nam_sinh": "Hủy"}, self._inputs("string"))
        assert self._val(out) == "Hủy"

    def test_embedded_ref_is_string_replaced(self):
        out = _substitute_scalar_params(self._ops("Năm ${nam_sinh}"), {"nam_sinh": "1990"}, self._inputs())
        assert self._val(out) == "Năm 1990"

    def test_no_declared_scalar_params_is_identity(self):
        ops = self._ops("${nam_sinh}")
        # Only a table input declared → no scalar params → identity (same list object).
        out = _substitute_scalar_params(ops, {"nam_sinh": "1990"},
                                        [{"name": "raw", "type": "table", "source": "user"}])
        assert out is ops

    def test_data_ref_keys_never_substituted(self):
        # left_ref/right_ref/input_ref are DATA refs — must be left intact even if they
        # syntactically look like a ${ref} and name a declared param.
        ops = [{"id": "o", "kind": "reconcile",
                "params": {"left_ref": "${nam_sinh}", "right_ref": "${nam_sinh}"}}]
        out = _substitute_scalar_params(ops, {"nam_sinh": "1990"}, self._inputs())
        assert out[0]["params"]["left_ref"] == "${nam_sinh}"
        assert out[0]["params"]["right_ref"] == "${nam_sinh}"

    def test_unknown_ref_left_untouched(self):
        # A ${x} that is not a declared scalar param is not our concern → left as-is.
        out = _substitute_scalar_params(self._ops("${other}"), {"nam_sinh": "1990"}, self._inputs())
        assert self._val(out) == "${other}"

    def test_missing_value_fails_loud(self):
        with pytest.raises(InterpreterError):
            _substitute_scalar_params(self._ops("${nam_sinh}"), {}, self._inputs())

    def test_uncoercible_value_fails_loud(self):
        with pytest.raises(InterpreterError):
            _substitute_scalar_params(self._ops("${nam_sinh}"), {"nam_sinh": "abc"}, self._inputs())


class TestArrayAndOptionalParams:
    """#2823 T-5c (ocr-core-quality R-5 c): a whole ``${name}`` of an ``array`` user-param
    keeps the bound LIST (was ``str(list)``); an absent OPTIONAL param leaves the call."""

    def _decl(self, required=True):
        return [{"name": "codes", "type": "array", "source": "user", "required": required}]

    def _ops(self, value):
        return [{"id": "o", "kind": "extract", "params": {"fields": [], "codes": value}}]

    def test_whole_token_array_stays_a_list(self):
        out = _substitute_scalar_params(self._ops("${codes}"), {"codes": ["A1", "B2"]},
                                        self._decl())
        assert out[0]["params"]["codes"] == ["A1", "B2"]

    def test_an_empty_list_stays_an_empty_list(self):
        out = _substitute_scalar_params(self._ops("${codes}"), {"codes": []}, self._decl(False))
        assert out[0]["params"]["codes"] == []

    def test_a_non_list_value_for_an_array_param_fails_loud(self):
        with pytest.raises(InterpreterError, match="danh sách"):
            _substitute_scalar_params(self._ops("${codes}"), {"codes": "A1"}, self._decl())

    def test_an_array_param_inside_text_fails_loud(self):
        with pytest.raises(InterpreterError, match="giữa chữ"):
            _substitute_scalar_params(self._ops("mã ${codes}"), {"codes": ["A1"]}, self._decl())

    @pytest.mark.parametrize("namespace", [{}, {"codes": None}])
    def test_an_absent_optional_param_leaves_the_call(self, namespace):
        ops = [{"id": "o", "kind": "extract",
                "params": {"fields": [], "codes": "${codes}", "keep": ["${codes}", "x"]}}]
        out = _substitute_scalar_params(ops, namespace, self._decl(False))
        assert out[0]["params"] == {"fields": [], "keep": ["x"]}

    def test_an_absent_optional_param_inside_text_fails_loud(self):
        with pytest.raises(InterpreterError):
            _substitute_scalar_params(self._ops("mã ${codes}"), {}, self._decl(False))

    def test_an_absent_required_array_param_still_fails_loud(self):
        with pytest.raises(InterpreterError):
            _substitute_scalar_params(self._ops("${codes}"), {}, self._decl())


class TestCoerceParamValue:
    @pytest.mark.parametrize("t,v,exp", [
        ("int", "1990", 1990), ("integer", " 42 ", 42),
        ("decimal", "12.5", 12.5), ("number", "3.14", 3.14),
        ("bool", "true", True), ("bool", "0", False), ("bool", "Có", True),
        ("date", "01/02/2026", "01/02/2026"), ("string", "x", "x"), ("enum", "a", "a"),
        ("array", ["a", "b"], ["a", "b"]), ("list", ("a",), ["a"]),
    ])
    def test_coerce(self, t, v, exp):
        assert _coerce_param_value("p", v, t) == exp

    def test_bad_int_raises(self):
        with pytest.raises(InterpreterError):
            _coerce_param_value("p", "abc", "int")


# ── Integration: a parameterised keep_rows runs correctly end-to-end ──────────────
class TestParamFilterEndToEnd:
    def _df(self):
        return pd.DataFrame({"Năm sinh": [1985, 1990, 1995, 2000], "Tên": ["a", "b", "c", "d"]})

    def test_filter_by_user_param_keeps_correct_rows(self):
        res = _run(_filter_spec(), {"raw": self._df(), "nam_sinh": "1992"})
        out = res.outputs["out"]
        assert sorted(out["Năm sinh"].tolist()) == [1995, 2000]

    def test_different_param_value_changes_result(self):
        res = _run(_filter_spec(), {"raw": self._df(), "nam_sinh": "1990"})
        out = res.outputs["out"]
        assert sorted(out["Năm sinh"].tolist()) == [1990, 1995, 2000]

    def test_missing_param_value_fails_loud(self):
        with pytest.raises(InterpreterError):
            _run(_filter_spec(), {"raw": self._df()})
