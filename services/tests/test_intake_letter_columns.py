"""P0-C — resolve Excel-letter column refs by position + drop the contradictory legend.

REAL-PATH: the FAF001 chain's Excel letters resolve to the REAL Vietnamese header names by
position (AF→'Ký hiệu HĐ', X→'Doanh Số Thực'), pushed through the REAL sample header; and
``_render_doc_tables`` on the REAL BRD keeps the process steps but drops the contradictory
``STT | Cột | Nội Dung | Kiểu Dữ Liệu`` legend (hole #6).
"""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from services.runtime.ai.intake_column_check import (
    excel_col_to_index,
    resolve_letter_columns_in_transforms,
    resolve_letter_ref,
)

_FAF001_CSV = Path("docs/requirements/af/fptshop/cqt/bi_faf001_17052026.csv")
_FAF001_DOCX = Path("docs/requirements/af/fptshop/AI_Bi_FAF001_Tax.docx")


def _real_header() -> list[str]:
    # The real FAF001 BRD sample is local-only (gitignored customer data — see
    # .gitignore), so it is ABSENT in CI. Skip the real-path tests there rather than
    # FileNotFoundError; they still run on a developer machine that has the file.
    if not _FAF001_CSV.exists():
        pytest.skip(f"real FAF001 BRD CSV is local-only (gitignored): {_FAF001_CSV}")
    raw = _FAF001_CSV.read_bytes().decode("utf-16").splitlines()[0]
    return next(csv.reader([raw], delimiter="\t"))


# ── excel_col_to_index ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("letters,idx", [
    ("A", 0), ("B", 1), ("Z", 25), ("AA", 26), ("AB", 27), ("AF", 31), ("AZ", 51),
])
def test_excel_col_to_index(letters, idx):
    assert excel_col_to_index(letters) == idx


def test_excel_col_to_index_non_letter_none():
    assert excel_col_to_index("3") is None
    assert excel_col_to_index("A3") is None
    assert excel_col_to_index("abc") is None  # lowercase is not an Excel ref


# ── resolve_letter_ref (positional, conservative) ──────────────────────────────────


def test_resolve_letter_ref_by_position_real_header():
    header = _real_header()
    assert resolve_letter_ref("AF", header) == "Ký hiệu HĐ"      # index 31
    assert resolve_letter_ref("X", header) == "Doanh Số Thực"     # index 23
    assert resolve_letter_ref("B", header) == "Số Hóa Đơn Đỏ"     # index 1
    assert resolve_letter_ref("A", header) == "Tỉnh/Thành Phố"    # index 0


def test_resolve_letter_ref_skips_real_allcaps_header():
    # VAT is a GENUINE all-caps header (index 24) — never remapped to a position.
    header = _real_header()
    assert "VAT" in header
    assert resolve_letter_ref("VAT", header) is None


def test_resolve_letter_ref_out_of_range_none():
    # The 37-col header has indices 0..36; 'AL' = index 37 (the MAP output, not in source).
    header = _real_header()
    assert excel_col_to_index("AL") == 37
    assert len(header) == 37
    assert resolve_letter_ref("AL", header) is None


def test_resolve_letter_ref_empty_header_none():
    assert resolve_letter_ref("AF", []) is None


# ── resolve_letter_columns_in_transforms (REAL-PATH chain) ─────────────────────────


def test_faf001_chain_letters_resolve_to_real_names():
    header = _real_header()
    chain = [
        {"op": "derive", "params": {"field": "MAP", "expr": "AF & B"}},
        {"op": "group", "params": {
            "by": ["AL", "A", "AF"],
            "agg": {"X": "sum", "Y": "sum", "Z": "sum"},
        }},
    ]
    out = resolve_letter_columns_in_transforms(chain, header)

    # derive 'AF & B' → the real Ký hiệu HĐ & Số Hóa Đơn Đỏ (via col['…'] safe-refs).
    derive_expr = out[0]["params"]["expr"]
    assert "Ký hiệu HĐ" in derive_expr and "Số Hóa Đơn Đỏ" in derive_expr
    assert "AF" not in derive_expr and "& B" not in derive_expr

    # group by → A→'Tỉnh/Thành Phố', AF→'Ký hiệu HĐ'; AL out-of-range stays 'AL'.
    by = out[1]["params"]["by"]
    assert "Tỉnh/Thành Phố" in by and "Ký hiệu HĐ" in by
    assert "AL" in by  # out-of-range (the derived MAP output) — conservatively untouched

    # agg keys X/Y/Z → the real Doanh Số Thực / VAT / Thành Tiền.
    agg = out[1]["params"]["agg"]
    assert "Doanh Số Thực" in agg and "VAT" in agg and "Thành Tiền" in agg
    assert "X" not in agg and "Z" not in agg


def test_resolve_does_not_mutate_input():
    header = _real_header()
    chain = [{"op": "group", "params": {"by": ["A"]}}]
    _ = resolve_letter_columns_in_transforms(chain, header)
    assert chain[0]["params"]["by"] == ["A"]  # original untouched


def test_resolve_empty_header_passes_through():
    chain = [{"op": "group", "params": {"by": ["A", "B"]}}]
    assert resolve_letter_columns_in_transforms(chain, []) == chain


# ── hole #6: _render_doc_tables drops the contradictory legend, keeps process steps ─


@pytest.mark.skipif(not _FAF001_DOCX.exists(),
                    reason="real FAF001 BRD .docx is local-only (gitignored customer data)")
def test_render_doc_tables_drops_legend_keeps_process_steps_real_brd():
    from services.api._intake_helpers import parse_uploaded_doc

    text = parse_uploaded_doc(str(_FAF001_DOCX))
    # Process steps (the table that fixed the original 1-vague-op collapse) survive.
    assert "2.3" in text and "2.5" in text
    assert "Hành Động" in text  # the process-steps header is present
    # The contradictory STT|Cột|... data-dictionary legend is NOT injected.
    assert "STT | Cột" not in text
    assert "A | MAP" not in text  # the legend's A=MAP row that mis-grounded the LLM


def test_is_column_legend_table_heuristics():
    from services.api._intake_helpers import _is_column_legend_table

    # STT|Cột|Nội Dung|Kiểu Dữ Liệu header → legend.
    legend_by_header = [
        ["STT", "Cột", "Nội Dung", "Kiểu Dữ Liệu", "Ghi Chú"],
        ["1", "A", "MAP", "Text", ""],
        ["2", "B", "Tỉnh/Thành Phố", "Text", ""],
    ]
    assert _is_column_legend_table(legend_by_header) is True

    # First-data-col single A–L letters → legend (even without the STT header).
    legend_by_letters = [
        ["Mã", "Tên", "Loại"],
        ["A", "MAP", "Text"],
        ["B", "Tỉnh", "Text"],
        ["C", "Ký hiệu", "Text"],
    ]
    assert _is_column_legend_table(legend_by_letters) is True

    # The process-steps table → NOT a legend (kept).
    process_steps = [
        ["Bước", "Hành Động", "Chi Tiết / Điều Kiện", "Output"],
        ["2.3", "Loại bỏ dòng", "Xóa dòng cột S chứa…", "File đã lọc"],
        ["2.5", "Chuẩn hóa ngày", "Cột E → dd/MM/yyyy", "Ngày đồng nhất"],
    ]
    assert _is_column_legend_table(process_steps) is False
