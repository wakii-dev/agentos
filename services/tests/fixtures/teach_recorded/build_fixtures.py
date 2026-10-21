"""Regenerate the SYNTHETIC teach_recorded fixtures + their expected outputs (T-0 / AD-1).

    .venv/bin/python services/tests/fixtures/teach_recorded/build_fixtures.py

Deterministic: seeded PRNG, fixed xlsx zip timestamps/core-props → byte-identical files on
every run (the exit gate compares sha256). Source rows live in ``_synth.py``.

The expected numbers are computed here with PLAIN pandas — independently of the runtime
ops (``services/runtime/operations``) — so a golden built from them actually tests the ops.
Inputs are read back through ``services/runtime/csv_io`` (the one reader the run uses), so
the expectation starts from the same frame the workflow sees. ``rules.md`` (both sets) is
rendered from the RULES tables below with the row counts this script measured.
"""
from __future__ import annotations

import io
import json
import random
import re
import sys
import zipfile
from pathlib import Path

import openpyxl
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))  # repo root → services.runtime.csv_io
sys.path.insert(0, str(HERE))
import _synth as S  # noqa: E402
from services.runtime.csv_io import read_csv_robust, read_excel_robust  # noqa: E402

FIXED_ZIP_TIME = (2026, 10, 1, 0, 0, 0)
FIXED_PROP_TIME = "2026-10-01T00:00:00Z"
TOLERANCE = 1000  # VND — rule R-reconcile
KEY = ["Ký hiệu HĐ", "Số hóa đơn"]
AMOUNT = "Tổng tiền thanh toán"


# ── deterministic writers ────────────────────────────────────────────────────────
def _write_xlsx(path: Path, sheet: str, title_rows: list[str], header: list, rows: list) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for t in title_rows:
        ws.append([t] if t else [])
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    out = io.BytesIO()
    with zipfile.ZipFile(buf) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*",
                              rb"\g<1>" + FIXED_PROP_TIME.encode(), data)
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            dst.writestr(zi, data)
    path.write_bytes(out.getvalue())


def _write_csv(path: Path, header: list, rows: list, *, encoding: str, sep: str) -> None:
    pd.DataFrame(rows, columns=header).to_csv(
        path, sep=sep, index=False, encoding=encoding, lineterminator="\n")


def _frame_csv(path: Path, df: pd.DataFrame) -> None:
    df.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")


