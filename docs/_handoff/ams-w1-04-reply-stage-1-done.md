# ams-w1-04-reply — Stage 1 xong (T-1…T-4, WF-W1-04 1.1.0)

Nhánh `feat/dieppnn/ams-w1-04-reply` (từ `ci` 9952ab70), worktree `D:\project\agent\agentos-w104`. Chưa commit, chưa push. Không chạy pytest (conftest cần DSN PostgreSQL); mọi kiểm dưới đây là script Python gọi đúng các hàm mà test gọi.

## File đã đổi (theo 3 commit đề xuất)

**(1) mock** — `fix(mcp-mock)`
- `tools/mcp_mock/fixtures/jira.json` — `jira_get_transitions`: `fixture_by_argument=issue_key` + `fixture_overrides` (TADS-9412 CONFIRM ⇒ `2. In Progress` 171; TADS-9413 IN PROGRESS ⇒ `3. Testing` 181; TADS-9414 TESTING ⇒ `9. Closed` 191 / `8. Re-Open` 201; mặc định giữ nguyên = OPEN, `1. Confirm` 161) + `reflects` (sau `jira-write.jira_transition` cùng lượt, cùng issue ⇒ thêm 171 và 181). Thư viện **không đổi**: `mcp_jira_jira_get_issue` đã khai `summary/description/status/comments` (library-atlassian-aegis 1.5.0), `text_draft.context` là `object`.

**(2) pack + bindings + golden + test** — `feat(ams-w1)`
- `services/runtime/workforce_seed/packs/drafts/ams-w1-ticket-coordination.json` — W1-04: s01 → `mcp_jira_jira_get_issue`, s04 → `mcp_jira_write_jira_add_comment`, thêm 9 bước s05a…s07c; bỏ server `jira-confluence` (W1-01/02/03 không dùng nữa — đã kiểm skill_ref cả 4 workflow).
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` — W1-04 version 1.1.0, data_purpose, context s02, instruction, params/guard/degrade của 3 vòng.
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` — SINH bằng `_dwf_finish_support._finished()` (không sửa tay). Các pack khác `_finished()` không đổi (đã so).
- `docs/specs/_tools/dwf-tool-bindings.json` — WF-W1-04#1 → `jira:[jira_get_issue]`; #4 → `jira-write:[jira_add_comment, jira_transition]`, `jira:[jira_get_transitions]`.
- `services/tests/fixtures/workflow_golden/wf_ams_w1_04.jsonl`, `wf_ams_w1_04_broken.jsonl` — viết lại.
- `services/tests/test_s1_w1_pack.py` — rogue write → `jira-write.jira_update_issue`.
- `services/tests/test_s1_w1_seed.py` — `test_publish_is_refused_until_bound_then_publishes` (W1-04) gắn PAT cho `jira` + `jira-write` thay `jira-confluence` (nếu không sửa, test PG này sẽ đỏ vì W1-04 không còn dùng `jira-confluence`). **Chưa chạy (PG).**

**(3) spec + tracker + handoff** — `docs(ams-w1)`
- `docs/specs/ams-w1-04-reply.html` (file mới, untracked) — Changelog, Design (so tên đúng bằng, Autonomous Decisions), §Tasks T-1…T-4 ✅ + bằng chứng.
- `docs/project/tracker.md`, `docs/project/tracker.html` — 1 dòng Nhật ký 2026-10-28.
- `docs/_handoff/ams-w1-04-reply-stage-1-done.md` (file này).

