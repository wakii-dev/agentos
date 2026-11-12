# hr-07a-econtract-import-prep — Stage 1 done (T-3a, T-3b, T-3c, T-4, T-6a)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html` (v9, B duyệt). Plan: `docs/_handoff/hr-07a-econtract-import-prep.md`.
> Jira AIN-1513 · GitLab #1997 · nhánh `feat/1997-hr-07a-econtract-import-prep`, HEAD 9d9122a9. **Chưa commit** (B test trước, T-10 commit).
> Ledger chi tiết (ruling, review, minor để lại): `.superpowers/sdd/hr-07a-econtract-import-prep/progress.md` (không commit).

## Files changed

| Task | File | Thay đổi |
|---|---|---|
| T-3a | `services/runtime/specs/expr_dates.py` | **mới** (90 LOC): `DATE_FUNCTIONS` / `DATE_CALL_SHAPES` / `DATE_VOCAB`; `_dt_add_months`; `_dt_add_days`, `_dt_add` chuyển nguyên từ `expr_engine.py` |
| T-3a | `services/runtime/specs/expr_engine.py` | 1010 → 973 LOC; import và trải 3 bảng của `expr_dates` |
| T-3a | `services/runtime/operations/_derive_dates.py` | `_MOMENT_ARGS` += `"dt_add_months": _ONE` |
| T-3a | `services/tests/test_expr_dates.py` | **mới** |
| T-3b | `services/runtime/operations/_intake_checks.py` | 204 LOC. `KEYS` += `unique_key_columns`, `max_rows`, `drop_blank_rows`. Thứ tự: bỏ dòng trống hoàn toàn → kiểm cột → đọc dạng chữ → `max_rows` → khoá không trùng |
| T-3b | `services/runtime/specs/schemas/operation_kinds.schema.json` | merge params: `unique_key_columns` (array, minItems 2, uniqueItems), `max_rows` (integer ≥ 1), `drop_blank_rows` (boolean) |
| T-3b | `services/runtime/workforce_seed/packs/library-table.json` | `pack_version` 1.20.0; thêm `uploaded_table_intake@1.2.0` ngay sau 1.1.0 (1.1.0 không đổi) |
| T-3b | `services/runtime/workforce_seed/packs/trials/library-table.json` | case 1.2.0 + 2 refuse mới |
| T-3b | `services/runtime/operations/merge.py` | chỉ docstring |
| T-3b | `services/tests/test_uploaded_table_intake_sheet.py` | 367 LOC (+unit, +e2e dòng trống giữa/cuối) |
| T-3b | `services/tests/test_s2b_library_defs.py` | pin `pack_version` 1.20.0 |
| T-3c | `scripts/_pack_from_template_finish.py:357-358` | kiểm "no workflow is deployed" chạy SAU `INCLUDE.include` (fragment được đếm, AD-1) |
| T-3c | `services/tests/test_s1d_finish.py` | 2 test mới (dòng 267-288) |
| T-4 | `tools/mcp_mock/fixtures/lc-inside-hr.json` | tool `getEmployeeProfilesByCodes`; `default` 17 dòng NV-MOCK-0701…0717; `__forbidden__` |
| T-4 | `services/runtime/workforce_seed/packs/library-inside.json` | skill `mcp_lc_inside_hr_get_employee_profiles_by_codes@1.0.0` (pack_version giữ 1.2.0 theo tiền lệ) |
| T-4 | `docs/specs/_tools/dwf_catalog.py:313-314` | dòng catalog `# hr-07a R-3 (đề nghị, chờ aegis T-1)` |
| T-4 | `services/tests/test_mcp_catalog_aegis.py:698` | set literal (vẫn 800 LOC) |
| T-4 | `services/tests/test_hr_bhxh_decrease_pack.py:244` | `effects` thêm `getEmployeeProfilesByCodes` |
| T-4 | `services/tests/test_lc_inside_hr_profiles_contract.py` | **mới** (181 LOC, 12 test item) |
| T-4 | `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html` | sinh lại đầy đủ từ generator |
| T-6a | `services/tests/fixtures/workflow_golden/files/hr07a-*.xlsx` | **14 file mới** (dưới) |

Fixture (T-6a): `contract-list-{synthetic, missing-column, duplicate-code, empty, 201-rows}`, `mapping-{synthetic, duplicate-pair, missing-sheet, plbn-0006}`, `{hdtv, hd12t, hd24t, hd24t-plbn, ppx}-marked-template`. Số marker 55 / 43 / 29 / 65 / 27. Script dựng và kiểm ở `tmp/hr07a-fixtures/` (không commit, AD-9).

## Hợp đồng / shape cho Stage 2

