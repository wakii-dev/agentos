"""P0-A column-fidelity gate — unit + REAL-PATH tests.

CRITICAL PRINCIPLE: the real-path test pushes the ACTUAL FAF001 sample header (UTF-16
tab-delimited, 37 Vietnamese columns) through the REAL extractor + gate and asserts the
12 phantom Excel-letter refs the live auto-map produced are reported — NOT a mock on both
sides. That blind spot (no test ever crossed the chain-refs ⟂ real-header seam) is exactly
why holes #2/#3/#9 survived "thousands of tests".
"""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from services.runtime.ai.intake_column_check import (
    excel_col_to_index,
    referenced_columns,
    unresolved_columns,
    _identifiers_in_expr,
)

# The real FAF001 sample (UTF-16, tab-delimited, 37 cols). Real Vietnamese header names.
_FAF001_CSV = Path("docs/requirements/af/fptshop/cqt/bi_faf001_17052026.csv")

# The live auto-mapped chain that EXPOSED the holes (intake-verb shape). 12 of its 14
# column refs are pure Excel LETTERS absent from the real header.
_FAF001_CHAIN = [
    {"op": "filter", "params": {"column": "TenSP", "predicate": "TenSP != 0"}},
    {"op": "derive", "params": {"field": "MAP", "expr": "AF & B"}},
    {"op": "normalize", "params": {"field": "Ngày Cập Nhật Doanh Thu", "ops": ["date"]}},
    {"op": "group", "params": {
        "by": ["AL", "A", "AF", "B", "C", "D", "G", "E", "AC"],
        "agg": {"X": "sum", "Y": "sum", "Z": "sum"},
    }},
]
# The 12 phantom letters (order-stable, first appearance across the chain).
_PHANTOM = ["AF", "B", "A", "AC", "AL", "C", "D", "E", "G", "X", "Y", "Z"]


def _real_header() -> list[str]:
    # The 35 MB real FAF001 BRD sample is local-only (gitignored customer data — see
    # .gitignore), so it is ABSENT in CI. Skip the real-path tests there rather than
    # FileNotFoundError; they still run on a developer machine that has the file.
    if not _FAF001_CSV.exists():
        pytest.skip(f"real FAF001 BRD CSV is local-only (gitignored): {_FAF001_CSV}")
    raw = _FAF001_CSV.read_bytes().decode("utf-16").splitlines()[0]
    return next(csv.reader([raw], delimiter="\t"))


# ── _identifiers_in_expr ──────────────────────────────────────────────────────────


def test_identifiers_AF_and_B():
    assert _identifiers_in_expr("AF & B") == {"AF", "B"}


def test_identifiers_col_subscript_vietnamese_key():
    assert _identifiers_in_expr("col['Ký hiệu HĐ']") == {"Ký hiệu HĐ"}


def test_identifiers_col_subscript_concat():
    # The real MAP derive: col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ'] (Excel =AF&B lowered).
    got = _identifiers_in_expr("col['Ký hiệu HĐ'] + col['Số Hóa Đơn Đỏ']")
    assert got == {"Ký hiệu HĐ", "Số Hóa Đơn Đỏ"}


def test_identifiers_excludes_safe_functions():
    # cell_text / regex_match are SAFE_FUNCTIONS — never counted as columns.
    assert _identifiers_in_expr("cell_text(AF) + cell_text(B)") == {"AF", "B"}
    assert _identifiers_in_expr("regex_match(Desc, '^58')") == {"Desc"}


def test_identifiers_excludes_col_row_and_literals():
    assert _identifiers_in_expr("col") == set()
    assert _identifiers_in_expr("CL != null") == {"CL"}


def test_identifiers_syntax_error_returns_empty():
    # A malformed expr never raises here (rides the best-effort gate path).
    assert _identifiers_in_expr("AF &") == set()
    assert _identifiers_in_expr("") == set()


# ── excel_col_to_index ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("letters,idx", [
    ("A", 0), ("B", 1), ("Z", 25), ("AA", 26), ("AF", 31), ("AL", 37),
    ("X", 23), ("Y", 24), ("Z", 25),
])
def test_excel_col_to_index(letters, idx):
    assert excel_col_to_index(letters) == idx


def test_excel_col_to_index_rejects_non_letter():
    assert excel_col_to_index("A1") is None
    assert excel_col_to_index("") is None
    assert excel_col_to_index(" AF ") == 31  # stripped


# ── referenced_columns (both shapes) ──────────────────────────────────────────────


