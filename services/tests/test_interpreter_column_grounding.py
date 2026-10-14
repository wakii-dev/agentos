"""Interpreter binds op column-refs to the REAL input columns before executing.

A portal/recording team's op-chain column names are the LLM intake's guess made at BUILD
time, when no sample exists to ground against — so an op can reference an abbreviated name
(``Số HĐ Đỏ``) or an Excel letter (``A``) that does not match the real export header
(``Số Hóa Đơn Đỏ``). The interpreter's ``_ground_operations`` resolves those refs against the
real input columns at the ONE shared execution seam (trial == run), so the Mode-B trial no
longer crashes with ``'Số HĐ Đỏ' is not defined`` once the real fetch replaces the simulated
stand-in. High-confidence → rewrite; ambiguous → fail loud; absent → left for the op to
surface honestly.
"""

from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.operations import OperationError
from services.runtime.specs.interpreter import _ground_operations


def _ns(*columns: str) -> dict:
    return {"src": pd.DataFrame(columns=list(columns))}


def test_resolves_abbreviated_name_against_real_header():
    ns = _ns("Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Ký hiệu HĐ", "Ngày Cập Nhật Doanh Thu")
    ops = [
        {"id": "d1", "kind": "derive",
         "params": {"as": "MAP", "kind": "concat", "left": "Ký hiệu HĐ",
                    "right": "Số HĐ Đỏ", "sep": ""}},
    ]
    out = _ground_operations(ops, ns)
    assert out[0]["params"]["right"] == "Số Hóa Đơn Đỏ"  # abbreviation grounded
    assert out[0]["params"]["left"] == "Ký hiệu HĐ"       # exact ref untouched
    assert (out[0]["id"], out[0]["kind"]) == ("d1", "derive")  # structure preserved


def test_resolves_name_inside_compiled_expr():
    # The REAL built shape: a no-expression {concat,left,right} derive is COMPILED to
    # ``expr: cell_text(col["left"]) + cell_text(col["right"])`` at build time, so the
    # abbreviated name lives INSIDE the expr (the screenshot's crash). resolve_expr_names
    # (the interpreter grounding) must resolve it too — the structured-only pass cannot.
    ns = _ns("Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "d1", "kind": "derive", "params": {"derivations": [
        {"as": "MAP",
         "expr": 'expr: cell_text(col["Ký hiệu HĐ"]) + cell_text(col["Số HĐ Đỏ"])'}]}}]
    out = _ground_operations(ops, ns)
    grounded_expr = out[0]["params"]["derivations"][0]["expr"]
    assert 'col["Số Hóa Đơn Đỏ"]' in grounded_expr  # abbreviation grounded inside the expr
    assert 'col["Số HĐ Đỏ"]' not in grounded_expr
    assert 'col["Ký hiệu HĐ"]' in grounded_expr      # exact ref untouched


def test_expr_does_not_remap_an_upstream_produced_column():
    # A second derive that references an upstream-produced column (``MAP``) must NOT have it
    # fuzzy-remapped to a source header column (RC-2 silent-wrong guard, for exprs).
    ns = _ns("Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [
        {"id": "d1", "kind": "derive", "params": {"derivations": [
            {"as": "MAP", "expr": 'expr: cell_text(col["Số HĐ Đỏ"])'}]}},
        {"id": "d2", "kind": "derive", "params": {"derivations": [
            {"as": "X", "expr": 'expr: cell_text(col["MAP"])'}]}},
    ]
    out = _ground_operations(ops, ns)
    assert 'col["MAP"]' in out[1]["params"]["derivations"][0]["expr"]


def test_resolves_excel_letter_by_position():
    # group_by referencing Excel letters 'A'/'C' → positional header columns (the screenshot's
    # absent ['A','C','D','G','AC'] case).
    ns = _ns("Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Số Đơn Hàng", "Khách Hàng")
    ops = [{"id": "g1", "kind": "group", "params": {"by": ["A", "C"], "agg": {}}}]
    out = _ground_operations(ops, ns)
    assert out[0]["params"]["by"] == ["Tỉnh/Thành Phố", "Số Đơn Hàng"]  # A→col0, C→col2


def test_exact_columns_unchanged_no_divergence():
    ns = _ns("Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "n1", "kind": "normalize",
            "params": {"field": "Số Hóa Đơn Đỏ", "ops": ["trim"]}}]
    out = _ground_operations(ops, ns)
    assert out[0]["params"]["field"] == "Số Hóa Đơn Đỏ"  # already exact → identical


