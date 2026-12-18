# approval-ux-wave-3 — stage 1 P-A done (A-1..A-3)

Nhánh `feat/3240-approval-ux-wave-3` (issue #3240), worktree `tmp/wt-3240`. Chưa commit, chưa push.
Spec: `docs/specs/approval-ux-wave-3.html` (§Tasks T-A, §Design "P-A — Autonomous Decisions" AD-A1..AD-A5).

## Kết quả ngắn

- Mỗi hàng phiếu duyệt có **một câu chính** (`action_text`) và **câu điều kiện** (`condition_text`). FE hiện câu chính, mã ticket, câu điều kiện, tệp đính kèm, "Nếu từ chối" ở luồng chính. `server.tool`, tham số và dòng "Người duyệt / Thực hiện bằng tài khoản" nằm trong "Chi tiết kỹ thuật" (gập sẵn) ở **mọi** hàng, kể cả hàng `unlabeled`. Câu "Chỉ chạy khi thoả điều kiện của bước" đã bỏ.
- Phiếu FADS-53943 (`jira_update_issue`, chỉ có `issue_key`) giờ có câu: câu bước W1-02 (vd "Gắn Monitor làm người phụ trách của ticket"), nếu không có thì câu `plain` "Cập nhật thông tin của ticket". Không còn tên công cụ ở luồng chính.
- **Còn mở (cần làm trước khi merge, AD-A5):** 12 workflow khác có bước ghi mà tiêu đề còn chữ nội bộ / tên hệ thống. Với thứ tự nguồn của A-1, các phiếu đó sẽ hiện tiêu đề này làm câu chính cho tới khi bước khai `approval_text`. Danh sách ở dưới.

## Hợp đồng hàng mới (`payload.planned_actions[]`, chỉ thêm khoá)

| Khoá | Nguồn | Rỗng khi |
|---|---|---|
| `action_text` | `approval_text` của bước → `title` của bước → `plain` của tool (`approval_labels.json`) | không nguồn nào có chữ ⇒ `""` (FE: `lines[0]` → `label` → "Thực hiện một thao tác của quy trình") |
| `condition_text` | `approval_condition` của bước | chưa khai ⇒ `""` (FE: `conditional` ⇒ "Có thể không thực hiện, tuỳ dữ liệu của ticket") |

- Hai câu đi qua `_text` (che ref nền tảng, cắt `MAX_VALUE_CHARS`). Chữ tĩnh, không thay `${…}`.
- Khoá cũ giữ nguyên. `label` giờ chỉ có khi file nhãn khai `label` (4 tool Jira có; tool mới chỉ có `plain`). `lines` vẫn luôn có với tool có nhãn.
- Candidate (`mcp_egress_bindings.egress_candidates`, thuần) mang thêm `title` / `approval_text` / `approval_condition` của bước (chỉ khoá có chữ), cho cả hàng `for_each`. Mã băm binding chỉ tính trên `arguments` nên không đổi.
- Khoá bước mới đăng ký ở: `contracts/schemas/worker-pack.schema.json` (`WorkerPackSkillUsageStep`, đóng) + `contracts/generated/{python,ts,rust}` + `STEP_KEYS` của `scripts/_pack_from_template_finish.py`. `dsl.WorkflowStep` đã `extra="allow"`; `skill_library.resolve_step` và `mcp_step.compile_mcp_step` giữ mọi khoá bước nên câu đi tới bước `mcp_call` đã dựng.
- FE getter: `actionTextOf`, `conditionTextOf`, `detailLinesOf` (`services/ui-v2/src/lib/approvalPlannedActions.ts`). Test id mới: `planned-action`, `planned-condition`; `planned-roles` giờ nằm trong `planned-technical`.
- Metric: `agentos_approval_unlabeled_total{tool}` (Counter, `approval_preview.UNLABELED_TOTAL`), tăng mỗi hàng có tool chưa khai trong `approval_labels.json`.

## Tool đã có `plain` (30)

Jira: `jira_update_issue`, `jira_add_comment`, `jira_add_attachment`, `jira_transition`, `jira_add_user_to_project_role`, `jira_add_user_to_group`, `jira_create_issue`, `add_attachment`, `grant_user_access` · Confluence: `confluence_grant_user_space_permissions`, `update_page` · DSMS: `create_warehouses`, `upsert_shop`, `createDsmsShop`, `updateDsmsShop`, `createDsmsWarehouse` · eContract: `create_contract`, `submit_contract_signing` · khác: `upload_content` (EHO), `grant_permission` (IAM), `attach_contract`, `import_dependents` (Inside), `inactivateFamily` (LC), `send_employee_message` (Long Chill), `send_mail`, `update_store_profile`, `request_resubmission` (MKT), `update_customer` (RSA), `create_fim_ticket` (Uservices), `createLeaveRequest` (LC leave).

Câu `label` / `lines` cũ bỏ tên hệ thống: "Sẽ ghi lên Jira: {}" → "Sẽ cập nhật: {}", "Comment lên ticket: {}" → "Thêm bình luận: {}", nhãn "… ticket Jira" → "… ticket".

Nguồn danh sách: mọi định nghĩa `tool_call` trong `packs/library-*.json` + tool `effects: write` mà pack worker tự khai (`mcp_servers`). Test hợp đồng: `test_every_pack_write_tool_has_a_plain_sentence` (thiếu ⇒ đỏ, in tên tool).

## Pack: bước đã khai (W1 pack, `wf_ams_w1_02` 2.1.2 → 2.2.0)

Sửa ở finished pack `packs/ams-w1-ticket-coordination.json` (cách repo đang làm với W1); overlay `packs/authoring/ams-w1-ticket-coordination.json` chỉ nâng version + `_comment`. `pack_version` giữ `0.1.1` (AD-A4). 28 test ghim version W1-02 sửa `"2.1.2"` → `"2.2.0"`.

`approval_text` cho cả 25 bước ghi của W1-02:

| Bước | `approval_text` | `approval_condition` |
|---|---|---|
| s05r / s05hr / s05kr `_jira_update_issue` (chỉ khi từ chối) | Gắn người từ chối làm người phụ trách và Monitor của ticket | — |
| s05kt_jira_add_comment (khi từ chối) | Thêm bình luận hỏi lại người báo | — |
| s06a / s06ha / s06ka / s06kma `_jira_add_attachment` | Đính kèm ảnh bằng chứng vào ticket | Chỉ khi có ảnh bằng chứng và chưa đính kèm trước đó |
| s06b / s06hb `_jira_add_comment` | Thêm bình luận tóm tắt cho team dự án | — |
| s06kb / s06kmb `_jira_add_comment` | Thêm bình luận đề xuất vào ticket | — |
| s06c / s06hc `_jira_update_issue` | Gắn PL, người phụ trách, Monitor và các trường phân loại cho ticket | Chỉ khi còn trường cần cập nhật |
| s06kc / s06kmc `_jira_update_issue` | Cập nhật các trường của ticket theo kết luận | Chỉ khi còn trường cần cập nhật |
| s06qb_jira_add_comment | Thêm bình luận ghi nhận yêu cầu vào ticket | — |
| s06qe_jira_transition | Chuyển ticket sang «1. Confirm» | — |
| s07c / s07hc `_jira_transition` | Chuyển ticket sang team dự án | Chỉ khi ticket còn mở và chuyển được sang trạng thái đích |
| s07t3 / s07kc / s07kmc `_jira_transition` | Chuyển ticket sang «1. Confirm» | Chỉ khi ticket còn mở và chuyển được sang trạng thái đích |
| s06aa / s06ma `_jira_update_issue` | Gắn Monitor làm người phụ trách của ticket | — |

Bước để trống `approval_condition` (guard rối: lane cờ, `dup_comment`, `reply_only`, actor) ⇒ FE hiện câu chung.

## Chưa làm (AD-A5) — 12 workflow còn tiêu đề kỹ thuật trên bước ghi

`wf_ams_log_trace` (ams-log-trace) · `wf_ams_sr_04_1`, `wf_ams_sr_18_2`, `wf_ams_sr_19_1` (W5) · `wf_ams_inc_17_1`, `wf_ams_inc_17_2`, `wf_ams_sr_05_1`, `wf_ams_access_grant` (W6) · `wf_hr_08` (H6) · `wf_hr_10`, `wf_hr_11` (H7) · `wf_mkt_03` (M1).
Ví dụ tiêu đề: "Ghi kết quả + bằng chứng lên ticket → WF-W1-04 (4.1)", "Thực hiện: Ticket về FIM", "Import người phụ thuộc hợp lệ vào Inside", "Cấp quyền space Confluence cho đúng người (đã duyệt)". Cách sửa: khai `approval_text` (và `approval_condition` nếu rõ) cho bước ghi, nâng MINOR từng workflow, sửa test ghim version (vd `wf_ams_sr_05_1` có 31 file test nhắc tới). Lý do tách: mỗi pack có nguồn khác nhau (W5/W6/H6/H7 dựng bằng `--finish` cần xlsx template không có trên máy; log-trace/M1 không qua generator), số test ghim lớn. Có thể kiểm sau khi sửa bằng cách mở rộng `test_w1_02_every_card_write_has_its_own_plain_sentence` ra mọi pack.

## Files changed

- Backend: `services/runtime/tools/approval_preview.py`, `services/runtime/tools/mcp_egress_bindings.py`, `services/runtime/tools/approval_labels.json`
- Hợp đồng: `contracts/schemas/worker-pack.schema.json`, `contracts/generated/python/schemas.py`, `contracts/generated/ts/schemas.ts`, `contracts/generated/rust/schemas.rs`, `scripts/_pack_from_template_finish.py`
- Pack: `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json`, `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json`
- FE: `services/ui-v2/src/components/approvals/PlannedActionsPanel.tsx` (114 dòng), `services/ui-v2/src/lib/approvalPlannedActions.ts`, `services/ui-v2/src/i18n/en/work.json` (+2 khoá, xoá `work.approvals.planned.conditional`), `services/ui-v2/src/i18n/vi.json` (sinh bằng `npm run i18n:extract`)
- Test: `services/tests/test_approval_action_text.py` (mới, 11 test), `services/tests/test_approval_planned_labels.py` (chữ mới), 28 test ghim version W1-02, `PlannedActionsPanel.test.tsx` (+6 ca), `approvalOtherCardsUnchanged.test.tsx` (snapshot: `planned-lines` → `planned-action`)
- Docs: `docs/guide/user-guide.html` (`#approvals-planned`), `docs/guide/agentops-user-guide.html` (đoạn "Nếu duyệt, hệ thống sẽ"), `docs/specs/approval-ux-wave-3.html`

## Exit gate (đã chạy trên máy Windows)

- `python -m pytest services/tests/test_approval_action_text.py services/tests/test_approval_planned_labels.py services/tests/test_approval_preview.py services/tests/test_approval_item_preview.py services/tests/test_approval_preview_files.py --noconftest -o addopts='' -q` → **49 passed**.
- Nhóm rộng (mọi test đổi + `test_dwf_worker_pack_schema`, `test_dwf_pack_from_template`, `test_s1_w1_pack`, `test_mcp_file_input`, `test_2259_auto_approve_actor`, `test_ams_2443_w1_02_start_date`) → **1044 passed, 16 failed, 1 skipped**. 16 test đỏ trùng khít khi chạy lại sau `git stash` (baseline sạch HEAD `2786335`) ⇒ đỏ sẵn, nhánh không thêm test đỏ mới: `test_ams_2054…::test_the_finished_pack_matches_the_overlay_for_the_changed_steps`, `test_ams_2335…::test_no_ams_pack_adds_a_ticket_note_violation…`, `test_ams_2380…::test_the_user_text_lint_is_clean`, `test_ams_2587…` (2), `test_ams_2774…` (2), `test_ams_2807…::test_versions`, `test_s1_w1_02_pic_evidence…` (3), `test_dwf_pack_from_template…` (2), `test_s1_w1_pack…` (3, gồm golden W1-01). `test_ams_2474_comment_one_conclusion.py` lỗi lúc collect (`page_link`) cả trên baseline.
- `test_2511_card_settled_guard.py`, `test_dwf_worker_pack_schema.py` … → 98 passed. **Chưa chạy được**: `test_2511_workflow_settled_guard.py`, `test_ext_t10_bindings_and_seed.py`, `test_ext_t13_a_bindings.py`, `test_approval_actor_ready.py` (cần PostgreSQL), `test_ams_2602_inc022_v130_no_error.py` (thiếu `reportlab`). `bash scripts/test-eks.sh …` không chạy được từ máy này: shim `aws` hỏng dưới Git Bash ⇒ "ECR get-authorization-token failed (profile agentos-dev)".
- vitest (gọi thẳng `node D:\Work\agentos\services\ui-v2\node_modules\vitest\vitest.mjs run …` vì `npx vitest` qua junction báo "Vitest failed to find the runner" ở mọi file, kể cả file không đổi): `src/components/approvals` → **19 files, 277 passed**; `src/lib` + `src/pages/Approvals.test.tsx` → 1044 passed, 2 failed: `auditEventCatalog.test.ts` (thiếu nhãn `workflow.created_from_source` / `workflow.source_drafted`, không thuộc file đổi; chưa chạy trên baseline) và `authToken.test.ts` timeout khi chạy cùng lúc (chạy riêng: 10/10 passed).
- `npm run check:fe`: lint ✓, `check:tokens` ✓, `check:i18n` ✓ (sau khi đổi EN sang "workflow" theo glossary), `check:e2e` ✓, `check:ts` 5 lỗi chỉ ở `IntakeFlowDiagram.tsx` / `workIntakeModel.test.ts` (thiếu `@xyflow/react` trong `node_modules` dùng chung — môi trường; 0 lỗi ở file khác).
- `python scripts/check_pack_versions.py <W1 pack>` → base=2786335 (HEAD) exit 0; `--base origin/ci` → base=f840586 exit 0.
- `scripts/lint-guardrails.sh --staged` (index tạm `GIT_INDEX_FILE`, index thật không đổi) → ALL CLEAN; `scripts/secret-scan.sh --staged` → BLOCK=0 WARN=0 CLEAN. `ruff check` file Python đổi → All checks passed.
- **Chưa chạy**: `make contracts-check` (bộ sinh `scripts/contracts/{node_modules,.venv}` chưa cài trong worktree; client sinh ra được viết tay đúng khuôn của `source_ref` — cần chạy trên máy có bộ sinh, lệch thì lấy bản sinh); ảnh chụp phiếu FADS-53943 sau deploy (§Verification của spec).

`git diff --stat`: 44 files changed, 359 insertions(+), 103 deletions(-); thêm 3 file chưa theo dõi (`test_approval_action_text.py`, handoff này; spec + handoff gốc đã có sẵn trước).
