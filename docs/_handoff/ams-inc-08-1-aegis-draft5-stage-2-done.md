# Stage 2 done — W1-02 (T-20), 2026-11-06

## Hợp đồng cho INC-08.1 (T-21)
`wf_ams_w1_02` 1.7.0. Input mới (tuỳ chọn, advanced, handoff_only): `assignee_team`, `evidence_ref`, `evidence_filename`. Có ref mà thiếu tên tệp ⇒ bước đính kèm lỗi, 0 lần ghi.
Thứ tự: s01_mapping (guard not assignee_team) → s02a_jira_get_issue → s02b_jira_get_edit_fields → s02c_team_pic (guard assignee_team) → s02d_evidence_check (guard evidence_ref) → s02e_transform → s03_mapping → s04_narrative → s05_approval → s06a_jira_add_attachment → s06b_jira_add_comment → s06c_jira_update_issue → s07a/b/c.
Bảng `ams_team_pic` 1.0.0 (project, team, assignee, assignee_role); đội `ict`, `payment` cho FADS. Server `jira-files-write` đã khai.

## Quyết định
- Tra đội ở bước `table_lookup` riêng, không đưa bảng vào `s02e_transform`, vì `s04_narrative` nhận toàn bộ cột của bước đó: mô hình không thấy SM đội khác.
- Tên tệp đính kèm chỉ ở `s02d_evidence_check`, không vào ngữ cảnh mô hình.
- Không có đội + không có bằng chứng: tham số ghi Jira giống hệt bản cũ (15 ca, 87 lời gọi); ngữ cảnh mô hình chỉ thêm khoá rỗng.

## Số đo
Golden W1-02 rc=0 (20 ca), _broken rc=1. Test W1: danh sách đỏ trùng origin/ci, 77 mục (27 failed + 50 errors). pack_lint 41 finding như origin/ci. W1-01/03/04 không đổi.

## Chưa kiểm
PG, Temporal, aegis thật, LLM thật, `pack_from_template.py --check` (không có xlsx), `planned_actions` cần DB, KhiemHT trên Jira, RAI revision. Tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.
