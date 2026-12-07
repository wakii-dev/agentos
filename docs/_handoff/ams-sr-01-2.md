# ams-sr-01-2 — Execution Prompt
> Spec: docs/specs/ams-sr-01-2.html (B đã `approve spec ams-sr-01-2` 2026-12-05) · Issue #2746 · Milestone `ams-sr-01-2` · Stages: 3

## TASK
Thay `wf_ams_sr_01_2` (pack W5, tenant long_chau, VADS, «Inactive Khách hàng») bản sinh tự động 1.2.7 bằng fragment viết tay 2.0.0 theo khuôn `wf_ams_sr_18_1`. Phạm vi CHỈ kiểm tra và phản hồi: tra profile bằng một tool chỉ đọc, đối chiếu mã LP + `isActive`, MỘT thẻ bàn giao sang `wf_ams_w1_02`. Ghi RSA: 0. Không bước duyệt. Không tự ghi Jira.

## WORKING DIR
`d:\private\agentos\tmp\wt-2746`, nhánh `feat/2746-ams-sr-01-2` (từ `origin/ci` 4120a806). Python: `..\..\.venv\Scripts\python.exe` (venv 3.14; repo dùng 3.12, xem AD-5). Test offline: `pytest --noconftest -o addopts=""` với `PYTHONUTF8=1`. Không dùng tham số cwd dạng `/d/...`. KHÔNG commit, KHÔNG push trong stage.

## CONTEXT
- **Mẫu chính:** fragment `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_18_1.json` (2.0.4, published). Chuỗi bước: `s00a_jira_get_issue` → `s00r_required_agent_comments` → `s00l_comment_history` → `s00l_line_values` → `s00r_required` (`ams_ticket_required_check` 1.2.0) → `s00v_requester_version` → `s00b_ticket_facts` (`column_derive` 1.0.1) → `s01a_get_person_by_lcv` (`vac-person-lookup.getVaccinePersonByLcvId`, transport aegis, L0, `token_strategy` user) → `s01b_customer_facts` → `s02a_detect` (`rule_table_decision` 1.1.0) → `s02c_evidence` → `s02d_ticket_text` → `s02e_handoff` (`workflow_handoff` 1.3.0, `allowed_targets` `wf_ams_w1_02`, business_keys `assignee_team`/`pl`/`monitor`/`reply_cause`/`reply_result`). matched ⇒ PL Vaccine + phản hồi; mismatch/no_customer ⇒ reply_only; missing_info/no_monitor/read_failed ⇒ degrade cho người xem.
- **Test/golden mẫu:** `services/tests/test_ams_2652_sr181_pack.py`, `test_ams_2652_sr181_w1.py`; `services/tests/fixtures/workflow_golden/wf_ams_sr_18_1.jsonl` (+ `_broken`); spec `docs/specs/ams-sr-18-1.html`.
- **Bản hiện có:** `wf_ams_sr_01_2` 1.2.7 published trong `packs/ams-w5-customer-vaccination-data.json`, 9 bước (`s01_get_customer`, `s02a_get_customer`, `s02b_jira_get_attachment`, `s02c_compare`, `s03_approval`, `s04_update_customer`, `s06a_jira_add_comment_notice_approval`, `s06a_jira_add_comment`, `s06b_handoff`): có ghi RSA (`update_customer`) và `jira_add_comment` ⇒ sai phạm vi. Overlay `authoring/ams-w5-customer-vaccination-data.json` có khối `workflows.wf_ams_sr_01_2` (data_classes `customer_personal_data`/`ticket`/`ticket_attachment`; data_purpose nói inactive sau duyệt); `include_workflows` hiện `['wf_ams_sr_04_2','wf_ams_sr_15_1','wf_ams_sr_18_1','wf_ams_sr_01_1']`. Golden cũ `wf_ams_sr_01_2.jsonl` + `_broken`.
- **W1** (`packs/ams-w1-ticket-coordination.json`): `wf_ams_w1_01` 1.95.2, `wf_ams_w1_02` 1.58.1; `ams_required_fields` 1.11.0 (cột use_case, field, label, pattern, source, ask, tier; SR-18.1 có 4 dòng image/lcv_code/tcqg_code/shop_code, mẫu lcv `(?<![a-z0-9])lp\d{7,18}(?!\d)`); `ams_use_case_keywords` 1.32.0 (SR-01.2 chỉ có «inactive khách hàng», «gộp mã KH», weight 1, project rỗng); `ams_use_case_fields` 1.37.0 KHÔNG có dòng SR-01.2. Đọc số version hiện tại trong file rồi mới bump.
- **Pack hoàn chỉnh = draft + overlay + fragments.** Workbook template không có trong repo ⇒ không chạy được `pack_from_template.py --finish`; áp phần chênh vào pack W5 và W1 bằng tay hoặc bằng `scripts/_pack_from_template_include.py` trên draft + overlay, tự xác minh bằng test (cách làm của ams-sr-01-1). Không chạy `widen_contracts` trên toàn pack đã commit.
- **PHÁT HIỆN:** ticket thật VADS-33507 («Hỗ trợ ẩn/xóa thông tin do KH … đã mất») không chứa từ khoá nào ⇒ hiện không route về SR-01.2. Từ khoá của sheet: inactive, Khách hàng, vô hiệu hóa, ngừng hoạt động, khóa profile. Theo tiền lệ SR-18.1 (bản 6): CHỈ thêm cụm của sheet, KHÔNG thêm cụm ngoài sheet («ẩn/xóa thông tin», «đã mất») để ép route ⇒ OQ-11 hỏi AMS.
- **Môi trường:** không có kubeconfig EKS trên máy ⇒ `scripts/test-eks.sh` chưa chạy được. Hook pre-commit gate I (`scripts/check_pack_versions.py`) đòi bump version khi đổi; `check_pack_versions.py` và `--base origin/ci` phải sạch.
- Chỉ làm SR-01.2. KHÔNG sửa SR-18.1, SR-01.1, bảng `ams_w5_conclusions` / `ams_w5_tcqg_conclusions`, hay workflow người khác (trừ bump version bắt buộc của W1).