def test_referenced_columns_intake_verb_derive_excludes_output():
    op = {"op": "derive", "params": {"field": "MAP", "expr": "AF & B"}}
    cols = referenced_columns(op)
    assert cols == {"AF", "B"}  # MAP (the OUTPUT) is excluded


def test_referenced_columns_lowered_derive_column():
    op = {"kind": "derive_column", "params": {
        "derivations": [{"as": "MAP", "expr": "col['Ký hiệu HĐ'] + col['Số Hóa Đơn Đỏ']"}],
    }}
    assert referenced_columns(op) == {"Ký hiệu HĐ", "Số Hóa Đơn Đỏ"}


def test_referenced_columns_replace_by_table_reports_source_column_only():
    # #1630: the source ``column`` is an input ref; ``from``/``to`` are columns of the bound
    # replacements table, ``table`` is an input name, ``as`` is the output — none are refs.
    op = {"kind": "derive_column", "params": {"derivations": [
        {"op": "replace_by_table", "column": "Địa chỉ", "as": "Địa chỉ chuẩn",
         "table": "replacements", "from": "tu", "to": "thanh"},
    ]}}
    assert referenced_columns(op) == {"Địa chỉ"}
    # The leaf duplicates the op name (no pandas import); pin it to the op's SoT.
    from services.runtime.ai._intake_column_refs import _REPLACE_BY_TABLE_OP
    from services.runtime.operations._replace_by_table import OP

    assert _REPLACE_BY_TABLE_OP == OP


def test_referenced_columns_replace_by_table_mixed_with_expr_derivation():
    op = {"kind": "derive_column", "params": {"derivations": [
        {"as": "MAP", "expr": "col['Ký hiệu HĐ'] + B"},
        {"op": "replace_by_table", "column": "Địa chỉ", "as": "Địa chỉ",
         "table": "replacements", "from": "tu", "to": "thanh"},
        {"op": "not_a_known_op", "column": "Ignored"},
    ]}}
    assert referenced_columns(op) == {"Ký hiệu HĐ", "B", "Địa chỉ"}


def test_referenced_columns_group_includes_agg_fields_excludes_as():
    op = {"op": "group", "params": {"by": ["AL", "A"], "agg": {"X": "sum"}}}
    assert referenced_columns(op) == {"AL", "A", "X"}


def test_referenced_columns_lowered_aggregate():
    op = {"kind": "aggregate", "params": {
        "group_by": ["AL", "A"],
        "aggregations": [{"field": "X", "func": "sum", "as": "sum_X"}],
    }}
    # sum_X (the OUTPUT) excluded; X (the input field) included.
    assert referenced_columns(op) == {"AL", "A", "X"}


def test_referenced_columns_lowered_transform_filter_predicate():
    op = {"kind": "transform", "params": {
        "rules": [{"type": "keep_rows", "predicate": "TenSP != 0"}],
    }}
    assert referenced_columns(op) == {"TenSP"}


def test_referenced_columns_lowered_transform_normalize_field():
    op = {"kind": "transform", "params": {
        "rules": [{"type": "normalize", "field": "Ngày Cập Nhật Doanh Thu", "ops": ["date"]}],
    }}
    assert referenced_columns(op) == {"Ngày Cập Nhật Doanh Thu"}


def test_referenced_columns_join_and_reconcile():
    join = {"kind": "merge", "params": {"mode": "join", "left_on": ["a"], "right_on": ["b"]}}
    assert referenced_columns(join) == {"a", "b"}
    rec = {"kind": "reconcile", "params": {
        "left_ref": "l", "right_ref": "r", "key": ["k"], "compare_fields": ["amt"],
    }}
    # left_ref/right_ref are DATA refs (excluded); key + compare_fields ARE columns.
    assert referenced_columns(rec) == {"k", "amt"}


def test_referenced_columns_pivot():
    op = {"op": "pivot", "params": {"index": ["A"], "columns": ["B"], "values": ["X"]}}
    assert referenced_columns(op) == {"A", "B", "X"}


# ── REAL-PATH: the FAF001 chain vs the REAL sample header ──────────────────────────


def test_real_faf001_chain_unresolved_columns():
    """The 12 phantom Excel-letter refs are reported against the REAL header; the two
    real column names (TenSP, Ngày Cập Nhật Doanh Thu) are NOT."""
    header = _real_header()
    assert len(header) == 37
    missing = unresolved_columns(_FAF001_CHAIN, header)
    assert missing == _PHANTOM
    # Sanity: the two genuine columns the chain also references are NOT flagged.
    assert "TenSP" in header and "Ngày Cập Nhật Doanh Thu" in header
    assert "TenSP" not in missing
    assert "Ngày Cập Nhật Doanh Thu" not in missing


