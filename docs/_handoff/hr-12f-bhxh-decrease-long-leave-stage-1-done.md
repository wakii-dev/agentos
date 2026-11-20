# hr-12f-bhxh-decrease-long-leave — Stage 1 done (T-1, T-2: tool, mock, thư viện, catalog)

> Spec `docs/specs/hr-12f-bhxh-decrease-long-leave.html` · GitLab #2344. Chưa commit. Workflow `wf_hr_12f` là việc của stage 2.
> Route aegis chưa có (T-0 ngoài): tên tool/đối số theo path Inside, đối chiếu lại khi route merge.

## File đổi

| File | Thay đổi |
|---|---|
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | + tool `getLongLeaveEmployees` (sau `getSalaryChangeEmployees`), + 1 dòng `_comment` |
| `docs/specs/_tools/dwf_catalog.py` | + tuple `getLongLeaveEmployees` (`L0 (PII, sức khoẻ)`) nối cùng dòng với tuple 12e; file giữ đúng 500 dòng |
| `services/runtime/workforce_seed/packs/library-inside.json` | + skill `mcp_lc_inside_hr_get_long_leave_employees@1.0.0` (fetch, L0, credential required) sau skill 12e |
| `packs/authoring/fragments/wf_hr_12{a,b,c,d,e}.json` | chỉ `allow_tools` thêm `getLongLeaveEmployees` (xếp theo ABC, khối server vẫn giống hệt ở cả 5 fragment). Pack `hr-h6-social-insurance.json` CHƯA sinh lại |
| `services/tests/test_mcp_catalog_aegis.py` | tập tool thừa ngoài danh sách verbatim thêm `getLongLeaveEmployees`; file giữ đúng 800 dòng |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại (203 tool, 170 đọc, 33 ghi) — cần để `test_mcp_tool_contracts_doc` xanh; stage 2 sinh lại lần nữa khi pack có 12f |

## Hợp đồng tool

- Tên `getLongLeaveEmployees`, `effects: read`, `L0`, `idempotency: none`, annotations như 12e.
- Đầu vào (bắt buộc cả hai, `additionalProperties:false`): `month` integer 1–12, `year` integer.
- Đầu ra `{totalEmployee, data[]}`, 21 trường/dòng: employeeCode, employeeName, leaveTypeCode, leaveTypeName, totalLeaveDays (int|null, >=0),
  socialInsuranceCode, dateOfBirth (pattern dd/MM/yyyy hoặc ""), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganName,
  shopOrganAddress, wardCode, boFoFlag (FO|BO|null), regionCode, regionName, positionSalary (number|null, >=0), socialInsuranceRate,
  leaveFrom (pattern dd/MM/yyyy hoặc "", null được). Mọi trường nullable trừ employeeCode/employeeName.
- Mô tả có câu 403 như 12e; `__forbidden__` = `$tool_error` 403 giống hệt 12c/12d/12e.
- Mock chọn dữ liệu theo `fixture_by_argument: ["month","year"]` (selector nhiều đối số có sẵn, `tools/mcp_mock/selectors.py`), khoá `"<month>|<year>"`.
- Skill: tham số `run_month`, `run_year` (integer, như `partner_id` của skill ict-payment-read); arguments `{"month":"${run_month}","year":"${run_year}"}`.
  Kiểu số sau khi thay `${}` KHÔNG kiểm ở stage này (mock nhận số nguyên; test `trial(mock) == gate_signature` nằm trong test_s2a_library_defs, xanh) — stage 2 cần xác nhận
  runtime truyền `${run_month}` thành số nguyên khi tham số lượt chạy là số.

## Dữ liệu mock (GIẢ)

Khoá `11|2026` (12 dòng, `NV-MOCK-0701…0712`, BHXH-MOCK-07xx, CCCD `009907NN`): 01 sạch ODS (32PT, 45 ngày) · 02 sạch OKL (05PT, Nam, 00991, ward 99901) ·
03 leaveTypeCode lạ `XXX` · 04 leaveFrom null · 05 số sổ null · 06 số sổ "" · 07 ngày sinh "" · 08 CCCD ngắn (7 số) · 09 positionSalary null ·
10 tỷ lệ `0PT` · 11 wardCode `99999` · 12 nhiều lỗi. Khoá `12|2026` (1 dòng sạch), `1|2027` (1 dòng sạch, qua năm), `2|2026` (rỗng, totalEmployee 0).
Mặc định (kỳ khác): 1 dòng sạch `NV-MOCK-0701`.

## Lưu ý / chưa kiểm

- **CCCD 12 số không biểu diễn được trong mock**: `test_mcp_mock_catalog::test_fixture_data_has_no_pii_shapes` cấm mọi chuỗi 9+ chữ số liền, nên cả dòng sạch cũng mang CCCD 8 số
  (`009907NN`); ca "CCCD 11 số" trong yêu cầu không làm được (dòng 08 dùng 7 số). Luật F-09 (đủ 12 số) phải kiểm bằng golden stage 2 (jsonl riêng), không bằng mock. Không nới test.
- Hình dạng 21 trường lấy từ brief/spec; KHÔNG đọc `tmp/inside` thật. Nullability từng trường là suy đoán theo mẫu 12e (an toàn: nới), cần đối chiếu khi aegis có `openapi.yaml`.
- Ngày `dd/MM/yyyy` của `leaveFrom` null/"" đều hợp lệ trong schema mock.

## Exit gate (offline, `--noconftest -o addopts=''`)

```
test_mcp_mock_catalog + test_mcp_tool_contracts_doc + test_s2a_library_defs + test_mcp_catalog_aegis + test_mcp_mock_selectors
=> 410 passed, 0 failed, 16 errors
```
16 errors đều là thiếu fixture PG khi `--noconftest` (baseline): `test_s2a_definitions_are_trialled_and_published_in_both_tenants` (pg_store) + 15 ở `test_mcp_catalog_aegis`
(TestRefreshCatalogAegis ×5, TestSeedAegisServer ×4, 6 test lẻ pg_conn/pg_store) — danh sách giống 12e stage 1.
`scripts/secret-scan.sh` trên fixture + library-inside: CLEAN.

## Đỏ liên quan, cho stage 2 (chạy `services/tests/test_hr_bhxh_*.py` + shop_change)

- `test_hr_bhxh_decrease_pack.py::test_one_read_tool_and_nothing_is_submitted` — pin `allow_tools`/`effects` của lc-inside-hr; thêm `getLongLeaveEmployees` (do stage 1 gây ra, đúng như 12e).
- `test_hr_bhxh_increase_maternity_pack.py::test_the_lc_inside_hr_server_is_declared_identically_by_every_fragment` — pin tập allow_tools; stage 2 thêm tool + fragment 12f vào phép so.
- `test_mcp_lc_inside_hr_shop_change.py::test_lc_inside_hr_answers_the_shop_change_contract_field_for_field` — KHÔNG do stage 1: tool `getCoreEmployeesByShopChange` trong fixture giữ nguyên so với HEAD (đã so từng khoá); đỏ sẵn trên HEAD (fixture có `2026-11-09`, test chưa nhắc).
