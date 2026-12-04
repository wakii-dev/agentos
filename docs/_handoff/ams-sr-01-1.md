# ams-sr-01-1 — Execution Prompt
> Spec: docs/specs/ams-sr-01-1.html (Draft 3, B đã duyệt phạm vi 2026-12-04) · Issue #2724 · Stages: 3

## TASK
Viết lại `wf_ams_sr_01_1` (pack W5, tenant long_chau, VADS) thành fragment 2.0.0 thay bản sinh S3i-gen 1.2.7, như `wf_ams_sr_04_2` (có duyệt + ghi + đọc lại + W1-02) và `wf_ams_sr_15_1` (đọc ticket, bắt buộc, W1-02). Ca DUY NHẤT: chuyển mã TCQG (gỡ khỏi «mã KH còn lại», gán vào «mã KH đúng») sau AMS duyệt.

## WORKING DIR
`d:\FRT\agentos\tmp\wt-2724`, nhánh `feat/2724-feat-ams-sr-01-1-tcqg-fragment-tay-cho` (từ `ci`). Python: `d:\FRT\agentos\.venv\Scripts\python.exe`. Test offline: `pytest --noconftest -o addopts=""`, PYTHONUTF8=1. Test cần PG không chạy được ở máy này. Không commit trong stage.

## CONTEXT
- Mẫu: fragments `authoring/fragments/wf_ams_sr_04_2.json` (duyệt/ghi/đọc lại/evidence/handoff), `wf_ams_sr_15_1.json` (ticket/bắt buộc/overlay/bảng W5/mcp_servers/external_tables), spec `ams-sr-15-1.html`, test `services/tests/test_ams_2655_sr151_pack.py`, golden `workflow_golden/wf_ams_sr_15_1.jsonl` (+ `_broken`).
- Bản hiện có: pack `ams-w5-customer-vaccination-data.json` (workflow `wf_ams_sr_01_1` 1.2.7, 10 bước, steps s01_get_customer/s02a_get_customer/s02b_jira_get_attachment/s02c_compare/s03_approval/s04a/s04b_update_customer/s06a…/s06b_handoff). Golden cũ `wf_ams_sr_01_1.jsonl` (4 ca) + `_broken`.
- Pack hoàn chỉnh = draft + overlay + fragments. Workbook template KHÔNG có trong repo ⇒ không chạy được `pack_from_template.py --finish`; áp phần chênh vào `packs/ams-w5-customer-vaccination-data.json` và `packs/ams-w1-ticket-coordination.json` bằng tay/bằng gọi `scripts/_pack_from_template_include.py` trên draft+overlay (tự xác minh kết quả khớp bằng test). Pack đã commit lệch bộ sinh sẵn nên chỉ áp phần chênh.
- Hook pre-commit gate I (`scripts/check_pack_versions.py`) đòi bump version workflow / bảng khi đổi; `python scripts/check_pack_versions.py` (và `--base origin/ci`) phải sạch.
- Chỉ làm phần SR-01.1. KHÔNG sửa SR-18.1, từ khoá `ams_use_case_keywords`, bảng `ams_w5_conclusions` hay workflow người khác.

## DESIGN (đã duyệt, tự quyết thêm ghi vào spec §Design «Quyết định tự chọn»)
Luồng: s00a đọc ticket (`mcp_jira_requester_read_jira_get_issue`, như SR-15.1) → s00r_required_agent_comments → s00r_required (`ams_ticket_required_check`, use_case `SR-01.1`, provided = `customer_code`, `customer_code_other`, `tcqg_code`, `attachment_id` nhập tay thắng) → s00b_ticket_facts (column_derive: lấy 4 giá trị từ ticket theo pattern của các dòng bảng, state `out_of_scope` khi project không có dòng trong bảng kết luận SR-01.1 / `need_info` khi thiếu hoặc hai mã không rõ chiều / `ready`) → đọc hồ sơ hai mã (`mcp_rsa_get_customer` 1.0.1, server rsa-by-project, chỉ khi ready) → s02 so sánh (column_derive: tên che + SĐT che + năm sinh bằng nhau ⇒ cùng khách) + kiểm TCQG đang có → rule_table_decision verdict: `not_found`, `different_customer`, `conflict` (mã đúng đang mang mã TCQG khác), `nothing_to_do` (mã đúng đã mang đúng mã và mã còn lại không mang), `ready_to_write` → `approval` (role `ams.approver`, guard verdict==ready_to_write, payload summary có issue_key + dòng hồ sơ che hai mã + tên ảnh, KHÔNG SĐT) → s04a gỡ khỏi mã còn lại (`mcp_rsa_update_customer` changes {tcqg_code: null}) → s04b gán vào mã đúng (changes {tcqg_code: ${tcqg}}) → đọc lại hai hồ sơ → kết quả (updated / không khớp sau ghi ⇒ degrade cho người xem) → `table_evidence_image` (bảng kết quả, chỉ mã KH + TCQG + kết quả, không tên/SĐT) → column_derive ticket_note / reply_* → MỘT `workflow_handoff` sang `wf_ams_w1_02` (single_card, item_key `${issue_key}:conclusion`, item_version từ `ams_requester_version` như SR-15.1). KHÔNG `jira_add_comment`, KHÔNG thẻ duyệt comment riêng, KHÔNG extract/llm_generate, SĐT không vào ghi chú. AMS từ chối thẻ duyệt ⇒ 0 ghi, kết thúc `rejected_no_write` (xem cách SR-04.2 xử lý từ chối).
- Bảng MỚI trong fragment: `ams_w5_tcqg_conclusions` 1.0.0 (cột như `ams_w5_conclusions`): project VADS, use_case SR-01.1; `updated`, `nothing_to_do`, `need_info` ⇒ trả lời Requester (requester_reply_result/cause), không PL; `different_customer`, `conflict`, `not_found` ⇒ pl `Vaccine`, assignee `Truclt`, kèm lý do. `external_tables`: `ams_required_fields`. `mcp_servers` fragment: giữ allow_tools hiện có của `rsa-by-project` (get_customer), `rsa-vaccine` (update_customer L3), `jira-requester-read`; không còn `jira-confluence` ghi.
- W1 `ams_required_fields`: bốn dòng use_case `SR-01.1`: `customer_code` (mã KH đúng `lp\d{18}` đi sau nhãn «đúng»/«cần gắn»), `customer_code_other` (sau nhãn «còn lại»/«sai»/«cần gỡ»), `tcqg_code` (15 số, mẫu SR-18.1), `image` (`image_attachment`). Nhãn nhìn theo chữ đã bỏ dấu của bảng (mẫu pattern các dòng khác). Bump bảng 1.9.0→1.10.0 và `wf_ams_w1_01` 1.94.0→1.94.1 (kiểm lại số version hiện tại trong file, đọc rồi mới bump).
- Contract inputs: giữ khai báo đầu vào tương thích với W1-01 (xem SR-15.1 AD-5 cờ `handoff_carried`, và bộ `widen_contracts`) để KHÔNG đổi hợp đồng của workflow khác; `customer_code`, `customer_code_other`, `tcqg_code`, `attachment_id` chuyển thành tuỳ chọn.

