# ams-sr-09-1 — #2954 viết lại 2.1–2.4 theo khuôn SR-06.1 (done, chưa commit)

> Spec: `docs/specs/ams-sr-09-1.html` (approved 2026-12-09, bản #2954: RW-1…RW-9, AD-16…AD-22, OQ-15…OQ-20).
> Nhánh `feat/2954-sr-09-1-rewrite` (worktree `tmp/wt-2954`) trên `origin/ci` d003fa1c6.

## Files changed

| File | Thay đổi |
|---|---|
| `packs/authoring/blocks/ams_confirm_evidence.json` (mới) | Block bằng chứng confirm: `ib_start`, `ib_ticket`, `ib_facts`, `ib_opinion`, `ib_people`, `ib_image_fetch`, `ib_image_ocr`, `ib_images`, `ib_title_ict`, `ib_title_lc`, `ib_titles` — biểu thức lấy nguyên `ams_data_export` (SR-06.1). Không kết luận. external_tables `ams_monitors` (W1), `ams_data_export_words`, `ams_title_policy_ict`, `ams_title_policy_lc` (W7, #3007 thay `ams_title_rank`). |
| `packs/authoring/fragments/wf_ams_sr_09_1.json` | 3.0.0: `include_blocks` ams_confirm_evidence trước `s00v`; bỏ `s00_entry`, `s00a`, `s02a_confirm_facts`, `s02b`, `s02c`, `s05ar`, `s05dr`, `s06r`; mới `s02a_confirm` (SR-06.1 + owner), `s07_w104` (W1-04, keep_status); trigger chỉ chat; input `issue_key` bắt buộc, thêm `image_max_*`, `title_first` (mặc định tenant), bỏ `ticket`, `confirmers`. |
| `packs/authoring/fragments/wf_ams_sr_09_1_remind.json` | xoá (workflow nhắc gỡ khỏi pack; loader archive bản đã cài). |
| `packs/ams-w6-access-config-admin.json` | splice: SR-09.1 = fragment + block (khớp `finish()` riêng pack), gỡ remind (workflows, intent_labels, workflow_tenants), thêm server `ict-employee-title`, `lc-employee-title`, `tenant_params` `ams_title_first` / `image_max_*`. |
| `packs/authoring/ams-w6-access-config-admin.json` | `include_workflows` = [SR-09.1]; tenant_params. |
| `packs/ams-w1-ticket-coordination.json` + overlay | `ams_required_fields` 1.38.0 (5 câu `ask` SR-09.1 dạng «thiếu …»), W1-01 1.124.0 (overlay cùng số). |
| `packs/sync/manifest.json` | W7 trước W6 (AD-20). |
| goldens `wf_ams_sr_09_1.jsonl` / `_broken` | 33 ca (khuôn mới, gồm reporter là owner ⇒ không cần confirm) + broken 2 ca; remind goldens xoá. Golden gắn bảng chính sách giả lập `mock_title_policy` (như golden SR-06.1); ca chức danh chưa rõ cấp đổi thành chức danh chưa được miễn ⇒ hỏi W1-04. |
| tests | `test_ams_2757_sr091_pack.py` viết lại; sửa `test_s1_w6_pack.py`, `test_s3_w6_pack.py`, `test_ams_2924_sr_support_request.py`, `test_ams_2757_sr091_w1.py`, `test_ams_2420_image_shrink.py`, `test_ams_2102_log_trace_followups.py`, `test_s1c_route_handoff.py`. |
| `scripts/.ticket-note-baseline.tsv`, `.user-text-baseline.tsv` | gỡ dòng `s06r_handoff`, `wf_ams_sr_09_1_remind`. |
| spec | §Requirements RW, §Design AD-16…AD-22, OQ-15…OQ-20, Tasks. |

## Contracts

- SR-09.1 → W1-02 (`s06_handoff`): như 2.2.1, bỏ `labels`.
- SR-09.1 → W1-04 (`s07_w104`): `cause, greeting, issue_key, keep_status=true, requester_action, result, reply_body`; `item_key ${issue_key}:reply`, `single_card`.
- W1-01 → SR-09.1: `issue_key` (bắt buộc), `monitor` (ib_start), project/issue_type như cũ.
- Pha 6.1: «1. Confirm» thuộc To Do ⇒ W1-01 quét lại khi dự án comment (đã kiểm Jira: 857 = 857).

## Verify

- `pack_lint` W1 sạch; W6 chỉ `rai` (đỏ sẵn: A chưa ký 1.2.0). `check_pack_versions --base origin/ci` rc=0.
- Golden offline (OCR double `test_ams_2757_sr091_pack.OCR`): 32/32 strict 1.0, evidence 1.0; broken exit 1.
- EKS (`scripts/test-eks.sh`, 14 file): 542 passed, 18 failed — cả 18 đỏ sẵn trên ci d003fa1c6 (so danh sách).
- Secret scan: BLOCK=0 WARN=0.

## Còn mở

- OQ-19 chốt: giữ mẫu cố định (RW-7b không làm). OQ-20 chốt: owner / Phó phòng / Trưởng phòng đồng ý là đủ, không phụ thuộc chức danh reporter (golden 32 ca).
- RAI W6: A ký lại (đã đỏ trước #2954).
- #3009: block nối block để `ams_data_export` dùng chung `ams_confirm_evidence`.
- `docs/integrations/mcp-requirements.html`, `mcp-tool-contracts.html` (bản chụp danh mục #2370) còn nhắc remind.
- T-15 E2E dev sau merge; credential bước mới (`ib_ticket` jira `skill_owner_secret`, title `item_actor_sso`) kiểm sau deploy.
