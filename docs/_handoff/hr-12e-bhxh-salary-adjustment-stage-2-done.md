# hr-12e-bhxh-salary-adjustment — Stage 2 done (T-3, T-4, phần tài liệu của T-5)

> Spec `docs/specs/hr-12e-bhxh-salary-adjustment.html` (v3, Reviewer Log Pass 3) · GitLab #1843 · đọc stage-1-done trước.
> Chưa commit (G4.2). Không đổi engine / op / skill.

## File đổi

| File | Thay đổi |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_12e.json` (mới) | Workflow `wf_hr_12e` "HR-12e - Điều chỉnh lương BHXH" 1.0.0, chỉ `long_chau`, trigger chat, form 2 cột; input `run_date` (date, ISO), `bhxh_salary_template` (file, stored), `bhxh_mapping` (= 12a); 16 bước; `tables` + `mcp_servers` giống hệt 12a |
| `.../packs/authoring/hr-h6-social-insurance.json` | include `wf_hr_12e`, `pack_version` 1.4.0, mô tả worker thêm "điều chỉnh lương BHXH" |
| `.../packs/hr-h6-social-insurance.json` | sinh lại (finisher), sha256 `190f9951a74d0549afec8bf673857225f131dd6a67c46cc91337a8904d058c68` |
| `services/tests/fixtures/workflow_golden/files/d02lt-salary-adjust-marked-template.xlsx` (mới) | mẫu marker GIẢ: dòng 1–6 tiêu đề của mẫu HR (không dòng dữ liệu), dòng 7 = 24 marker, BO2 "Ghi chú lỗi", sheet "Điều chỉnh lương - BHXH" |
| `services/tests/fixtures/workflow_golden/wf_hr_12e.jsonl`, `wf_hr_12e_broken.jsonl` (mới) | 4 case `hsa_*` (tháng 10/2026 14 dòng, qua năm 12/2026, chạy ngày 01/03 ⇒ 02/2026, HR từ chối) + 1 case broken |
| `services/tests/test_hr_bhxh_salary_adjust_pack.py` (mới, 373 dòng) | 19 test (xem dưới) |
| `services/tests/test_hr_bhxh_decrease_pack.py` | `_run(..., template_input="bhxh_template")`; pin 1.4.0, include / workflow / allow_tools / effects có 12e |
| `services/tests/test_hr_bhxh_increase_maternity_pack.py` | so khối server qua 5 fragment, allow_tools có `getSalaryChangeEmployees` |
| `services/tests/test_s2_h6_pack.py`, `test_s1d_finish.py`, `test_hr_bhxh_worker_consolidation.py` | thêm `wf_hr_12e` vào danh sách |
| `services/tests/fixtures/intent_golden/factory.jsonl`, `factory_scenario.json` | f-0211…f-0215 (`workflow:wf_hr_12e`); scenario thêm 12e rồi `intent_golden_run --refresh-factory-scenario` |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại (70 workflow; lc-inside-hr dùng bởi 5 workflow) |
| `docs/guide/user-guide.html`, `agentops-user-guide.html` | đoạn HR-12e sau 12d (VN/EN) |
| `docs/guide/digital-worker-team-test-guide.html` | dòng nhóm An Xử Lý BHXH: 1.4.0, thêm 12e + spec |
| `docs/governance/rai/hr-h6-social-insurance.json` | `data_classes.wf_hr_12e`; revision `2.4-draft` CHƯA KÝ (chữ ký vẫn 1.3.0) |
| `docs/specs/hr-12e-bhxh-salary-adjustment.html` | §Tasks T-1…T-5, Autonomous Decisions, Changelog v3, Reviewer Log Pass 3 |

## Bước của wf_hr_12e

s01 `mcp_lc_inside_hr_get_salary_change_employees@1.0.0` (`{run_date}` ⇒ aegis `{currentDate}`) · s02m/s02j/s02t/s02b/s03/s04/s06b = 12a nguyên byte; s02a = 12a chỉ đổi nguồn sang s01 · **s05k** `column_derive@1.0.1` `khoa_ky='1'` · **s05r** `table_lookup@1.0.0` với `reference: [{"khoa_ky":"1","run_date":"${run_date}"}]` · s05_derive (`run_date` dạng `yyyy-MM-dd`; Y = AE = `dt_text(01 của LAST_N,'dd/MM/yyyy')`, Z = `dt_text(LAST_N,'MM/yyyy')`, LAST_N = ngày cuối tháng trước tháng chạy; AC 'DC'; AG theo tỷ lệ) · s06_check (6 lý do R-8 → `ghi_chu`) · s07_select (24 cột = 24 marker) · s08_fill marker · s09_approval hr.approver.

**Đường `run_date` bảng 1 dòng: CHẠY ĐƯỢC** trên engine hiện tại — 16/16 bước succeeded, 14 dòng vào = 14 dòng ra, data_flow lint không báo gì.

## Số liệu

- Golden 12e: 4 case, `decision_strict` 1.0, `evidence_rate` 1.0, `pii_hits` 0, `unapproved_writes` 0, exit 0. Broken: exit 1, strict 0.0.
- `test_hr_bhxh_salary_adjust_pack.py`: 19 passed.
- Bộ exit gate (13 file, `--noconftest`): 479 passed, 2 skipped, 5 failed, 22 error. Sau đó sinh lại `mcp-tool-contracts.html` ⇒ `test_mcp_tool_contracts_doc` 4/4.
  - 22 error = thiếu fixture `pg_conn` / `pg_store` / `self_hosted_llm` (cần PG harness, baseline).
  - `test_s2_h6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci`: `['rai']` — RAI chưa ký 1.4.0 (có chủ đích).
  - `test_s1d_finish` 3 test ams (`…merge_the_overlay…`, `keeps_the_draft_structure[ams-w1-…]`, `[ams-w6-…]`): ĐỎ SẴN trên HEAD sạch (worktree `760bd0eb`), không liên quan 12e.
- Intent: `test_intent_router_golden` 9 passed (2 error PG baseline); `test_intent_r8_kb_golden` 82 passed.
- `pack_lint hr-h6-social-insurance.json`: 1 finding `[rai]`.
- Finish 2 lần: cùng sha256 `190f9951…8c68`.
- Reverse check: đổi `-1` thành `0` trong LAST_N ⇒ 3 test đỏ (golden, tháng N, file điền); khôi phục ⇒ sha `190f9951…` và 19 passed.
- `bash scripts/lint-guardrails.sh`: 0 BLOCK (333 warning toàn repo, không cái nào ở file của 12e).
- `bash scripts/secret-scan.sh <32 file đổi/mới>`: BLOCK 0, WARN 0, INFO 4 (số mẫu trong test guide, đã whitelist) — CLEAN.
- Mẫu marker: so với dòng 7–8 của mẫu HR chỉ trùng giá trị `1`, `2`, `32` (số cột / tỷ lệ ở tiêu đề), không có dữ liệu cá nhân.

## Còn lại (stage 3 / T-5, T-6)

- Senior review G8, user test, A ký RAI 1.4.0 (khi đó `test_s2_h6_pack` lint xanh), MR vào `ci` với `Closes #1843`.
- T-0: tool aegis `getSalaryChangeEmployees` merge; T-6 chạy thật trên CI.
- Không có ca golden cho 403 (lượt hỏng không có kết luận) — kiểm bằng test `_adhoc`.
