"""Tests for ``services.runtime.ai._intake_full_validate.full_validate`` — §k / T-E11.

Spec: ``docs/specs/portal_v2/portal-v2-setup-from-data.html`` §(k) "Full Validation".

What these prove (rules.md §0 · rules.md §3 generic proof):
  * The engine runs the built workflow DETERMINISTICALLY on FULL frames (no LLM) and
    golden-diffs vs the FULL expected frame — reusing the SAME map_intake → build_from_mapped
    → run_chained_preview → compute_golden_diff path the sample verify uses.
  * TWO different-domain synthetic datasets (sales per-row derive; orders filter) flow
    through the SAME callable → generic, no per-case branch.
  * A DEEP special row (row 8 / last) that a sample-5 run would MISS is caught by the full
    run as a value mismatch.
  * Missing-row + extra-row cases map to the summary counts.
  * A no-stable-key case returns ``key_columns=None`` + a fail-loud issue (never a silent
    order-align, never a fabricated pass).
  * ``output_preview`` surfaces ≤10 REAL output rows.

Deterministic: frames built in-memory, definition built via the no-LLM map→build path,
NO DB, NO live LLM. Run: ``.venv\\Scripts\\python.exe -m pytest \
services/tests/test_intake_full_validate.py -q -o addopts=""``.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from services.runtime.ai._intake_full_validate import full_validate
from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake

TENANT = "fptshop"


# ── deterministic no-LLM definition builder ───────────────────────────────────────────


def _definition(intake: dict[str, Any], name: str) -> dict[str, Any]:
    """intake → map_intake → build_from_mapped → definition (the deterministic path, no LLM)."""
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    built = build_from_mapped(intake, mapped, tenant_id=TENANT, name=name)
    assert built.get("ok") is True, built.get("issues")
    return built["definition"]


# ── Dataset 1: SALES — per-row line amount (derive mul) ────────────────────────────────

_SALES_INTAKE = {
    "goal": "Tính thành tiền từng dòng bán hàng.",
    "sources": [
        {"name": "Bán hàng", "kind": "file", "auth": "none", "role": "input",
         "description": "File giao dịch bán hàng."},
        {"name": "Kết quả", "kind": "file", "auth": "none", "role": "output",
         "description": "Bảng thành tiền theo dòng."},
    ],
    "sessions": [],
    "transforms": [
        {"op": "derive",
         "params": {"as": "ThanhTien", "kind": "mul", "left": "SoLuong", "right": "DonGia"},
         "from_ref": "Bán hàng", "description": "Thành tiền = Số lượng × Đơn giá."},
    ],
    "output": [{"name": "Kết quả", "format": "xlsx", "description": "Bảng thành tiền",
                "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"]}],
    "schedule": {"mode": "manual"},
}


def _sales_input_frame(n: int) -> dict[str, "pd.DataFrame"]:
    rows = [
        {"MaSP": chr(ord("A") + i), "SoLuong": i + 1, "DonGia": 10}
        for i in range(n)
    ]
    # Frame key = the ingest skill id (== the source slug of "Bán hàng").
    return {"ban_hang": pd.DataFrame(rows)}


def _sales_expected_frame(n: int, *, deep_bad_row: int | None = None) -> "pd.DataFrame":
    rows = []
    for i in range(n):
        thanh_tien = (i + 1) * 10
        if deep_bad_row is not None and i == deep_bad_row:
            thanh_tien += 999  # a business special-case the plain formula does NOT capture
        rows.append({"MaSP": chr(ord("A") + i), "SoLuong": i + 1,
                     "DonGia": 10, "ThanhTien": thanh_tien})
    return pd.DataFrame(rows)


# ── Dataset 2: ORDERS — keep completed orders (filter, different op family) ────────────

_ORDERS_INTAKE = {
    "goal": "Lọc đơn đã hoàn thành.",
    "sources": [
        {"name": "Đơn hàng", "kind": "file", "auth": "none", "role": "input",
         "description": "Danh sách đơn hàng."},
        {"name": "Đơn hoàn thành", "kind": "file", "auth": "none", "role": "output",
         "description": "Các đơn đã hoàn thành."},
    ],
    "sessions": [],
    "transforms": [
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "TrangThai", "op": "==", "value": "Done"}]},
         "from_ref": "Đơn hàng", "description": "Chỉ giữ đơn có trạng thái Done."},
    ],
    "output": [{"name": "Đơn hoàn thành", "format": "xlsx", "description": "Đơn hoàn thành",
                "columns": ["MaDon", "TrangThai", "GiaTri"]}],
    "schedule": {"mode": "manual"},
}


# ── 1. SALES full match — summary + preview (dataset domain 1) ─────────────────────────


def test_sales_full_match_summary_and_preview():
    definition = _definition(_SALES_INTAKE, "Thành tiền")
    frames = _sales_input_frame(6)
    expected = _sales_expected_frame(6)

    res = full_validate(definition, frames, expected)

    s = res["summary"]
    assert s["input_rows"] == 6
    assert s["expected_rows"] == 6
    assert s["output_rows"] == 6
    assert s["matched_rows"] == 6
    assert s["mismatched_rows"] == 0
    assert s["missing_rows"] == 0
    assert s["extra_rows"] == 0
    assert s["match_pct"] == 1.0
    assert res["key_columns"] == ["MaSP"]
    assert res["mismatch_preview"] == []
    assert not res["issues"]
    # output_preview holds REAL output rows with the derived column.
    assert res["output_preview"][0]["ThanhTien"] == 10
    assert {"MaSP", "SoLuong", "DonGia", "ThanhTien"} <= set(res["output_preview"][0])


# ── 2. DEEP special row: sample-5 would miss, full catches the mismatch ────────────────


def test_deep_row_mismatch_caught_by_full_run():
    definition = _definition(_SALES_INTAKE, "Thành tiền")
    n = 8
    frames = _sales_input_frame(n)
    # Row index 7 (the 8th / last row) carries a business special-case the formula misses.
    expected = _sales_expected_frame(n, deep_bad_row=7)

    res = full_validate(definition, frames, expected)

    s = res["summary"]
    # A naive sample-5 run (rows A..E) would report 100%; the full run finds the deep row.
    assert s["matched_rows"] == n - 1
    assert s["mismatched_rows"] == 1
    assert s["missing_rows"] == 0
    assert s["extra_rows"] == 0
    assert s["match_pct"] == round((n - 1) / n, 4)
    # The surfaced mismatch is the DEEP row (MaSP "H"), on the ThanhTien column.
    differs = [m for m in res["mismatch_preview"] if m["bucket"] == "value_differs"]
    assert len(differs) == 1
    assert differs[0]["key"] == {"MaSP": "H"}
    assert differs[0]["col"] == "ThanhTien"
    assert differs[0]["expected"] == 8 * 10 + 999
    assert differs[0]["actual"] == 8 * 10


# ── 3. ORDERS filter — missing-row + extra-row (dataset domain 2) ──────────────────────


def test_orders_filter_missing_and_extra_rows():
    definition = _definition(_ORDERS_INTAKE, "Đơn hoàn thành")
    # Input: 8 orders; the filter keeps the 6 "Done" rows (D1,D3,D4,D6,D7,D8).
    frames = {"don_hang": pd.DataFrame([
        {"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
        {"MaDon": "D2", "TrangThai": "WIP", "GiaTri": 200},
        {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300},
        {"MaDon": "D4", "TrangThai": "Done", "GiaTri": 400},
        {"MaDon": "D5", "TrangThai": "WIP", "GiaTri": 500},
        {"MaDon": "D6", "TrangThai": "Done", "GiaTri": 600},
        {"MaDon": "D7", "TrangThai": "Done", "GiaTri": 700},
        {"MaDon": "D8", "TrangThai": "Done", "GiaTri": 800},
    ])}
    # Expected: D1,D3,D4,D6,D7 match; D9 is MISSING (in expected, not produced);
    # D8 is EXTRA (produced, not in expected).
    expected = pd.DataFrame([
        {"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
        {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300},
        {"MaDon": "D4", "TrangThai": "Done", "GiaTri": 400},
        {"MaDon": "D6", "TrangThai": "Done", "GiaTri": 600},
        {"MaDon": "D7", "TrangThai": "Done", "GiaTri": 700},
        {"MaDon": "D9", "TrangThai": "Done", "GiaTri": 900},
    ])

    res = full_validate(definition, frames, expected)

    s = res["summary"]
    assert s["input_rows"] == 8
    assert s["expected_rows"] == 6
    assert s["output_rows"] == 6
    assert s["matched_rows"] == 5
    assert s["mismatched_rows"] == 0
    assert s["missing_rows"] == 1
    assert s["extra_rows"] == 1
    assert s["match_pct"] == round(5 / 6, 4)
    assert res["key_columns"] == ["MaDon"]
    buckets = {m["bucket"] for m in res["mismatch_preview"]}
    assert {"missing", "extra"} <= buckets
    missing = [m for m in res["mismatch_preview"] if m["bucket"] == "missing"]
    extra = [m for m in res["mismatch_preview"] if m["bucket"] == "extra"]
    assert missing[0]["key"] == {"MaDon": "D9"}
    assert extra[0]["key"] == {"MaDon": "D8"}


# ── 4. No stable align key → key_columns=None + fail-loud issue ────────────────────────


def test_no_stable_key_returns_null_key_columns():
    definition = _definition(_SALES_INTAKE, "Thành tiền")
    frames = _sales_input_frame(4)
    # Expected frame whose columns are DISJOINT from the produced output → the golden's
    # inferred key ("KhongKhopKhoa", first expected col) is absent from the actual frame.
    expected = pd.DataFrame([
        {"KhongKhopKhoa": "x1", "GiaTriKhac": 1},
        {"KhongKhopKhoa": "x2", "GiaTriKhac": 2},
    ])

    res = full_validate(definition, frames, expected)

    assert res["key_columns"] is None
    assert any("cần chọn khóa để đối chiếu" in i for i in res["issues"])
    # Never a fabricated pass: counts stay at their fail-loud zero.
    assert res["summary"]["matched_rows"] == 0
    assert res["summary"]["match_pct"] == 0.0


# ── 5. output_preview capped at ≤10 REAL rows ──────────────────────────────────────────


def test_output_preview_capped_at_ten_rows():
    definition = _definition(_SALES_INTAKE, "Thành tiền")
    frames = _sales_input_frame(12)
    expected = _sales_expected_frame(12)

    res = full_validate(definition, frames, expected)

    assert res["summary"]["output_rows"] == 12
    assert len(res["output_preview"]) == 10
    assert res["summary"]["match_pct"] == 1.0


# ── 6. Fail-loud: empty expected / no input never fabricate a pass ─────────────────────


def test_empty_expected_and_no_input_fail_loud():
    definition = _definition(_SALES_INTAKE, "Thành tiền")

    empty = full_validate(definition, _sales_input_frame(3), pd.DataFrame())
    assert empty["summary"]["match_pct"] == 0.0
    assert empty["issues"]
    assert empty["key_columns"] is None

    no_input = full_validate(definition, {}, _sales_expected_frame(3))
    assert no_input["summary"]["match_pct"] == 0.0
    assert no_input["issues"]


# ── 7. PII in output_preview is masked (same redactor + intake policy) ─────────────────


def test_output_preview_redacts_pii_name():
    # A passthrough intake that keeps a customer-name column in the output.
    intake = {
        "goal": "Giữ nguyên danh sách.",
        "sources": [
            {"name": "Khach", "kind": "file", "auth": "none", "role": "input",
             "description": "Danh sách khách."},
            {"name": "Ket qua", "kind": "file", "auth": "none", "role": "output",
             "description": "Danh sách."},
        ],
        "sessions": [],
        "transforms": [
            {"op": "derive",
             "params": {"as": "Gap", "kind": "mul", "left": "SoLuong", "right": "SoLuong"},
             "from_ref": "Khach", "description": "Cột phụ."},
        ],
        "output": [{"name": "Ket qua", "format": "xlsx", "description": "Danh sách",
                    "columns": ["MaKH", "KhachHang", "SoLuong", "Gap"]}],
        "schedule": {"mode": "manual"},
    }
    definition = _definition(intake, "Danh sách")
    frames = {"khach": pd.DataFrame([
        {"MaKH": "K1", "KhachHang": "Nguyễn Văn An", "SoLuong": 2},
        {"MaKH": "K2", "KhachHang": "Trần Thị Bình", "SoLuong": 3},
    ])}
    expected = pd.DataFrame([
        {"MaKH": "K1", "KhachHang": "Nguyễn Văn An", "SoLuong": 2, "Gap": 4},
        {"MaKH": "K2", "KhachHang": "Trần Thị Bình", "SoLuong": 3, "Gap": 9},
    ])

    res = full_validate(definition, frames, expected)

    # The engine ran and produced output rows.
    assert res["summary"]["output_rows"] == 2
    if any("KhachHang" in row for row in res["output_preview"]):
        # If the customer-name column reaches the preview, its PII value MUST be masked.
        import json

        blob = json.dumps(res["output_preview"], ensure_ascii=False)
        assert "Nguyễn Văn An" not in blob
        assert "Trần Thị Bình" not in blob