def test_unresolved_columns_empty_known_cannot_judge():
    # No sample uploaded yet → cannot judge → [].
    assert unresolved_columns(_FAF001_CHAIN, []) == []


def test_real_faf001_gate_reports_not_ready_with_named_columns():
    """The api-side gate (apply_column_gate) forces ok=False and NAMES the phantom
    columns in the readiness issue — pushed through the REAL header."""
    from services.api._intake_column_gate import apply_column_gate, column_fidelity_issue

    header = _real_header()
    spec = {
        "intake": {"transforms": _FAF001_CHAIN},
        "sample_columns": {"file_cqt": {"columns": header}},
        "readiness": {"ok": True, "issues": []},
    }
    issue, missing = column_fidelity_issue(spec)
    assert missing == _PHANTOM
    assert issue is not None and "'AF'" in issue and "'AL'" in issue

    gated = apply_column_gate({"ok": True, "issues": []}, spec)
    assert gated["ok"] is False
    # The single ❌ blocking issue names the phantom columns.
    assert any("'AF'" in str(i) and "'Z'" in str(i) for i in gated["issues"])


def test_contract_validate_column_fidelity_on_built_definition():
    """A REAL built definition validated WITH the real header surfaces a BLOCKING
    COLUMN_NOT_IN_SAMPLE issue for the phantom letters; WITHOUT the header it does not
    (the old defer-to-dry-run stance still holds for an unknown header)."""
    from services.runtime.ai.contract_validator import (
        CODE_COLUMN_NOT_IN_SAMPLE,
        contract_validate,
    )
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = {
        "goal": "FAF001",
        "sources": [
            {"name": "BI FPTShop", "kind": "file", "auth": "none", "role": "input",
             "description": "BI"},
            {"name": "Báo cáo", "kind": "file", "auth": "none", "role": "output",
             "description": "out"},
        ],
        "transforms": [
            {"op": "group", "params": {"by": ["AL", "A"], "agg": {"X": "sum"}},
             "from_ref": "BI FPTShop"},
        ],
        "output": [{"name": "Báo cáo", "format": "xlsx", "description": "out"}],
        "schedule": {"mode": "manual"},
    }
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform",
         "primitive": "aggregate", "confidence": 0.9, "rationale": "x", "unknown": False},
    ], "unmapped": [], "readiness": {"ok": True, "issues": []}}

    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="FAF001")
    assert result["ok"], result.get("issues")
    definition = result["definition"]
    header = _real_header()

    # WITHOUT the header → no column-fidelity issue (unknown header, cannot judge).
    no_header = contract_validate(definition)
    assert not [i for i in no_header if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE]

    # WITH the header → the group's letter refs A/AL/X are reported as blocking.
    with_header = contract_validate(definition, known_columns=header)
    col_issues = [i for i in with_header if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE]
    assert len(col_issues) == 1
    detail = col_issues[0]["detail"]
    assert "'A'" in detail and "'AL'" in detail and "'X'" in detail
    assert col_issues[0]["severity"] == "error"


def test_readiness_checklist_blocks_on_phantom_columns():
    """The R-04 readiness_checklist (used by /confirm) marks ok=False with the
    COLUMN_NOT_IN_SAMPLE blocking when the real header is threaded in."""
    from services.api._intake_helpers import readiness_checklist
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = {
        "goal": "x",
        "sources": [
            {"name": "BI", "kind": "file", "auth": "none", "role": "input", "description": "x"},
            {"name": "Out", "kind": "file", "auth": "none", "role": "output", "description": "x"},
        ],
        "transforms": [
            {"op": "group", "params": {"by": ["AL"], "agg": {"X": "sum"}}, "from_ref": "BI"},
        ],
        "output": [{"name": "Out", "format": "xlsx", "description": "x"}],
        "schedule": {"mode": "manual"},
    }
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform",
         "primitive": "aggregate", "confidence": 0.9, "rationale": "x", "unknown": False},
    ], "unmapped": [], "readiness": {"ok": True, "issues": []}}
    definition = build_from_mapped(intake, mapped, tenant_id="fptshop", name="X")["definition"]
    header = _real_header()

    clean = readiness_checklist(definition, known_columns=None)
    assert clean["ok"] is True

    blocked = readiness_checklist(definition, known_columns=header)
    assert blocked["ok"] is False
    assert any(b.get("code") == "COLUMN_NOT_IN_SAMPLE" for b in blocked["blocking"])


