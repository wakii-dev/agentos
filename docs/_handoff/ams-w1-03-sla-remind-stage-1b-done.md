# ams-w1-03-sla-remind — stage 1b (T-2) done

## Files changed
| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/jira.json` | `jira_search`: description = aegis text live; `output_schema.issues.items` + `assignee_name`, `assignee_email` (`["string","null"]`); default fixture TADS-9001 → `Nhân viên Mẫu 02` / `nhanvienmau02` / `nhanvienmau02@example.com`, TADS-9002 → `Nhân viên Mẫu 03` / `nhanvienmau03` / `nhanvienmau03@example.com` |
| `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` | `mcp_jira_jira_search` mission + op `call_jira_search` description: "người xử lý (tên, username, email)". Version skill KHÔNG đổi (1.0.0) |

## Fixture shape (jira_search item)
`{key, summary, status, priority, assignee, assignee_name, assignee_email, reporter, updated, duedate}`

## Consumers checked
- Không có bản copy byte của `jira.json`: `infra/kind/mcp-mocks.yaml` mount nguyên thư mục `fixtures/*.json`.
- Golden `wf_ams_w1_03*.jsonl` dùng `jira-confluence.json`, không phải `jira.json` → không ảnh hưởng.
- `docs/specs/_tools/dwf_catalog.py` dòng `jira.jira_search` chỉ mô tả output (text) — chưa sửa (ngoài danh sách file; T-3 có thể cập nhật nếu cần).

## Tests
- Run 1: hơn 350 test chạy, lên tới ~55% có 1 `F` + 6 `E` thì lệnh hết giờ (1500 s); chưa xem được traceback.
- Run 2: lỗi kết nối ở conftest (`psycopg ConnectionTimeout` tới PG 127.0.0.1:5433) — có vẻ port-forward bị rớt.
- JSON của cả 2 file parse OK.
- **Exit gate CHƯA đạt** — cần khởi động lại port-forward PG rồi chạy lại; chưa biết 1 F là regression hay đỏ sẵn (chưa làm baseline `git stash`).
