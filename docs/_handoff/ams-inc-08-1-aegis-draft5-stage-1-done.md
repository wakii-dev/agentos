# Stage 1 done — phần dùng chung (T-18, T-19), 2026-11-06

## Hợp đồng cho stage 2
- Skill ảnh: `table_evidence_image@1.0.0` (library-report 1.3.0). Input `rows`, `title`, `source_note`, `filename` qua step `inputs`; `columns`, `column_map` (`{as, from}`) qua step `params`. Output `report`; ref ở `${<step>.report.ref}` = `minio://<bucket>/tenants/<tenant>/runs/<run>/<step>/<filename>`.
- Skill đính kèm: `mcp_jira_files_write_jira_add_attachment@1.0.0` (library-atlassian-aegis 1.6.0), L3. Input `issue_key`, `filename`, `file_ref`, `mime` (luôn gửi `image/png`). Output `attachments[]`. `filename` theo `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`.
- Dòng server pack W1: `jira-files-write`, transport aegis, `approver_pat`, credential_system jira, `X-Jira-Token`, L3, allow `jira_add_attachment`, base_url mock `http://mcp-mock-jira-files-write.agentos.svc.cluster.local:8000/mcp/jira-files-write`, display "Jira — đính kèm tệp".
- `jira_get_issue` trả `attachments[].filename` (dùng cho AD-36).

## Lưu ý stage 2
- Engine golden gọi `run_skill_spec` trực tiếp: không materialize, không có `report.ref`, không qua `call_tool` ⇒ cần stand-in, và golden không chứng minh chuyển base64 (đã có test hub).
- Chưa kiểm: `${run_id}` trong `inputs` bước report (mới thấy ở `params` bước MCP).
- `Đã thu` hiện True/False; cần cột chữ trước skill ảnh. Số không có dấu phân cách, giữ nguyên số.
- `dwf-tool-bindings.json` dòng ~1804 ghi write server không có add_attachment ⇒ cập nhật khi W1-02 gắn tool.

## Số đo (orchestrator chạy lại)
ruff sạch; test_report_png + test_report_delivery 48 passed; test_mcp_file_input 20 passed (sau AD-37); pack_lint 2 pack 0 finding.
T-19 báo 5 failed + 74 errors trên 23 file, danh sách giống baseline sạch (agent so, chưa kiểm PG).

## Chưa kiểm
PG, kho artifact thật, aegis thật, Temporal, thân request ~7 MB qua Kong/Higress, Console (T-22). Tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.

## AD-37 (orchestrator, sau báo cáo T-19)
Từ chối gửi tệp cho server zone=external; test tương ứng đổi theo. Egress guard + hash phê duyệt chỉ chạy cho vùng ngoài, nên với jira-files-write bảo vệ là bước duyệt + approver_pat.
