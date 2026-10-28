# ams-w1-finish-123 — done (2026-10-28)

Pack `ams-w1-ticket-coordination`, nhánh `feat/dieppnn/ams-w1-02-aegis`. Chưa commit / push.

## Files đổi

| File | Đổi gì |
|---|---|
| `docs/specs/_tools/dwf_catalog.py` | SERVERS: `jira.jira_get_edit_fields` (read L0) + server mới `jira-files` (`jira_get_attachment`). SYSTEM_MAP không đụng |
| `docs/specs/_tools/dwf-tool-bindings.json` | `WF-W1-01#1` + `jira-files: [jira_get_attachment]`; `WF-W1-02#2` + `jira_get_edit_fields`; sửa note (#1, #2, #6) |
| `tools/mcp_mock/fixtures/jira.json` | + `jira_get_edit_fields` (records theo `issue_key`; mặc định synthetic: PL = 23 mã masterdata, Chuỗi = 8 giá trị B nêu, Monitor kiểu user) |
| `tools/mcp_mock/fixtures/jira-files.json` | **mới** — `jira_get_attachment` theo hợp đồng aegis (input chỉ `attachment_id`, records theo `attachment_id`) |
| `infra/kind/mcp-mocks.yaml` | `jira-files` cùng pod `mcp-mock-atlassian` + Service `mcp-mock-jira-files` |
| `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` | 1.4.0: + `mcp_jira_jira_get_edit_fields`, + `mcp_jira_files_jira_get_attachment` |
| `packs/drafts/ams-w1-ticket-coordination.json` | sinh lại (xem "Cách sinh") |
| `packs/authoring/ams-w1-ticket-coordination.json` | W1-01 1.5.0, W1-02 1.2.0, bảng `ams_pl_chain`, server `jira-files` |
| `packs/ams-w1-ticket-coordination.json` | finished — sinh lại, không sửa tay |
| `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl`, `wf_ams_w1_02{,_broken}.jsonl` | golden |
| `services/tests/test_s1_w1_pack.py` | double cho 3 ticket mới + kiểm nội dung tệp có trong `document`; 2 test ghim mới |
| `services/tests/test_{atlassian_aegis_library_defs,mcp_mock_contract,mcp_mock_catalog,mcp_mock_multi_server}.py` | thêm `jira-files` / `jira_get_edit_fields`, library 1.4.0 — **sửa nhưng KHÔNG chạy** (quy tắc task: chỉ chạy test pack W1) |
| `docs/specs/ams-w1-0{1,2}-aegis.html` §Tasks (T-9), `docs/project/tracker.md` §6 | đồng bộ |

## Cách sinh (thay `pack_from_template.py --finish`)

`pack_from_template.py --finish` bắt buộc `--template ams=… --template hr=…`. Workbook AMS local
(`review/DW-AMS/…v02-template.xlsx`) thiếu sheet `Digital worker` / `Worker-Workflow-Skill`, và
không có workbook HR ⇒ lệnh trả exit 2. Theo tiền lệ handoff W1 2026-10-28:
1. Mô phỏng 2 hàng đổi (`WF-W1-01#1`, `WF-W1-02#2`) qua chính `_pack_from_template_build._steps`;
   với binding CŨ ⇒ **byte-identical** với draft đã check-in; với binding mới ⇒ splice vào draft
   (bước kế nối `depends_on`, server qua quy tắc `_servers`).
2. Finish = `_dwf_finish_support._finished()` (finish → derive_dispatch → widen_contracts →
   check_markers, đúng hàm của `--finish`). Chỉ `ams-w1-ticket-coordination.json` đổi.
Cần KhoiPD chạy `pack_from_template.py --check` với xlsx thật để xác nhận.

Id bước do generator đặt: W1-01 thêm `s01c_jira_get_attachment`; W1-02 `s02b_transform` →
**`s02c_transform`** (thêm `s02b_jira_get_edit_fields`). Overlay + golden đổi khoá theo.

## Việc 1 — W1-01 đọc tệp văn bản ✅
- `s01c` đọc `attachments.0` khi `mime_type` ∈ {text/plain, text/csv, text/markdown, text/html,
  text/xml, application/json, application/xml}; text nối vào `s02_detect.document` và text chấm
  từ khoá `s07a`.
- Ảnh/PDF/xlsx ⇒ bỏ đọc, **run degraded** có lý do, phần còn lại vẫn chạy; không có tệp ⇒ bỏ qua
  không degrade (`unless`).
- Giới hạn: chỉ xét tệp ĐẦU TIÊN (guard không lọc được danh sách); ticket ảnh trước, txt sau ⇒
  không đọc txt.

## Việc 2 — nhận diện use case ✅ (verify, không viết lại)
- Đã verify **W1-01 không hardcode project**: `project_key` = regex tiền tố; mọi flow đích nhận
  `project_key: string`. Trigger poll dùng `tenant_params.ams_projects` (dữ liệu) ⇒ project mới
  chỉ cần thêm vào đó.
- Phát hiện + sửa: `wf_ams_w1_02.inputs.project_key` là **enum cứng 5 project** ⇒ đổi `string`.
- Từ khoá (42 regex) + `ams_use_case_routes` vẫn là dữ liệu pack; không phủ ⇒ "AMS chọn tay".

## Việc 3 — W1-02 PL + Chuỗi + Monitor 🟡 (logic ✅, dữ liệu Chuỗi chờ AMS)
Shape `s02c_transform.rows_derived.0.fields` → `s06b jira_update_issue.arguments.fields`:
```
{"duedate": "YYYY-MM-DD", "labels": [...], "assignee": {"name": u},
 "customfield_10530": [{"id": <allowed id>}],   # PL  (value nếu option không có id)
 "customfield_11408": [{"id": <allowed id>}],   # Chuỗi
 "customfield_11114": {"name": <monitor>}}      # Monitor
```
Mỗi trường chỉ có mặt khi hợp lệ; lý do bỏ ở `skip_note` (cũng vào comment s06a).

## Golden
- W1-01: 9 ca (6 cũ — có ảnh nên nay `degraded` + `s01c` skipped; + tệp văn bản quyết định use case,
  + project QADS route theo mã, + project QADS use case không phủ ⇒ AMS chọn tay).
- W1-02: 12 ca (9 cũ + PL id; + PL+Monitor ghi / Chuỗi chờ, + PL không khớp allowed_values,
  + project QADS không có masterdata).
- Test ghim: Chuỗi ghi được khi có ánh xạ (dữ liệu synthetic); bảng `ams_pl_chain` không bịa.

## Các điểm degrade
- W1-01 tệp không phải văn bản; W1-02 không ghi PL (không khớp), Chuỗi (chưa ánh xạ / không khớp),
  Monitor (không có username hợp lệ / trường không sửa được).

## Dữ liệu còn thiếu — cần AMS
- **Ánh xạ PL→Chuỗi còn thiếu cho TẤT CẢ 27 cặp Project+PL** (template + 2 file câu trả lời AMS
  không có). Điền cột `chain` của `ams_pl_chain` trong overlay.
- **allowed_values PL thật chưa biết**: mock dùng mã masterdata + id synthetic; masterdata ghi cả
  `Groric` (TADS, sheet Masterdata PL) lẫn `Goric` (Assignee) — cần AMS chốt.
- **Nguồn username Monitor**: nay là input tuỳ chọn `monitor`; chưa có luật lấy tự động.
- Wrapper output `jira_get_edit_fields` giả định là danh sách (hub ⇒ `items`) như các tool list
  aegis khác — kiểm lại khi gọi thật.

## Chưa làm
E2E kind/CI, senior review §8, ruff (máy không có ruff), test ngoài pack W1 (đã sửa, chưa chạy).
Epic (OQ-3), ảnh/PDF (spec D) — ngoài phạm vi.
