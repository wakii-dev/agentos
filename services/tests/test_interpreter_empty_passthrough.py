"""AD-13 (GitLab #1931): an untyped-empty table in => an untyped-empty table out.

The rule lives once at the interpreter seam (``specs/empty_passthrough.py``), so these run the REAL
shipped library skills (``column_derive``, ``table_lookup``, ``table_union``) through the REAL
``Interpreter`` — no per-skill code is exercised, only the generic rule.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import OperationError
from services.runtime.specs import empty_passthrough
from services.runtime.specs.empty_passthrough import EMPTY_INPUT_NOTE, is_untyped_empty
from services.runtime.specs.interpreter import Interpreter
from services.runtime.workforce_seed.skill_library import apply_params

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"

DERIVE = ("column_derive", "1.1.0", {
    "derivations": [{"as": "pham_vi", "expr": "'toan_quoc'"},
                    {"as": "khoa", "expr": "pham_vi & '|' & cell_text(jobTitleCode)"}],
    "column_formats": {}})
LOOKUP = ("table_lookup", "1.0.0", {"left_on": ["shopCode"], "right_on": ["Mã shop"]})
UNION = ("table_union", "1.0.0", {})
SHOP_TABLE = pd.DataFrame({"Mã shop": ["S1"], "Tên shop": ["Shop 1"]})


def _skill(usage: tuple) -> dict:
    """The shipped library definition with a usage's constants filled in (as a workflow does)."""
    skill_id, version, params = usage
    lib = json.loads((PACKS / "library-table.json").read_text("utf-8"))
    entry = next(e for e in lib["skills"]
                 if e["skill_id"] == skill_id and e.get("version") == version)
    return apply_params(entry["spec"], params, skill_id)


def _run(usage: tuple, inputs: dict, spec: dict | None = None):
    return asyncio.run(Interpreter().run_skill_spec(spec or _skill(usage), inputs))


@pytest.mark.parametrize("usage, inputs", [
    (DERIVE, {"rows": pd.DataFrame()}),
    (LOOKUP, {"rows": pd.DataFrame(), "reference": SHOP_TABLE}),
])
def test_untyped_empty_table_passes_through_two_different_op_kinds(usage, inputs):
    result = _run(usage, inputs)
    (out,) = result.outputs.values()
    assert is_untyped_empty(out)
    (step,) = result.trace
    assert step["note"] == EMPTY_INPUT_NOTE and step["result"] == "0 dòng"
    assert empty_passthrough.EMPTY_INPUT_WARNING in result.warnings


def test_without_the_rule_the_same_inputs_fail_loud(monkeypatch):
    """Red when the rule is reverted: the 2nd derivation reads a column the
    column-less frame never had (the first derived column made it "typed"); the lookup's column
    grounding fuzzy-matches ``shopCode`` against the reference table's headers and raises."""
    monkeypatch.setattr("services.runtime.specs.interpreter.plan_empty_passthrough",
                        lambda *a, **k: set())
    with pytest.raises(OperationError):
        _run(DERIVE, {"rows": pd.DataFrame()})
    with pytest.raises(OperationError):
        _run(LOOKUP, {"rows": pd.DataFrame(), "reference": SHOP_TABLE})


def test_zero_rows_with_columns_keeps_todays_behaviour():
    typed = pd.DataFrame({"shopCode": pd.Series([], dtype=object),
                          "jobTitleCode": pd.Series([], dtype=object)})
    derived = _run(DERIVE, {"rows": typed})
    (out,) = derived.outputs.values()
    assert "khoa" in out.columns and len(out) == 0
    assert not derived.trace[0].get("note") and not derived.warnings
    looked_up = _run(LOOKUP, {"rows": typed, "reference": SHOP_TABLE})
    (joined,) = looked_up.outputs.values()
    assert "Tên shop" in joined.columns and len(joined) == 0
    assert not looked_up.trace[0].get("note")


def test_rows_with_data_are_unchanged():
    rows = pd.DataFrame({"shopCode": ["S1", "S2"], "jobTitleCode": ["a", "b"]})
    (out,) = _run(LOOKUP, {"rows": rows, "reference": SHOP_TABLE}).outputs.values()
    assert list(out["Tên shop"].iloc[:1]) == ["Shop 1"] and len(out) == 2


def test_an_empty_reference_table_alone_is_not_a_pass_through():
    """Only the PRIMARY (fact) table counts: an untyped-empty reference + real rows keeps the
    lookup's own behaviour, never a silent drop of the rows."""
    rows = pd.DataFrame({"shopCode": ["S1"]})
    try:
        (out,) = _run(LOOKUP, {"rows": rows, "reference": pd.DataFrame()}).outputs.values()
        assert len(out) == 1
    except OperationError:
        pass  # still loud, as before — the point is it was NOT passed through silently


def test_a_join_with_no_left_row_and_an_untyped_empty_reference_passes_through():
    """hr-07b T-9: 0 left rows (WITH columns) + an untyped-empty reference ⇒ no row out, a
    note — the lookup would otherwise fail on the reference's missing key column."""
    rows = pd.DataFrame({"shopCode": pd.Series([], dtype=object)})
    result = _run(LOOKUP, {"rows": rows, "reference": pd.DataFrame()})
    (out,) = result.outputs.values()
    assert len(out) == 0
    assert any(EMPTY_INPUT_NOTE in str(t) for t in result.trace)


def test_a_join_with_left_rows_and_an_untyped_empty_reference_is_untouched(monkeypatch):
    """The extension never drops a row: real left rows keep the lookup's own behaviour."""
    plan = empty_passthrough.plan_empty_passthrough
    spec = _skill(LOOKUP)
    ops = spec["operations"]
    assert plan(spec, ops, {"rows": pd.DataFrame({"shopCode": ["S1"]}),
                            "reference": pd.DataFrame()}) == set()
    assert plan(spec, ops, {"rows": pd.DataFrame({"shopCode": pd.Series([], dtype=object)}),
                            "reference": SHOP_TABLE}) == set()


def test_union_passes_through_only_when_both_sides_are_untyped_empty():
    (both,) = _run(UNION, {"first": pd.DataFrame(), "second": pd.DataFrame()}).outputs.values()
    assert is_untyped_empty(both)
    (one,) = _run(UNION, {"first": pd.DataFrame(), "second": pd.DataFrame({"a": [1]})}
                  ).outputs.values()
    assert len(one) == 1


def test_emptiness_chains_through_every_following_op_of_the_skill():
    spec = _skill(DERIVE)
    second = {**spec["operations"][0], "id": "derive2", "input_ref": "derive"}
    spec = {**spec, "operations": [spec["operations"][0], second]}
    result = _run(DERIVE, {"rows": pd.DataFrame()}, spec=spec)
    assert [t["op_id"] for t in result.trace] == ["derive", "derive2"]
    assert all(t["note"] == EMPTY_INPUT_NOTE for t in result.trace)
    assert result.warnings.count(empty_passthrough.EMPTY_INPUT_WARNING) == 1


def test_an_untyped_empty_upload_is_not_a_pass_through():
    """Only a declared ``table`` counts; a ``file`` input stays loud (an empty upload is a user
    error, not "no data today")."""
    ops = [{"id": "ingest", "kind": "merge", "input_ref": "file"}]
    empty = {"file": pd.DataFrame()}
    plan = empty_passthrough.plan_empty_passthrough
    assert plan({"inputs": [{"name": "file", "type": "file"}]}, ops, empty) == set()
    assert plan({"inputs": [{"name": "file", "type": "table"}]}, ops, empty) == {"ingest"}
