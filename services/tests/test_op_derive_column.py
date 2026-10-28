"""Tests for the ``derive_column`` operation — parameterised computed columns.

This op is the đối-soát domain's immediate blocker: after an outer-join the value
columns are suffixed (``Tien_x`` / ``Tien_y``), so a đối-soát needs a DERIVE step
(``CL = Tien_x - Tien_y``) BEFORE the filter. Without ``derive_column`` every
đối-soát is incomplete.

Covers (per the task acceptance list):
  * derive a diff column over a 2-col frame;
  * reference a post-join SUFFIXED column (``Tien_x - Tien_y``);
  * a bad expr → a precise OperationError;
  * a missing referenced column → a precise OperationError naming the column;
  * multiple derivations applied IN ORDER (a later one references an earlier one);
  * NO MUTATION of the input frame.

Plus: registry presence, the ``rules`` alias, null-safe binding, overwrite of an
existing column, fail-closed on malformed params / duplicate ``as`` / group-key
collision, determinism, and that the engine never invokes raw ``eval``/``exec``.
"""

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import OperationError, derive_column, known_kinds
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def _run(params, data):
    return asyncio.run(derive_column.execute(params, data, _ctx()))


def _two_col() -> pd.DataFrame:
    return pd.DataFrame({"a": [10, 20, 30], "b": [1, 2, 3]})


def _post_join() -> pd.DataFrame:
    # The shape an outer-join leaves: the shared value column suffixed _x / _y.
    return pd.DataFrame(
        {
            "invoice": ["A1", "A2", "A3"],
            "Tien_x": [100.0, 200.0, 300.0],
            "Tien_y": [100.0, 195.0, 305.0],
        }
    )


# ── Registry ──────────────────────────────────────────────────────────────────

def test_derive_column_is_registered():
    assert "derive_column" in known_kinds()


# ── Correctness ───────────────────────────────────────────────────────────────

def test_derive_diff_over_two_col_frame():
    out = _run(
        {"derivations": [{"as": "diff", "expr": "a - b"}]},
        _two_col(),
    )
    assert out["diff"].tolist() == [9, 18, 27]
    # The new column is APPENDED; the originals are preserved in order.
    assert list(out.columns) == ["a", "b", "diff"]


def test_derive_references_post_join_suffixed_column():
    # The đối-soát blocker: CL = Tien_x - Tien_y over the suffixed post-join frame.
    out = _run(
        {"derivations": [{"as": "CL", "expr": "Tien_x - Tien_y"}]},
        _post_join(),
    )
    assert out["CL"].tolist() == [0.0, 5.0, -5.0]
    assert list(out.columns) == ["invoice", "Tien_x", "Tien_y", "CL"]


def test_multiple_derivations_apply_in_order():
    # The 2nd derivation references the column the 1st produced — proving ordered,
    # left-to-right application against the growing frame.
    out = _run(
        {
            "derivations": [
                {"as": "diff", "expr": "a - b"},
                {"as": "doubled", "expr": "diff * 2"},
            ]
        },
        _two_col(),
    )
    assert out["diff"].tolist() == [9, 18, 27]
    assert out["doubled"].tolist() == [18, 36, 54]
    assert list(out.columns) == ["a", "b", "diff", "doubled"]


def test_rules_alias_is_accepted():
    out = _run({"rules": [{"as": "diff", "expr": "a - b"}]}, _two_col())
    assert out["diff"].tolist() == [9, 18, 27]


def test_expr_prefix_is_stripped():
    out = _run({"derivations": [{"as": "diff", "expr": "expr: a - b"}]}, _two_col())
    assert out["diff"].tolist() == [9, 18, 27]


def test_overwrites_existing_column():
    out = _run({"derivations": [{"as": "a", "expr": "a + b"}]}, _two_col())
    # 'a' is OVERWRITTEN in place (not appended), keeping the column position.
    assert out["a"].tolist() == [11, 22, 33]
    assert list(out.columns) == ["a", "b"]


def test_null_safe_binding():
    # NaN binds to None (engine `null`), so an explicit null-test expr is well-defined
    # and never raises on a missing cell.
    df = pd.DataFrame({"x": [1.0, None, 3.0]})
    out = _run({"derivations": [{"as": "is_null", "expr": "x == null"}]}, df)
    assert out["is_null"].tolist() == [False, True, False]


# ── Fail-closed ───────────────────────────────────────────────────────────────

def test_bad_expr_raises_precise_error():
    with pytest.raises(OperationError) as exc:
        _run({"derivations": [{"as": "bad", "expr": "a +"}]}, _two_col())
    msg = str(exc.value)
    assert "derive_column" in msg
    assert "bad" in msg  # names the offending derivation
    assert "a +" in msg  # surfaces the offending expression


