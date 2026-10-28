# ams-w1-03-sla-remind — Stage 2 xong (T-3 pack W1-03 1.1.0 + T-4 golden)

## File đã đổi
- `packs/drafts/ams-w1-ticket-coordination.json` — cấu trúc 4 bước của W1-03 (s01 `mcp_jira_jira_search`, s02 approval, s03 `mcp_jira_write_jira_add_comment`, s04 notify_send); bỏ `jira_search` khỏi allow_tools của `jira-confluence` (chỉ W1-03 dùng; W1-01 dùng `jira.jira_search`; W1-04 vẫn giữ `jira_get_issue`/`jira_add_comment`). Config draft của s04 chỉ còn `{channel}` (bỏ `recipients: [owner]`, vì overlay gộp config theo key).
- `packs/authoring/ams-w1-ticket-coordination.json` — W1-03: version 1.1.0, data_purpose, JQL/max_results, approver_role + guard, for_each + comment có mention, inputs/config digest.
- `packs/ams-w1-ticket-coordination.json` — SINH bằng `services/tests/_dwf_finish_support._finished()` (đúng hàm `--finish` dùng, TD-2188); không sửa tay. Diff chỉ nằm ở W1-03 + allow_tools của jira-confluence.
- `docs/specs/_tools/dwf-tool-bindings.json` — WF-W1-03#1 → `jira:[jira_search]`, #2 → `jira-write:[jira_add_comment]`.
- `docs/specs/_tools/dwf_catalog.py` — output của `jira.jira_search` thêm `assignee_name, assignee_email`.
- `tools/mcp_mock/fixtures/jira.json` — `jira_search` thêm chế độ fixture `__empty__` (`total 0, issues []`) cho ca 0 ticket (cùng kiểu đặt tên với `__no_confirm__`).
- `services/tests/fixtures/workflow_golden/wf_ams_w1_03{,_broken}.jsonl` — viết lại.

## JSON bước cuối cùng (pack finished)
```json
[{"id":"s01_jira_search","type":"ai_generated","depends_on":[],
  "skill_ref":{"skill_id":"mcp_jira_jira_search","version":"1.0.0"},
  "params":{"jql":"project in (${tenant.ams_projects}) AND statusCategory != Done AND assignee is not EMPTY AND duedate >= -30d AND duedate <= endOfDay() ORDER BY duedate ASC","max_results":50}},
 {"id":"s02_approval","type":"approval","depends_on":["s01_jira_search"],"guard":"s01_jira_search.total > 0",
  "approver_role":"platform.admin",
  "payload":{"approver_hint":"AMS xác nhận trên AgentOS","summary":"AMS xác nhận nhắc hạn các ticket trước khi comment + nhắn FPTChat"}},
 {"id":"s03_jira_add_comment","type":"ai_generated","depends_on":["s02_approval"],"guard":"s01_jira_search.total > 0",
  "skill_ref":{"skill_id":"mcp_jira_write_jira_add_comment","version":"1.0.0"},
  "for_each":{"over":"${s01_jira_search.issues}","max_items":50,"on_item_error":"continue"},
  "params":{"issue_key":"${item.key}","comment_body":"[~${item.assignee_name}] Nhắc hạn xử lý: ticket ${item.key} đến hạn ${item.duedate}. Nhờ anh/chị cập nhật tiến độ trên ticket."}},
 {"id":"s04_notify","type":"activity","activity":"notify_send","depends_on":["s03_jira_add_comment"],"guard":"s01_jira_search.total > 0",
  "inputs":{"items":"${s01_jira_search.issues}"},
  "config":{"channel":"fptchat","digest":{"recipient_field":"assignee_email","title":"Nhắc hạn xử lý: anh/chị có {count} ticket AMS đến hạn hoặc quá hạn","line":"• {key} — {summary} (hạn {duedate})","max_recipients":50}}}]
```
Triggers giữ nguyên: chat + cron `0 8-17 * * 1-6` Asia/Ho_Chi_Minh. Write dùng chung guard với approval, đúng như `mcp_gate._enforces` yêu cầu (cùng biểu thức, đọc bước nằm trước approval).

**data_classes giữ `ticket_metadata`**: không có class `employee_contact`/kiểu liên hệ nào trong `services/runtime/data_classes.py::CLASS_CATEGORY`. Class gần nhất là `employee_identifier` nhưng thuộc loại PERSONAL, mà `--finish` sẽ chèn bước duyệt thông báo dữ liệu cá nhân (TD-2035) ⇒ đổi cấu trúc. **OQ cho B:** email assignee có cần được phân loại là dữ liệu cá nhân không.

## Các ca golden (`wf_ams_w1_03.long_chau`, mock `jira` + `jira-write`)
| Ca | Mock | Duyệt | Assert |
|---|---|---|---|
| `two_assignees_approved_comment_and_digest` | mặc định (TADS-9001 nhanvienmau02, TADS-9002 nhanvienmau03) | approved | total 2, s03 count 2, s04 succeeded, calls jira_search 1 / jira-write.add_comment 2, writes 2, writes_before_approval 0, human_approvals 1 |
| `no_due_ticket_no_approval_no_write` | `jira.jira_search=__empty__` | — | total 0, s02 skipped, s03 succeeded với count 0 (guard xét theo từng item, 0 item), s04 skipped, writes 0, human_approvals 0, run succeeded |
| `approval_rejected_no_write` | mặc định | rejected | run.outcome rejected, writes 0, add_comment 0 |
| _broken_ `broken_expects_one_comment_per_assignee_pair` | mặc định | approved | count/writes 1, human_approvals 0 ⇒ exit 1 |

- **R-7 "thiếu username" chưa có ca riêng:** mock không chạy JQL; lọc `assignee is not EMPTY` là việc của Jira. Fixture mặc định chỉ chứa ticket hợp lệ (đã ghi trong `_comment` của golden). Kiểm thật ở T-7.
- **notify_send offline** (`_golden_fake_engine._execute`): chỉ ghi nhận rồi trả `None` ⇒ không có `outputs.s04_notify.notify_receipt`; golden chỉ assert **trạng thái bước**. Phần nhóm/receipt được phủ bởi `test_notify_send_digest.py`.

## Test (PG, `-n 0`)
`test_s1_w1_pack + test_s1_w1_seed + test_notify_send_digest + test_s1d_gen + test_mcp_mock_{contract,catalog,multi_server}` ⇒ **479 passed, 8 skipped, 5 failed**. Cả 5 ca đỏ đã có sẵn từ trước: đã `git stash -u` toàn bộ thay đổi trên nhánh (= `ci` HEAD 7d0fb3fd), chạy lại thì đỏ y hệt.
- `test_s1_w1_seed.py` × 4 — `TRIAL FAILED: mcp_jira_files_jira_get_attachment@1.0.0: the tool answer has no ['base64']` (TD-2194). Hệ quả: **assert `wf_ams_w1_03 == tested` của seed chưa được chạy**. Cần kiểm lại khi TD-2194 được fix.
- `test_s1d_gen.py::test_a_one_system_read_phase_gets_no_comparison` — `s01d_compare` của W1-01 (không phải W1-03; đỏ sẵn trên ci, chưa có trong ledger).
- Pack lint + golden W1 (`test_s1_w1_pack.py` 24/24) xanh ⇒ lint W1 0 finding.

## Context7
Không thêm thư viện mới — n/a.