# ── regression: the gate must NOT false-flag an upstream-PRODUCED column ──────
# (caught at integration: derive MAP → group by MAP wrongly reported MAP phantom,
#  which would block every đối-soát derive-then-use chain.)
def test_unresolved_threads_produced_columns_no_false_positive():
    from services.runtime.ai.intake_column_check import unresolved_columns, produced_columns
    hdr = ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Doanh Số Thực"]
    chain = [
        {"op": "derive", "params": {"field": "MAP", "expr": "col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']"}},
        {"op": "group", "params": {"by": ["MAP"], "agg": {"Doanh Số Thực": "sum"}}},
    ]
    assert unresolved_columns(chain, hdr) == [], "a produced column (MAP) must not be flagged downstream"
    # derive CL → filter CL (the classic đối-soát discrepancy pattern)
    cl = [
        {"op": "derive", "params": {"derivations": [{"as": "CL", "expr": "a - b"}]}},
        {"op": "filter", "params": {"rules": [{"type": "keep_rows", "predicate": "CL != 0"}]}},
    ]
    assert unresolved_columns(cl, ["a", "b"]) == []
    # produced_columns surfaces the outputs
    assert "MAP" in produced_columns(chain[0])
    assert "CL" in produced_columns(cl[0])


def test_unresolved_still_flags_genuine_phantom_after_a_produce():
    """A produce upstream must not mask a genuinely-absent ref downstream."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    chain = [
        {"op": "derive", "params": {"field": "MAP", "expr": "x"}},  # produces MAP (x in header)
        {"op": "group", "params": {"by": ["MAP", "AL", "NOPE"], "agg": {"X": "sum"}}},
    ]
    out = unresolved_columns(chain, ["x"])
    assert "MAP" not in out and "AL" in out and "NOPE" in out and "X" in out


# ── Part B (spec intake-fetch-column-sampling R-3): merge/join/union OUTPUT column ─────
# A union/merge op names a NEW key column via ``as`` (e.g. Ma_Doi_soat). It must be
# threaded as PRODUCED, else a downstream join (left_on) or report (columns projection)
# referencing it is false-flagged COLUMN_NOT_IN_SAMPLE — the report_frt trial block.


def test_produced_columns_covers_merge_union_output():
    from services.runtime.ai.intake_column_check import produced_columns
    assert produced_columns(
        {"kind": "merge", "params": {"mode": "union", "as": "Ma_Doi_soat"}}
    ) == {"Ma_Doi_soat"}
    # a plain join with no `as` produces no NEW name (its output cols come from upstream).
    assert produced_columns(
        {"kind": "merge", "params": {"mode": "join", "left_on": ["k"], "right_on": ["k"]}}
    ) == set()


def test_union_output_not_false_flagged_downstream():
    """The report_frt shape: group → union(as=Ma_Doi_soat) → join(left_on=Ma_Doi_soat)
    → report(columns=[Ma_Doi_soat]). With both branch keys in the sampled header, the
    union output must thread through so nothing downstream trips COLUMN_NOT_IN_SAMPLE."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    chain = [
        {"kind": "merge", "params": {"mode": "union", "union_columns": ["A_key", "B_key"], "as": "Ma_Doi_soat"}},
        {"kind": "merge", "params": {"mode": "join", "left_on": ["Ma_Doi_soat"], "right_on": ["A_key"], "join_how": "left"}},
        {"kind": "report", "params": {"columns": ["Ma_Doi_soat"], "format": "xlsx"}},
    ]
    assert unresolved_columns(chain, ["A_key", "B_key"]) == []


