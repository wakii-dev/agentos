# hr-12d-bhxh-increase-maternity-return — Stage 1 done (T-1, T-2: tool, mock, thư viện, catalog)

> Spec `docs/specs/hr-12d-bhxh-increase-maternity-return.html` · GitLab #1785 · nguồn aegis `a435a8a6`
> (`kong-routes/apis/lc-inside-hr/{tools.yaml,openapi.yaml}`, chỉ đọc, không sửa repo aegis).

## File đổi

| File | Thay đổi |
|---|---|
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | + tool `getMaternityEndEmployees` (tên, mô tả nguyên văn gồm câu 403, input schema theo tools.yaml + `additionalProperties:false`); output_schema 21 trường; fixture default + 6 khoá `fromDate`; chế độ `__forbidden__`; 2 dòng `_comment` |
| `services/runtime/workforce_seed/packs/library-inside.json` | + skill `mcp_lc_inside_hr_get_maternity_end_employees@1.0.0` (fetch, L0, sau skill 12c, cùng dạng) |
| `docs/specs/_tools/dwf_catalog.py` | + dòng `getMaternityEndEmployees` (`L0 (PII, sức khoẻ)`); tuple đầu của server `lc-inside-hr` gộp lên cùng dòng với header để file giữ đúng 500 dòng (hành vi không đổi) |
| 3 fragment cũ (`wf_hr_bhxh_decrease*.json`, `wf_hr_bhxh_increase_new_contract.json`) | chỉ `allow_tools` của `lc-inside-hr` thêm `getMaternityEndEmployees` (khối server phải giống hệt ở cả bốn fragment) |
| `services/tests/test_mcp_catalog_aegis.py` | test wire: so từng tool của danh sách verbatim và đòi đúng 1 tool thừa là `getMaternityEndEmployees` (tool này được pin nguyên văn ở test 12d). File giữ đúng 800 dòng |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại bằng `build_mcp_tool_contracts.py` / `build_mcp_requirements.py` (119→120 tool, 93→94 đọc; yêu cầu 110→111) |

## Hợp đồng nguồn (đã đối chiếu aegis `a435a8a6`)

- Đầu vào `{fromDate, toDate}` (YYYY-MM-DD, bắt buộc, không thêm gì). Đầu ra `{totalEmployee, data[]}`.
- Mỗi dòng đúng 21 khóa như `EmployeeFirstContractDto`, `maternityEndDate` thay `contractSignDate`; không có `shopOrganName`.
- Mock: `maternityEndDate` là `["string","null"]` KHÔNG có `pattern` (DTO thật là chuỗi nullable) để mang được `""` và ngày
  sai định dạng. Các trường khác giữ ràng buộc như mock 12c.

## Dữ liệu mock (GIẢ, khoá theo `fromDate`)

| fromDate | Dòng | Ca |
|---|---|---|
| mặc định | NV-MOCK-0501 | 1 dòng sạch |
| 2026-10-01 | 0511…0522 (12) | hết 01/10 và 31/10 (hai đầu kỳ), 05/10 (chống đảo ngày/tháng), cờ 2 nơi true/false/null, sổ `""`/null, lương null, CCCD null + ngày sinh `""`, phường 99999/trống, thường trú `""`, phường thường trú null, SĐT `""`, ngày hết thai sản null / `""` / `2026-10-31`; 0511–0513 sạch |
| 2026-11-01 | 0531, 0532 | hết 30/11 (→ X 01/12, chủ đích), 01/11 |
| 2026-12-01 | 0541 | hết 31/12 (→ 01/01/2027), BO, cờ true |
| 2027-01-01 | 0551 | kỳ bắt đầu 01/01/2027 (chứng minh không lùi ngày: khoá lệch sẽ ra 0501) |
| 2027-02-01 | 0561–0563 | ca biên: 28/02/2027, 28/02/2028 (nhuận), 03/04/2026 (không phải một kỳ thật) |
| 2026-09-01 | 0571, 0572 | chỉ ngày lỗi (`""`, `2026-10-31`): cả cột không đọc được ⇒ lượt chạy dừng |

CCCD `009905xx` (8 số, giữ số 0 đầu dạng chữ), SĐT `090****5xx`, `NV-MOCK-05xx`, `BHXH-MOCK-05xx`. Test
`test_mcp_mock_catalog::test_fixture_data_has_no_pii_shapes` xanh.

## Tự quyết

- Nhãn server `Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu` giữ nguyên (45 ký tự, trần 48): không đổi nhãn để khỏi
  đụng ba fragment ngoài `allow_tools`.
- Tên mô tả tool lấy nguyên văn từ tools.yaml (gồm câu 403); khác bản 12c được probe ở `17f0dbd` (chưa có câu 403).

## Exit gate (offline, `--noconftest`)

- `test_mcp_mock_catalog` 246 passed · `test_mcp_tool_contracts_doc` 4 passed · `test_mcp_catalog_aegis` (6 test lc-inside-hr xanh; phần còn lại cần PG).
- `test_s2a_library_defs`: xanh trừ 1 ERROR thiếu fixture PG.
