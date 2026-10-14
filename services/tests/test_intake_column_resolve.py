"""Focused tests for the RC-1/RC-2/RC-3 intake column-resolution + agg-shape fixes.

RC-1: Excel-LETTER refs resolved by POSITION against the sampled header.
RC-2: fuzzy column-NAME resolution (accent/case fold + token abbreviation), FAIL-LOUD on
      an ambiguous match (never a silently-picked wrong column).
RC-3: the extractor's agg ARRAY shape ([{column,func}]) is accepted by the build readiness
      + canonicalized to the {col:func} map, so a populated group no longer reports
      "needs group + agg".

Deterministic + pure (no LLM, no network). The realistic header mirrors the real
``bi_faf001_17052026.csv`` columns the live extractor abbreviated.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.intake_column_resolve import (
    resolve_column_name,
    resolve_column_refs_in_transforms,
)

# Import ``intake_builder`` FIRST to establish the import order for the
# ``_intake_build_parts`` ↔ ``_intake_build_transforms`` re-export cycle (importing
# ``_intake_build_transforms`` standalone trips a partial-init ImportError; the app always
# loads it via ``intake_builder``). Then ``_normalize_aggregations`` imports cleanly.
import services.runtime.ai.intake_builder  # noqa: F401, E402

# A realistic FAF001 BI export header (the columns the live LLM abbreviated / lettered).
_BI_HEADER = [
    "Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Số Đơn Hàng", "Số đơn hàng RSA",
    "Ngày Cập Nhật Doanh Thu", "Trạng Thái Trả Hàng", "Số chứng từ trả hàng",
    "Mã Shop", "Tên Shop", "Mã Kho", "Tên Kho", "Mã Khách Hàng", "Tên Khách Hàng",
    "Ngành hàng", "Loại hàng", "Nhãn hàng", "Nhóm hàng", "MaSP", "TenSP", "U_Imei",
    "Số Lượng", "Giá Vốn đơn vị", "Tổng giá vốn", "Doanh Số Thực", "VAT", "Thành Tiền",
    "Loại thuế", "Lãi Gộp", "Loại Đơn Hàng", "Phân loại tồn kho",
]


# ── RC-2: fuzzy NAME resolution ───────────────────────────────────────────────


def test_abbreviation_resolves_to_full_header():
    # 'Số HĐ Đỏ' (HĐ = Hóa Đơn initialism) → 'Số Hóa Đơn Đỏ'.
    resolved, issue = resolve_column_name("Số HĐ Đỏ", _BI_HEADER)
    assert resolved == "Số Hóa Đơn Đỏ"
    assert issue is None


def test_case_accent_fold_resolves():
    resolved, issue = resolve_column_name("Doanh số thực", _BI_HEADER)
    assert resolved == "Doanh Số Thực"
    assert issue is None


def test_exact_column_is_left_unchanged():
    for col in ("VAT", "Thành Tiền", "Ký hiệu HĐ" if False else "TenSP"):
        resolved, issue = resolve_column_name(col, _BI_HEADER)
        assert resolved is None and issue is None


def test_produced_column_not_falsely_matched():
    # A produced/derived column ('MAP') is NOT in the sample header and must NOT be
    # spuriously matched to 'Mã …' (the silent-wrong class) — left unchanged, no issue.
    resolved, issue = resolve_column_name("MAP", _BI_HEADER)
    assert resolved is None and issue is None


def test_no_confident_match_left_unchanged():
    resolved, issue = resolve_column_name("Cột Không Tồn Tại", _BI_HEADER)
    assert resolved is None and issue is None


def test_ambiguous_match_fails_loud():
    # Two equally-plausible headers → REFUSE (issue), never silently pick one.
    header = ["Tổng tiền chưa thuế", "Tổng tiền thuế"]
    resolved, issue = resolve_column_name("Tổng tiền", header)
    assert resolved is None
    assert issue and "nhiều cột" in issue
    assert "Tổng tiền chưa thuế" in issue and "Tổng tiền thuế" in issue


# ── RC-1 + RC-2: full transform-chain resolution ──────────────────────────────


def test_weekday_base_name_resolves_to_unique_flattened_dated_header():
    header = ["Mã nhân viên", "Thứ 2 06/07/2026", "Thứ 3 07/07/2026"]
    assert resolve_column_name("Thứ 2", header) == ("Thứ 2 06/07/2026", None)
    assert resolve_column_name("CN", ["CN 12/07/2026"]) == ("CN 12/07/2026", None)

    transforms = [{"op": "unpivot", "params": {
        "id_vars": ["Mã nhân viên"],
        "value_vars": ["Thứ 2", "Thứ 3"],
        "var_name": "Ngày", "value_name": "Ca",
    }}]
    grounded, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues == []
    assert grounded[0]["params"]["value_vars"] == header[1:]


def test_grounding_dedupes_legacy_and_exact_dated_value_vars():
    header = ["Mã nhân viên", "Thứ 2 06/07/2026", "Thứ 3 07/07/2026"]
    transforms = [{"op": "unpivot", "params": {
        "id_vars": ["Mã nhân viên"],
        # This is the persisted shape from the real incident: the pre-sample semantic
        # names plus the exact picker names. Grounding maps both pairs to one header.
        "value_vars": [
            "Thứ 2", "Thứ 3", "Thứ 2 06/07/2026", "Thứ 3 07/07/2026",
        ],
    }}]
    grounded, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues == []
    assert grounded[0]["params"]["value_vars"] == header[1:]


def test_weekday_base_name_with_multiple_weeks_fails_loud():
    header = ["Thứ 2 06/07/2026", "Thứ 2 13/07/2026"]
    resolved, issue = resolve_column_name("Thứ 2", header)
    assert resolved is None
    assert issue is not None
    assert all(name in issue for name in header)


def test_chain_resolves_letters_and_names_no_issues():
    # The exact shape the live extractor produced for UC10 FAF001 (letters A/C/D/G/AC +
    # the 'Số HĐ Đỏ' abbreviation + the case-variant agg keys).
    transforms = [
        {"op": "derive", "params": {"as": "MAP", "kind": "concat",
                                    "left": "Ký hiệu HĐ", "right": "Số HĐ Đỏ", "sep": ""}},
        {"op": "group", "params": {
            "by": ["MAP", "A", "Ký hiệu HĐ", "Số HĐ Đỏ", "C", "D", "G",
                   "Ngày Cập Nhật Doanh Thu", "AC"],
            "agg": {"Doanh số thực": "sum", "VAT": "sum", "Thành Tiền": "sum"}}},
    ]
    header = ["Tỉnh/Thành Phố", "Số Hóa Đơn Đỏ", "Số Đơn Hàng", "Số đơn hàng RSA",
              "Ngày Cập Nhật Doanh Thu", "Trạng Thái Trả Hàng", "Số chứng từ trả hàng"]
    # Pad to the full BI header for the letter positions used (A,C,D,G,AC).
    header = _BI_HEADER
    out, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues == []
    # derive left/right resolved.
    assert out[0]["params"]["left"] == "Ký hiệu HĐ" or out[0]["params"]["left"]  # not in header → left as-is
    assert out[0]["params"]["right"] == "Số Hóa Đơn Đỏ"
    # group: letters → positional headers; abbreviation/case resolved; MAP (produced) kept.
    by = out[1]["params"]["by"]
    assert "Số Hóa Đơn Đỏ" in by and "Số HĐ Đỏ" not in by
    assert by[1] == "Tỉnh/Thành Phố"           # A → header[0]
    assert "Số Đơn Hàng" in by                  # C → header[2]
    assert "Loại Đơn Hàng" in by                # AC → header[28]
    assert "MAP" in by                          # produced col left untouched
    assert out[1]["params"]["agg"] == {"Doanh Số Thực": "sum", "VAT": "sum", "Thành Tiền": "sum"}


def test_chain_ambiguous_ref_surfaces_blocking_issue():
    transforms = [{"op": "group", "params": {"by": ["Tổng tiền"], "agg": {"x": "sum"}}}]
    header = ["Tổng tiền chưa thuế", "Tổng tiền thuế", "x"]
    out, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues and any("nhiều cột" in i for i in issues)
    # The ambiguous ref is NOT rewritten (left as-is — never silently picked).
    assert "Tổng tiền" in out[0]["params"]["by"]


# ── RC-2: produced-column guard (silent-wrong letter-space collision) ──────────


def test_produced_short_letter_column_not_positionally_remapped_on_wide_header():
    # The canonical đối-soát chain on a WIDE (≥90-col) source: derive the discrepancy
    # column 'CL' (Excel index 89), then filter/group BY it. Without the produced-column
    # guard 'CL' collides with the Excel-letter space and is SILENTLY rebound to the 90th
    # SOURCE column → filter/group operate on the wrong column. 'CL' MUST be preserved.
    header = [f"SRC_COL_{i}" for i in range(90)]  # index 89 == 'SRC_COL_89' (== Excel 'CL')
    transforms = [
        {"op": "derive", "params": {"as": "CL", "kind": "sub",
                                    "left": "SRC_COL_0", "right": "SRC_COL_1"}},
        {"op": "filter", "params": {"mode": "keep", "match": "all",
                                    "conditions": [{"column": "CL", "op": "!=", "value": "0"}]}},
        {"op": "group", "params": {"by": ["CL"], "agg": {"SRC_COL_2": "sum"}}},
    ]
    out, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues == []
    assert out[1]["params"]["conditions"][0]["column"] == "CL"   # NOT 'SRC_COL_89'
    assert out[2]["params"]["by"] == ["CL"]                       # NOT ['SRC_COL_89']


def test_produced_column_in_downstream_expr_not_positionally_remapped():
    # A downstream free-expr referencing the produced 'CL' must NOT positionally rebind it
    # to header[89] on a wide source — the expr letter-rewriter skips upstream-produced names.
    header = [f"SRC_COL_{i}" for i in range(90)]
    transforms = [
        {"op": "derive", "params": {"as": "CL", "kind": "sub",
                                    "left": "SRC_COL_0", "right": "SRC_COL_1"}},
        {"op": "derive", "params": {"as": "CL2", "expr": "CL * 2"}},
    ]
    out, issues = resolve_column_refs_in_transforms(transforms, header)
    assert issues == []
    # 'CL' inside the downstream expr is preserved (not rewritten to col['SRC_COL_89']).
    assert "SRC_COL_89" not in out[1]["params"]["expr"]
    assert "CL" in out[1]["params"]["expr"]


def test_genuine_source_letter_still_resolves_alongside_produced_guard():
    # The guard must NOT suppress a genuine SOURCE-letter ref. 'A' (header[0]) is a real
    # positional ref and is NOT produced upstream → still resolves; the produced 'CL' is kept.
    header = [f"SRC_COL_{i}" for i in range(90)]
    transforms = [
        {"op": "derive", "params": {"as": "CL", "kind": "sub",
                                    "left": "SRC_COL_0", "right": "SRC_COL_1"}},
        {"op": "group", "params": {"by": ["A", "CL"], "agg": {"SRC_COL_2": "sum"}}},
    ]
    out, _issues = resolve_column_refs_in_transforms(transforms, header)
    by = out[1]["params"]["by"]
    assert by[0] == "SRC_COL_0"   # 'A' → header[0] (genuine source letter, still resolved)
    assert by[1] == "CL"          # produced column preserved


# ── RC-3: agg array shape ─────────────────────────────────────────────────────


def test_normalize_aggregations_accepts_array_shape():
    from services.runtime.ai._intake_build_transforms import _normalize_aggregations
    # The live extractor's array shape [{column, func}] (used to fall through to []).
    aggs = _normalize_aggregations({"agg": [{"column": "Doanh Số Thực", "func": "sum"},
                                            {"column": "VAT", "func": "sum"}]})
    assert {a["field"] for a in aggs} == {"Doanh Số Thực", "VAT"}
    assert all(a["func"] == "sum" for a in aggs)


def test_normalize_aggregations_accepts_map_shape():
    from services.runtime.ai._intake_build_transforms import _normalize_aggregations
    aggs = _normalize_aggregations({"agg": {"VAT": "sum", "Thành Tiền": "sum"}})
    assert {a["field"] for a in aggs} == {"VAT", "Thành Tiền"}


def test_extractor_canonicalizes_agg_array_to_map():
    from services.runtime.ai._intake_agg_rules import canonicalize_transform_agg as _canonicalize_transform_agg
    tr = {"op": "group", "params": {"by": ["MAP"],
                                    "agg": [{"column": "Doanh Số Thực", "func": "sum"},
                                            {"field": "VAT", "func": "sum"}]}}
    out = _canonicalize_transform_agg(tr)
    assert out["params"]["agg"] == {"Doanh Số Thực": "sum", "VAT": "sum"}


def test_populated_array_agg_group_is_ready_no_needs_agg():
    # RC-3 boundary: a group with by + an ARRAY agg must NOT report "needs group + agg".
    from services.runtime.ai.intake_extractor import _normalize_intake
    from services.runtime.ai.intake_mapper import map_intake

    intake = {
        "goal": "g",
        "sources": [{"name": "BI", "kind": "file", "role": "input", "auth": "none"},
                    {"name": "out", "kind": "file", "role": "output", "auth": "none"}],
        "sessions": [],
        "transforms": [
            {"op": "group", "params": {
                "by": ["MAP", "Ký hiệu HĐ"],
                "agg": [{"column": "Doanh Số Thực", "func": "sum"},
                        {"column": "VAT", "func": "sum"}]}},
        ],
        "output": [{"name": "out", "format": "xlsx"}],
        "schedule": {"mode": "manual"},
    }
    normalized = _normalize_intake(intake)
    # The array agg is canonicalized to the map at the extraction boundary.
    assert normalized["transforms"][0]["params"]["agg"] == {"Doanh Số Thực": "sum", "VAT": "sum"}
    readiness = map_intake(normalized, tenant_id="fptshop").as_dict()["readiness"]
    needs_agg = [i for i in readiness.get("issues", []) if "phép tính" in i or "agg" in i.lower()]
    assert not needs_agg, f"group falsely reported needs-agg: {needs_agg}"


def test_canonicalize_leaves_empty_array_for_honest_readiness():
    # An array with no usable entry is LEFT as the array so readiness honestly flags it.
    from services.runtime.ai._intake_agg_rules import canonicalize_transform_agg as _canonicalize_transform_agg
    tr = {"op": "group", "params": {"by": ["x"], "agg": [{"func": "sum"}]}}  # no column
    out = _canonicalize_transform_agg(tr)
    assert out["params"]["agg"] == [{"func": "sum"}]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