## STAGES (DAG)
### Stage 1 (song song, FILE KHÔNG TRÙNG)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A | Fragment `wf_ams_sr_01_1` 2.0.0 + overlay W5 (`workflows.wf_ams_sr_01_1 = {"deploy": false}`, `include_workflows`, bỏ khối tác giả cũ, `_comment`) + áp delta vào pack W5 hoàn chỉnh (workflow mới, bảng mới, servers) | `packs/authoring/fragments/wf_ams_sr_01_1.json`, `packs/authoring/ams-w5-customer-vaccination-data.json`, `packs/ams-w5-customer-vaccination-data.json` |
| B | W1: 4 dòng `ams_required_fields` + bump bảng + `wf_ams_w1_01` ở authoring VÀ pack hoàn chỉnh, các test ghim version W1 (tìm bằng grep `1.9.0` / `1.94.0` trong `services/tests`) | `packs/authoring/ams-w1-ticket-coordination.json`, `packs/ams-w1-ticket-coordination.json`, các `services/tests/test_*.py` ghim version (liệt kê trước khi sửa) |
- Exit gate A: `json` hợp lệ; fragment nạp được bởi `scripts/_pack_from_template_include.py` (không `FinishError`); `pack_lint.py` 0 finding trên pack W5; shipped workflow == fragment (id, name, version, status, data_classes, data_purpose, golden, step ids trừ `*_notice_approval`).
- Exit gate B: `python scripts/check_pack_versions.py` sạch; các test W1 liên quan xanh; 4 pattern chạy đúng trên text ticket giả (đưa ca đúng, ca thiếu nhãn, ca một mã) qua chính code của `ams_ticket_required_check`.
- Handoff: `docs/_handoff/ams-sr-01-1-stage-1-done.md`.

### Stage 2 — Reads: stage-1-done (agent C, một agent)
Golden `workflow_golden/wf_ams_sr_01_1.jsonl` (≥ 9 ca: updated_after_approval, rejected_no_write, different_customer, not_found, conflict, nothing_to_do, need_info (một mã), need_info (không rõ chiều), out_of_scope (project khác), + SĐT không xuất hiện) + `_broken`; `services/tests/test_ams_2724_sr011_pack.py` (mẫu test 2655); sửa `test_s3_w5_pack.py` / `test_s3_w5_golden.py` (SR-01.1 thành «replaced», bỏ ghim 2 bước update và SAME guard cũ), `test_ams_2655_sr151_pack.py` (tập bảng pack = hai bảng); tài liệu hợp đồng sinh lại (`docs/integrations/_tools/build_mcp_tool_contracts.py`, `build_mcp_requirements.py`) nếu `test_mcp_tool_contracts_doc.py` đòi. Exit gate: các pytest offline ở §Verification của spec xanh, `_broken` đỏ đúng chủ ý, lệch so với nền sạch `origin/ci` chỉ là các test đã đỏ sẵn (so DANH SÁCH). Handoff stage-2-done.

### Stage 3 (orchestrator) — review G8, scan G9, commit, MR vào `ci`, sau merge: publish CI + credential + E2E (xem spec T-5). Dừng chờ B trước khi push / merge.

## ORCHESTRATOR
Re-read spec mỗi stage; verify exit gate bằng lệnh; cập nhật spec §Tasks + issue #2724 trong commit.