### `uploaded_table_intake@1.2.0` (T-5 dùng ở s01, s04h)
- Tham số usage mới: `unique_key_columns` (danh sách ≥ 2 cột khác nhau; không khai cùng `unique_key`), `max_rows` (int ≥ 1). Các tham số 1.1.0 giữ nguyên: `sheet`, `required_columns`, `text_columns`, `unique_key`.
- Hằng trong op merge: `drop_blank_rows: true` (không phải tham số usage). Dòng trống hoàn toàn (kể cả ô `NaT`/`pd.NA` của cột ngày) bị bỏ trước mọi kiểm, không tính vào `max_rows`, không vào Bị loại.
- Thông báo lỗi (tiếng Việt, fail-loud):
  - 0 dòng ⇒ "`<where>`: không có dòng dữ liệu nào";
  - vượt ⇒ "`<where>` có N dòng, quá L dòng một lần chạy";
  - trùng cặp ⇒ "`<where>`: cặp giá trị (Mã = '…' / Mẫu = '…') của khoá bị trùng — mỗi cặp chỉ được có một dòng";
  - một cột: thông báo cũ của 1.1.0, giữ nguyên từng byte.
- Khoá có ô trống thì không xét trùng.

### `lc-inside-hr.getEmployeeProfilesByCodes` (đề nghị, chờ aegis T-1 — AD-4)
- Input: `{employeeCodes: string[] (minLength 1, minItems 1, maxItems 200)}`, `additionalProperties:false`, required.
- Output: `{totalEmployee: int ≥ 0, data: [row]}`. Mỗi dòng có đúng 19 key UC-03 theo thứ tự spec, đều required. `employeeCode` string minLength 1. 4 trường ngày dạng `dd/mm/yyyy` hoặc null. 1 cờ boolean|null. 11 trường còn lại string|null.
- `effects` read, L0, `idempotency` none. Mock chỉ trả `fixtures.default` (AD-3, không `fixture_by_argument`).
- Skill: `skill_ref {mcp_lc_inside_hr_get_employee_profiles_by_codes, 1.0.0}`, param `employee_codes`, op `call_get_employee_profiles_by_codes` arguments `{"employeeCodes": "${employee_codes}"}`, output `data`.
- T-5 gọi với `employee_codes = ${s02f_with_code.unmatched.*.ma_nv}` (ruling bước `s02f_with_code`, dưới).

### `dt_add_months(value, months)` (T-5 dùng ở s06a)
- `CallShape(2,2)`. Ngày cuối tháng được kẹp (31/01 + 1 ⇒ 28/29/02). `value` hoặc `months` thiếu ⇒ `None`. `months` không nguyên ⇒ `ExprSyntaxError`. `pd.Timestamp` giữ kiểu.

### Finisher (T-3c)
- Pack chỉ có fragment (mọi draft workflow `deploy:false`) hoàn tất được. Không draft nào và không fragment nào thì vẫn bị từ chối (`no workflow is deployed`).

## Quyết định ở Stage 1 (ruling — áp cho Stage 2+)
1. **Dòng trống hoàn toàn**: hằng `drop_blank_rows: true` trong merge op của 1.2.0. Không đổi reader `csv_io`, vì đổi reader chạm mọi đường upload.
2. **Mã NV trống mà dòng còn dữ liệu** vẫn là E-FILE. Inside chỉ nhận mã khác rỗng ⇒ T-5 thêm bước `s02f_with_code` (rule_partition trên dòng s02, `ma_nv == ""` ⇒ matched). s03 nhận `${s02f_with_code.unmatched.*.ma_nv}`. Workflow có **32 bước**.
3. **PPX = 27 cột B–AB, 27 marker**; marker cột B là `action` (spec điền Action = CREATE). Spec ghi 28 là đếm sai.
4. **Lương trong fixture** là họ 4812000 / "4.812.000" / "4,812,000" / "4.812.000,50" và 5812000 / "5.812.000", để không trùng ô lương mẫu của BU (R-17).
5. **Tiêu đề sheet HĐ dùng đúng như file BU, kể cả khoảng trắng cuối** (`'Mã loại Hợp đồng '`, `'Ký hiệu Hợp đồng '`, `'Tên Hợp đồng '`…). T-5 chép tên từ fixture bằng code, không gõ lại.
6. **R-17 allow-list**: các nhãn danh mục mà spec bắt fixture ghi nguyên văn được phép trùng BU: "60 ngày", "Khối Shop", "Khối BO", hai tên loại HĐ (0006, 0008), THV/PR2/PR4, số STT nhỏ. Overlap không giải thích được = 0.
7. **Reader cắt dòng cuối thưa**: `csv_io._table_end` chỉ cắt dòng cuối khi dòng đó điền dưới nửa số cột lõi VÀ ô khoá (`Mã NV`) trống hoặc có ô mở đầu bằng từ chân trang. Dòng thiếu một phần mà còn phần lớn ô thì không bị cắt và vẫn là E-FILE. Trên đường run, `trimmed_rows` chưa được hiển thị (dry-run thì có). Đây là gap chung của reader ⇒ mở issue nợ, không vá riêng cho workflow này.
8. Số file fixture là **14** (bảng plan liệt kê 14; con số 15 trong prompt điều phối là sai).

