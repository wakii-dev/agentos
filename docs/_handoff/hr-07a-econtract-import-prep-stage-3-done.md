# hr-07a-econtract-import-prep — Stage 3 done (T-6b, T-6d, T-6e)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html`. Plan: `docs/_handoff/hr-07a-econtract-import-prep.md`. Trước: `…-stage-2-done.md`.
> Jira AIN-1513 · GitLab #1997 · nhánh `feat/1997-hr-07a-econtract-import-prep`, HEAD 9d9122a9. **Chưa commit.**
> Ledger: `.superpowers/sdd/hr-07a-econtract-import-prep/progress.md`; báo cáo: `task-T-6b-report.md`, `task-T-6d-report.md`, `task-T-6e-report.md`.

## Files changed

| Task | File | Thay đổi |
|---|---|---|
| T-6b | `services/tests/test_hr_07a_econtract_import_pack.py` | **mới** (348 LOC): cấu trúc 33 bước, 1 lời gọi Inside read, result_steps, marker 3 phía, … |
| T-6b | `services/tests/test_hr_07a_econtract_import_pack_golden.py` | **mới** (418 LOC): golden, lý do trích giá trị, ngày Inside sai (9 ca, đỏ-khi-gỡ), khoảng trắng trong mã (2 ca trên cặp hợp lệ, đỏ-khi-gỡ), Inside `data: []`, OQ-T16 skip |
| T-6b | `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl`, `wf_hr_07a_broken.jsonl` | **mới**: 9 ca + 1 ca hỏng |
| T-6b | `services/tests/test_hr_bhxh_decrease_pack.py` | `_run` thêm kw-only `intakes`, `templates` (AD-8; mặc định không đổi) |
| T-6b | `services/tests/test_s3_h5_pack.py` | viết lại cho pack 1.1.0 (giữ test hold wf_hr_06; pin đúng finding `[rai]`) |
| T-6b | `services/tests/test_s3_h5_golden.py`, `fixtures/workflow_golden/wf_hr_07{,_broken}.jsonl` | **xoá** |
| T-6d | `services/tests/fixtures/intent_golden/factory.jsonl` | +10 dòng mù f-0223…f-0232 (6 đúng 07a, 4 gần đúng: 12c, `none`, `kb:default`, 12a) |
| orch. | `services/tests/fixtures/intent_golden/factory_scenario.json` | thêm `wf_hr_07a`, sinh lại tên/mô tả từ pack (`--refresh-factory-scenario`) |
| orch. | `contracts/naming-map.json` | `keep` literal "Template chuẩn sẽ tạo trên Agent (flow 0)" (tiêu đề cột BU, phải khớp nguyên văn) |
| T-6e | `services/ui-v2/e2e/hr-07a-econtract-import.spec.ts` | **mới** (132 LOC): trang chạy Portal → Ca làm → 2 bảng → 5 file |
| T-6e | `scripts/e2e/hr_07a_cowork_e2e.py` | **mới** (339 LOC): chat Cowork → thẻ form 1 ô file → confirm → summary → so từng ô 5 file với golden `h07a_batch_rules_and_rejections` |
| T-6e | `services/ui-v2/playwright.config.ts` | project `hr-07a` (timeout 900 s) |
| T-6e | `scripts/e2e-local.sh` | lane `hr_07a` (LANES_ALL, need_playwright, lane_desc; không vào `--quick`) |

## Golden (offline, engine thật)
- `h07a_batch_rules_and_rejections`: 10 Bị loại · 2 Cảnh báo · 8 hợp lệ · 5 file (HDTV 1, HD12T 4, HD24T 2, HD24T_PLBN 1, PPX 7 dòng).
- Ca dừng cả lượt: thiếu cột, trùng mã, file rỗng, 201 dòng, trùng cặp sheet HĐ, thiếu sheet, Inside 403. Ca dữ liệu: cặp mới trong sheet HĐ chạy được mà không sửa quy trình (R-4).
- Reviewer tính lại từ spec (không từ output): ngày HDTV/HD12T/năm nhuận/KTH/phụ lục, số tài liệu, r13 7 lý do < 500 ký tự, r19 với mapping plbn-0006.
- `_broken` exit 1 đúng thiết kế. `pack_lint` chỉ còn `[rai]` (chờ A ký).

