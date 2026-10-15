"""End-to-end interpreter tests (skill-fidelity spec, R-03).

The headline test runs the REAL "An Khoa: merge 6 CQT files -> clean -> normalize"
skill spec (the same fixture the validator test uses) over synthetic CQT data and
asserts the produced table is actually correct: 6 parts merged, duplicates removed,
null/cancelled rows dropped, columns renamed + typed. This proves the execution
path works — not just that the spec validates.
"""

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import (
    FetchNotAvailable,
    OperationError,
    UnknownOperationKind,
)
from services.runtime.specs.interpreter import (
    CodeGenNotApproved,
    Interpreter,
    InterpreterError,
)

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _spec() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _run(spec, inputs, **kw):
    return asyncio.run(Interpreter().run_skill_spec(spec, inputs, **kw))


def _cqt_files() -> list[pd.DataFrame]:
    """6 synthetic CQT parts. Columns: txn_id, amount, status, Ngày (dd/mm/yyyy).

    Seeded with: a cross-file duplicate txn_id, a null txn_id row, a null amount
    row, and a CANCELLED row — so every clean/dedupe rule has something to do.
    """
    files = []
    for i in range(6):
        base = i * 10
        files.append(
            pd.DataFrame(
                {
                    "txn_id": [f"T{base+1}", f"T{base+2}"],
                    "amount": ["100.50", "200.00"],
                    "status": ["OK", "OK"],
                    "Ngày": ["01/02/2026", "02/02/2026"],
                }
            )
        )
    # part 0 also carries the dirty rows + a duplicate of T1 (keep_first wins).
    files[0] = pd.concat(
        [
            files[0],
            pd.DataFrame(
                {
                    "txn_id": ["T1", None, "T99", "T98"],
                    "amount": ["999.99", "5.00", None, "7.00"],
                    "status": ["OK", "OK", "OK", "CANCELLED"],
                    "Ngày": ["01/02/2026", "03/02/2026", "04/02/2026", "05/02/2026"],
                }
            ),
        ],
        ignore_index=True,
    )
    return files


class TestAnKhoaEndToEnd:
    def test_full_pipeline(self):
        result = _run(_spec(), {"cqt_files": _cqt_files()})
        out = result.outputs["cqt_clean"]
        assert isinstance(out, pd.DataFrame)

        # columns normalised to the declared output schema
        assert set(out.columns) == {"txn_id", "amount", "txn_date", "status"}

        # duplicate txn_id removed (T1 appears twice across parts -> keep_first)
        assert out["txn_id"].is_unique
        assert "T1" in set(out["txn_id"])

        # null txn_id / null amount rows dropped; CANCELLED dropped
        assert out["txn_id"].notna().all()
        assert out["amount"].notna().all()
        assert "T99" not in set(out["txn_id"])  # had null amount
        assert "T98" not in set(out["txn_id"])  # was CANCELLED
        assert None not in set(out["txn_id"])

        # types: amount numeric, txn_date datetime
        assert pd.api.types.is_numeric_dtype(out["amount"])
        assert pd.api.types.is_datetime64_any_dtype(out["txn_date"])

        # keep_first kept the original T1 amount (100.50), not the dup (999.99)
        t1 = out.loc[out["txn_id"] == "T1", "amount"].iloc[0]
        assert float(t1) == 100.50

    def test_expected_parts_enforced(self):
        # 5 files instead of 6 -> merge on_missing_part:"fail"
        with pytest.raises(Exception) as ei:
            _run(_spec(), {"cqt_files": _cqt_files()[:5]})
        assert "expected 6 parts" in str(ei.value)

    def test_op_outputs_exposed(self):
        result = _run(_spec(), {"cqt_files": _cqt_files()})
        assert set(result.op_outputs) == {"op_merge", "op_clean", "op_normalize"}
        # merge output still has the dirty rows (clean happens later)
        assert len(result.op_outputs["op_merge"]) > len(result.outputs["cqt_clean"])


class TestFailClosed:
    def test_unknown_kind_raises(self):
        spec = _spec()
        spec["operations"][0]["kind"] = "frobnicate"
        with pytest.raises(UnknownOperationKind):
            _run(spec, {"cqt_files": _cqt_files()}, validate=False)

    def test_invalid_spec_raises(self):
        spec = _spec()
        del spec["version"]
        with pytest.raises(InterpreterError):
            _run(spec, {"cqt_files": _cqt_files()})

    def test_unresolved_input_ref_raises(self):
        spec = _spec()
        spec["operations"][0]["input_ref"] = "nonexistent_input"
        with pytest.raises(InterpreterError):
            _run(spec, {"cqt_files": _cqt_files()}, validate=False)

    def test_code_gen_execution_gated(self):
        spec = _spec()
        spec["code_gen"] = {"escape_hatch": True, "custom_python": "df.head()"}
        with pytest.raises(CodeGenNotApproved):
            _run(spec, {"cqt_files": _cqt_files()}, validate=False)