## Tests — lệnh + kết quả thật (2026-11-11)

```
.venv/bin/python -m pytest --noconftest -o addopts='' \
  services/tests/test_expr_dates.py services/tests/test_s1e_derive_dates.py \
  services/tests/test_safe_expression_vocabulary.py services/tests/test_uploaded_table_intake_sheet.py \
  services/tests/test_library_versions_no_major_bump.py services/tests/test_s1d_finish.py \
  services/tests/test_lc_inside_hr_profiles_contract.py services/tests/test_mcp_catalog_aegis.py \
  services/tests/test_mcp_mock_contract.py services/tests/test_mcp_tool_contracts_doc.py \
  services/tests/test_mcp_requirements_doc.py services/tests/test_s2a_library_defs.py \
  services/tests/test_s2b_library_defs.py services/tests/test_hr_bhxh_decrease_pack.py \
  services/tests/test_hr_bhxh_increase_pack.py -q -p no:cacheprovider
→ 6 failed, 545 passed, 1 skipped, 18 errors
```
- 18 errors đều là fixture PG (`pg_conn` 11, `pg_store` 7), đúng như dự kiến khi chạy `--noconftest`.
- 6 failed đều có sẵn trên HEAD (danh sách baseline dưới). `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current` đỏ trên HEAD, nay **xanh** vì T-4 sinh lại doc.
- `wc -l services/runtime/specs/expr_engine.py` = 973 (≤ 1010).
- `ls services/tests/fixtures/workflow_golden/files/hr07a-* | wc -l` = 14.
- Mock `getEmployeeProfilesByCodes.default`: `totalEmployee` 17, 17 dòng NV-MOCK-0701…0717. `NV-MOCK-0799` (dòng golden "không có trong Inside") cố ý vắng.
- Fixture: `tmp/hr07a-fixtures/verify.py` cho 84 ok / 0 FAIL. `secret-scan.sh` trên CSV dump của 14 file CLEAN. Không có chuỗi ≥ 9 chữ số.
- Bộ PG (`scripts/test-eks.sh`) chạy ở exit gate Stage 2, sau khi T-5 sinh lại pack.

**Baseline FAILED trên HEAD 9d9122a9 (không phải của nhánh này):**
- `test_s1d_finish.py::test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts`
- `test_s1d_finish.py::test_a_finished_pack_keeps_the_draft_structure[ams-w1-ticket-coordination]`
- `test_s1d_finish.py::test_a_finished_pack_keeps_the_draft_structure[ams-w6-access-config-admin]`
- `test_s1d_finish.py::test_an_overlay_authors_how_a_generated_server_is_reached`
- `test_mcp_requirements_doc.py::test_no_deferred_tool_is_asked_for` (dòng jira-files-write)
- `test_hr_bhxh_increase_pack.py::test_an_unknown_plan_leaves_rate_and_group_empty[ON]`
- `test_project_role_groups.py:131` pin "1.9.0" đã cũ (chỉ đỏ trên bộ PG)

## Context7
Không thêm thư viện. T-3a dùng stdlib (`calendar`, `datetime`), T-3b dùng pandas đã có, T-6a dùng openpyxl đã có (chỉ trong `tmp/`). Không có API mới cần kiểm.

## Review
5 task đều được task reviewer APPROVED. T-3b qua 2 vòng sửa (drop_blank_rows; pin test_s2b), T-6a qua 1 vòng (PPX 27, lương, 14 file). Các minor để lại cho review cuối (Stage 4) có trong ledger.

## Mở cho B
- **OQ-T16** (Inside trả trùng `employeeCode`): đề xuất (a) `table_lookup` chung thêm `reference_unique: true`. T-6b ghim hành vi hiện tại bằng test `skip(reason="OQ-T16")`.
- **OQ-T14**: giữ instance fptshop `wk_hr_h5` (mặc định: giữ).
- Mở các issue nợ trên GitLab (ledger đã đóng từ 2026-10-30): generator `_sample()` minItems; pin `test_project_role_groups.py:131`; các test đỏ có sẵn; tiêu đề thẻ xác nhận Cowork bị viết thường (`park_confirmation`: `name.lower()`); đường run chưa hiện `csv_io.trimmed_rows`.

## Stage 2 đọc file này
T-5 (fragment + overlay + pack), T-7 (RAI 1.1.0), T-6c (pack đóng băng 1.0.0 + guide).
