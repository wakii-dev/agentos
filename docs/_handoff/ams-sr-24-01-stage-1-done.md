# ams-sr-24-01 — Stage 1 done (pha 1: T-1, T-2, T-3; T-4 một phần)

> Spec `docs/specs/ams-sr-24-01.html` (approved 2026-11-17, `approve spec ams-sr-24-01`) · issue #2205 · branch `feat/2205-ams-sr-24-01` (worktree `tmp/wt-2205`).
> Khuôn: SR-22.3 stage 1 (`docs/_handoff/ams-sr-22-3-aegis-stage-1-done.md`): `mcp_lc_rsa_order_invoice_read_get_order_invoice` + `lc-rsa-order-invoice-read.json` + `mcp-mock-lc-rsa-order-invoice-read`.
> Nguồn hợp đồng: mã nguồn `be-rsa-v2-service` (máy dev) + gọi thử 3 API trên instance CI của `be-rsa-v2-service` (host nội bộ không ghi ở đây) ngày 2026-11-17 (chỉ đọc). Chưa có MR aegis (T-A): select là ĐỀ XUẤT.
> Đã commit và push lên nhánh `feat/2205-ams-sr-24-01` (commit `eeb19547`). Phạm vi sau bản 4 của spec: xem `docs/specs/ams-sr-24-01.html` (bỏ clear book).

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-lc.json` | pack 1.6.0 → **1.7.0**; thêm 1 dòng `_comment` + 2 định nghĩa mới ở cuối bằng nối văn bản (định nghĩa cũ giữ nguyên byte) |
| `tools/mcp_mock/fixtures/lc-inventory-read.json` | **mới** |
| `tools/mcp_mock/fixtures/lc-booking-read.json` | **mới** |
| `infra/eks/mcp-mocks.yaml` | 2 Deployment + 2 Service `mcp-mock-lc-inventory-read`, `mcp-mock-lc-booking-read` (sao từ `mcp-mock-lc-rsa-order-invoice-read`, nhãn `mcp-transport: aegis`); danh sách đầu file cập nhật; 72 → 76 tài liệu YAML |
| `docs/specs/_tools/dwf_catalog.py` | 2 dòng server (long_chau, R / L0) cùng dòng với các server LC — file vẫn 500 dòng |
| `docs/specs/_tools/dwf_server_notes.py` | 2 ghi chú |
| `services/tests/test_lc_inventory_booking_library_defs.py` | **mới** |
| `services/tests/test_lc_library_defs.py`, `test_lc_order_invoice_buyer_library_defs.py` | ghim `pack_version` 1.7.0 |
| `services/tests/test_lc_promotion_library_defs.py` | ghim 1.7.0; `keys[-3:]` → tìm theo vị trí + liền nhau (vì 1.7.0 nối sau) |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | tập server dạng aegis có thêm 2 server mới |
| `docs/specs/ams-sr-24-01.html` | tên kỹ năng thứ hai, quyết định tự chủ, kết quả gọi thử CI (OQ-1…OQ-5, OQ-8) |

Không chạm (để sang spec workflow): `dwf-tool-bindings.json` (khoá `<Workflow ID>#<TT>`, cần workflow + OQ-6), `docs/integrations/mcp-requirements.*`, `mcp-tool-contracts.html`, pack W1/W2.

## Kỹ năng (`1.0.0`, published, `fetch`, L0, credential `required`)

