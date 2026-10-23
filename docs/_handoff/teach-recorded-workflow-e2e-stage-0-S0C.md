# teach-recorded-workflow-e2e — Stage 0 · S0-C (T-0 under AD-1)

Status: **T-0 🟡**. A synthetic fixture set is in place. Real de-identified files from B
will replace it. Nothing is committed.

## Files (all new, inside `services/tests/fixtures/teach_recorded/**` only)
- `_synth.py`: the row generator. It is pure data with seed 20261021, and all codes are `SYN-…`.
- `build_fixtures.py`: writes the files and computes the expected outputs **independently**
  with plain pandas, reading through `services/runtime/csv_io` (`read_excel_robust`,
  `read_csv_robust`). It also renders both `rules.md` files.
- `einvoice_branch_{a,b,c}.xlsx`: sheet "Hóa đơn điện tử", 3 title rows + 2 blank rows,
  header at row 6. The columns are the same 19 as `sample_data/CQT_File1_HDDT.xlsx`: STT …
  Số hóa đơn, Ngày lập, MST người bán … Tổng tiền thanh toán, …, Trạng thái hóa đơn, Kết quả
  kiểm tra. Rows: 41 / 35 / 29.
- `bi_sales_detail.csv`: UTF-16 LE, TAB-separated, 112 rows. The 11 BI columns are
  Tỉnh/Thành Phố, Ký hiệu HĐ, Số Hóa Đơn Đỏ (8-digit zero-padded), Số Đơn Hàng, Số đơn hàng
  RSA, Số chứng từ trả hàng, Ngày Cập Nhật Doanh Thu, Loại Đơn Hàng (Bán lẻ / Trả hàng /
  Đặt cọc), Doanh Số Thực, VAT, Thành Tiền.
- `rules.md`, `expected/{summary.json, einvoice_prepared.csv, bi_prepared.csv, reconcile_result.csv}`.
- `generic_warehouse/`: `stock_wh_{north,central,south}.xlsx` (header at row 1; Mã kho, Mã
  hàng, Tên hàng, ĐVT, Vị trí, Số lượng tồn, Trạng thái), `stock_ledger.csv` (UTF-8, comma;
  Mã kho, Mã hàng, Tên hàng, Tồn sổ sách), `rules.md`, `expected/{summary.json,
  stock_prepared.csv, reconcile_result.csv}`.
- `README.md`: states the data is synthetic, how to regenerate it, and that B's files replace it.

## Rule table (R-9) — op vocabulary checked against `services/runtime/operations/*`
| ID | Rule | Op | Effect on fixture |
|---|---|---|---|
| E1 | concat the 3 branch files | merge `{mode: concat, expected_parts: 3}` | 41+35+29 = 105 |
| E2 | drop cancelled (contains "hủy", ci) | transform drop_rows `conditions` | 105 → 99 (−6) |
| E3 | normalize keys (series strip+upper; no. strip+lstrip_zeros) | transform normalize | 8 cells changed |
| E4 | dedupe on form + series + no. | transform dedupe keep_first | 99 → 96 (−3) |
| E5 | `Ký hiệu HĐ` = form + series | derive_column `str(col['Ký hiệu mẫu số']) + col['Ký hiệu hóa đơn']` | 96 written |
| B1 | keep `Loại Đơn Hàng == Bán lẻ` | transform keep_rows | 112 → 105 (−7) |
| B2 | normalize BI keys + rename Số Hóa Đơn Đỏ→Số hóa đơn | transform normalize + rename | 108 cells changed |
| B3 | sum split lines | aggregate group_by key, sum Thành Tiền as Tổng tiền thanh toán | 105 → 101 |
| R1 | reconcile key [Ký hiệu HĐ, Số hóa đơn], key_normalize [strip, upper, strip_leading_zeros], tolerance 1000 | reconcile | 105 rows |

**Expected reconcile (main):** match **88** · mismatch **4** · only e-invoice
(`missing_right`) **4** · only BI (`missing_left`) **9** (6 cancelled + 3 BI-only). The
mismatches are deltas of 1001, 50000, −120000 and 2000000. Within-tolerance deltas of 500,
1000 (boundary) and −300 count as match.

**Generic warehouse (R-17):** W1 concat 32+27+36 = 95 → W2 drop "Ngừng kinh doanh" 89 (−6)
→ W3 normalize Mã hàng (9 cells) → W4 aggregate per (Mã kho, Mã hàng) 84 (−5) · L1 rename
ledger (91 rows) → W5 reconcile with tolerance 0. Result: match **79** · mismatch **3** ·
stock-only **2** · ledger-only **9**.

## Verification (run in this stage)
- Determinism: built twice, `shasum -a 256` over all 19 files → `diff` empty, **IDENTICAL**.
- Cross-check against the REAL ops: a scratch script ran `merge/transform/derive_column/aggregate/reconcile`
  with the exact `rules.md` params on the fixture. Main gave 96 / 101 and
  `{match 88, missing_left 9, missing_right 4, mismatch 4}`. Warehouse gave 84 / 91 and
  `{79, 9, 3, 2}`. Key and `_match` are **identical** to `expected/reconcile_result.csv` for both sets.
- `bash scripts/secret-scan.sh <all fixture files>` → BLOCK=0 WARN=0 INFO=0 **CLEAN**. The
  decoded UTF-16 CSV and xlsx contents were also scanned from a non-whitelisted scratch path:
  CLEAN, with no 9–12 digit runs.
- `ruff check` passes on both .py files (E501 is ignored by repo config). LOC is 192 / 296.

## Decisions / notes for later stages
- The `_match` vocabulary is the op's own: `match` / `mismatch` / `missing_right` (= only_left) /
  `missing_left` (= only_right). The spec's "khớp / lệch / chỉ một bên" maps onto it.
- `read_excel_robust` turns padded text such as `"0000003 "` in an xlsx cell into int 3. The
  zero-padding anomaly therefore really bites on the BI side (CSV read as `dtype=str`).
- Reconcile output keys are the normalized values: `1C26TAA` and `12`, unpadded.
- Versions: pandas 2.3.3 in .venv (3.0.6 is latest; not upgraded, out of scope) and openpyxl
  3.1.5 (latest). Context7 was not needed because no new library API is used. `unverified`
  N/A.

## Debt (for the orchestrator's ledger)
- None new. T-0 stays 🟡 until B supplies real files. OQ-10 (BI system, period) is still open.

## Requests to other owners
- None.
