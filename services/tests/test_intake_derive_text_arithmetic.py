"""TD-0207: arithmetic on a column whose REAL sample is text is refused by the Validation
layer BEFORE the chain runs — not left to the extractor (LLM) emitting a ``number`` token.

Without it, ``col['Thu'] - col['Chi']`` over a text amount (``"1.000"``) dies mid-chain in
``derive_column`` with ``unsupported operand type(s) for -``. The backstop reads the uploaded
frames' real types, tracks them through the chain (``cast`` → number, ``normalize`` → text,
``rename``, join suffixes) and names the column + the convert step.

Red when reverted: drop ``text_arithmetic_derives`` from ``_intake_full_validate.full_validate``
⇒ the full run reaches the chain and reports a chain crash instead of the named refusal; drop it
from ``_intake_dry_run_persisted`` / ``_intake_dry_run.dry_run_for_session`` ⇒ that dry-run lane
runs the chain. Pure, no LLM.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pandas as pd

from services.api import _intake_dry_run_persisted as persisted
from services.api._intake_derive_operand_types import (
    text_arithmetic_derives, text_arithmetic_issues,
)
from services.runtime.ai._intake_full_validate import full_validate
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake

TENANT = "fptshop"


def _intake(transforms: list[dict]) -> dict[str, Any]:
    return {
        "goal": "Tính chênh lệch thu chi.",
        "sources": [
            {"name": "Sổ", "kind": "file", "auth": "none", "role": "input", "description": "x"},
            {"name": "Kết quả", "kind": "file", "auth": "none", "role": "output",
             "description": "y"},
        ],
        "sessions": [],
        "transforms": transforms,
        "output": [{"name": "Kết quả", "format": "xlsx", "description": "r",
                    "columns": ["Ma", "ChenhLech"]}],
        "schedule": {"mode": "manual"},
    }


_DERIVE = {"op": "derive", "params": {"field": "ChenhLech", "expr": "col['Thu'] - col['Chi']"},
           "from_ref": "Sổ", "description": "Chênh lệch = Thu − Chi."}


def _definition(transforms: list[dict]) -> dict[str, Any]:
    intake = _intake(transforms)
    built = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                              tenant_id=TENANT, name="Thu chi")
    assert built.get("ok") is True, built.get("issues")
    return built["definition"]


def _frames(thu: list) -> dict[str, pd.DataFrame]:
    return {"so": pd.DataFrame({"Ma": ["a", "b"], "Thu": thu, "Chi": [100, 200]})}


def _ops_def(*ops: dict) -> dict:
    return {"steps": [{"id": "s", "config": {"skill_spec": {"operations": list(ops)}}}]}


def _derive_op(expr: str, **extra) -> dict:
    return {"kind": "derive_column", "params": {"derivations": [{"as": "D", "expr": expr, **extra}]}}


# ── detection on the real built chain ─────────────────────────────────────────

def test_text_amount_in_arithmetic_derive_is_named_with_the_fix():
    findings = text_arithmetic_derives(_definition([_DERIVE]), _frames(["1.000", "2.000"]))
    assert findings == [{"step": "transform_0_derive", "field": "ChenhLech", "column": "Thu"}]
    text = text_arithmetic_issues(findings)[0]
    assert "'Thu'" in text and "dạng số" in text and "num(col['Thu'])" in text
    assert "1.000" not in text  # never quotes a customer cell


def test_numeric_sample_and_upstream_number_step_pass():
    assert text_arithmetic_derives(_definition([_DERIVE]), _frames([1000, 2000])) == []
    convert = {"op": "normalize", "params": {"field": "Thu", "ops": ["strip", "number"]},
               "from_ref": "Sổ", "description": "Thu về dạng số."}
    derive = {**_DERIVE, "from_ref": None}
    definition = _definition([convert, derive])
    assert text_arithmetic_derives(definition, _frames(["1.000", "2.000"])) == []


# ── type tracking through the chain (pure) ────────────────────────────────────

def test_normalize_turns_a_numeric_column_into_text():
    definition = _ops_def(
        {"kind": "transform", "params": {"rules": [
            {"type": "normalize", "field": "Chi", "ops": ["strip"]}]}},
        _derive_op("col['Thu'] - col['Chi']"),
    )
    found = text_arithmetic_derives(definition, _frames([1, 2]))
    assert [f["column"] for f in found] == ["Chi"]


def test_conversions_concat_and_coerced_paths_are_not_refused():
    frames = {"f": pd.DataFrame({"Ho": ["A"], "Ten": ["B"], "Thu": ["1"], "Chi": [1]})}
    for op in (
        _derive_op("num(col['Thu']) - col['Chi']"),          # explicit conversion
        _derive_op("col['Ho'] + ' ' + col['Ten']"),         # text concat is legit
        _derive_op("x", _vec={"op": "-", "left": "Thu", "right": "Chi"}),  # coerced fast path
    ):
        assert text_arithmetic_derives(_ops_def(op), frames) == [], op
    cast = {"kind": "transform", "params": {"rules": [
        {"type": "cast", "field": "Thu", "to_type": "number"}]}}
    assert text_arithmetic_derives(_ops_def(cast, _derive_op("Thu * 2")), frames) == []


def test_add_with_a_number_rename_and_join_suffix_are_tracked():
    frames = {"f": pd.DataFrame({"Thu": ["1"], "Chi": [1]})}
    assert [f["column"] for f in text_arithmetic_derives(
        _ops_def(_derive_op("col['Thu'] + 1")), frames)] == ["Thu"]
    rename = {"kind": "transform", "params": {"rules": [
        {"type": "rename", "map": {"Thu": "Tien"}}]}}
    assert [f["column"] for f in text_arithmetic_derives(
        _ops_def(rename, _derive_op("Tien - Chi")), frames)] == ["Tien"]
    join = {"kind": "merge", "params": {"mode": "join", "left_on": ["k"], "right_on": ["k"]}}
    assert [f["column"] for f in text_arithmetic_derives(
        _ops_def(join, _derive_op("Thu_x - Thu_y")), frames)] == ["Thu_x", "Thu_y"]


# ── wired into the Validation paths that run before the chain ─────────────────

def test_full_validate_refuses_before_running_the_chain():
    expected = pd.DataFrame({"Ma": ["a", "b"], "ChenhLech": [900.0, 1800.0]})
    result = full_validate(_definition([_DERIVE]), _frames(["1.000", "2.000"]), expected)
    assert result["summary"]["output_rows"] == 0
    assert any("'Thu'" in i and "dạng số" in i for i in result["issues"]), result["issues"]
    assert not any("Không chạy được" in i for i in result["issues"])


def test_persisted_dry_run_refuses_before_running_the_chain(monkeypatch):
    definition = _definition([_DERIVE])
    monkeypatch.setattr(persisted, "load_persisted_samples", lambda *_a, **_k: SimpleNamespace(
        source_files={"Sổ": [object()]}, source_values={}, headers=["Ma", "Thu", "Chi"]))
    monkeypatch.setattr(persisted, "resolve_definition",
                        lambda *_a, **_k: {"ok": True, "definition": definition})
    monkeypatch.setattr(persisted, "bind_persisted_samples", lambda *_a: SimpleNamespace(
        frames_by_source=_frames(["1.000", "2.000"])))

    def must_not_run(*_a, **_k):
        raise AssertionError("the chain ran despite a text-arithmetic derive")

    monkeypatch.setattr(persisted, "run_dry_run", must_not_run)
    result = persisted.dry_run_persisted_samples({"intake": {}}, "t1", "s1", "Thu chi")
    assert result["ok"] is False
    assert result["text_arithmetic"][0]["column"] == "Thu"
    assert "dạng số" in result["issues"][0]


def test_upload_dry_run_refuses_before_running_the_chain(monkeypatch):
    from services.api import _intake_dry_run as upload_lane

    definition = _definition([_DERIVE])
    monkeypatch.setattr(upload_lane, "resolve_definition",
                        lambda *_a, **_k: {"ok": True, "definition": definition})

    def must_not_run(*_a, **_k):
        raise AssertionError("the chain ran despite a text-arithmetic derive")

    monkeypatch.setattr(upload_lane, "run_dry_run", must_not_run)
    csv = "Ma,Thu,Chi\na,1.000 đ,100\nb,2.000 đ,200\n".encode("utf-8")
    result = upload_lane.dry_run_for_session({"intake": {}}, "t1", "Thu chi", [("so.csv", csv)])
    assert result["ok"] is False
    assert result["text_arithmetic"][0]["column"] == "Thu"
