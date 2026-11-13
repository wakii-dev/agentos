"""``derive_column`` derivation ``replace_by_table`` — rewrite the phrases of a text column
from a reference table of (from, to) pairs (spec ``docs/specs/hr-12-bhxh-decrease-resigned.html``
R-17, T-14).

Harness: **Context** (the pairs are pack-table DATA, never code). Generic: no address,
province or form name in the op (``operations/_replace_by_table.py``).
Library: ``column_derive@1.1.0`` (``library-table.json``, optional table input
``replacements``); 1.0.0 / 1.0.1 and the expression path stay unchanged, and the template
generator keeps resolving ``column_derive`` to 1.0.x (1.1.0 declares no library key).
Synthetic place names only (rules §9).
"""
from __future__ import annotations

import asyncio
import copy
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import OperationError, derive_column
from services.runtime.operations._replace_by_table import replace_text
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"

PAIRS = sorted([("Hoà", "Hòa"), ("Mẫu B", "Thành phố Mẫu B"), ("Hòa", "Khác"),
                ("Tỉnh A", "Tỉnh B"), ("Tỉnh A Mới", "Tỉnh Z")], key=lambda kv: -len(kv[0]))
DERIVATION = {"op": "replace_by_table", "as": "dia_chi", "column": "dia_chi",
              "table": "replacements", "from": "tu", "to": "thanh"}


def _table(pairs=(("Hoà", "Hòa"), ("Mẫu B", "Thành phố Mẫu B"))) -> pd.DataFrame:
    return pd.DataFrame([{"tu": a, "thanh": b} for a, b in pairs])


def _run(rows, tables, derivations=None):
    params = {"derivations": derivations or [dict(DERIVATION)]}
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": tables})
    return asyncio.run(derive_column.execute(params, rows, ctx))


# ── the matching rules (pure) ────────────────────────────────────────────────


def test_the_longest_phrase_wins():
    assert replace_text("Tỉnh A Mới, Tỉnh A", PAIRS) == "Tỉnh Z, Tỉnh B"


def test_replaced_text_is_never_rescanned():
    assert replace_text("Phường Hoà", PAIRS) == "Phường Hòa"  # not "Khác" (Hòa → Khác)


def test_text_already_reading_an_expansion_target_is_kept():
    text = "Thành phố Mẫu B"
    assert replace_text(text, PAIRS) is text
    assert replace_text("Quận 1, Mẫu B", PAIRS) == "Quận 1, Thành phố Mẫu B"
    assert replace_text(replace_text("Mẫu B", PAIRS), PAIRS) == "Thành phố Mẫu B"


@pytest.mark.parametrize("text", ["Phường Hoàng Mai", "XHoà", "Hoà1", "Tỉnh Ab"])
def test_only_a_whole_phrase_is_replaced(text):
    assert replace_text(text, PAIRS) is text


def test_a_decomposed_vietnamese_letter_is_never_split():
    # "Hoa" + combining grave: the mark belongs to the letter — no match on "Hoa"
    assert replace_text("Hoà Bình, Hoa Lư", [("Hoa", "Y")]) == "Hoà Bình, Y Lư"


def test_punctuation_is_a_boundary():
    assert replace_text("(Hoà)-Tỉnh A.", PAIRS) == "(Hòa)-Tỉnh B."


@pytest.mark.parametrize("text", ["", "Không khớp gì"])
def test_no_match_returns_the_same_object(text):
    assert replace_text(text, PAIRS) is text


# ── the op ───────────────────────────────────────────────────────────────────


def test_the_op_rewrites_in_place_and_keeps_nulls_and_untouched_cells():
    rows = pd.DataFrame({"ref": ["A", "B", "C", "D"],
                         "dia_chi": ["Phường Hoà Bình", None, "Thành phố Mẫu B", "Không"]})
    out = _run(rows, {"replacements": _table()})
    assert out["dia_chi"].tolist() == ["Phường Hòa Bình", None, "Thành phố Mẫu B", "Không"]
    assert rows["dia_chi"].tolist()[0] == "Phường Hoà Bình"  # input never mutated
    assert len(out) == len(rows) and out["ref"].tolist() == rows["ref"].tolist()


def test_a_new_output_column_leaves_the_source_column_alone():
    rows = pd.DataFrame({"dia_chi": ["Phường Hoà"]})
    out = _run(rows, {"replacements": _table()}, [{**DERIVATION, "as": "dia_chi_moi"}])
    assert out.loc[0, "dia_chi"] == "Phường Hoà" and out.loc[0, "dia_chi_moi"] == "Phường Hòa"


def test_a_later_expression_reads_the_rewritten_column():
    rows = pd.DataFrame({"dia_chi": ["Mẫu B"]})
    out = _run(rows, {"replacements": _table()},
               [dict(DERIVATION), {"as": "nhan", "expr": "dia_chi & '!'"}])
    assert out.loc[0, "nhan"] == "Thành phố Mẫu B!"


def test_the_table_may_arrive_as_records():
    rows = pd.DataFrame({"dia_chi": ["Phường Hoà"]})
    out = _run(rows, {"replacements": [{"tu": "Hoà", "thanh": "Hòa"}]})
    assert out.loc[0, "dia_chi"] == "Phường Hòa"


