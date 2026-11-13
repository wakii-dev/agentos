# hr-12e-bhxh-salary-adjustment — Stage 1 done (T-1, T-2: tool, mock, thư viện, catalog)

> Spec `docs/specs/hr-12e-bhxh-salary-adjustment.html` · GitLab #1843 · nguồn aegis working tree 05/11/2026
> (`kong-routes/apis/lc-inside-hr/{tools.yaml,openapi.yaml}`, chưa commit, chỉ đọc, không sửa repo aegis).
> Chưa commit (G4.2). Workflow `wf_hr_12e` là việc của stage 2.

## File đổi

| File | Thay đổi |
|---|---|
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | + tool `getSalaryChangeEmployees` (tên, mô tả nguyên văn gồm câu 403, input `{currentDate}` theo tools.yaml + `additionalProperties:false`); output_schema 20 trường; fixture default + 3 khoá `currentDate`; chế độ `__forbidden__`; 2 dòng `_comment`. Sinh bằng script đọc thẳng tools.yaml (mô tả và mô tả đối số không gõ tay) |
| `services/runtime/workforce_seed/packs/library-inside.json` | + skill `mcp_lc_inside_hr_get_salary_change_employees@1.0.0` (fetch, L0, credential required, sau skill 12d, cùng dạng); một tham số `run_date` "Ngày chạy (YYYY-MM-DD)"; arguments `{"currentDate": "${run_date}"}`; outputs totalEmployee + data |
| `docs/specs/_tools/dwf_catalog.py` | + tuple `getSalaryChangeEmployees` (`L0 (PII)`) nối vào cùng dòng với tuple 12d để file giữ đúng 500 dòng (hành vi không đổi; import kiểm: server có 5 tool đúng thứ tự) |
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_12{a,b,c,d}.json` | chỉ `allow_tools` của `lc-inside-hr` thêm `getSalaryChangeEmployees` (đã sắp xếp; khối server giống hệt ở cả bốn). Pack `hr-h6-social-insurance.json` CHƯA sinh lại (stage 2) |
| `services/tests/test_mcp_catalog_aegis.py` | test wire: hai tool thừa ngoài danh sách verbatim là `getMaternityEndEmployees` và `getSalaryChangeEmployees` (pin nguyên văn ở test 12d / 12e). File giữ đúng 800 dòng |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại bằng `build_mcp_tool_contracts.py` / `build_mcp_requirements.py` (yêu cầu 111→112 tool, đọc 85→86) |

## Hợp đồng nguồn (đã đối chiếu aegis tools.yaml + openapi.yaml, 05/11/2026)

- Đầu vào: đúng một đối số `currentDate` (query `CurrentDate`, bắt buộc, YYYY-MM-DD, mô tả "Ngày tham chiếu, YYYY-MM-DD,
  ví dụ 2026-11-16"). Mock từ chối `{}`, `{fromDate}`, và đối số thừa (đã chạy).
- Đầu ra `{totalEmployee, data[]}`; mỗi dòng đúng 20 khoá của `EmployeeSalaryChangeDto`: employeeCode, employeeName,
  socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganAddress, wardCode,
  boFoFlag, regionCode, regionName, positionSalaryN1, positionSalaryN2, socialInsuranceRate, permanentAddress,
  permanentWard, phoneNumber1. Không có ngày sự kiện, `dualInsuranceFlag`, `shopOrganName`.
- Ràng buộc từng trường chép từ mock 12d (`positionSalaryN1/N2` = ràng buộc của `positionSalary`: `number|null`, `>= 0`;
  `dateOfBirth` pattern `^([0-9]{2}/[0-9]{2}/[0-9]{4})?$`; `boFoFlag` enum FO/BO/null; `employeeCode` minLength 1).
- 403: `__forbidden__` = `{"$tool_error": "call failed, status: 403, response: {\"error\":\"FORBIDDEN\",\"message\":\"User không có quyền xem dữ liệu này.\"}"}`
  (giống hệt 12c/12d, đọc bởi `mcp_aegis_result.tool_error_hook`).
- Skill ↔ mock: `trial(mock, entry) == gate_signature(entry["spec"])` cho skill mới (đã chạy offline, True).

## Dữ liệu mock (GIẢ, khoá theo `currentDate`)

Mặc định mỗi dòng: Nữ, sinh 15/03/1998, jobCode `00992` / "Bác Sĩ", wardCode `99902`, FO, `RG-MOCK-01`, N1 5330000,
N2 4330000, `32PT`, thường trú "Số xx Đường Mock, Phường Mock Hai, Tỉnh Mock" / `99101`; chỉ ghi phần khác.

| currentDate | Dòng | Ca |
|---|---|---|
| mặc định (ngày khác) | NV-MOCK-0601 | 1 dòng sạch |
| 2026-11-16 (kỳ 10/2026) | 0611 | sạch, hình dạng dòng mẫu của HR: Nữ, 00992, phường 99902, 32PT, N1 5330000 / N2 4330000, thường trú đủ; địa chỉ CH "Số 11 Đường Mock, Phường Hoà Bình, Cần Thơ" (chạm sheet Mapping tỉnh) |
| | 0612 | sạch: Nam (E trống), 00991 "Điều Dưỡng", phường 99901, `05PT`, N1 6000000 / N2 5500000 |
| | 0613 | sạch: N1 = N2 = 7000000 (R-2: vẫn vào file, không lỗi), 09901, phường 99903, BO |
| | 0614 | socialInsuranceCode `""` ⇒ Thiếu số sổ BHXH |
| | 0615 | socialInsuranceCode null ⇒ Thiếu số sổ BHXH |
| | 0616 | dateOfBirth `""` ⇒ Thiếu hoặc sai ngày sinh |
| | 0617 | idCardNumber null ⇒ Thiếu số CCCD |
| | 0618 | positionSalaryN1 null ⇒ Thiếu mức lương tháng N |
| | 0619 | sạch: positionSalaryN2 null (R-2: không lỗi), `5PT` |
| | 0620 | socialInsuranceRate `0PT` (mã lạ) ⇒ Tỷ lệ đóng không thuộc 32% hoặc 0,5% |
| | 0621 | socialInsuranceRate null ⇒ cùng lỗi tỷ lệ |
| | 0622 | wardCode `99999` (không có trong bảng) ⇒ Không tra được mã phường 99999 |
| | 0623 | wardCode `""` ⇒ không tra được mã phường (trống) |
| | 0624 | nhiều lỗi: Nam, sổ `""`, ngày sinh `""`, CCCD null, jobCode `JOB-MOCK-99` (không có trong bảng ⇒ G dùng jobName "Dược Sĩ Mock"), phường 99999, N1 null, `0PT` |
| 2027-01-16 (kỳ 12/2026, qua năm) | 0631 | 1 dòng sạch |
| 2026-03-01 (kỳ 02/2026) | 0641 | 1 dòng sạch |

14 dòng ở kỳ 11/2026: 4 sạch (0611, 0612, 0613, 0619), 10 có lỗi. CCCD `009906xx` (8 số, giữ số 0 đầu dạng chữ), SĐT
`090****6xx`, `NV-MOCK-06xx`, `BHXH-MOCK-06xx`, `SHOP-MOCK-6xx`, tên "… Mock DCL …". Test
`test_mcp_mock_catalog::test_fixture_data_has_no_pii_shapes` xanh.

## Mã quy đổi đã dùng (`services/tests/fixtures/workflow_golden/files/hr12-bhxh-mapping-synthetic.xlsx`)

| Mã | Sheet | Kết quả tra |
|---|---|---|
| jobCode `00992` | Chức danh | "Bác Sĩ" ⇒ Chức danh chuyển đổi "Nhân sự khám sàng lọc" |
| jobCode `00991` | Chức danh | "Điều Dưỡng" ⇒ "Nhân viên thực hành tiêm chủng" |
| jobCode `09901` | Chức danh | "Chức danh Mock A" ⇒ "Chức danh Mock Chuyển Đổi" |
| jobCode `JOB-MOCK-99` | Chức danh | không có ⇒ G dùng jobName |
| wardCode `99902` | Mã Vùng BHXH | Mã Vùng BHXH `99000002` (ô chữ), Vùng BHXH "Vùng 2" |
| wardCode `99901` | Mã Vùng BHXH | `99000001` (ô số trong xlsx), "Vùng 1" |
| wardCode `99903` | Mã Vùng BHXH | `99000003` (ô số trong xlsx), "Vùng 3" |
| wardCode `99999`, `""` | Mã Vùng BHXH | không có ⇒ AI trống + lỗi |
| "Cần Thơ" / "Phường Hoà Bình" | Mapping tỉnh | "Thành phố Cần Thơ" / "Phường Hòa Bình" |

Mã tỷ lệ: bảng `rate_code` của fragment 12a có `32PT`, `05PT`, `5PT`; `0PT` không có (dùng làm mã lạ).

## Tự quyết

- Mức PII trong catalog `L0 (PII)` (không thêm nhãn "lương"): `dwf_catalog` cắt mức theo 2 ký tự đầu, nhãn khác chỉ là
  chữ; giữ cùng bộ nhãn như 12a/12c.
- Nhãn server `Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu` giữ nguyên (như 12d): đổi nhãn sẽ đụng cả năm fragment
  ngoài `allow_tools`.
- Fixture 2026-11-16 có 14 dòng (task nói ~10) để mỗi lý do R-8 có một ca riêng, cộng hai ca R-2 (N1 = N2, N2 null),
  hai mã tỷ lệ 05PT / 5PT, Nam, và một dòng nhiều lỗi.
- Không thêm test riêng cho 12e ở stage này (file test 12e là của stage 2); hành vi mock đã chạy thử bằng tay
  (`resolve_output` 4 khoá + `__forbidden__`, `validate_arguments` từ chối `{}`, `{fromDate}`, đối số thừa).

## Exit gate (offline, `--noconftest -o addopts=''`)

```
test_mcp_mock_catalog        249 passed
test_mcp_tool_contracts_doc    4 passed
test_s2a_library_defs         29 passed, 1 error   (pg_store: test_s2a_definitions_are_trialled_and_published_in_both_tenants)
test_mcp_catalog_aegis        20 passed, 15 errors (pg_conn ×11, pg_store ×4: TestRefreshCatalogAegis ×5, TestSeedAegisServer ×4,
                                                    test_refresh_with_only_aegis_servers_needs_no_gateway,
                                                    test_refresh_with_no_gateway_and_no_aegis_server_is_a_policy_error,
                                                    test_aegis_sweep_disables_only_its_own_server,
                                                    test_gateway_sweep_never_disables_an_aegis_servers_tools,
                                                    test_unannotated_refresh_keeps_the_seeded_label_and_output_schema,
                                                    test_unannotated_refresh_keeps_the_seeded_hints)