| skill_id | server · tool | input → argument |
|---|---|---|
| `mcp_lc_inventory_read_get_inventory_items_shops` | `lc-inventory-read` · `getInventoryItemsShops` | `shop_code` → `shopCode`, `sku` → `sku` (bản 4.8: một MSP, aegis#318; trước đó `sku_codes` mảng → `skuCodes`) |
| `mcp_lc_booking_read_get_booking_transaction_by_sku_whs_code` | `lc-booking-read` · `getBookingTransactionBySkuWhsCode` | `sku`, `shop_code` → `shopCode`, `from_date` → `fromDate`, `to_date` → `toDate`, `page_number` (int) → `pageNumber`, `page_size` (int) → `pageSize` |

Output của cả hai = `items` (array). Khoá item (thứ tự upstream, CI 2026-11-17):
- tồn kho: `sku, skuName, shopCode, whsCode, whsName, quantity, quantityOrder, quantityAvailable, quantityUnits[{unitCode, unitName, unitLevel, quanitityExchange, quantity, quantityOrder, quantityAvailable, slHangDiDuong}]`
- giao dịch book: `id, transNum, transName, transType, createdDate, sku, whsCode, whsName, quantity, quantityTrans, unitCode, unitName, unitCodeMinLevel, unitNameMinLevel, createdBy, quantityUnits[{unitCode, unitName, unitLevel, quantityExchange, quantity}]` — **không** `createdByName`, **không** `systemBook`, **không** trạng thái.

## Ghi chú hợp đồng cho stage sau (workflow)

- Mọi trường đều tuỳ chọn (`required: []`, kiểu có `null`).
- Tồn kho: dòng mà mọi số bằng 0 bị service bỏ ⇒ không có dòng của MSP = tồn và book bằng 0, không phải lỗi (R-3).
- `quantityAvailable = quantity − quantityOrder` ở mức dòng (đơn vị nhỏ nhất); test chốt cho mọi dòng mẫu.
- Giao dịch book: mới nhất trước; phân trang từ 1, không có tổng ⇒ đọc tới khi trang ngắn hơn `page_size`; `items` rỗng + tồn kho còn book = book mồ côi.
- Lỗi upstream = lỗi công cụ (mock 504), không bao giờ là danh sách rỗng.
- `whsCode` / `whsCodes` không đưa vào input (bỏ trống ⇒ mọi kho).
- Base URL mock cho stage sau: `http://mcp-mock-lc-inventory-read.agentos.svc.cluster.local:8000/mcp/lc-inventory-read`, `http://mcp-mock-lc-booking-read.agentos.svc.cluster.local:8000/mcp/lc-booking-read`.

## Ca mẫu (tổng hợp, shop không tồn tại)

| shop | tồn kho | giao dịch book |
|---|---|---|
| 99241 | book mồ côi: kho 99241010 `quantityOrder` 40, `quantityAvailable` 0; kho 99241020 không book | `[]` |
| 99242 | `[]` (sau khi clear) | `[]` |
| 99243 | có thể bán âm (−70) | 2 giao dịch: bán hàng (transType 1, mã đơn 23 số) + LCNB (transType 5) |
| 99249 | lỗi 504 | lỗi 504 |
| khác | mặc định 99240, đủ mọi khoá | mặc định 99240, đủ mọi khoá |

## Gate outputs

- **ruff** trên 8 file `.py` đã chạm: `All checks passed!`
- **pack_lint** `library-lc.json`: `ok: true`, `findings: []`.
- **check_pack_versions** `--base origin/ci`: rc 0.
- **secret scan** (`bash scripts/secret-scan.sh <16 file>`): lần đầu BLOCK=2 (hai mã đơn thật từ comment ticket trong `sr-24-01-api-collection.md`) ⇒ đã che; lần sau `BLOCK=0 WARN=0 INFO=0 CLEAN`. Tìm hai mã đó trong cả worktree: 0.
- **Offline pytest** (`--noconftest -o addopts=''`, venv `tmp/venv-2205`, Python 3.12.10): file mới + 11 file liên quan (`test_lc_*` ×7, `test_mcp_mock_catalog`, `test_mcp_conformance_checker`, `test_mcp_catalog_aegis`, `test_kind_aegis_egress`, `test_dwf_library_defs`):
  - Nhánh: **723 passed, 1 failed, 1 skipped, 20 errors**.
  - 20 errors = fixture PG (`pg_conn`, `pg_store`) — cần EKS.
  - 1 failed = `test_lc_library_defs.py::test_every_canned_history_answer_carries_the_four_new_keys`, **đỏ sẵn**: cùng test đỏ trên worktree sạch `origin/ci` 6803ba6b (`1 failed, 357 passed` với `test_lc_library_defs` + `test_mcp_mock_catalog`). Nhánh không thêm lỗi mới.
  - Lần chạy đầu có thêm `test_fixture_data_has_no_pii_shapes[lc-booking-read]` đỏ (mã LCNB mẫu có dãy 14 chữ số) ⇒ đổi thành `TR-MOCK-2403-LCNB`, đã xanh.
- **EKS PG run: chưa chạy** (máy chưa có `kubectl` / context `eks-agentos-dev`). Lệnh để chạy lại:
  ```
  bash scripts/test-eks.sh services/tests/test_lc_inventory_booking_library_defs.py services/tests/test_lc_library_defs.py services/tests/test_lc_promotion_library_defs.py services/tests/test_lc_order_invoice_buyer_library_defs.py services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_conformance_checker.py services/tests/test_mcp_catalog_aegis.py services/tests/test_dwf_library_defs.py -n 4 -ra
  ```

## Not verified

- Câu trả lời thật qua AgentOS (`verified_against` null) — cần MR aegis (T-A).
- Select của aegis (đề xuất, team aegis chốt) và cách xác thực (OQ-8).
- Dạng `transNum` trên dữ liệu thật (CI trả UUID 36 ký tự với đơn bán; ticket có mã đơn 23 số — OQ-1).
- Pod mock trên EKS: chưa deploy.