def test_missing_referenced_column_raises_precise_error():
    with pytest.raises(OperationError) as exc:
        _run({"derivations": [{"as": "d", "expr": "Tien_x - Tien_z"}]}, _post_join())
    msg = str(exc.value)
    assert "derive_column" in msg
    assert "Tien_z" in msg  # names the missing column
    # surfaces the available columns so the author can self-correct
    assert "Tien_x" in msg


def test_missing_column_on_empty_frame_still_fails_closed():
    # An outer-join CAN legitimately yield 0 rows; with no rows the per-row loop never
    # runs, so a missing-column typo must STILL surface (not silently emit an empty
    # derived column) — proven via a once-per-derivation static probe.
    empty = pd.DataFrame({"Tien_x": pd.Series([], dtype=float)})
    with pytest.raises(OperationError) as exc:
        _run({"derivations": [{"as": "d", "expr": "Tien_x - Tien_z"}]}, empty)
    msg = str(exc.value)
    assert "Tien_z" in msg  # names the missing column even with 0 rows
    assert "Tien_x" in msg  # surfaces the available columns


def test_empty_frame_with_valid_columns_succeeds():
    # The probe must NOT false-positive on a valid expr over an empty frame: a derive on
    # a 0-row outer-join result yields a 0-row frame with the derived column declared.
    empty = pd.DataFrame(
        {"Tien_x": pd.Series([], dtype=float), "Tien_y": pd.Series([], dtype=float)}
    )
    out = _run({"derivations": [{"as": "CL", "expr": "Tien_x - Tien_y"}]}, empty)
    assert list(out.columns) == ["Tien_x", "Tien_y", "CL"]
    assert len(out) == 0


def test_an_untyped_empty_frame_derives_zero_cells():
    # A list that came back ``[]`` (no column, no row — e.g. a project whose roles the
    # reader cannot see, access-request-chat-self-service T-8) has no shape to check a
    # column against: zero rows in, zero rows out, the derived column declared. A TYPED
    # empty frame still fails closed on a missing column (the test above).
    out = _run({"derivations": [{"as": "id", "expr": "regex_extract(col['value'], "
                                                    "'[0-9]+$')"}]}, pd.DataFrame([]))
    assert list(out.columns) == ["id"] and len(out) == 0


def test_ordered_derivation_missing_column_on_empty_frame_fails_closed():
    # A later derivation referencing a MISSING column (not one an earlier derivation
    # produced) must fail-closed even on an empty frame.
    empty = pd.DataFrame(
        {"Tien_x": pd.Series([], dtype=float), "Tien_y": pd.Series([], dtype=float)}
    )
    with pytest.raises(OperationError) as exc:
        _run(
            {
                "derivations": [
                    {"as": "diff", "expr": "Tien_x - Tien_y"},
                    {"as": "dbl", "expr": "nope * 2"},
                ]
            },
            empty,
        )
    assert "nope" in str(exc.value)


def test_spaced_column_reference_via_col_dict():
    # The no-typing builder's headline case: a header with SPACES ("Ký hiệu HĐ") is
    # reached via the per-row `col` dict (`col['Ký hiệu HĐ']`), which the op binds in BOTH
    # the per-row context AND the zero-row probe. A regression here (probe missing the
    # `col` binding) crashed the WHOLE op with a spurious "col not defined".
    df = pd.DataFrame({"Ký hiệu HĐ": ["AB/24E", "CC"], "Số HĐ Đỏ": [12, 34]})
    out = _run(
        {"derivations": [{"as": "MAP", "expr": "cell_text(col[\"Ký hiệu HĐ\"]) + cell_text(col[\"Số HĐ Đỏ\"])"}]},
        df,
    )
    assert out["MAP"].tolist() == ["AB/24E12", "CC34"]


@pytest.mark.parametrize(
    "expr",
    [
        "col['Ca'].map({'Ca 1':'BO_0815','Ca 2':'CA29'})",
        "{'Ca 1':'BO_0815','Ca 2':'CA29'}.get(col['Ca'], None)",
    ],
)
def test_literal_lookup_supports_legacy_map_and_canonical_get(expr):
    """Saved LLM specs using pandas spelling are safely compiled, not scalar-evaluated."""
    df = pd.DataFrame({"Ca": ["Ca 1", "Ca 2", "Off"]})
    out = _run({"derivations": [{"as": "Mã ca", "expr": expr}]}, df)
    assert out["Mã ca"].iloc[:2].tolist() == ["BO_0815", "CA29"]
    assert pd.isna(out["Mã ca"].iloc[2])