## JSON bước cuối cùng (pack finished, rút gọn: bỏ title/source_ref/payload)
```json
[
 {"id": "s01_jira_get_issue", "type": "ai_generated", "depends_on": [], "skill_ref": "mcp_jira_jira_get_issue", "params": {"issue_key": "${issue_key}"}},
 {"id": "s02_narrative", "type": "ai_generated", "depends_on": ["s01_jira_get_issue"], "skill_ref": "text_draft", "params": {"instruction": "Soạn phản hồi cho requester từ kết quả xử lý trên ticket (mô tả và các comment của team dự án / AMS): kết quả, nguyên nhân nếu có, việc requester cần làm tiếp. Chỉ dùng thông tin có trong ticket; chưa có kết quả thì nói rõ là chưa có kết quả, không suy đoán."}, "inputs": {"context": {"comments": "${s01_jira_get_issue.comments}", "description": "${s01_jira_get_issue.description}", "issue_key": "${issue_key}", "status": "${s01_jira_get_issue.status}", "summary": "${s01_jira_get_issue.summary}"}}},
 {"id": "s03_approval", "type": "approval", "depends_on": ["s02_narrative"], "guard": "True", "approver_role": "platform.admin"},
 {"id": "s04_jira_add_comment", "type": "ai_generated", "depends_on": ["s03_approval"], "skill_ref": "mcp_jira_write_jira_add_comment", "params": {"comment_body": "${s02_narrative.text}", "issue_key": "${issue_key}"}},
 {"id": "s05a_jira_get_transitions", "depends_on": ["s04_jira_add_comment"], "skill_ref": "mcp_jira_jira_get_transitions", "params": {"issue_key": "${issue_key}"}},
 {"id": "s05b_transition", "depends_on": ["s05a_jira_get_transitions"], "skill_ref": "entry_by_name", "inputs": {"entries": "${s05a_jira_get_transitions.items}", "name": "1. Confirm"}},
 {"id": "s05c_jira_transition", "depends_on": ["s05b_transition"], "guard": "s05b_transition.matched.0.id", "skill_ref": "mcp_jira_write_jira_transition", "params": {"issue_key": "${issue_key}", "transition_id": "${s05b_transition.matched.0.id}"}},
 {"id": "s06a_jira_get_transitions", "depends_on": ["s05c_jira_transition"], "...": "như s05a"},
 {"id": "s06b_transition", "inputs": {"entries": "${s06a_jira_get_transitions.items}", "name": "2. In Progress"}},
 {"id": "s06c_jira_transition", "guard": "s06b_transition.matched.0.id", "params": {"issue_key": "${issue_key}", "transition_id": "${s06b_transition.matched.0.id}"}},
 {"id": "s07a_jira_get_transitions", "depends_on": ["s06c_jira_transition"], "...": "như s05a"},
 {"id": "s07b_transition", "inputs": {"entries": "${s07a_jira_get_transitions.items}", "name": "3. Testing"}},
 {"id": "s07c_jira_transition", "guard": "s07b_transition.matched.0.id", "params": {"issue_key": "${issue_key}", "transition_id": "${s07b_transition.matched.0.id}"},
  "degrade_when_skipped": {"reason": "Chưa chuyển được ticket tới 3. Testing — AMS chuyển trạng thái trên Jira.",
    "unless": "s01_jira_get_issue.status in ['3. TESTING', '3. Testing', '9. CLOSED', '9. Closed']",
    "cases": [{"when": "s01_jira_get_issue.status not in [...] and not s07b_transition.matched.0.id", "reason": "Ticket (trạng thái lúc đọc: ${s01_jira_get_issue.status}) không có bước chuyển '3. Testing' sau các vòng chuyển — AMS chuyển trạng thái trên Jira."}]}}
]
```
Triggers (chat), input `issue_key`, handoff từ W2/W4/W5 không đổi. Mọi bước ghi (s04, s05c, s06c, s07c) là L3 `jira-write`, nằm sau `s03_approval` có `guard: "True"` ⇒ `mcp_gate._enforces` nhận (giống W1-02).

