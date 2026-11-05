"""#1866 — a step guard reads a TABLE value as data, never as its ``repr``.

First run of ``ams-log-trace`` on real Log Center data failed GUARD_UNEVALUABLE on
``s01b_scope.decisions.0.check_id == 'search' and s03c_union.rows.0``: the union of two
log sources left a missing cell, which crossed the activity boundary as JSON ``NaN``; the
guard pasted ``repr(row)`` (``{… 'employee_code': nan}``) into the expression and
``nan`` is not a name. A table large enough to SPILL (a ``TableRef`` handle) was worse:
``table.0`` read ``handle["0"]`` = None — the guard was silently FALSE.

Pinned (each red when the fix in ``specs/guard.py`` is reverted):
  * a row with a NaN / timestamp cell is evaluable (NaN = a missing cell = None);
  * a spilled table answers ``table.0`` from its row count, and a path INTO its rows is
    unevaluable (fail-loud), never a silent None;
  * a frame envelope / live frame is its rows (an empty one is falsy);
  * the Temporal body asks ``GUARD_TABLE_PATCH``: a replay without it keeps the old verdict.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.perf import table_transport
from services.runtime.refs import FRAME_ENVELOPE_KIND
from services.runtime.specs import guard as g

GUARD = "scope == 'search' and union.rows.0"
REF = {"__kind__": table_transport.TABLE_REF_KIND, "uri": "runs/r/spill/s/out-x.parquet",
       "format": "parquet", "rows": 44, "columns": ["id", "employee_code"], "bytes": 1,
       "content_hash": "x"}


def _vars(rows) -> dict:
    return {"scope": "search", "union": {"rows": rows}}


def test_the_literal_kind_matches_the_transport():
    assert g.TABLE_REF_KIND == table_transport.TABLE_REF_KIND
    assert table_transport.FRAME_ENVELOPE_KIND == FRAME_ENVELOPE_KIND


def test_a_row_with_a_missing_cell_is_evaluable():
    """The real CI shape: a frame envelope whose first record has a NaN cell."""
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["id", "employee_code"],
           "records": [{"id": "log-1", "employee_code": float("nan"), "status": 200.0}]}
    assert g.eval_guard_tristate(GUARD, _vars(env)) is True
    assert g.eval_guard_strict(GUARD, _vars(env), raise_with=RuntimeError) is True
    # the cell itself reads as a missing value
    assert g.eval_guard_tristate("not union.rows.0.employee_code", _vars(env)) is True
    assert g.eval_guard_tristate("union.rows.0.ts", _vars(
        [{"ts": pd.Timestamp("2026-11-05T02:58:27Z")}])) is True


def test_a_spilled_table_answers_has_rows_from_its_count():
    assert g.eval_guard_tristate(GUARD, _vars(REF)) is True
    assert g.eval_guard_tristate("union.rows.43", _vars(REF)) is True
    assert g.eval_guard_tristate("union.rows.44", _vars(REF)) is False
    assert g.eval_guard_tristate("union.rows", _vars(REF)) is True


def test_a_path_into_a_spilled_row_fails_loud_never_silently_false():
    for expr in ("union.rows.0.employee_code", "union.rows.*.id"):
        assert g.eval_guard_tristate(expr, _vars(REF)) is None, expr
        with pytest.raises(RuntimeError, match="GUARD_UNEVALUABLE"):
            g.eval_guard_strict(expr, _vars(REF), raise_with=lambda m, **_k: RuntimeError(m))


def test_an_empty_table_is_falsy_in_every_transport():
    empty_env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["id"], "records": []}
    for rows in ([], empty_env, pd.DataFrame({"id": []})):
        assert g.eval_guard_tristate("union.rows", _vars(rows)) is False, type(rows)
        assert g.eval_guard_tristate(GUARD, _vars(rows)) is False, type(rows)


def test_plain_values_keep_their_verdict():
    v = {"a": {"groups": ["g1", "g2"], "n": 3, "name": "x", "ok": True}}
    assert g.eval_guard_tristate("'g2' in a.groups and a.n > 2 and a.ok", v) is True
    assert g.eval_guard_tristate("a.name == 'x' and not a.missing", v) is True


def test_the_temporal_body_gates_the_change_on_a_patch():
    """An in-flight run recorded before GUARD_TABLE_PATCH replays the old verdict."""
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["e"], "records": [{"e": float("nan")}]}

    def strict(patches: set[str]):
        return g.select_guard(lambda pid: pid in patches, shared=None, legacy=None,
                              raise_with=lambda m, **_k: RuntimeError(m))

    new = strict({g.GUARD_TABLE_PATCH, g.GUARD_STRICT_PATCH})
    assert new(GUARD, _vars(env)) is True
    assert new(GUARD, _vars(REF)) is True
    old = strict({g.GUARD_STRICT_PATCH})
    with pytest.raises(RuntimeError, match="GUARD_UNEVALUABLE"):
        old(GUARD, _vars(env))
    assert old(GUARD, _vars(REF)) is False  # the recorded (legacy) verdict
    # control barriers: same gate
    patched = {g.BARRIER_FAILCLOSED_PATCH, g.GUARD_TABLE_PATCH}
    assert g.barrier_skip("not union.rows.0", _vars(REF), lambda p: p in patched,
                          legacy=None) is True