# --------------------------------------------------------------------------- #
# Per-operation coverage (minimal specs exercising reconcile / detect / report /
# fetch directly through the interpreter).
# --------------------------------------------------------------------------- #
def _minimal(operations, outputs, inputs_decl):
    return {
        "skill_id": "t",
        "name": "t",
        "skill_type": "transform",
        "inputs": inputs_decl,
        "outputs": outputs,
        "operations": operations,
        "version": 1,
    }


class TestOtherOperations:
    def test_reconcile(self):
        left = pd.DataFrame({"id": [1, 2, 3], "amt": [10, 20, 30]})
        right = pd.DataFrame({"id": [1, 2, 4], "amt": [10, 25, 40]})
        spec = _minimal(
            [{"id": "op_rec", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["id"],
                         "compare_fields": ["amt"], "on_mismatch": "flag"}}],
            [{"name": "rec", "type": "table"}],
            [{"name": "a", "type": "table"}, {"name": "b", "type": "table"}],
        )
        out = _run(spec, {"a": left, "b": right}).outputs["rec"]
        status = dict(zip(out["id"], out["_match"]))
        assert status[1] == "match"
        assert status[2] == "mismatch"      # 20 vs 25
        assert status[3] == "missing_right"  # only in left
        assert status[4] == "missing_left"   # only in right

    def test_reconcile_key_normalize_matches_cosmetic_key_differences(self):
        # CQT zero-pads the invoice number, BI does not — the SAME invoice.
        # Without normalization both sides report "missing"; key_normalize collapses
        # the cosmetic difference so they match (real invoice-recon false-discrepancy).
        left = pd.DataFrame({"MAP": ["1C26MSA05614175", " 1c26msb00965139 "], "TT": [100, 200]})
        right = pd.DataFrame({"MAP": ["1C26MSA5614175", "1C26MSB965139"], "TT": [100, 200]})
        spec = _minimal(
            [{"id": "op_rec", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["MAP"],
                         "compare_fields": ["TT"], "on_mismatch": "flag",
                         "key_normalize": ["trim", "upper", "strip_leading_zeros"]}}],
            [{"name": "rec", "type": "table"}],
            [{"name": "a", "type": "table"}, {"name": "b", "type": "table"}],
        )
        out = _run(spec, {"a": left, "b": right}).outputs["rec"]
        assert list(out["_match"]) == ["match", "match"], out[["MAP", "_match"]].to_dict()
        # without normalization the same data would be 4 "missing" rows
        spec_raw = _minimal(
            [{"id": "op_rec", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["MAP"],
                         "compare_fields": ["TT"], "on_mismatch": "flag"}}],
            [{"name": "rec", "type": "table"}],
            [{"name": "a", "type": "table"}, {"name": "b", "type": "table"}],
        )
        raw = _run(spec_raw, {"a": left, "b": right}).outputs["rec"]
        assert (raw["_match"] != "match").all()

    def test_reconcile_unknown_key_normalize_fails_closed(self):
        left = pd.DataFrame({"id": ["1"], "amt": [10]})
        right = pd.DataFrame({"id": ["1"], "amt": [10]})
        spec = _minimal(
            [{"id": "op_rec", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["id"],
                         "compare_fields": ["amt"], "key_normalize": ["bogus"]}}],
            [{"name": "rec", "type": "table"}],
            [{"name": "a", "type": "table"}, {"name": "b", "type": "table"}],
        )
        with pytest.raises(OperationError) as ei:
            _run(spec, {"a": left, "b": right}, validate=False)
        assert "key_normalize" in str(ei.value)

    def test_detect(self):
        df = pd.DataFrame({"amount": [10, -5, 0, -1]})
        spec = _minimal(
            [{"id": "op_det", "kind": "detect", "input_ref": "t",
              "params": {"checks": [
                  {"id": "neg", "predicate": "expr: amount < 0", "severity": "error"}]}}],
            [{"name": "findings", "type": "table"}],
            [{"name": "t", "type": "table"}],
        )
        out = _run(spec, {"t": df}).outputs["findings"]
        assert list(out["check_id"]) == ["neg", "neg"]
        assert set(out["row_index"]) == {1, 3}

    def test_report(self):
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4], "c": [5, 6]})
        spec = _minimal(
            [{"id": "op_rep", "kind": "report", "input_ref": "t",
              "params": {"format": "csv", "columns": ["a", "b"], "filename": "out.csv"}}],
            [{"name": "report", "type": "report"}],
            [{"name": "t", "type": "table"}],
        )
        art = _run(spec, {"t": df}).outputs["report"]
        assert art.columns == ["a", "b"]
        assert art.row_count == 2
        assert art.format == "csv" and art.filename == "out.csv"

    def test_fetch_not_available_is_failclosed(self):
        spec = _minimal(
            [{"id": "op_fetch", "kind": "fetch",
              "params": {"source": "recording", "recording_id": "rec_x"}}],
            [{"name": "data", "type": "table"}],
            [],
        )
        with pytest.raises(FetchNotAvailable):
            _run(spec, {}, validate=False)

    def test_reconcile_uncomparable_field_fails_closed(self):
        # A compare_field that is absent on both sides (typo / key / single-side)
        # must NOT silently report "match" — it must fail closed (R-07 fail-closed).
        left = pd.DataFrame({"id": [1], "amt": [10]})
        right = pd.DataFrame({"id": [1], "amt": [99]})
        spec = _minimal(
            [{"id": "op_rec", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["id"],
                         "compare_fields": ["WRONGNAME"], "on_mismatch": "flag"}}],
            [{"name": "rec", "type": "table"}],
            [{"name": "a", "type": "table"}, {"name": "b", "type": "table"}],
        )
        with pytest.raises(OperationError) as ei:
            _run(spec, {"a": left, "b": right}, validate=False)
        assert "not comparable" in str(ei.value)

    def test_transform_rename_collision_fails_closed(self):
        # Two columns renamed to the same name would create duplicate columns and
        # silently corrupt the frame — must fail closed instead.
        df = pd.DataFrame({"A": [1], "B": [2]})
        spec = _minimal(
            [{"id": "op_t", "kind": "transform", "input_ref": "t",
              "params": {"rules": [{"type": "rename", "map": {"A": "X", "B": "X"}}]}}],
            [{"name": "out", "type": "table"}],
            [{"name": "t", "type": "table"}],
        )
        with pytest.raises(OperationError) as ei:
            _run(spec, {"t": df}, validate=False)
        assert "duplicate column" in str(ei.value)

    def test_fetch_uses_supplied_data(self):
        df = pd.DataFrame({"x": [1, 2]})
        spec = _minimal(
            [{"id": "op_fetch", "kind": "fetch",
              "params": {"source": "recording", "recording_id": "rec_x"}}],
            [{"name": "data", "type": "table"}],
            [],
        )
        out = _run(spec, {}, validate=False, extra={"fetch_data": {"op_fetch": df}})
        assert out.outputs["data"].equals(df)


