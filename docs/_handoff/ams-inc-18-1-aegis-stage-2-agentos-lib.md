# ams-inc-18-1-aegis — Stage 2 (AgentOS): thư viện + mock `ict-pos-order-read`

> Spec `docs/specs/ams-inc-18-1-aegis.html` (bản nháp 9) · T-3 phần AgentOS · Issue #2307 ·
> nhánh `feat/2307-ams-inc-18-1-aegis` (base HEAD 85118346). Chưa commit / push. Không làm pack W4 / W1 (stage 3).

## Kết quả

- Định nghĩa thư viện **`mcp_ict_pos_order_read_get_pos_order_status@1.0.0`** (published, L0, credential
  required, `mcp_server` `ict-pos-order-read`, tool `getPosOrderStatus`, library_key
  `mcp:ict-pos-order-read.getPosOrderStatus`) trong pack MỚI **`library-ict-pos-order@1.0.0`**
  (ho_shared fptshop + long_chau, như `library-ict-product`). Pack riêng vì là upstream khác (service DB POS),
  và để không đụng `library-ict-sales.json` mà #2302 nâng lên 1.8.0.
- Input: `order_code` (bắt buộc) → `orderCode`; `shop_code`, `created_after` (tuỳ chọn, vắng ⇒ không gửi) → cùng tên.
- Output (khai trong spec): `found, target, sync_rows, sync_completed_at, pos, doc_entry_present`.
- **on_tool_error: KHÔNG có** — spec không nói degrade; giữ như `mcp_ict_order_read_get_order_by_order_code`
  (đọc nghiệp vụ chính của bước 4.3 ⇒ lỗi 422 / 502 / 503 / 504 đi nhánh lookup_error của workflow, không âm thầm
  degrade). Nếu stage 3 cần đọc mềm ⇒ thêm version MỚI (1.1.0) có `on_tool_error: degrade`, không sửa 1.0.0.

## Nguồn contract

1. `agentos-mcps-wt-pos-order/servers/ict-pos-order/openapi.json` **chưa có** ⇒ lấy theo spec R-5 + model trả lời
   thật của service đang làm: `src/ict_pos_order/schemas.py` (`StatusAnswer`, `SyncRow`, `PosState`) và
   `lookup.py` (`NOT_FOUND`, `pos_state`, `POS_STATUS_LABELS`, `choose_row`), lỗi theo `errors.py`.
2. aegis `aegis-wt-pos-order/kong-routes/apis/ict-pos-order/tools.yaml` (điều phối báo sau): args
   `orderCode` (path), `shop_code`, `created_after` (query) — khớp; `response.select` = đúng allowlist R-5.
   **Lưu ý gjson:** service trả `pos: null` ⇒ qua aegis thành `pos: {}`. Fixture case found false dùng `pos: {}`;
   output_schema `pos` nhận cả `{}` lẫn null. **Pack stage 3 phải xét `pos.doc_status` rỗng / `found`, KHÔNG xét
   `pos == null`** (đã ghi trong `_comment` fixture, mission định nghĩa, `_comment` pack).

## Mock `tools/mcp_mock/fixtures/ict-pos-order-read.json`

Wire aegis (`/mcp/ict-pos-order-read`, không annotations / outputSchema), `fixture_by_argument: orderCode`.
Mã đơn tổng hợp `ICTMOCKPOSORDER18NNNN` (21 ký tự chữ-số, khớp `^[A-Za-z0-9]{20,32}$`, dãy số dài nhất 6),
shop `11201`, target `hni`. Mọi trường đủ (không cắt).

| Mã (đuôi) | Trả lời | Dùng cho golden (R-6) |
|---|---|---|
| 0001 (= default) | 1 dòng 4, POS F, ordr | (1) RSA 4 ↔ F khớp |
| 0002 | found false, `pos: {}` | (2) POS chưa nhận đơn |
| 0003 | dòng 4 + dòng 6 (mới nhất trước), POS F; sync_completed_at = dòng 4 | (3) |
| 0004 | chỉ dòng 6, POS D, sync_completed_at null | (4) khi RSA 4 ⇒ lệch |
| 0005 / 0006 | dòng 4, POS T / W | (5), (14) — RSA 3↔T, 5↔W (+ ghi chú), 4↔W lệch |
| 0007 | dòng 6, POS C | (12) RSA 2 ↔ C |
| 0008 | dòng 6, POS D | (11) RSA 6 ↔ D |
| 0009..0012 | dòng 1, POS N / O / S / A | (13) RSA 1 chưa hoàn tất |
| 0013 | dòng 4, POS F, source archive | (6) |
| 0014 | POS `X`, status_label null | (15) mã POS lạ |
| 0015 | doc_entry_present true, source none | DocEntry không thấy ở ORDR / archive |
| 0016 | doc_entry_present false, source none | dòng đồng bộ không có DocEntry |
| 0017 | `$tool_error` 504 upstream_timeout | lỗi tool theo mã |
| `ICT-MOCK-POS-BAD-0001` | `$tool_error` 422 invalid_arguments field orderCode | (8) mã sai định dạng |
| mode `__timeout__` / `__unreachable__` / `__unconfigured__` | 504 / 502 / 503 | lookup_error |

input_schema KHÔNG đặt `pattern` (như `ict-pis-read`): để case 422 đi đường lỗi công cụ như thật, và trial tự
sinh đối số vẫn hợp lệ.

## File đổi