def test_a_row_blank_on_both_sides_is_not_a_pair():
    """Two pair tables side by side on one sheet: the shorter one leaves rows whose ``from``
    AND ``to`` are blank (null / NaN / empty / spaces) — skipped, not an error. A row blank
    on ONE side still fails loud (the parametrised cases below)."""
    table = pd.DataFrame({"tu": ["Hoà", None, float("nan"), "", "  "],
                          "thanh": ["Hòa", None, float("nan"), "", " "],
                          "khac_tu": ["X", "Y", "Z", "W", "V"]})
    rows = pd.DataFrame({"dia_chi": ["Phường Hoà"]})
    assert _run(rows, {"replacements": table}).loc[0, "dia_chi"] == "Phường Hòa"
    records = [{"tu": "Hoà", "thanh": "Hòa"}, {"tu": None, "thanh": None}, {"khac": "x"}]
    assert _run(rows, {"replacements": records}).loc[0, "dia_chi"] == "Phường Hòa"
    with pytest.raises(OperationError, match="row 2 has a null 'thanh'"):
        _run(rows, {"replacements": [{"tu": "Hoà", "thanh": "Hòa"}, {"tu": "Y", "thanh": None}]})
    with pytest.raises(OperationError, match="row 2 has a blank or non-text 'tu'"):
        _run(rows, {"replacements": [{"tu": "Hoà", "thanh": "Hòa"}, {"tu": " ", "thanh": "Y"}]})


@pytest.mark.parametrize("tables, derivation, match", [
    ({}, {}, "table 'replacements' is not bound"),
    ({"replacements": None}, {}, "table 'replacements' is not bound"),
    ({"replacements": _table().rename(columns={"thanh": "x"})}, {}, r"no column\(s\) \['thanh'\]"),
    ({"replacements": pd.DataFrame()}, {}, "no column"),
    ({"replacements": _table((("Hoà", "Hòa"), ("Hoà", "Hoa")))}, {}, "maps 'Hoà' to both"),
    ({"replacements": _table((("", "x"),))}, {}, "row 1 has a blank or non-text 'tu'"),
    ({"replacements": pd.DataFrame({"tu": ["Hoà"], "thanh": [None]})}, {}, "null 'thanh'"),
    ({"replacements": "not a table"}, {}, "is not a table"),
    ({"replacements": [{"tu": "Hoà", "thanh": "Hòa"}, 7]}, {}, "row 2 is not a record"),
    ({"replacements": _table()}, {"column": "khong_co"}, "absent column 'khong_co'"),
    ({}, {"table": ""}, "non-empty string 'table'"),
    ({}, {"from": "tu", "to": "tu"}, "two different columns"),
    ({}, {"expr": "1"}, "unknown keys"),
    ({}, {"op": "khac"}, "unknown op 'khac'"),
])
def test_a_bad_table_or_derivation_fails_loud(tables, derivation, match):
    rows = pd.DataFrame({"dia_chi": ["Phường Hoà"]})
    with pytest.raises(OperationError, match=match):
        _run(rows, tables, [{**DERIVATION, **derivation}])


def test_an_expression_derivation_is_unchanged():
    out = _run(pd.DataFrame({"a": [1, 2], "b": [3, 4]}), {}, [{"as": "c", "expr": "a + b"}])
    assert out["c"].tolist() == [4, 6]
    with pytest.raises(OperationError, match="needs a non-empty string 'expr'"):
        _run(pd.DataFrame({"a": [1]}), {}, [{"as": "x"}])


# ── library: column_derive@1.1.0 ─────────────────────────────────────────────


def _entries():
    from services.runtime.workforce_seed.loader import load_pack

    return {e["version"]: e for e in load_pack("library-table")["skills"]
            if e["skill_id"] == "column_derive"}


def test_the_new_version_passes_its_contract_case_and_the_old_ones_still_do():
    from services.runtime.skills.contract_trial_cases import case_for, case_trial

    entries = _entries()
    assert set(entries) == {"1.0.0", "1.0.1", "1.1.0"}
    for entry in entries.values():
        assert case_trial(entry, case_for(entry))
    new = entries["1.1.0"]
    inputs = {i["name"]: i for i in new["spec"]["inputs"]}
    assert inputs["replacements"]["type"] == "table" and not inputs["replacements"]["required"]
    (op,), (old,) = new["spec"]["operations"], entries["1.0.1"]["spec"]["operations"]
    assert {**op, "description": None} == {**old, "description": None}  # same op-chain


def test_a_drifted_expectation_of_the_new_case_fails():
    from services.runtime.skills.contract_trial import ContractTrialError
    from services.runtime.skills.contract_trial_cases import case_for, case_trial

    entry = _entries()["1.1.0"]
    case = copy.deepcopy(case_for(entry))
    case["expect"]["rows_derived"][1]["dia_chi"] = "Thành phố Thành phố Mẫu B"
    with pytest.raises(ContractTrialError, match="rows_derived"):
        case_trial(entry, case)


def test_the_generator_keeps_resolving_column_derive_to_1_0_x():
    sys.path[:0] = [str(ROOT / "scripts")]
    import _pack_from_template_build as build
    import _pack_from_template_parts as parts

    library = build.load_library(PACK_DIR)
    assert {d.version for d in library if d.skill_id == "column_derive"} == {"1.0.0", "1.0.1"}
    assert parts._definition(library, "column_derive", build.BuildError).version == "1.0.1"
    prov = _entries()["1.1.0"]["spec"].get("provenance") or {}
    assert not prov.get("library_key") and not prov.get("library_keys")
