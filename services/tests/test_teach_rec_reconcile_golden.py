"""Reconcile golden (T-12, R-9): the fixture rule tables, run through the REAL runtime ops,
reproduce ``expected/`` cell by cell.

The rule table ``rules.md`` is the human-readable source (one Vietnamese sentence + the op +
its params). Each set's ops are parsed from that file — not copied here — and executed through
the operation registry (``services.runtime.operations.get(kind)``), the same executors a run
dispatches to. ``expected/`` was computed independently with plain pandas
(``build_fixtures.py``), so a drift in any op (normalisation, dedupe, aggregate, tolerance,
``_match`` vocabulary) turns this red.

Two sets: the tax-shaped e-invoice ↔ BI set, and the ``generic_warehouse`` set (R-17).
"""
from __future__ import annotations

import asyncio
import json
import math
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime import operations as ops
from services.runtime.csv_io import read_csv_robust, read_excel_robust
from services.runtime.operations import OpContext
from services.runtime.specs.expr_engine import ExprEngine

FIX = Path(__file__).resolve().parent / "fixtures" / "teach_recorded"
WH = FIX / "generic_warehouse"

_RULE_BLOCK = re.compile(r"^### (\w+) · `(\w+)`\s*\n+```json\n(.*?)\n```", re.S | re.M)


def _rules(md_path: Path) -> dict[str, tuple[str, dict]]:
    """``{rule_id: (op_kind, params)}`` parsed from a generated ``rules.md``."""
    found = {m.group(1): (m.group(2), json.loads(m.group(3)))
             for m in _RULE_BLOCK.finditer(md_path.read_text(encoding="utf-8"))}
    assert found, f"no op blocks parsed from {md_path}"
    return found


def _summary(root: Path) -> dict:
    return json.loads((root / "expected" / "summary.json").read_text(encoding="utf-8"))


def _cell(v) -> str:
    """Canonical text of one cell: blank for null, integral floats without ``.0``."""
    if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _assert_frame_equals(actual: pd.DataFrame, expected_csv: Path, key: list[str]) -> None:
    expected = pd.read_csv(expected_csv, dtype=str, keep_default_na=False)
    cols = list(expected.columns)
    missing = [c for c in cols if c not in actual.columns]
    assert not missing, f"{expected_csv.name}: runtime output lacks columns {missing}"
    a = actual[cols].map(_cell).sort_values(key).reset_index(drop=True)
    e = expected[cols].map(_cell).sort_values(key).reset_index(drop=True)
    assert len(a) == len(e), f"{expected_csv.name}: {len(a)} rows, expected {len(e)}"
    diffs = [(i, c, a.at[i, c], e.at[i, c]) for i in range(len(e)) for c in cols
             if a.at[i, c] != e.at[i, c]]
    assert not diffs, f"{expected_csv.name}: {len(diffs)} cell(s) differ, first: {diffs[:5]}"


class _Runner:
    def __init__(self, rules: dict[str, tuple[str, dict]]) -> None:
        self.rules = rules
        self.ctx = OpContext(expr=ExprEngine())

    def __call__(self, rule_id: str, data):
        kind, params = self.rules[rule_id]
        return asyncio.run(ops.get(kind)(params, data, self.ctx))


# ── set 1: e-invoice exports × BI sales detail (tax-shaped) ──────────────────────────
@pytest.fixture(scope="module")
def main_run() -> dict:
    run = _Runner(_rules(FIX / "rules.md"))
    out: dict = {"rows": {}}
    parts = [read_excel_robust(FIX / f"einvoice_branch_{c}.xlsx") for c in "abc"]
    out["parts"] = [len(p) for p in parts]
    e = run("E1", parts)
    out["rows"]["E1"] = len(e)
    for rid in ("E2", "E3", "E4", "E5"):
        e = run(rid, e)
        out["rows"][rid] = len(e)
    b = read_csv_robust(FIX / "bi_sales_detail.csv", dtype=str)
    for rid in ("B1", "B2", "B3"):
        b = run(rid, b)
        out["rows"][rid] = len(b)
    res = run("R1", {"left": e, "right": b})
    out["rows"]["R1"] = len(res)
    out.update(left=e, right=b, result=res)
    return out


def test_main_rule_row_counts_match_summary(main_run):
    summary = _summary(FIX)
    assert main_run["parts"] == summary["E1"]["parts"]
    for rid, n in main_run["rows"].items():
        assert n == summary[rid]["rows_out"], f"{rid}: {n} rows, expected {summary[rid]['rows_out']}"