def test_merge_output_produce_still_flags_genuine_phantom():
    """The merge `as` produce must not mask a genuinely-absent projected column."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    chain = [
        {"kind": "merge", "params": {"mode": "union", "as": "MDS"}},
        {"kind": "report", "params": {"columns": ["MDS", "NOPE"]}},
    ]
    out = unresolved_columns(chain, ["A_key"])
    assert "MDS" not in out and "NOPE" in out


# ── coverage: EVERY lowered transform rule type names its SOURCE columns ────────
# (a raw-``rules`` / advanced-authoring chain must not smuggle a phantom column past
#  the gate — derive uses ``value`` not ``expr``; cast/fill/dedupe/rename also bind cols.)
def test_referenced_columns_all_transform_rule_types():
    from services.runtime.ai.intake_column_check import referenced_columns, produced_columns
    # derive rule expr lives under ``value`` (NOT ``expr``); ``field`` is the OUTPUT.
    derive = {"kind": "transform", "params": {"rules": [
        {"type": "derive", "field": "OUT", "value": "PHANTOM * 2"}]}}
    assert referenced_columns(derive) == {"PHANTOM"}
    assert produced_columns(derive) == {"OUT"}
    # cast / fill / dedupe / rename each name their source column(s); rename map VALUES
    # are OUTPUT names (excluded from refs, surfaced as produced).
    misc = {"kind": "transform", "params": {"rules": [
        {"type": "cast", "field": "CASTCOL", "to_type": "int"},
        {"type": "fill", "field": "FILLCOL", "value": 0},
        {"type": "dedupe", "key": ["DEDUPECOL"]},
        {"type": "rename", "map": {"OLDNAME": "NEWNAME"}},
    ]}}
    assert referenced_columns(misc) == {"CASTCOL", "FILLCOL", "DEDUPECOL", "OLDNAME"}
    assert "NEWNAME" in produced_columns(misc)


def test_rename_and_derive_rule_outputs_thread_downstream():
    """A rename target / a transform-derive output is known to a later op (no false-flag)."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    rename_chain = [
        {"kind": "transform", "params": {"rules": [{"type": "rename", "map": {"old": "new"}}]}},
        {"op": "group", "params": {"by": ["new"], "agg": {"a": "sum"}}},
    ]
    assert unresolved_columns(rename_chain, ["old", "a"]) == []
    derive_rule_chain = [
        {"kind": "transform", "params": {"rules": [{"type": "derive", "field": "D", "value": "a + b"}]}},
        {"op": "filter", "params": {"rules": [{"type": "keep_rows", "predicate": "D != 0"}]}},
    ]
    assert unresolved_columns(derive_rule_chain, ["a", "b"]) == []


# ── REAL activate gate enforces COLUMN_NOT_IN_SAMPLE (a direct activate POST must not
#    bypass the phantom-column block — the FE /confirm checklist is NOT the boundary). ──
def test_activate_gate_blocks_phantom_columns_from_intake_sample():
    """``_contract_issues_for_session`` (the source the activate gate + /validate share)
    threads the team's intake ``sample_columns`` into ``contract_validate`` so a
    phantom-column chain surfaces a BLOCKING COLUMN_NOT_IN_SAMPLE issue at activate."""
    from services.api._intake_activate_bridge import session_blobs_from_definition
    from services.api._teams_contract import (
        _contract_issues_for_session, _summarize_contract_issues,
    )
    from services.runtime.ai.intake_builder import build_from_mapped

    header = _real_header()
    intake = {
        "goal": "x",
        "sources": [
            {"name": "BI", "kind": "file", "auth": "none", "role": "input", "description": "x"},
            {"name": "Out", "kind": "file", "auth": "none", "role": "output", "description": "x"},
        ],
        "transforms": [
            {"op": "group", "params": {"by": ["AL"], "agg": {"X": "sum"}}, "from_ref": "BI"},
        ],
        "output": [{"name": "Out", "format": "xlsx", "description": "x"}],
        "schedule": {"mode": "manual"},
    }
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source", "primitive": "upload",
         "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform",
         "primitive": "aggregate", "confidence": 0.9, "rationale": "x", "unknown": False},
    ], "unmapped": [], "readiness": {"ok": True, "issues": []}}
    definition = build_from_mapped(intake, mapped, tenant_id="fptshop", name="X")["definition"]
    blobs = session_blobs_from_definition(definition, analysis_hash="h")

    # WITH the sampled header on the intake spec → the activate gate BLOCKS.
    sess = {"session_id": "s1", "name": "X", "tenant_id": "fptshop",
            "intake_spec": {"sample_columns": {"file_cqt": {"columns": header}},
                            "definition": definition}, **blobs}
    issues, defn = _contract_issues_for_session(sess, "fptshop")
    summary = _summarize_contract_issues(issues, defn)
    assert summary["ok"] is False
    assert any(b.get("code") == "COLUMN_NOT_IN_SAMPLE" for b in summary["blocking"])

    # WITHOUT an intake spec (no sampled header) → no false block on the column class.
    sess_no = {"session_id": "s2", "name": "X", "tenant_id": "fptshop", **blobs}
    issues_no, defn_no = _contract_issues_for_session(sess_no, "fptshop")
    summary_no = _summarize_contract_issues(issues_no, defn_no)
    assert not any(b.get("code") == "COLUMN_NOT_IN_SAMPLE" for b in summary_no["blocking"])