## OWNER DECISIONS
- B 2026-12-04: phạm vi chỉ kiểm tra và phản hồi, không ghi RSA, không gọi `inactive-person`.
- B 2026-12-04, OQ-1: bắt buộc = mã profile KH (mã LP HOẶC SĐT, ít nhất một), mô tả lỗi, ảnh; họ tên, Hành động, Lý do không bắt buộc riêng.
- B 2026-12-04, OQ-2: phương án tạm: workflow chỉ xác nhận mã LP tồn tại và `isActive`; AMS tự đối chiếu họ tên với ảnh.
- B 2026-12-04, OQ-9: thẻ AMS hiện họ tên ghi trên ticket nguyên văn (Requester nhập, không từ RSA, không qua LLM).
- OQ-5, OQ-6: tự chọn tạm theo AD-1 / AD-2 trong spec §Design, chờ AMS xác nhận (KHÔNG phải B chốt).
- OQ-3, OQ-4, OQ-8, OQ-10, OQ-11: còn mở; cách xử lý tạm ở AD-3, AD-4, AD-6 và Stage 1 Agent B.

## CONSTRAINTS
G0 (harness: Context + Tool + Validation + Security + Governance), G4 (đọc module + caller + một ví dụ mẫu; mọi symbol phải grep xác nhận tồn tại; không gold-plating), G5, G6 (không LLM trên dữ liệu cá nhân), G9 (scan trước commit), P1.2 (không per-case hardcode; tên use case chỉ ở test/fixture), P2.3, P8.1 (commit chỉ sau khi B test và xác nhận). Cấm: tool ghi RSA, `approval`, `jira_add_comment`/`update_issue`/`add_attachment`/`transition` do workflow tự gọi, `extract`, `llm_generate`, đọc họ tên/SĐT/ngày sinh từ RSA. Không đưa mã LP thật, họ tên thật, username, mật khẩu, token, host nội bộ vào file hay fixture (dữ liệu tổng hợp). Không mở rộng `generate_skill_specs`. Chữ hiển thị theo P4 (không «agent», «archetype», «op-chain», «trợ lý»).