def test_transform_dedupe_absent_key_fails_closed():
    """dedupe with an absent key column must raise a clean OperationError (mirroring
    merge's dedupe_key check), not leak a raw pandas KeyError."""
    df = pd.DataFrame({"a": [1, 1, 2]})
    spec = _minimal(
        [{"id": "op", "kind": "transform", "input_ref": "t",
          "params": {"rules": [{"type": "dedupe", "key": ["missing_col"]}]}}],
        [{"name": "out", "type": "table"}], [{"name": "t", "type": "table"}])
    with pytest.raises(OperationError) as ei:
        _run(spec, {"t": df}, validate=False)
    assert "dedupe key columns absent" in str(ei.value)


def test_unbound_declared_output_warns_not_silent():
    """A 2nd declared output whose name matches no op id is dropped from outputs —
    it must surface as a warning, never a silent product loss."""
    df = pd.DataFrame({"a": [1]})
    spec = _minimal(
        [{"id": "op", "kind": "transform", "input_ref": "t",
          "params": {"rules": [{"type": "dedupe"}]}}],
        [{"name": "primary", "type": "table"}, {"name": "secondary", "type": "table"}],
        [{"name": "t", "type": "table"}])
    res = _run(spec, {"t": df})
    assert "primary" in res.outputs and "secondary" not in res.outputs
    assert any("secondary" in w for w in res.warnings), res.warnings


def test_resolve_data_collapses_list_for_single_frame_ops():
    """Regression (trial 'expects a DataFrame, got list'): a single input_ref that
    resolves to a list[DataFrame] (a file[] input / fan-in) is collapsed to ONE
    frame for single-frame ops, kept as a list for merge/join, and each side is
    collapsed for reconcile."""
    interp = Interpreter()
    ns = {"src": [pd.DataFrame([{"a": 1}]), pd.DataFrame([{"a": 2}])]}
    # single-frame ops → collapsed to one 2-row frame
    for kind in ("report", "detect", "transform", "aggregate"):
        d = interp._resolve_data({"id": "o", "kind": kind, "input_ref": "src"}, ns)
        assert isinstance(d, pd.DataFrame) and len(d) == 2, f"{kind} should get one frame"
    # merge/join consume a LIST of frames → keep the list intact
    for kind in ("merge", "join"):
        d = interp._resolve_data({"id": "o", "kind": kind, "input_ref": "src"}, ns)
        assert isinstance(d, list) and len(d) == 2, f"{kind} should keep the list"
    # reconcile → each side collapsed to a single frame
    ns2 = {"L": [pd.DataFrame([{"a": 1}])], "R": pd.DataFrame([{"a": 2}])}
    d3 = interp._resolve_data(
        {"id": "o", "kind": "reconcile", "params": {"left_ref": "L", "right_ref": "R"}}, ns2)
    assert isinstance(d3["left"], pd.DataFrame) and isinstance(d3["right"], pd.DataFrame)