# ── #8: sample-preflight gate (column-reading chain must validate before activate) ──
def test_sample_preflight_blocks_unvalidated_column_chain():
    from services.api._intake_column_gate import sample_preflight_issue
    # reads columns, NO sample uploaded → BLOCK (must validate before activate)
    reads = {"intake": {"transforms": [{"op": "filter", "params": {"column": "TenSP", "predicate": "contains x"}}]}}
    assert sample_preflight_issue(reads) is not None
    # reads columns, sample KNOWN → no preflight (the fidelity gate judges the real cols)
    with_sample = {"sample_columns": {"f": {"columns": ["TenSP"]}}, **reads}
    assert sample_preflight_issue(with_sample) is None
    # no column-reading transform → no preflight (don't over-block a trivial team)
    assert sample_preflight_issue({"intake": {"transforms": []}}) is None
    assert sample_preflight_issue(None) is None


def test_preflight_is_a_hard_activate_code_but_not_a_confirm_block():
    """#8 is enforced at the ACTIVATE gate (hard code) — NOT folded into apply_column_gate,
    which runs at CONFIRM (before the user has uploaded a sample)."""
    from services.api._teams_contract import _HARD_CONTRACT_CODES
    from services.api._intake_column_gate import apply_column_gate
    assert "NEEDS_SAMPLE_PREFLIGHT" in _HARD_CONTRACT_CODES
    # apply_column_gate must NOT block a no-sample column chain (that is confirm-time)
    reads = {"intake": {"transforms": [{"op": "filter", "params": {"column": "TenSP", "predicate": "contains x"}}]}}
    out = apply_column_gate({"ok": True, "issues": [], "blocking": [], "counts": {}}, reads)
    assert out["ok"] is True, "confirm-time readiness must not block on a not-yet-uploaded sample"


# ── REGRESSION: the column gate threads DERIVED/produced columns (incl. the reconcile
# fan-out <col>_left / <col>_right / _match) so only a GENUINE phantom SOURCE column fails
# loud — verified generically below with an inline op-chain (no per-case composer).


def test_reconcile_fanout_threads_left_right_match():
    """The reconcile op's outer-join outputs (<col>_left / <col>_right / _match) are threaded
    so a downstream op reading them is not false-flagged, while a column neither produced nor
    a reconcile output is still phantom."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    chain = [
        {"kind": "reconcile", "params": {
            "left_ref": "l", "right_ref": "r", "key": ["k"],
            "compare_fields": ["amt"], "tolerance": 1,
        }},
        {"op": "derive", "params": {"derivations": [
            {"as": "CL", "expr": "col['amt_left'] - col['amt_right']"},
            {"as": "Phan_loai", "expr": "col['_match']"},
        ]}},
        {"op": "filter", "params": {"rules": [{"type": "keep_rows", "predicate": "CL != 0 and GHOST != 0"}]}},
    ]
    out = unresolved_columns(chain, ["k", "amt"])
    assert "amt_left" not in out and "amt_right" not in out and "_match" not in out
    assert "GHOST" in out, "a column neither produced nor a reconcile output is still phantom"


# ── R-1 report projection fidelity (spec intake-naming-report-projection, TD-0029) ──


def test_report_projection_phantom_column_is_flagged():
    """A report projecting a column NEITHER in the sample header NOR produced upstream
    (a business name the plan meant to derive but no op materialised, e.g. Thu_Bravo) is
    flagged by the threaded fidelity gate — fail-loud at readiness, not at trial."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    transforms = [
        {"op": "derive", "params": {"as": "CL", "expr": "a - b"}},
        {"op": "report", "params": {"format": "xlsx", "columns": ["a", "CL", "Thu_Bravo"]}},
    ]
    missing = unresolved_columns(transforms, ["a", "b"])
    assert "Thu_Bravo" in missing        # phantom projection → flagged
    assert "CL" not in missing           # produced by the upstream derive → OK
    assert "a" not in missing            # in the sample header → OK


def test_report_projecting_only_real_columns_is_clean():
    """A report projecting only sample/produced columns raises NO fidelity issue."""
    from services.runtime.ai.intake_column_check import unresolved_columns
    transforms = [
        {"op": "derive", "params": {"as": "CL", "expr": "a - b"}},
        {"op": "report", "params": {"format": "xlsx", "columns": ["a", "CL"]}},
    ]
    assert unresolved_columns(transforms, ["a", "b"]) == []