# ── independent normalisation (mirrors the documented normalizer semantics) ────────
def _strip_upper(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip().str.upper()


def _strip_zeros(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip().str.lstrip("0")


def _changed(before: pd.Series, after: pd.Series) -> int:
    return int((before.astype("string") != after.astype("string")).sum())


# ── set 1: e-invoice exports × BI sales detail ─────────────────────────────────
RULES_MAIN = [
    ("E1", "Gộp 3 file hoá đơn của 3 chi nhánh thành một bảng.", "merge",
     {"mode": "concat", "expected_parts": 3}),
    ("E2", "Bỏ các hoá đơn đã huỷ (cột \"Trạng thái hóa đơn\" có chữ \"hủy\", không phân biệt hoa thường).",
     "transform", {"rules": [{"type": "drop_rows", "match": "all", "conditions": [
         {"column": "Trạng thái hóa đơn", "op": "contains", "value": "hủy", "ci": True}]}]}),
    ("E3", "Chuẩn hoá khoá: ký hiệu bỏ khoảng trắng + viết hoa; số hoá đơn bỏ khoảng trắng + bỏ số 0 đầu.",
     "transform", {"rules": [
         {"type": "normalize", "field": "Ký hiệu hóa đơn", "ops": ["strip", "upper"]},
         {"type": "normalize", "field": "Số hóa đơn", "ops": ["strip", "lstrip_zeros"]}]}),
    ("E4", "Hoá đơn xuất trùng (cùng mẫu số + ký hiệu + số) chỉ giữ dòng đầu.", "transform",
     {"rules": [{"type": "dedupe", "strategy": "keep_first",
                 "key": ["Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn"]}]}),
    ("E5", "Tạo cột \"Ký hiệu HĐ\" = mẫu số ghép ký hiệu (khớp cách BI ghi).", "derive_column",
     {"derivations": [{"as": "Ký hiệu HĐ",
                       "expr": "str(col['Ký hiệu mẫu số']) + col['Ký hiệu hóa đơn']"}]}),
    ("B1", "Chỉ giữ đơn \"Bán lẻ\" (bỏ trả hàng, đặt cọc chưa xuất hoá đơn).", "transform",
     {"rules": [{"type": "keep_rows", "match": "all", "conditions": [
         {"column": "Loại Đơn Hàng", "op": "==", "value": "Bán lẻ"}]}]}),
    ("B2", "Chuẩn hoá khoá BI như bên hoá đơn và đổi tên \"Số Hóa Đơn Đỏ\" → \"Số hóa đơn\".",
     "transform", {"rules": [
         {"type": "normalize", "field": "Ký hiệu HĐ", "ops": ["strip", "upper"]},
         {"type": "normalize", "field": "Số Hóa Đơn Đỏ", "ops": ["strip", "lstrip_zeros"]},
         {"type": "rename", "map": {"Số Hóa Đơn Đỏ": "Số hóa đơn"}}]}),
    ("B3", "Một hoá đơn tách nhiều dòng BI ⇒ cộng \"Thành Tiền\" theo ký hiệu + số.", "aggregate",
     {"group_by": KEY, "aggregations": [{"field": "Thành Tiền", "func": "sum", "as": AMOUNT}]}),
    ("R1", "Khớp 1-1 hoá đơn ↔ BI theo ký hiệu + số; lệch tổng tiền quá 1.000đ là \"lệch\".",
     "reconcile", {"key": KEY, "key_normalize": ["strip", "upper", "strip_leading_zeros"],
                   "compare_fields": [AMOUNT], "tolerance": TOLERANCE, "on_mismatch": "flag"}),
]


def _reconcile(left: pd.DataFrame, right: pd.DataFrame, key: list[str], field: str,
               tol: float) -> pd.DataFrame:
    m = left[key + [field]].merge(right[key + [field]], on=key, how="outer",
                                  suffixes=("_left", "_right"), indicator=True)
    lv = pd.to_numeric(m[f"{field}_left"], errors="coerce")
    rv = pd.to_numeric(m[f"{field}_right"], errors="coerce")
    status = pd.Series("match", index=m.index)
    status[(lv - rv).abs() > tol] = "mismatch"
    status[m["_merge"] == "left_only"] = "missing_right"
    status[m["_merge"] == "right_only"] = "missing_left"
    m["_match"] = status
    # fixture amounts/quantities are whole numbers — keep them integral (nullable) in the CSV
    m[f"{field}_left"], m[f"{field}_right"] = lv.astype("Int64"), rv.astype("Int64")
    return m.drop(columns="_merge").sort_values(key).reset_index(drop=True)


def build_main(rng: random.Random) -> dict:
    einv = S.einvoice_rows(rng)
    titles = ["BẢNG KÊ HÓA ĐƠN ĐIỆN TỬ — EXPORT (DỮ LIỆU TỔNG HỢP)",
              f"Kỳ báo cáo: {S.PERIOD}", "Xuất bởi: Cổng hoá đơn (mô phỏng)", "", ""]
    for code, _series, city, _n in S.BRANCHES:
        _write_xlsx(HERE / f"einvoice_{code}.xlsx", "Hóa đơn điện tử",
                    titles[:2] + [f"Chi nhánh: {city}"] + titles[3:], S.EINVOICE_HEADER,
                    einv[code])
    _write_csv(HERE / "bi_sales_detail.csv", S.BI_HEADER, S.bi_rows(rng, einv),
               encoding="utf-16", sep="\t")

    parts = [read_excel_robust(HERE / f"einvoice_{c}.xlsx") for c, *_ in S.BRANCHES]
    counts: dict[str, dict] = {}
    e = pd.concat(parts, ignore_index=True)
    counts["E1"] = {"parts": [len(p) for p in parts], "rows_out": len(e)}
    cancel = e["Trạng thái hóa đơn"].astype("string").str.contains("hủy", case=False)
    counts["E2"] = {"rows_in": len(e), "rows_removed": int(cancel.sum())}
    e = e[~cancel].reset_index(drop=True)
    counts["E2"]["rows_out"] = len(e)
    sym, num = _strip_upper(e["Ký hiệu hóa đơn"]), _strip_zeros(e["Số hóa đơn"])
    counts["E3"] = {"cells_changed": _changed(e["Ký hiệu hóa đơn"], sym)
                    + _changed(e["Số hóa đơn"], num), "rows_out": len(e)}
    e["Ký hiệu hóa đơn"], e["Số hóa đơn"] = sym, num
    before = len(e)
    e = e.drop_duplicates(["Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn"]).reset_index(drop=True)
    counts["E4"] = {"rows_in": before, "rows_removed": before - len(e), "rows_out": len(e)}
    e["Ký hiệu HĐ"] = e["Ký hiệu mẫu số"].astype("string") + e["Ký hiệu hóa đơn"]
    counts["E5"] = {"rows_written": len(e), "rows_out": len(e)}

    b = read_csv_robust(HERE / "bi_sales_detail.csv", dtype=str)
    keep = b["Loại Đơn Hàng"] == "Bán lẻ"
    counts["B1"] = {"rows_in": len(b), "rows_removed": int((~keep).sum()), "rows_out": int(keep.sum())}
    b = b[keep].reset_index(drop=True)
    sym, num = _strip_upper(b["Ký hiệu HĐ"]), _strip_zeros(b["Số Hóa Đơn Đỏ"])
    counts["B2"] = {"cells_changed": _changed(b["Ký hiệu HĐ"], sym)
                    + _changed(b["Số Hóa Đơn Đỏ"], num), "rows_out": len(b)}
    b["Ký hiệu HĐ"], b["Số hóa đơn"] = sym, num
    b["Thành Tiền"] = pd.to_numeric(b["Thành Tiền"])
    agg = (b.groupby(KEY, sort=True)["Thành Tiền"].sum().rename(AMOUNT).reset_index())
    counts["B3"] = {"rows_in": len(b), "rows_out": len(agg), "groups_merged": len(b) - len(agg)}

    res = _reconcile(e, agg, KEY, AMOUNT, TOLERANCE)
    by = res["_match"].value_counts().to_dict()
    counts["R1"] = {"rows_out": len(res), **{k: int(by.get(k, 0)) for k in
                                             ("match", "mismatch", "missing_right", "missing_left")}}
    exp = HERE / "expected"
    exp.mkdir(exist_ok=True)
    _frame_csv(exp / "einvoice_prepared.csv", e[KEY + [AMOUNT, "Trạng thái hóa đơn"]])
    _frame_csv(exp / "bi_prepared.csv", agg)
    _frame_csv(exp / "reconcile_result.csv", res)
    return counts


# ── set 2 (R-17 second domain): warehouse stock exports × stock ledger ─────────────
WKEY = ["Mã kho", "Mã hàng"]
RULES_WAREHOUSE = [
    ("W1", "Gộp 3 file tồn kho của 3 kho thành một bảng.", "merge",
     {"mode": "concat", "expected_parts": 3}),
    ("W2", "Bỏ mặt hàng \"Ngừng kinh doanh\".", "transform",
     {"rules": [{"type": "drop_rows", "match": "all", "conditions": [
         {"column": "Trạng thái", "op": "contains", "value": "ngừng", "ci": True}]}]}),
    ("W3", "Chuẩn hoá mã hàng: bỏ khoảng trắng, viết hoa.", "transform",
     {"rules": [{"type": "normalize", "field": "Mã hàng", "ops": ["strip", "upper"]}]}),
    ("W4", "Một mặt hàng nằm ở nhiều vị trí ⇒ cộng số lượng theo kho + mã hàng.", "aggregate",
     {"group_by": WKEY, "aggregations": [
         {"field": "Số lượng tồn", "func": "sum", "as": "Số lượng"}]}),
    ("L1", "Sổ kho: đổi tên \"Tồn sổ sách\" → \"Số lượng\".", "transform",
     {"rules": [{"type": "rename", "map": {"Tồn sổ sách": "Số lượng"}}]}),
    ("W5", "Khớp tồn thực tế ↔ sổ kho theo kho + mã hàng; lệch bất kỳ là \"lệch\".", "reconcile",
     {"key": WKEY, "key_normalize": ["strip", "upper"], "compare_fields": ["Số lượng"],
      "tolerance": 0, "on_mismatch": "flag"}),
]


def build_warehouse(rng: random.Random) -> dict:
    root = HERE / "generic_warehouse"
    (root / "expected").mkdir(parents=True, exist_ok=True)
    stock = S.stock_rows(rng)
    for code, _wh, _n in S.WAREHOUSES:
        _write_xlsx(root / f"stock_{code}.xlsx", "Tồn kho", [], S.STOCK_HEADER, stock[code])
    _write_csv(root / "stock_ledger.csv", S.LEDGER_HEADER, S.ledger_rows(stock),
               encoding="utf-8", sep=",")

    parts = [read_excel_robust(root / f"stock_{c}.xlsx") for c, *_ in S.WAREHOUSES]
    counts: dict[str, dict] = {}
    w = pd.concat(parts, ignore_index=True)
    counts["W1"] = {"parts": [len(p) for p in parts], "rows_out": len(w)}
    stop = w["Trạng thái"].astype("string").str.contains("ngừng", case=False)
    counts["W2"] = {"rows_in": len(w), "rows_removed": int(stop.sum()), "rows_out": int((~stop).sum())}
    w = w[~stop].reset_index(drop=True)
    item = _strip_upper(w["Mã hàng"])
    counts["W3"] = {"cells_changed": _changed(w["Mã hàng"], item), "rows_out": len(w)}
    w["Mã hàng"] = item
    agg = w.groupby(WKEY, sort=True)["Số lượng tồn"].sum().rename("Số lượng").reset_index()
    counts["W4"] = {"rows_in": len(w), "rows_out": len(agg), "groups_merged": len(w) - len(agg)}
    led = read_csv_robust(root / "stock_ledger.csv").rename(columns={"Tồn sổ sách": "Số lượng"})
    counts["L1"] = {"rows_out": len(led)}
    led["Mã hàng"] = _strip_upper(led["Mã hàng"])
    res = _reconcile(agg, led, WKEY, "Số lượng", 0)
    by = res["_match"].value_counts().to_dict()
    counts["W5"] = {"rows_out": len(res), **{k: int(by.get(k, 0)) for k in
                                             ("match", "mismatch", "missing_right", "missing_left")}}
    _frame_csv(root / "expected" / "stock_prepared.csv", agg)
    _frame_csv(root / "expected" / "reconcile_result.csv", res)
    return counts


# ── rules.md + summary ────────────────────────────────────────────────────────────
def _effect(c: dict) -> str:
    if "match" in c:
        return (f"{c['rows_out']} dòng: khớp {c['match']} · lệch {c['mismatch']} · "
                f"chỉ bên trái {c['missing_right']} · chỉ bên phải {c['missing_left']}")
    if "parts" in c:
        return f"{' + '.join(map(str, c['parts']))} = {c['rows_out']} dòng"
    if "rows_removed" in c:
        return f"{c['rows_in']} → {c['rows_out']} dòng (bỏ {c['rows_removed']})"
    if "groups_merged" in c:
        return f"{c['rows_in']} → {c['rows_out']} dòng (gộp {c['groups_merged']})"
    if "cells_changed" in c:
        return f"{c['cells_changed']} ô đổi giá trị · {c['rows_out']} dòng"
    if "rows_written" in c:
        return f"ghi {c['rows_written']} dòng"
    return f"{c['rows_out']} dòng"


def _rules_md(title: str, intro: str, rules: list, counts: dict) -> str:
    lines = [f"# {title}", "", intro, "",
             "<!-- GENERATED by build_fixtures.py — do not edit by hand; rerun the script. -->",
             "", "| ID | Quy tắc (tiếng Việt) | Op | Ảnh hưởng trên fixture |", "|---|---|---|---|"]
    for rid, vi, op, _p in rules:
        lines.append(f"| {rid} | {vi} | `{op}` | {_effect(counts[rid])} |")
    lines += ["", "## Tham số op (dạng `services/runtime/operations`)", ""]
    for rid, _vi, op, params in rules:
        lines += [f"### {rid} · `{op}`", "", "```json",
                  json.dumps(params, ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def main() -> None:
    rng = random.Random(S.SEED)
    main_counts = build_main(rng)
    wh_counts = build_warehouse(random.Random(S.SEED + 1))
    (HERE / "rules.md").write_text(_rules_md(
        "Bảng quy tắc — hoá đơn 3 chi nhánh ↔ BI (TỔNG HỢP, T-0 tạm)",
        "Dữ liệu tổng hợp hoàn toàn (AD-1). Chuỗi: E1–E5 trên hoá đơn, B1–B3 trên BI, R1 khớp. "
        "\"Chỉ bên trái\" = `missing_right` (có hoá đơn, không có BI); \"chỉ bên phải\" = "
        "`missing_left`. Dung sai R1: lệch tuyệt đối > 1.000đ mới là lệch.",
        RULES_MAIN, main_counts), encoding="utf-8")
    (HERE / "generic_warehouse" / "rules.md").write_text(_rules_md(
        "Bảng quy tắc — tồn kho 3 kho ↔ sổ kho (miền thứ hai, R-17)",
        "Dữ liệu tổng hợp. Chuỗi W1–W4 trên file tồn kho, L1 trên sổ kho, W5 khớp (dung sai 0).",
        RULES_WAREHOUSE, wh_counts), encoding="utf-8")
    for path, counts in ((HERE / "expected" / "summary.json", main_counts),
                         (HERE / "generic_warehouse" / "expected" / "summary.json", wh_counts)):
        path.write_text(json.dumps(counts, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")


if __name__ == "__main__":
    main()