def test_main_match_breakdown_matches_summary(main_run):
    by = main_run["result"]["_match"].value_counts().to_dict()
    expect = _summary(FIX)["R1"]
    for status in ("match", "mismatch", "missing_left", "missing_right"):
        assert int(by.get(status, 0)) == expect[status], status


def test_main_prepared_einvoice_cells(main_run):
    _assert_frame_equals(main_run["left"], FIX / "expected" / "einvoice_prepared.csv",
                         ["Ký hiệu HĐ", "Số hóa đơn"])


def test_main_prepared_bi_cells(main_run):
    _assert_frame_equals(main_run["right"], FIX / "expected" / "bi_prepared.csv",
                         ["Ký hiệu HĐ", "Số hóa đơn"])


def test_main_reconcile_result_cells(main_run):
    _assert_frame_equals(main_run["result"], FIX / "expected" / "reconcile_result.csv",
                         ["Ký hiệu HĐ", "Số hóa đơn"])


# ── set 2: warehouse stock × stock ledger (R-17 second domain) ────────────────────────
@pytest.fixture(scope="module")
def wh_run() -> dict:
    run = _Runner(_rules(WH / "rules.md"))
    out: dict = {"rows": {}}
    parts = [read_excel_robust(WH / f"stock_{c}.xlsx") for c in ("wh_north", "wh_central",
                                                                 "wh_south")]
    out["parts"] = [len(p) for p in parts]
    w = run("W1", parts)
    out["rows"]["W1"] = len(w)
    for rid in ("W2", "W3", "W4"):
        w = run(rid, w)
        out["rows"][rid] = len(w)
    led = run("L1", read_csv_robust(WH / "stock_ledger.csv"))
    out["rows"]["L1"] = len(led)
    res = run("W5", {"left": w, "right": led})
    out["rows"]["W5"] = len(res)
    out.update(left=w, result=res)
    return out


def test_warehouse_rule_row_counts_match_summary(wh_run):
    summary = _summary(WH)
    assert wh_run["parts"] == summary["W1"]["parts"]
    for rid, n in wh_run["rows"].items():
        assert n == summary[rid]["rows_out"], f"{rid}: {n} rows, expected {summary[rid]['rows_out']}"


def test_warehouse_match_breakdown_matches_summary(wh_run):
    by = wh_run["result"]["_match"].value_counts().to_dict()
    expect = _summary(WH)["W5"]
    for status in ("match", "mismatch", "missing_left", "missing_right"):
        assert int(by.get(status, 0)) == expect[status], status


def test_warehouse_prepared_stock_cells(wh_run):
    _assert_frame_equals(wh_run["left"], WH / "expected" / "stock_prepared.csv",
                         ["Mã kho", "Mã hàng"])


def test_warehouse_reconcile_result_cells(wh_run):
    _assert_frame_equals(wh_run["result"], WH / "expected" / "reconcile_result.csv",
                         ["Mã kho", "Mã hàng"])


# ── the comparator itself is not vacuous ──────────────────────────────────────────────
def test_cell_comparator_catches_a_single_changed_cell(main_run, tmp_path):
    src = FIX / "expected" / "reconcile_result.csv"
    df = pd.read_csv(src, dtype=str, keep_default_na=False)
    df.loc[0, "_match"] = "mismatch" if df.loc[0, "_match"] != "mismatch" else "match"
    bad = tmp_path / "reconcile_result.csv"
    df.to_csv(bad, index=False)
    with pytest.raises(AssertionError, match="1 cell"):
        _assert_frame_equals(main_run["result"], bad, ["Ký hiệu HĐ", "Số hóa đơn"])


def test_tolerance_is_load_bearing(main_run):
    """Dropping R1's tolerance turns within-tolerance deltas into mismatches — the golden
    would go red, so the 1.000đ rule is actually exercised by the fixture."""
    kind, params = _rules(FIX / "rules.md")["R1"]
    strict = dict(params, tolerance=0)
    res = asyncio.run(ops.get(kind)(strict, {"left": main_run["left"], "right": main_run["right"]},
                                    OpContext(expr=ExprEngine())))
    assert int((res["_match"] == "mismatch").sum()) > _summary(FIX)["R1"]["mismatch"]
