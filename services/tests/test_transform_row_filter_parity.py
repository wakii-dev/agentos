"""``keep_rows`` / ``drop_rows`` after the row-filter mask moved into ``_row_filter_mask``
(spec ams-inc-15-1-aegis R-10, shared with ``window``): same rows, same lineage, same errors
as the inline code it replaced. ``_reference_apply`` is that code as it stood on ``ci`` before
the move; generated frames × conditions × predicates must give identical results."""
from __future__ import annotations

import random

import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations._conditions_vectorised import ConditionError, conditions_mask
from services.runtime.operations._predicate import row_mask
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.reconciliation.provenance import lineage_rows, select_lineage
from services.runtime.specs.expr_engine import ExprEngine, ExprError


def _reference_apply(df: pd.DataFrame, rule: dict, ctx: OpContext) -> pd.DataFrame:
    """The keep_rows/drop_rows branch of ``transform._apply_rule`` before the refactor."""
    rtype = rule.get("type")
    ctx = transform._bind_run_date(rule, df, ctx)
    conditions = rule.get("conditions")
    predicate = rule.get("predicate")
    if isinstance(conditions, list) and conditions:
        try:
            mask = conditions_mask(df, conditions, str(rule.get("match") or "all"))
        except ConditionError as exc:
            if "un-buildable" in str(exc):
                raise OperationError(
                    f"{rtype} conditions are empty or un-buildable — each needs a "
                    "column + op (and a value for contains/not_contains/startswith/in)",
                    kind="transform",
                ) from exc
            raise OperationError(f"conditions failed: {exc}", kind="transform") from exc
    elif predicate:
        try:
            mask = row_mask(df, predicate, ctx.expr)
        except ExprError as exc:
            raise OperationError(f"predicate failed: {exc}", kind="transform") from exc
    else:
        raise OperationError(f"{rtype} rule missing predicate or conditions", kind="transform")
    keep = ~mask if rtype == "drop_rows" else mask
    return select_lineage(df, df[keep]).reset_index(drop=True)


_POOL = {
    "num": [1, 2, 3.5, -1, 0, None, float("nan"), 10, 100],
    "txt": ["A", "a", "B", "", " ", None, "0123", "123", "abc", "Abc", "x y", "đơn"],
    "numstr": ["1", "01", "2.5", "10", "-3", "", None, "1,000", "abc"],
    "date": ["2026-11-01", "01/11/2026", "2026-11-01 10:00:00", None, "", "31/02/2026",
             pd.Timestamp("2026-01-01")],
    "mixed": [1, "1", None, "x", 2.0, True, "", float("nan")],
}
_OPS = ["==", "!=", ">", ">=", "<", "<=", "contains", "not_contains", "startswith", "in", "bad"]
_VALUES = [1, "1", "A", "a", "", None, "0123", "2026-11-01", "01/11/2026", 2.5, "x,y",
           ["A", "B"], "A,B", 0, "abc"]
_PREDICATES = ["expr: num > 1", "expr: txt == 'A'", "expr: num != null",
               "expr: txt != null and num >= 0", "expr: numstr == '1'", "expr: bad ((",
               "expr: absent > 1", "", None]


def _case(rng: random.Random) -> tuple[pd.DataFrame, dict]:
    n = rng.choice([0, 1, 2, 5, 13])
    df = pd.DataFrame({c: [rng.choice(v) for _ in range(n)] for c, v in _POOL.items()})
    if rng.random() < 0.2:
        df.index = pd.Index(rng.sample(range(100), n))
    rule: dict = {"type": rng.choice(["keep_rows", "drop_rows"])}
    if rng.random() < 0.65:
        rule["conditions"] = [
            {"column": rng.choice([*_POOL, "absent"]), "op": rng.choice(_OPS),
             **({"value": rng.choice(_VALUES)} if rng.random() < 0.9 else {})}
            for _ in range(rng.choice([1, 1, 2, 3]))]
        if rng.random() < 0.8:
            rule["match"] = rng.choice(["all", "any", "ANY", ""])
    elif rng.random() < 0.9:
        rule["predicate"] = rng.choice(_PREDICATES)
    else:
        rule["conditions"] = []
    return df, rule


def _outcome(fn, df: pd.DataFrame, rule: dict):
    try:
        out = fn(df.copy(), rule, OpContext(expr=ExprEngine(), extra={}))
    except Exception as exc:  # noqa: BLE001 — the error itself is compared
        return ("error", type(exc).__name__, str(exc))
    return ("ok", out, lineage_rows(out))


@pytest.mark.parametrize("seed", range(4))
def test_keep_and_drop_rows_match_the_pre_refactor_code(seed):
    rng = random.Random(seed)
    ok = 0
    for _ in range(400):
        df, rule = _case(rng)
        ref, new = _outcome(_reference_apply, df, rule), _outcome(transform._apply_rule, df, rule)
        assert ref[0] == new[0], (rule, ref, new)
        if ref[0] == "error":
            assert ref == new, rule
            continue
        ok += 1
        pd.testing.assert_frame_equal(ref[1], new[1])
        assert ref[2] == new[2]
    assert ok > 100  # the generator reaches the filtering path, not only its errors