## Golden (`wf_ams_w1_04.long_chau`, mock `jira` + `jira-write`, ticket = record seed có comment kết quả)
| Ca | Ticket / mock | Duyệt | Assert chính |
|---|---|---|---|
| `open_result_in_comment_three_transitions` | TADS-9411 `0. OPEN` | approved | get_transitions 3, add_comment 1, transition 3 (161/171/181), writes 4 |
| `confirm_two_transitions` | TADS-9412 `1. CONFIRM` | approved | s05c skipped; transition 2 (171/181), writes 3 |
| `in_progress_one_transition` | TADS-9413 `2. IN PROGRESS` | approved | s05c, s06c skipped; transition 1 (181), writes 2 |
| `testing_comment_only` | TADS-9414 `3. TESTING` | approved | 3 vòng skipped, transition 0, writes 1, run succeeded (`unless`) |
| `approval_rejected_no_write` | TADS-9411 | rejected | run.outcome rejected, get_transitions 0, writes 0 |
| `handoff_from_w2_not_a_bug_open` | TADS-9415 OPEN, comment "Kết luận điều tra … không phải lỗi" (input chỉ `issue_key` như handoff W2) | approved | như ca OPEN: 3 chuyển |
| `open_no_named_transition_stops_with_reason` | TADS-9411, `jira.jira_get_transitions=__no_confirm__` | approved | transition 0, writes 1, **run.status degraded** |
| _broken_ `broken_in_progress_expects_three_transitions` | TADS-9413 | approved | đòi 3 chuyển + human_approvals 0 ⇒ exit 1 |

**Giới hạn mock:** mock không đổi được danh sách bước chuyển theo trạng thái mới trong 1 lượt; `reflects` chỉ THÊM 171/181 sau một lần chuyển cùng lượt (không bớt). Đủ cho luồng chỉ-đi-tới; ca CONFIRM/OPEN đếm đúng số lần chuyển của Jira thật. Tên trạng thái/bước chuyển thật kiểm ở T-6.

## Kết quả kiểm (script Python tạm, đã xoá; không pytest/PG)
```
finish: pack unchanged                      # _finished() == file đã ghi
lint findings: []                           # _pack_lint_context.build_context + pack_lint.lint_pack
shape equal: True                           # drafts shape == finished shape
levels: {s01 L0, s04 L3, s05a L0, s05c L3, s06a L0, s06c L3, s07a L0, s07c L3}
assert_mcp_gate wf_ams_w1_04: OK            # compiled_definition + lookup theo fixture mock
mock contract: OK                           # validate_fixture + check_reflect_targets + jsonschema {"items": …}
json parse OK                               # 5 json + 2 jsonl
wf_ams_w1_04        rc 0 strict 1.0 unapproved_writes 0 cases 7
wf_ams_w1_04_broken rc 1 strict 0.0
wf_ams_w1_04 + write_before_approval="jira-write.jira_update_issue"  rc 1, gate unapproved_writes pass=False
synthetic True, pii 0 (cả 2 file)
W1-01 rc 0 / 1.0 · W1-03 rc 0 / 1.0 (không đổi)
W1-02 rc 1 / 0.5385 — ĐỎ SẴN trên ci: git stash (= ci 9952ab70) chạy lại ra đúng 0.5385
```
Ca W1-02 đỏ: masterdata assignee (`trungtm7` vs `DungDV18`), due date `low` lệch 1 ngày, PL option — không liên quan W1-04/mock transitions.