def test_lookup_missing_column_fails_closed_with_available_columns():
    with pytest.raises(OperationError) as exc:
        _run({"derivations": [{"as": "Mã ca", "expr": "col['Ca'].map({'Ca 1':'X'})"}]},
             pd.DataFrame({"Ngày": ["06/07/2026"]}))
    assert "Ca" in str(exc.value) and "Ngày" in str(exc.value)


def test_spaced_column_missing_on_empty_frame_fails_closed():
    # A col['...'] reference to a MISSING spaced column on a 0-row frame must STILL surface
    # (not silently emit an empty derived column) — the probe binds `col` as a mapping that
    # raises name-not-defined on a missing key, mirroring a missing BARE name.
    empty = pd.DataFrame({"Ký hiệu HĐ": pd.Series([], dtype=object)})
    with pytest.raises(OperationError) as exc:
        _run({"derivations": [{"as": "d", "expr": "col[\"Không Có\"]"}]}, empty)
    assert "Không Có" in str(exc.value)


def test_non_dataframe_input_raises():
    with pytest.raises(OperationError):
        _run({"derivations": [{"as": "d", "expr": "a"}]}, [1, 2, 3])


def test_missing_derivations_raises():
    with pytest.raises(OperationError):
        _run({}, _two_col())


def test_non_list_derivations_raises():
    with pytest.raises(OperationError):
        _run({"derivations": {"as": "d", "expr": "a"}}, _two_col())


def test_empty_derivations_raises():
    with pytest.raises(OperationError):
        _run({"derivations": []}, _two_col())


def test_derivation_missing_as_raises():
    with pytest.raises(OperationError):
        _run({"derivations": [{"expr": "a - b"}]}, _two_col())


def test_derivation_missing_expr_raises():
    with pytest.raises(OperationError):
        _run({"derivations": [{"as": "d"}]}, _two_col())


def test_derivation_empty_as_raises():
    with pytest.raises(OperationError):
        _run({"derivations": [{"as": "", "expr": "a - b"}]}, _two_col())


def test_derivation_blank_expr_raises():
    with pytest.raises(OperationError):
        _run({"derivations": [{"as": "d", "expr": "   "}]}, _two_col())


def test_derivation_not_an_object_raises():
    with pytest.raises(OperationError):
        _run({"derivations": ["a - b"]}, _two_col())


def test_duplicate_output_name_raises():
    with pytest.raises(OperationError) as exc:
        _run(
            {
                "derivations": [
                    {"as": "d", "expr": "a - b"},
                    {"as": "d", "expr": "a + b"},
                ]
            },
            _two_col(),
        )
    assert "d" in str(exc.value)


def test_as_colliding_with_group_key_raises():
    # A derived column overwriting a declared group key would corrupt a downstream
    # group-by (it would group on the derived value, not the key).
    with pytest.raises(OperationError) as exc:
        _run(
            {"group_key": ["a"], "derivations": [{"as": "a", "expr": "a + b"}]},
            _two_col(),
        )
    assert "a" in str(exc.value)


def test_both_list_keys_present_raises():
    # An op carrying BOTH `derivations` and `rules` is ambiguous → fail-closed.
    with pytest.raises(OperationError):
        _run(
            {
                "derivations": [{"as": "d", "expr": "a - b"}],
                "rules": [{"as": "e", "expr": "a + b"}],
            },
            _two_col(),
        )


def test_security_escape_attempt_raises():
    # The engine forbids dunder/import escapes — a derive expr can never break out.
    with pytest.raises(OperationError):
        _run(
            {"derivations": [{"as": "evil", "expr": "__import__('os')"}]},
            _two_col(),
        )


# ── Determinism + no-mutate ───────────────────────────────────────────────────

def test_deterministic_repeated_runs():
    params = {"derivations": [{"as": "diff", "expr": "a - b"}]}
    a = _run(params, _two_col())
    b = _run(params, _two_col())
    pd.testing.assert_frame_equal(a, b)


def test_does_not_mutate_input_frame():
    src = _post_join()
    before_cols = list(src.columns)
    before = src.copy(deep=True)
    out = _run({"derivations": [{"as": "CL", "expr": "Tien_x - Tien_y"}]}, src)
    # The source keeps its original columns (no CL) and original values.
    assert list(src.columns) == before_cols
    assert "CL" not in src.columns
    pd.testing.assert_frame_equal(src, before)
    # And the output is a distinct, derived frame.
    assert "CL" in out.columns