## DESIGN (rút gọn; bản đầy đủ ở spec §Design)
- `wf_ams_sr_01_2` 2.0.0 = fragment viết tay `authoring/fragments/wf_ams_sr_01_2.json` theo khuôn SR-18.1. Overlay W5 đặt `workflows.wf_ams_sr_01_2 = {"deploy": false}`, cập nhật `data_purpose` (chỉ đọc, kiểm tra và phản hồi, không ghi RSA), thêm `wf_ams_sr_01_2` vào `include_workflows`; áp delta vào pack hoàn chỉnh W5.
- Luồng: đọc ticket (tài khoản người chạy) → kiểm bắt buộc (use_case `SR-01.2`) → ticket facts (mã LP, họ tên ghi trên ticket nguyên văn nếu có theo dạng `LP… - Họ tên`, mô tả, ảnh) → tra `getVaccinePersonByLcvId` (chỉ khi đủ dữ liệu) → customer facts chỉ dùng `lcvId` + `isActive` → `rule_table_decision`: `missing_info`, `no_monitor`, `read_failed`, `no_customer`, `already_inactive` (isActive=false), `matched` (isActive=true) → evidence (`table_evidence_image`: chỉ mã LP + trạng thái + kết luận) → ticket text (ghi chú cho AMS gồm họ tên ghi trên ticket nguyên văn, không qua LLM) → MỘT `workflow_handoff` sang `wf_ams_w1_02`.
- Kết luận: matched ⇒ PL Vaccine + phản hồi «khớp» (chỉ xác nhận mã LP tồn tại và đang hoạt động; không khẳng định đã inactive, không hứa xử lý). already_inactive / no_customer ⇒ reply_only nêu lý do. missing_info / no_monitor / read_failed ⇒ degrade như SR-18.1 (missing_info do W1-01 hỏi lại).
- `mcp_servers` fragment: chỉ `vac-person-lookup` `allow_tools [getVaccinePersonByLcvId]` như SR-18.1.
- W1: `ams_required_fields` thêm dòng SR-01.2: `image` (`image_attachment`), `customer_code` = MỘT dòng mẫu hai nhánh «mã LP hoặc SĐT, ít nhất một» (cơ chế dòng regex `|` theo AD-14 spec ams-sr-18-1; agent PHẢI xác minh trên code `ams_ticket_required_check`, nếu không đúng ⇒ DỪNG và báo), `description` (mô tả lỗi) nếu cơ chế hỗ trợ trường mô tả (kiểm cách SR-15.1 / SR-18.1 lấy «mô tả lỗi»; không có nguồn sẵn ⇒ ghi OQ, không tự chế). `ams_use_case_keywords` thêm 3 cụm của sheet cho SR-01.2 (project VADS): «vô hiệu hóa/hoá», «ngừng hoạt động», «khóa/khoá profile»; không phá dòng SR-18.1 «active lại» (`none_of` đã chứa các cụm này). `ams_use_case_fields`: thêm dòng VADS · SR-01.2 nếu SR-18.1 matched cần (đối chiếu cách SR-18.1 lấy PL: `handoff_inputs` pl hay bảng). Bump version mọi bảng/workflow đổi.
- AD-1…AD-6 ở spec §Design.

## STAGES (DAG)
### Stage 1 — song song, FILE KHÔNG TRÙNG
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A | Fragment `wf_ams_sr_01_2` 2.0.0 + overlay W5 + áp delta vào pack W5 hoàn chỉnh | `packs/authoring/fragments/wf_ams_sr_01_2.json` (mới), `packs/authoring/ams-w5-customer-vaccination-data.json`, `packs/ams-w5-customer-vaccination-data.json` |
| B | W1: dòng `ams_required_fields` SR-01.2, 3 cụm từ khoá, `ams_use_case_fields` nếu cần, bump bảng và `wf_ams_w1_01` ở authoring VÀ pack; các test ghim version W1 (liệt kê bằng grep trước khi sửa) | `packs/authoring/ams-w1-ticket-coordination.json`, `packs/ams-w1-ticket-coordination.json`, các `services/tests/test_*.py` ghim version W1 |
(đường dẫn pack: `services/runtime/workforce_seed/packs/`)
- **Exit gate A:** JSON hợp lệ; `scripts/_pack_from_template_include.py` nạp fragment không `FinishError`; `scripts/pack_lint.py` 0 finding trên pack W5; workflow shipped == fragment (id, version, status, data_classes, data_purpose, golden, step ids).
- **Exit gate B:** `scripts/check_pack_versions.py` sạch; mẫu bắt buộc chạy đúng trên ticket giả qua chính code `ams_ticket_required_check` (đủ, thiếu ảnh, thiếu mã KH, chỉ SĐT, thiếu họ tên); ticket giả có «vô hiệu hóa» / «ngừng hoạt động» / «khóa profile» route về SR-01.2; ticket «active lại mã KH» vẫn về SR-18.1.
- **Handoff:** `docs/_handoff/ams-sr-01-2-stage-1-done-A.md`, `docs/_handoff/ams-sr-01-2-stage-1-done-B.md` (file đổi · contract/shape · số test · version đã xác minh).