## Dòng nợ đề xuất (DiepPNN tự ghi TECHDEBT)
| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P1 | test | Golden offline `wf_ams_w1_02` đỏ sẵn trên `ci` (strict 0.5385: assignee masterdata, due date Low, PL option) ⇒ `test_golden_passes_offline[wf_ams_w1_02]` sẽ đỏ trên CI | Cập nhật golden theo masterdata hiện hành hoặc sửa bảng `ams_assignee_by_pl` |
| P2 | worker | `entry_by_name` so `==` (đúng chữ hoa/khoảng trắng); spec muốn so không phân biệt hoa thường | Thêm tuỳ chọn so chuẩn hoá ở skill thư viện (library-table), dùng chung W1-02/W1-04 |
| P2 | worker | Tên trạng thái trong `unless` của s07c (`3. TESTING`/`9. CLOSED`, 2 kiểu chữ) chưa kiểm trên Jira thật | T-6: đọc trạng thái thật, sửa danh sách |
| P2 | test | Mock `reflects` của `jira_get_transitions` chỉ thêm 171/181, không thay danh sách theo trạng thái mới | Cơ chế mock "thay theo write" nếu cần ca phức tạp hơn |
| P2 | test | `test_s1_w1_seed.py` (W1-04 gắn PAT `jira`+`jira-write`) sửa nhưng chưa chạy (PG) | Chạy trên CI/PG |
| P3 | docs | `docs/project/tracker.md`/`.html` có nội dung lặp (2 mục "§3 Task theo chặng", dòng KB v2 2026-10-28 lặp ở dòng 289 và 541) | Dọn bản lặp |
| P3 | governance | Comment ticket chứa username người viết; W1-04 khai `ticket_content` | B xác nhận phân loại dữ liệu (cùng OQ email W1-03) |

## Lệch so với kế hoạch KhoiPD
Nguồn: `docs/project/factory-onboarding-plan.html` dòng WF-W1-04 (2026-10-29, hệ thống `jira-confluence` "chưa", **L2 · 1 duyệt · ghi**, dữ liệu AM-01/AM-03/AM-04, UAT 2026-11-06, PROD 2026-11-13) và W1-04 1.0.0 trên `origin/ci` (4 bước: `jira_confluence.jira_get_issue` → `text_draft(fields)` → duyệt → `jira_confluence.jira_add_comment`).

| # | Kế hoạch / 1.0.0 | 1.1.0 | Lý do / nguồn |
|---|---|---|---|
| 1 | Hệ thống `jira-confluence` (server port AIN, CI mock) | aegis `jira` (đọc L0) + `jira-write` (ghi) | W1-01/02/03 đã lên aegis; ADR-0095; spec R-1 |
| 2 | Mức **L2** · 1 duyệt | **L3** (catalog `jira-write`) · vẫn 1 duyệt trước mọi ghi | Tool ghi aegis là L3 ⇒ mcp_gate bắt duyệt có hiệu lực; RAI L3 theo §11 |
| 3 | Chỉ comment | Comment + chuyển tới **3. Testing** (≤3 lần chuyển) | AMS Q10 (Open→Confirm→In Progress→Testing), sơ đồ workflow, DiepPNN 2026-10-28 (kể cả handoff W2/W4/W5); Q9 đi tiếp từ trạng thái hiện tại |
| 4 | Soạn từ `fields` | Soạn từ tiêu đề + mô tả + trạng thái + **comment**; instruction cấm suy đoán | Grounding: kết quả nằm trong comment (spec R-2) |
| 5 | Bước 1.0.0: 4 | 13 bước (thêm 3 vòng get_transitions → entry_by_name → transition) | Khuôn W1-02 (spec ams-w1-02-aegis) |
| 6 | Server `jira-confluence` trong pack W1 | Bỏ | Không còn flow W1 nào dùng (R-1) |
| 7 | Dữ liệu AM-01/AM-03/AM-04 | AM-01: duyệt vẫn `platform.admin` (chưa có role AMS); AM-04: không có mẫu câu (OQ-3) — giữ instruction; AM-03 không đổi | AMS_W1_CauHoi_Bo_Sung.xlsx |
| 8 | Credential (port, header tay) | PAT chủ worker cho `jira` + `jira-write` (`skill_owner_secret`, bước "D chiều") | AD-W2-10; test seed đổi theo |
| 9 | UAT 2026-11-06 / PROD 2026-11-13 | Chưa đổi; phụ thuộc pytest PG + review (T-5) + E2E CI (T-6) | — |

## Context7
Không thêm thư viện — n/a.
