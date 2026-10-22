"""Lane-found (T-11, ``teach_recorded``): reconcile keys read NATIVELY from a machine download.

A file the machine downloads reaches the run through ``artifact_data.load_download_frame``
→ ``csv_io.read_csv_robust`` with native dtypes (numbers stay numbers — the dry-run and
the golden need real numerics). A zero-padded invoice number column ("00000021") is then a
NUMBER column, upcast to float by any blank cell, and every cleanup that turns a key into
text (``transform`` normalize, ``reconcile``/``merge`` ``key_normalize``) produced "21.0" —
which never matches the "21" the other source holds. On the kind lane every invoice was
"only on one side" (0 matches of 88). One canonical text of a cell: an integral float is
written as the integer it is.

The test replays the T-0 rule table on the fixtures read exactly as the run reads them and
must reproduce the hand-computed result (``expected/summary.json``).
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.csv_io import read_csv_robust, read_excel_robust
from services.runtime.operations import OpContext, get
from services.runtime.operations._key_normalize import normalize_key_value
from services.runtime.specs.expr_engine import ExprEngine

FIX = Path(__file__).parent / "fixtures" / "teach_recorded"
_RULE = re.compile(r"### ([A-Z]\d) · `(\w+)`\s+```json\s+(.*?)```", re.S)


def _rules(path: Path) -> dict[str, tuple[str, dict]]:
    return {m.group(1): (m.group(2), json.loads(m.group(3)))
            for m in _RULE.finditer(path.read_text(encoding="utf-8"))}


def _run(kind: str, params: dict, data):
    return asyncio.run(get(kind)(params, data, OpContext(expr=ExprEngine())))


def _chain(frame, rules, ids):
    for rid in ids:
        kind, params = rules[rid]
        frame = _run(kind, params, frame)
    return frame


@pytest.mark.parametrize("variant", ["einvoice", "warehouse"])
def test_the_rule_table_on_natively_read_downloads_gives_the_golden(variant):
    root = FIX if variant == "einvoice" else FIX / "generic_warehouse"
    rules = _rules(root / "rules.md")
    expected = json.loads((root / "expected" / "summary.json").read_text())
    if variant == "einvoice":
        parts = [read_excel_robust(FIX / f"einvoice_branch_{x}.xlsx") for x in "abc"]
        other = read_csv_robust(FIX / "bi_sales_detail.csv")          # native, like the run
        left_ids, right_ids, rec = ["E2", "E3", "E4", "E5"], ["B1", "B2", "B3"], "R1"
    else:
        parts = [read_excel_robust(root / f"stock_wh_{x}.xlsx")
                 for x in ("north", "central", "south")]
        other = read_csv_robust(root / "stock_ledger.csv")
        left_ids, right_ids, rec = ["W2", "W3", "W4"], ["L1"], "W5"
    merged = pd.concat(parts, ignore_index=True)
    left = _chain(merged, rules, left_ids)
    right = _chain(other, rules, right_ids)
    out = _run("reconcile", rules[rec][1], {"left": left, "right": right})
    counts = out["_match"].value_counts().to_dict()
    want = {k: v for k, v in expected[rec].items() if k != "rows_out"}
    assert {k: int(counts.get(k, 0)) for k in want} == want


@pytest.mark.parametrize("value, ops, text", [
    (21.0, ["trim"], "21"), (21.5, ["trim"], "21.5"), (7, ["strip_leading_zeros"], "7"),
    ("00000021 ", ["trim", "strip_leading_zeros"], "21")])
def test_an_integral_float_key_is_its_integer_text(value, ops, text):
    assert normalize_key_value(value, ops) == text
