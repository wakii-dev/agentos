# ams-inc-11-1-aegis — Stage 1 done (S1-A: T-1 + T-2)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` (bản nháp 5) · Issue #2091 · nhánh `feat/ams-inc-11-1-aegis`
> Khuôn: commit `da77758c7` (INC-08.1 → ict-order-read), lc-rsa-order-invoice-read (test defs mới nhất).
> Không commit, không push. Không sửa pack W1/W2, overlay, draft, `dwf-tool-bindings.json`, lc-payment-read, engine.

## Files changed

| File | Thay đổi |
|---|---|
| `docs/specs/_tools/dwf_catalog.py` | + dòng server `vac-order-read` (long_chau, lc-sso-user tenant lc, tool `getVaccineOrderByTicket`, R, L0), sau `lc-voucher-read` |
| `docs/specs/_tools/dwf_server_notes.py` | + note `vac-order-read` |
| `tools/mcp_mock/fixtures/vac-order-read.json` | mới |
| `infra/eks/mcp-mocks.yaml` | + Deployment/Service `mcp-mock-vac-order-read` (sau lc-loyalty-point-read, nhãn `mcp-transport: aegis`, args `--server vac-order-read`) + tên trong danh sách ở header |
| `services/runtime/workforce_seed/packs/library-vac-sales.json` | mới, `pack_version` 1.0.0, 1 skill |
| `services/runtime/workforce_seed/packs/sync/manifest.json` | + `library-vac-sales` (cuối `libraries`) |
| `services/tests/test_vac_sales_library_defs.py` | mới, 10 test |
| `services/tests/test_mcp_catalog_aegis.py` | + `test_vac_order_read_mock_publishes_the_aegis_wire` |
| `services/tests/test_mcp_mock_catalog.py` | + `vac-order-read` trong tập `outside` |
| `services/tests/test_mcp_conformance_checker.py` | + `vac-order-read` trong tập `assert not {...} & keys` |

## Contract (nguồn: aegis `origin/main:kong-routes/apis/vac-rsa-be-v2/tools.yaml` + `openapi.yaml`, đọc 2026-11-14)

- Wire: `mcp_path /mcp/vac-order-read`, `annotations/output_schema/structured_content: false`.
- Input: `orderCode` (string, path), `ticketCode` (string, query); cả hai required; `additionalProperties: false`.
- Output: object phẳng, `required: []`, mọi trường `[T, "null"]`, theo thứ tự select:
  `orderCode` s, `orderStatus` number, `orderStatusName` s, `orderType` s, `isCompleted` bool, `totalBill` n, `total` n,
  `payment` n, `totalDeposit` n, `paymentRequestCode` s, `depositedAmount` n, `remainingAmount` n, `totalBillAfterVoucher` n,
  `orderPayments[]` {paymentCode s, paymentAmount n, paymentType n, paymentStatus n, paymentDate s, totalBillBase n},
  `paymentMethods[]` {type n, paymentMethod s, amount n, dateOfPayment s}, `lines[]` {itemCode s, itemName s, quantity, price,
  total, totalBill, vaccinatedNowTotal, preOrderTotal, preOrderQuantity: n}.
- Lệch DTO có chủ đích duy nhất: `paymentMethods[].dateOfPayment` DTO khai `object` (Date của NestJS, không có kiểu JSON) ⇒ khai `string|null` (ghi trong `_comment` fixture và comment test).
- Kiểu dùng `number` đúng DTO (không `integer` như ict-order-read).
- Skill `mcp_vac_order_read_get_vaccine_order_by_ticket@1.0.0`: `order_code`→`orderCode`, `ticket_code`→`ticketCode`, credential required, L0, fetch, `library_key mcp:vac-order-read.getVaccineOrderByTicket`.
- **Lệch brief:** `verified_against: null` (không phải ngày). Lý do: spec T-A ghi chưa gọi tools/call thật; khuôn mới nhất (lc-rsa-order-invoice-read) để null tới lượt trả lời thật đầu tiên trên CI. Ghi ngày khi T-A xong.

## Fixture records (`fixture_by_argument: ["orderCode", "ticketCode"]`, khoá `orderCode|ticketCode`, không khoá chỉ-mã-đơn)

| Khoá | Ca | Mã thanh toán |
|---|---|---|
| `VAC-MOCK-1101\|TK-MOCK-1101` | (a) 1 mã chưa trả, payment 500000, depositedAmount 0, remainingAmount 500000 | `PC-MOCK-1101` (status 1) |
| `VAC-MOCK-1102\|TK-MOCK-1102` | (b) 1 mã đã trả, remainingAmount 0, isCompleted true | `PC-MOCK-1102` (status 2) |
| `VAC-MOCK-1103\|TK-MOCK-1103` | (c) 2 mã: đợt 1 đã trả 500000, đợt 2 mở 1000000 | `PC-MOCK-1131` (2), `PC-MOCK-1132` (1) |
| `VAC-MOCK-1104\|TK-MOCK-1104` | (d) không có `orderPayments` (khoá vắng) | — |
| `VAC-MOCK-1105\|TK-MOCK-1105` | (e) cặp không có ⇒ `{}` | — |
| `VAC-MOCK-1106\|TK-MOCK-1106` | (f) 1 mã chưa trả, `remainingAmount` vắng | `PC-MOCK-1106` (1) |
| default (cặp khác) | `VAC-MOCK-1100`, đã trả, đủ mọi khoá (contract trial) | `PC-MOCK-1100` (2) |

`paymentStatus` 1 = mở / 2 = đã trả chỉ là quy ước mock (nghĩa thật: OQ-2). `PC-MOCK-11xx` chưa có trong `lc-payment-read.json` (stage golden thêm). `paymentRequestCode` = `PR-MOCK-<n>`.

## Tests (local, `--noconftest`, không PG)

- `ruff check` 6 file .py đã đổi: All checks passed.
- Exit gate 4 file: **544 passed, 15 errors**. 15 error = fixture `pg_conn` không có khi `--noconftest` (test PG trong `test_mcp_catalog_aegis.py`). Clean `origin/ci` (d62fceb0, worktree tạm, đã gỡ): 530 passed, 15 errors, **danh sách error giống hệt** (diff rỗng).
- `test_vac_sales_library_defs.py`: 10 passed. Đổi `orderStatus` sang `integer` ⇒ 1 failed (`…aegis_select_with_dto_types`); đổi `orderPayments[].paymentStatus` sang `string` ⇒ 5 failed. Đã khôi phục fixture (cmp khớp).
- `python scripts/pack_lint.py …/library-vac-sales.json`: OK 0 finding.
- Test liên quan đã chạy thêm: 3 FAILED.
  - `test_dwf_gate_identity.py::test_gateway_policy_admits_the_service_identity_on_owner_targets_only` (inside) và `test_kind_aegis_egress.py::test_the_kind_api_may_dial_every_aegis_server_a_pack_seeds` (thiếu Service `mcp-mock-lc-payment-read`, #2092): **đỏ sẵn trên origin/ci** (đã chạy).
  - `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current`: **do nhánh này** (catalog có server mới ⇒ `docs/integrations/mcp-tool-contracts.html` cũ); xanh trên origin/ci. Sinh lại ở Stage 4 (cùng `mcp-requirements.{html,xlsx}`), theo kế hoạch.
- Chưa kiểm: pytest PG (`scripts/test-eks.sh`) — tạm miễn G13 (local-overrides), chạy ở chốt chặn trước MR.