Tổng: 302 passed, 16 errors (tất cả là fixture PG thiếu khi --noconftest), 0 failed
```

- `bash scripts/secret-scan.sh tools/mcp_mock/fixtures/lc-inside-hr.json services/runtime/workforce_seed/packs/library-inside.json`
  ⇒ `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- `wc -l`: `docs/specs/_tools/dwf_catalog.py` 500 (budget 500) · `services/tests/test_mcp_catalog_aegis.py` 800 (budget 800).

## So baseline (rộng hơn exit gate: 31 file test chạm fragment HR / pack H6 / mock / catalog)

Worktree sạch ở HEAD `760bd0eb` so với nhánh, cùng lệnh offline: baseline 59 đỏ, nhánh 60 đỏ.

- **Mới đỏ do stage 1 (stage 2 phải sửa, cùng chỗ 12d đã sửa):**
  - `test_hr_bhxh_decrease_pack.py::test_one_read_tool_and_nothing_is_submitted` — pin `allow_tools` và `effects` của
    `lc-inside-hr` đúng bốn tool; cần thêm `getSalaryChangeEmployees` (hằng `RETURN_TOOL` có sẵn, thêm một hằng 12e).
  - `test_hr_bhxh_increase_maternity_pack.py::test_the_lc_inside_hr_server_is_declared_identically_by_every_fragment` —
    pin tập `allow_tools` đúng bốn tool và chỉ so bốn fragment; stage 2 thêm tool + `wf_hr_12e` vào phép so.
  Hai file này nằm ngoài danh sách file của stage 1 nên chưa sửa.
- **Hết đỏ nhờ stage 1:** `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current`
  (bản html commit trên HEAD đã cũ; sinh lại ⇒ xanh).
- 58 đỏ còn lại giống hệt baseline (fixture PG / `self_hosted_llm` thiếu khi `--noconftest`, `test_teams_session_store_seams`,
  `test_s2c_generator`, `test_s2_h6_golden`…), không do nhánh này.