### Stage 2 — Agent C, Reads: stage-1-done-A và -B
- Golden `services/tests/fixtures/workflow_golden/wf_ams_sr_01_2.jsonl` viết lại (≥ 8 ca: matched, already_inactive, no_customer, read_failed, missing_info thiếu ảnh, missing_info thiếu mã KH, chỉ SĐT ⇒ need_info, thiếu họ tên nhưng đủ ⇒ không need_info; kèm khẳng định không có SĐT / họ tên từ RSA trong output) + `_broken` (đỏ đúng chủ ý).
- Test mới `services/tests/test_ams_2746_sr012_pack.py` (mẫu `test_ams_2652_sr181_pack.py`): 0 tool ghi RSA, không approval, không `jira_add_comment`, MỘT handoff `wf_ams_w1_02`, thẻ có họ tên ticket nguyên văn, không LLM, không trường tên/SĐT/ngày sinh từ RSA.
- Sửa `test_s3_w5_pack.py` / `test_s3_w5_golden.py` nếu ghim bản sinh SR-01.2 (SR-01.2 thành «replaced»); sinh lại tài liệu hợp đồng nếu `test_mcp_tool_contracts_doc.py` đòi (`docs/integrations/_tools/build_mcp_tool_contracts.py`, `build_mcp_requirements.py`).
- **FILES TO WRITE:** `services/tests/fixtures/workflow_golden/wf_ams_sr_01_2.jsonl`, `…_broken.jsonl`, `services/tests/test_ams_2746_sr012_pack.py`, `services/tests/test_s3_w5_pack.py`, `services/tests/test_s3_w5_golden.py`, tài liệu hợp đồng nếu cần.
- **Exit gate:** pytest offline xanh trừ đúng danh sách BASELINE; `_broken` đỏ đúng chủ ý. Handoff `docs/_handoff/ams-sr-01-2-stage-2-done.md`.

### Stage 3 — orchestrator
Review G8 (senior reviewer, mô hình mạnh nhất), scan G9, cập nhật spec §Tasks + issue #2746. KHÔNG commit cho tới khi B test và xác nhận (P8.1). Push / MR chỉ khi B yêu cầu. `scripts/test-eks.sh` và E2E CI chạy sau khi có kubeconfig và sau publish.

## ORCHESTRATOR
Re-read spec mỗi stage; mỗi agent trả về được kiểm bằng LỆNH (test/grep/build), không tin lời kể; FAIL ⇒ quy trình G4.3 trong stage đó, không bỏ qua; ghi handoff rồi mới mở stage kế; cập nhật spec §Tasks + issue #2746 cùng thay đổi.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại đúng phần thiếu. Cơ chế «ít nhất một trong mã LP hoặc SĐT» không chạy trên `ams_ticket_required_check` ⇒ DỪNG, báo orchestrator, không tự chế. Hạ tầng EKS không có ⇒ ghi «chưa chạy», không mock thay. Công cụ tra doc không có ⇒ ghi `unverified`. Test đỏ không do thay đổi này ⇒ chứng minh trên nền sạch (BASELINE) rồi ghi issue một dòng, không sửa ngoài phạm vi.

## FINAL EXIT
R-1…R-13 ✅ (R-13 Could, hoãn theo OQ-8) · pytest offline xanh trừ BASELINE · `check_pack_versions.py` (và `--base origin/ci`) sạch · `pack_lint.py` 0 finding · `bash scripts/secret-scan.sh` CLEAN · review 0 P0–P1 · `test-eks.sh` và E2E CI qua W1-01 sau khi có kubeconfig và publish (nếu chưa: ghi «chưa chạy», chờ). Commit chỉ sau khi B xác nhận.

## BASELINE
Nền sạch `origin/ci` 4120a806, bộ test liên quan, offline Python 3.14: **365 passed, 9 failed, 1 error có sẵn** (so DANH SÁCH, không so số):
- `test_s1_w1_pack.py::test_golden_passes_offline[wf_ams_w1_01]`, `[wf_ams_w1_02]`, `[wf_ams_w1_03]`, `[wf_ams_w1_04]`
- `test_s1_w1_pack.py::test_ticket_note_is_appended_to_the_comment_only_when_passed`
- `test_s1_w1_pack.py::test_a_long_ticket_note_is_capped_and_says_so`
- `test_s1_w1_pack.py::test_monitor_and_field_tables_are_data_usernames_only`
- `test_s1_w1_pack.py::test_w1_01_ask_back_is_written_as_the_ticket_monitor_or_the_approver`
- `test_s1_w1_pack.py::test_inc21_boom_tickets_route_to_their_workflow_and_exclusions_do_not`
- ERROR `test_s3_w5_pack.py::test_installs_and_publishes_only_once_bound`
- `scripts/check_pack_versions.py` sạch.
