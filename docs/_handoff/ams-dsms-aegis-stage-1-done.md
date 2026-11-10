# ams-dsms-aegis — stage 1 done (T-1, T-2, T-3; lớp hợp đồng phía AgentOS)

> Spec `docs/specs/ams-dsms-aegis.html` · issue #1935 · nhánh `feat/1935-ams-dsms-aegis` (worktree `tmp/wt-1935`, từ `origin/ci` `a08170f9`). Không commit, không push. aegis MR !106 mở riêng.

## Files changed

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/dsms-master-data.json` | MỚI. Server aegis, 1 tool đọc `getDsmsMasterData`; mặc định là mảng (hub bọc thành `items`), override theo `TemplateCode` (Region, Area, WarehouseSubType, WarehouseType, ShopType, CountryRegion). |
| `tools/mcp_mock/fixtures/dsms-shop-read.json` | MỚI. 3 tool đọc: `findDsmsShop`, `findDsmsWarehouse` (`{total, items[{id, code, name, status}]}`), `getDsmsShop` (30 trường allowlist, thứ tự = `response.select` của aegis). |
| `tools/mcp_mock/fixtures/dsms-shop-write.json` | MỚI. 3 tool ghi L3 `run_step`: `createDsmsShop`, `updateDsmsShop`, `createDsmsWarehouse`; `input_schema` bắt đủ 20 khoá Shop (fail loud trước khi gọi). |
| `infra/eks/mcp-mocks.yaml` | +3 Deployment/Service `mcp-mock-dsms-*` (nhãn `mcp-transport: aegis`), danh sách đầu file. |
| `docs/specs/_tools/dwf_catalog.py` | +3 server (7 tool), `SYSTEM_MAP['DSMS']` → 3 server mới; mục `dsms` cũ giữ (488/500 dòng). |
| `docs/specs/_tools/dwf_server_notes.py` | +4 ghi chú (3 mới, `dsms` legacy). |
| `services/runtime/workforce_seed/packs/library-dsms.json` | `pack_version` 1.0.0 → **1.1.0**, +7 định nghĩa @1.0.0 nối thêm; 4 định nghĩa cũ bằng nhau với `origin/ci`. |
| `services/tests/test_dsms_aegis_library_defs.py` | MỚI, 32 test (+1 bỏ qua khi không có aegis) (hợp đồng, allowlist, dữ liệu golden, từ chối giá trị thiếu, đối chiếu `tools.yaml` aegis khi có `AEGIS_KONG_ROUTES`). |
| `services/tests/test_mcp_mock_catalog.py` | 3 server mới vào tập "aegis-shaped". |

## Contracts (boundary = fixture mock = `response.select` của aegis MR !106)

| Skill (library-dsms @1.0.0) | Tool | Inputs → arg | Output |
|---|---|---|---|
| `mcp_dsms_master_data_get_dsms_master_data` | `dsms-master-data.getDsmsMasterData` | tenant_name→TenantName, template_code→TemplateCode | items[] |
| `mcp_dsms_shop_read_find_dsms_shop` | `dsms-shop-read.findDsmsShop` | search_text→SearchText | total, items[{id, code, name, status}] |
| `mcp_dsms_shop_read_find_dsms_warehouse` | `dsms-shop-read.findDsmsWarehouse` | search_text→SearchText | cùng dạng |
| `mcp_dsms_shop_read_get_dsms_shop` | `dsms-shop-read.getDsmsShop` | shop_id→shopId | 30 trường (tham chiếu = MÃ) |
| `mcp_dsms_shop_write_create_dsms_shop` | `dsms-shop-write.createDsmsShop` | value→value | id, code, name, templateCode |
| `mcp_dsms_shop_write_update_dsms_shop` | `…updateDsmsShop` | shop_id→id, modify_description→modifyDescription, value | cùng dạng |
| `mcp_dsms_shop_write_create_dsms_warehouse` | `…createDsmsWarehouse` | value→value {code, name, status, warehouseSubtype[]} | cùng dạng |

`verified_against: null` ở mọi tool (chưa có probe aegis).

## Findings

- `mcp_wire.tool_output` chỉ nhận object/array; gateway aegis không bọc được body không phải object/array ⇒ `GET /api/Shop/shop-id` (chuỗi trần) bỏ; aegis !106 dùng `template-value-list` (comment !106 note_947125).
- Test PII-shape của mock chặn id tổng hợp có ≥ 9 chữ số liên tiếp ⇒ id giả xen chữ (`bbbba1c89901`).
- `trial()` gọi tool với tham số mặc định ⇒ fixture mặc định của tool đọc phải là đối tượng đầy đủ.

## Exit gate (2026-11-08, `--noconftest -n 0`)

`pytest test_dsms_aegis_library_defs.py test_mcp_mock_catalog.py` = 299 đạt, 1 skip (đối chiếu aegis khi không có `AEGIS_KONG_ROUTES`; có thì 1/1 đạt).