## Tests — lệnh + kết quả (2026-11-11)
- pytest offline (`--noconftest`) trên 26 module Stage 1–3 → **6 failed, 784 passed, 5 skipped, 24 errors**.
  - 26 module (danh sách review cuối dựng lại từ ledger, vì handoff này chưa ghi): `test_{expr_dates, s1e_derive_dates, safe_expression_vocabulary, uploaded_table_intake_sheet, library_versions_no_major_bump, s1d_finish, lc_inside_hr_profiles_contract, mcp_catalog_aegis, mcp_mock_contract, mcp_tool_contracts_doc, mcp_requirements_doc, s2a_library_defs, s2b_library_defs, hr_bhxh_decrease_pack, hr_bhxh_increase_pack, jsonsafe_outputs_dates, spilled_table_refs, dwf_usage_token_strategy, s3_h5_pack, hr_07a_econtract_import_pack, hr_07a_econtract_import_pack_golden, intent_router_golden, intent_golden_fixture, library_packs_trial_green, intent_r8_kb_golden, pack_lint_display_labels}.py` (review cuối: 6 failed = baseline, 963 passed, 4 skipped, 23 errors PG — số khác vì bộ dựng lại có thể khác bộ gốc).
  - 6 failed = đúng danh sách baseline HEAD (stage-1-done), không có fail mới.
  - 5 skipped: OQ-T16; 3 test cần workbook/xlsx local của B; 1 test cần embedding model (chạy trong image EKS).
  - 24 errors = fixture PG/Temporal.
- `scripts/lint-guardrails.sh` (whole repo) → PASSED WITH WARNINGS; 0 warning trên file của nhánh; size budget PASS; legacy-name PASS.
- T-6e offline: `py_compile`, `tsc -p tsconfig.e2e.json`, `playwright test --list --project=hr-07a` (1 test), eslint, `bash -n`, `e2e-local.sh --list` có `hr_07a`; `wf_readiness` hết finding `e2e_lane`.
- secret-scan CLEAN trên mọi file mới/sửa.
- **CHƯA chạy:** bộ PG (`scripts/test-eks.sh`) — thiếu `~/.kube/agentos-eks-dev.yaml` trên máy này. E2E thật (T-9) — cần EKS + tài khoản OQ-T15.

## Quyết định ở Stage 3
1. `factory_scenario.json` chọn workflow theo id ⇒ thêm `wf_hr_07a`, văn bản sinh lại từ pack.
2. Gate tên cũ chặn tiêu đề BU có chữ "Agent" ⇒ thêm một `keep` literal ở SoT `contracts/naming-map.json` (không đổi tiêu đề, không `naming-ignore`).
3. `kb_golden_r8_turns.json` giữ nguyên: dòng 394 là lượt ngoài phạm vi, file giữ nhãn workflow đã nghỉ như đã ghi (giống `wf_hr_12.long_chau`).
4. Golden PPX là danh sách dòng, 4 mẫu eContract là envelope `.records`: hành vi thật của `frame_to_inline` (envelope chỉ khi có lineage). Script E2E đọc được cả hai.
5. Playwright lấy byte file qua sự kiện download của nút "Tải …" (Node không tới được host S3 ký sẵn); vẫn kiểm `download-url` 200.

## Mở cho B / nợ thêm
- **OQ-T20**: ô "Ngày sinh người ký HĐ" (HDTV, sheet Chức danh) đi ra nguyên giá trị ("20/05/1975"), không định dạng dd-MM-yyyy như các ngày khác; nếu sheet thật là ô ngày Excel sẽ ra "1975-05-20 00:00:00". Cùng nhóm OQ-B5.
- Nợ P3: một dòng `cap_hop_le == ''` mà không cờ nào khác bật sẽ được nhận là hợp lệ (hiện các kiểm trước phủ hết); một kiểm chung trên `cap_hop_le` sẽ đóng hẳn.
- OQ-T14, T15, T16, T17, T18, T19; A ký RAI 1.1.0; issue nợ như stage-2-done.

## Cho Stage 4
Senior review toàn nhánh (§8) + scan (§9). Điểm soi thêm: `ly_do_loi` trích ngày sinh / ngày cấp CCCD — không được lọt ra log / audit / guard_event chưa redact; T-3d đổi wire format ngày cho mọi workflow; minor để lại trong ledger (Stage 1–3).