def test_ambiguous_ref_fails_loud():
    # ref folds to TWO real columns → refuse, never silently pick (RC-2). Two headers that
    # both fold to the same accent/case/space key as the ref.
    ns = _ns("Doanh Số", "DOANH SO")
    ops = [{"id": "n1", "kind": "normalize", "params": {"field": "doanh so", "ops": ["trim"]}}]
    with pytest.raises(OperationError) as ei:
        _ground_operations(ops, ns)
    assert "Doanh Số" in str(ei.value) or "khớp với nhiều" in str(ei.value)


def test_no_input_columns_is_noop():
    # a fetch agent runs before any frame exists → nothing to ground, ops returned as-is.
    ops = [{"id": "f1", "kind": "fetch", "params": {"source": "recording"}}]
    assert _ground_operations(ops, {}) is ops


def test_empty_operations_noop():
    assert _ground_operations([], _ns("a", "b")) == []


# ── Lowered ``transform`` op rules (the dominant đối-soát op shape) ──────────────────────
# filter/normalize/cast verbs LOWER to a single ``transform`` op whose column refs live INSIDE
# ``rules[]`` (predicate/conditions/field/value/map/key) — NOT at top-level params. These must
# ground the SAME as the intake-verb shape, else the abbreviated-column crash persists one
# op-kind over (the bug B class).

def test_grounds_lowered_transform_filter_predicate():
    ns = _ns("Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "t1", "kind": "transform", "params": {"rules": [
        {"type": "keep_rows", "predicate": 'col["Số HĐ Đỏ"] != 0'}]}}]
    out = _ground_operations(ops, ns)
    assert out[0]["params"]["rules"][0]["predicate"] == 'col["Số Hóa Đơn Đỏ"] != 0'


def test_grounds_lowered_transform_normalize_field_and_conditions():
    ns = _ns("Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "t1", "kind": "transform", "params": {"rules": [
        {"type": "normalize", "field": "Số HĐ Đỏ", "ops": ["trim"]},
        {"type": "keep_rows", "conditions": [
            {"column": "Số HĐ Đỏ", "op": "!=", "value": 0}], "match": "all"}]}}]
    out = _ground_operations(ops, ns)
    assert out[0]["params"]["rules"][0]["field"] == "Số Hóa Đơn Đỏ"
    assert out[0]["params"]["rules"][1]["conditions"][0]["column"] == "Số Hóa Đơn Đỏ"


def test_grounds_lowered_transform_derive_value_expr():
    ns = _ns("Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "t1", "kind": "transform", "params": {"rules": [
        {"type": "derive", "field": "MAP", "value": 'cell_text(col["Số HĐ Đỏ"])'}]}}]
    out = _ground_operations(ops, ns)
    rule = out[0]["params"]["rules"][0]
    assert rule["value"] == 'cell_text(col["Số Hóa Đơn Đỏ"])'
    assert rule["field"] == "MAP"  # the OUTPUT name is never remapped


def test_grounds_lowered_transform_rename_map_keys():
    ns = _ns("Số Hóa Đơn Đỏ", "Ký hiệu HĐ")
    ops = [{"id": "t1", "kind": "transform", "params": {"rules": [
        {"type": "rename", "map": {"Số HĐ Đỏ": "InvoiceNo"}}]}}]
    out = _ground_operations(ops, ns)
    # the SOURCE key is grounded; the OUTPUT value is kept verbatim.
    assert out[0]["params"]["rules"][0]["map"] == {"Số Hóa Đơn Đỏ": "InvoiceNo"}


def test_intra_op_produced_column_not_remapped_to_letter():
    # RC-2 silent-wrong (intra-op): a derive PRODUCES ``CL`` then a LATER rule in the SAME op
    # references it — ``CL`` must NOT positionally rebind to Excel-letter ``header[89]`` on a
    # wide export.
    cols = [f"C{i}" for i in range(95)]
    ns = {"src": pd.DataFrame(columns=cols)}
    ops = [{"id": "t1", "kind": "transform", "params": {"rules": [
        {"type": "derive", "field": "CL", "value": "C0 - C1"},
        {"type": "keep_rows", "predicate": "CL != 0"},
        {"type": "keep_rows", "conditions": [
            {"column": "CL", "op": "!=", "value": 0}], "match": "all"}]}}]
    out = _ground_operations(ops, ns)
    rules = out[0]["params"]["rules"]
    assert rules[1]["predicate"] == "CL != 0"            # NOT col["C89"]
    assert rules[2]["conditions"][0]["column"] == "CL"   # NOT C89