**Mới:**
- `services/runtime/workforce_seed/packs/library-ict-pos-order.json`
- `tools/mcp_mock/fixtures/ict-pos-order-read.json`
- `docs/specs/_tools/dwf_catalog_ict_pos.py` (`ICT_POS_READS`, tách để `dwf_catalog.py` giữ budget 500 LOC)
- `services/tests/test_ict_pos_order_library_defs.py` (9 test)
- handoff này

**Chung (chỉ THÊM, ít dòng nhất):**
- `services/runtime/workforce_seed/packs/sync/manifest.json` — +1 dòng `"library-ict-pos-order"` sau `library-ict-sales`.
- `docs/specs/_tools/dwf_catalog.py` — net 0 dòng (đúng 500 LOC = budget guardrail): import
  `ICT_POS_READS` thay dòng trống trước `SERVERS:`; dòng `]` cuối list thứ hai thành `    *ICT_POS_READS]  # …`.
- `docs/specs/_tools/dwf_server_notes.py` — +1 dòng `"ict-pos-order-read"` sau `"dsms-shop-write"`.
- `infra/eks/mcp-mocks.yaml` — +1 dòng comment header (sau dòng `dsms-shop-write.`) + khối Deployment/Service
  `mcp-mock-ict-pos-order-read` ở CUỐI file.
- `services/tests/test_mcp_mock_catalog.py` — +1 dòng `"ict-pos-order-read"` sau `"vac-order-read", "lc-loyalty-exchange-read",`.
- Sinh lại: `docs/integrations/mcp-requirements.html`, `mcp-requirements.xlsx`, `mcp-tool-contracts.html`
  (test `test_mcp_tool_contracts_doc` đòi file commit = bản build).

Không đụng: `library-ict-sales.json`, `dwf-tool-bindings.json` (binding dòng skill là việc stage 3), pack W4/W1.

## Ghi chú merge

- Thử `git merge-tree` (cây index nhánh này × cây index `wt-inc-12-1` / #2302): **chỉ** xung đột
  `docs/integrations/mcp-requirements.html` + `.xlsx` (sinh ra). `dwf_catalog.py`, `dwf_server_notes.py`,
  `mcp-mocks.yaml`, `test_mcp_mock_catalog.py`, manifest tự merge.
- Thử với `origin/ci` mới (c1dd682, SR-24.01 + prod-readiness đã vào): chỉ xung đột 3 file sinh ra
  (`mcp-requirements.html/.xlsx`, `mcp-tool-contracts.html`).
- Cách giải: lấy bản bất kỳ rồi **chạy lại** `build_mcp_requirements.py` + `build_mcp_tool_contracts.py`
  (không ghép tay; jmerge không áp cho HTML/xlsx). Không file JSON chung nào cần `jmerge.py`
  (manifest tự merge; pack thư viện là file mới).
- Sau merge kiểm `wc -l docs/specs/_tools/dwf_catalog.py` ≤ 500 (#2302 net 0 dòng).

## Exit gate (đã chạy 2026-11-19)

```
$ ~/.cache/ams-usecase-aegis/venv/bin/python scripts/check_pack_versions.py --base origin/ci
base=c1dd682 (origin/ci)
rc=0

$ bash ~/.claude/skills/ams-usecase-aegis/scripts/compare_tests.sh test_ict_pos_order_library_defs \
  test_mcp_mock_catalog test_mcp_requirements_doc test_mcp_tool_contracts_doc test_dwf_library_defs \
  test_dwf_pack_lint test_dwf_gate_identity test_library_packs_trial_green test_library_contract_trial \
  test_library_versions_no_major_bump test_pack_load_validation test_pack_sync_plan test_pack_sync_retire \
  test_ext_t9_zone_lint test_s2c_tenant_scope test_mcp_conformance_checker test_ict_sales_library_defs \
  test_ict_product_library_defs test_pack_lint_display_labels test_dwf_pack_from_template \
  test_ext_t13_e_contract_catalog
== đỏ MỚI trên nhánh (không có trên ci):
== đỏ có sẵn trên ci, nhánh đã hết:

plainrun: test_ict_pos_order_library_defs passed 9 failed 0 · test_mcp_mock_catalog passed 340 failed 0 ·
          test_mcp_tool_contracts_doc passed 4 failed 0 · test_mcp_requirements_doc passed 2 (6 cần PG)

$ uvx ruff@0.8.6 check <5 file py đổi>          → All checks passed!
$ git add -A && bash scripts/secret-scan.sh      → BLOCK=0 WARN=0 INFO=0 CLEAN
$ bash scripts/lint-guardrails.sh --staged       → ALL CLEAN (dwf_catalog.py 500/500 LOC)
grep dòng thêm (git diff --cached HEAD, trừ xlsx): dãy ≥9 chữ số = 0, IPv4 = 0
```

pytest PG trên EKS (`scripts/test-eks.sh`): **chưa chạy** (các test đã chạy không cần PG).

## Việc cho stage 3

- Pack W4: `mcp_servers` thêm `ict-pos-order-read` transport aegis, base_url mock
  `http://mcp-mock-ict-pos-order-read.agentos.svc.cluster.local:8000` (Service đã có); binding dòng skill trong
  `dwf-tool-bindings.json`; bỏ `pos.get_order` (mock).
- Golden RSA ↔ POS: mock `ict-order-read` cần đơn có mã khớp `ICTMOCKPOSORDER18NNNN` (mã ict-order-read hiện có
  dạng `<shop>-MOCK-ORDER-…` có dấu `-`, service POS từ chối ⇒ chỉ dùng cho case 422).
- Luật kết luận đọc `found` + `pos.doc_status` (rỗng / null = không có chứng từ), không `pos == null`.
