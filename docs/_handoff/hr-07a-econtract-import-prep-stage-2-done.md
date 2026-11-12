# hr-07a-econtract-import-prep — Stage 2 done (T-5, T-7, T-6c + T-3d)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html`. Plan: `docs/_handoff/hr-07a-econtract-import-prep.md`. Trước: `…-stage-1-done.md`.
> Jira AIN-1513 · GitLab #1997 · nhánh `feat/1997-hr-07a-econtract-import-prep`, HEAD 9d9122a9. **Chưa commit.**
> Ledger (ruling, review, minor để lại): `.superpowers/sdd/hr-07a-econtract-import-prep/progress.md` (không commit). Báo cáo chi tiết từng task: `task-T-5-report.md`, `task-T-7-report.md`, `task-T-6c-report.md`, `task-T-3d-report.md` cùng thư mục.

## Files changed

| Task | File | Thay đổi |
|---|---|---|
| T-5 | `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_07a.json` | **mới** — workflow `wf_hr_07a` 1.0.0, 7 input, **33 bước**, result_steps, intent |
| T-5 | `services/runtime/workforce_seed/packs/authoring/hr-h5-labor-contract-review.json` | `include_workflows: ["wf_hr_07a"]`, pack_version 1.1.0, `wf_hr_07 {"deploy": false}`, `_comment` viết lại |
| T-5 | `services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json` | sinh lại bằng `finished_text` (sha256 `df40ae45d9475ec58c9392d3a2c69fa8d8b22409b1dd04ee757d5fa38082543b`, 3 lần như nhau) |
| T-5 | `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | sinh lại (lần 2 không đổi) |
| T-7 | `docs/governance/rai/hr-h5-labor-contract-review.json` | data_classes `wf_hr_07a`, evidence / conditions viết lại cho 07a, `revisions[0]` 2.0 "Chờ A ký 1.1.0"; pack_version, chữ ký giữ bản 1.0.0 |
| T-6c | `services/tests/fixtures/packs/hr-h5-labor-contract-review-1.0.0.json` | **mới**, giống từng byte `git show HEAD:` pack hr-h5 |
| T-6c | `services/tests/_legacy_hr_h5_pack.py` | **mới** (24 LOC), khuôn `_legacy_leave_pack.py` |
| T-6c | `services/tests/test_dwf_usage_token_strategy.py` | đọc pack 1.0.0 đóng băng |
| T-6c | `docs/guide/digital-worker-team-test-guide.html` | dòng 131, 382: `wf_hr_07a`, chỉ Long Châu, câu chat mẫu, không bước duyệt |
| T-3d | `services/runtime/specs/jsonsafe_outputs.py` | Timestamp / Timedelta → `str(value)`; NaT → `None` trên mọi đường (records, envelope, list cell, mảng datetime) |
| T-3d | `services/tests/test_jsonsafe_outputs_dates.py` | **mới** (9 test) |
| T-3d | `services/tests/test_spilled_table_refs.py` | chỉ comment dòng 137 |

## Các bước như đã dựng (33)
s01_contract_list (uploaded_table_intake@1.2.0; 9 cột; text_columns 8 cột gồm 2 cột ngày phụ lục; unique_key Mã NV; max_rows 200) → s02_rename (template_columns_select@1.0.1; 9 cột + 2 bản sao khoá `khoa_loai_hd`, `khoa_ma_mau`) → s02f_with_code (rule_partition; mã rỗng) → s03_inside (Inside, `employee_codes = ${s02f_with_code.unmatched.*.ma_nv}`); song song s04c_job_title_table (@1.1.0, sheet "Chức danh") và s04h_contract_type_table (@1.2.0, sheet "HĐ", khoá cặp, tiêu đề đúng từng byte kể cả khoảng trắng cuối) → s05a/b/c (table_lookup: Inside theo mã NV; Chức danh theo jobCode; HĐ theo cặp bản sao khoá) → s06a_dates, s06b_texts (column_derive@1.1.0) → s07_errors (row_rule_check@1.2.0, `ly_do_loi`, 52+ kiểm) → s07w_warnings (`canh_bao`, 3 kiểm) → **s07r_reason_values** (column_derive; thay token `§cột§` trong lý do bằng giá trị thật) → s08_split → s08e_rejected ("Bị loại") · s08w1_warned → s08w2_warnings ("Cảnh báo") · 5 × (s09_x rule_partition → s10_x template_columns_select → s11_x template_report_fill@1.2.0 marker, sheet "Import", file `hr07a-econtract-{hdtv,hd12t,hd24t,hd24t-plbn}.xlsx`, `hr07a-ppx-import.xlsx`).

Bảng đầy đủ (id, skill, depends_on, tham số) và bảng marker → cột làm việc của 5 mẫu (55 / 43 / 29 / 65 / 27): `task-T-5-report.md` §"Step table as built" và §"Marker → work-column map". Reviewer đã đối chiếu: tên `as` của s10_x trùng marker của mẫu từng ký tự, đủ số, đúng thứ tự.

## Hợp đồng / shape cho Stage 3
- Workflow `wf_hr_07a` (instance `wf_hr_07a.long_chau`), name "HR-07a - Chuẩn bị file import HĐLĐ lên eContract và PPX", 1.0.0, published, `golden` `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl` (**chưa có** — T-6b), `triggers [{"kind":"chat"}]`, `definition.form {"columns": 2}`.
- Input theo thứ tự: `contract_list` (không lưu, `provenance: real`), `hdld_mapping`, `tpl_hdtv`, `tpl_hd12t`, `tpl_hd24t`, `tpl_hd24t_plbn`, `tpl_ppx` (lưu sẵn, synthetic).
- `result_steps`: `s08e_rejected` cột ma_nv, ten_nv, ma_mau, ly_do_loi (nhãn Mã NV, Tên NV, Mã mẫu, Lý do); `s08w2_warnings` cột ma_nv, ten_nv, canh_bao (Cảnh báo).
- Lý do lỗi: chỉ text tiếng Việt trong `ly_do_loi` / `canh_bao`; mã nhóm (E-FILE …) chỉ là id kiểm, không ra output.
- Lương ghi vào file dạng số (khi cột có ô trống, pandas đổi sang float ⇒ golden mong `4812000.0`).
- Intent: 8 examples (đúng danh sách plan), 4 negatives (gồm "báo tăng BHXH cho nhân viên mới ký hợp đồng"); không example nào trùng positive của workflow khác.

## Smoke offline (engine thật, DB-free, harness `tmp/hr07a-t5/`)
`hr07a-contract-list-synthetic.xlsx` + `hr07a-mapping-synthetic.xlsx` + 5 mẫu, mock Inside default: **succeeded · 10 Bị loại · 2 Cảnh báo · 8 hợp lệ · 5 file điền đủ** (khớp bảng golden của plan). Các ca dừng cả lượt đều dừng: thiếu cột, trùng mã, file rỗng, 201 dòng, mapping trùng cặp / thiếu sheet, Inside 403. Ngày Inside sai định dạng (dateOfBirth, currentContractEndDate, longChauStartDate) ⇒ dòng bị loại, lý do trích nguyên giá trị (review fix round 1).

## Gates — lệnh + kết quả (2026-11-11)
- `pack_lint.py …hr-h5….json` → 2 finding, đúng dự kiến: `[golden] wf_hr_07a.jsonl does not exist` (T-6b) và `[rai] … signed for pack_version '1.0.0', pack is '1.1.0'` (chờ A ký).
- `wf_readiness.py --workflow wf_hr_07a` → 9 missing · 5 unknown · 41 ok. Missing: 6 file lưu sẵn (synthetic), e2e_lane (T-6e), golden (T-6b), RAI (A). Unknown: verified_against / registry / credential của aegis (T-1, chạy với `--endpoints` trên EKS).
- `check_pack_versions.py --base origin/ci` → exit 0.
- Lead-in check: `deployment.tenants == ["long_chau"]`, workflow ids `["wf_hr_07a"]`, khối `lc-inside-hr` = hr-h6 trừ `allow_tools`.
- `validate_checklist` (RAI) → `(True, [])`; data_classes RAI == data_classes pack.
- pytest offline (`--noconftest`) trên 21 module Stage 1–2 → **12 failed, 615 passed, 3 skipped, 23 errors**. 23 errors = fixture PG/Temporal. 12 failed = 6 baseline (stage-1-done) + 6 `test_s3_h5_pack.py` (đọc `wf_hr_07`, đã tắt — T-6b sửa ở Stage 3).
- T-3d: 19 module dùng `jsonsafe_outputs` / `table_transport` cho cùng danh sách fail/error như HEAD sạch (worktree), +9 test mới xanh.
- `git status`: chỉ file trong FILE OWNERSHIP Stage 1–2 + T-3d.
- secret-scan CLEAN trên mọi file đã ghi; không chuỗi ≥ 9 chữ số.
- **CHƯA chạy:** bộ PG (`scripts/test-eks.sh`) — máy này không có `~/.kube/agentos-eks-dev.yaml` (chỉ có context `kind-frt-data`). Gom vào lượt PG đầy đủ trước Stage 4 khi có kubeconfig.

## Quyết định ở Stage 2 (ruling)
1. **33 bước**: thêm `s07r_reason_values` để lý do trích đúng giá trị HR gõ ('5', 'HD12T ', lương, level, tên). row_rule_check chỉ có lý do cố định; tiền lệ 12c `s06b_ward_note`.
2. **T-3d — sửa chung `jsonsafe_outputs`** (P0 mất dữ liệu im lặng, ngoại lệ §10): ô `pd.Timestamp` qua ranh giới activity thành `{}`; NaT thành `{}` hoặc "NaT". Nay Timestamp/Timedelta → text như `default=str`, NaT → `None` ở mọi đường. Ảnh hưởng mọi workflow có cột ngày đi giữa các bước (trước đây mất ngày, không báo).
3. **Mã loại HĐ ngoài 7 mã ⇒ E-FILE** theo §Design ([HD] UC-02), dù R-2 ghi 0012/0014/0017 là E-TEMPLATE ⇒ OQ-T17 cho B.
4. **Bản sao khoá** `khoa_loai_hd`, `khoa_ma_mau`: table_lookup trim khoá, nên "HD12T " không được khớp im lặng; dòng như vậy ⇒ E-TEMPLATE trích 'HD12T '.
5. **`ky_hieu_hd` dẫn xuất**: điều kiện kiểm trim tên cột nên không trỏ được tới tiêu đề có khoảng trắng cuối (gap chung → issue nợ).
6. **4 kiểm E-TEMPLATE dữ liệu thêm** (thiếu Ký hiệu HĐ, Ký hiệu tên tài liệu, Tên loại HĐ ghi trên HĐ, Thời hạn không đọc được) để ô trống trong sheet HĐ không sinh tên tài liệu hỏng.
7. **Ngày Inside**: cờ hợp lệ tính ở s06b trên cột gốc; thêm chặn "cặp hợp lệ mà ngày bắt đầu trống" ⇒ lỗi.
8. **RAI**: `effective_level` L3 (lint đòi ≥ mức của worker), `pack_version` 1.0.0 tới khi A ký.

## Mở cho B
- OQ-T14 (giữ instance fptshop), OQ-T16 (Inside trùng mã), **OQ-T17** (danh mục mã loại HĐ cố định 7 mã hay lấy từ sheet HĐ — R-2/R-4), **OQ-T18** (ngày bắt đầu phụ lục ≤ ngày kết thúc — spec không yêu cầu), **OQ-T19** (mẫu tái ký có "Thời hạn = Theo chức danh" chạy với ngày kiểu thử việc — có cho phép không).
- OQ-T15: tài khoản E2E (T-9). A ký RAI 1.1.0.
- Issue nợ (GitLab): như stage-1-done, thêm: `_conditions.col_ref` trim tên cột; Inside `data: []` ⇒ lỗi merge khó hiểu thay vì mọi dòng E-INSIDE; một trường ngày sai toàn bộ ⇒ cả lượt dừng, nêu cột nội bộ (`qd_txt`); `pd.Period` vẫn thành `{}` qua `jsonsafe_outputs`.

## Cho Stage 3
- **T-6b**: golden 10/2/8 như trên; test đỏ-khi-gỡ cho kiểm ngày Inside (dùng lại ca trong `tmp/hr07a-t5/repro.py`); unit test Inside `data: []` ghim lỗi to; sửa `test_s3_h5_pack.py` (6 test đọc `wf_hr_07`); xoá `test_s3_h5_golden.py` + golden wf_hr_07. Lương float.
- **T-6d**: intent golden mù (không đọc fragment).
- **T-6e**: lane e2e nhắc `wf_hr_07a` (readiness đang báo thiếu).
- Review cuối (Stage 4) soi thêm: `ly_do_loi` nay trích ngày sinh / ngày cấp CCCD — kiểm không lọt ra log / audit / guard_event chưa redact.
