# ams-w1-03-sla-remind — Execution Prompt
> Plan: docs/specs/ams-w1-03-sla-remind.html (DiepPNN duyệt 2026-10-27) · Stages: 2 + review · Deliverables: T-1…T-5

## TASK            W1-03 1.1.0: aegis Jira, @mention, 1 duyệt/lượt, FPTChat gộp theo assignee (notify_send digest generic).
## WORKING DIR     d:\project\agent\agentos, nhánh feat/dieppnn/ams-w1-03-sla-remind (tách từ ci). KHÔNG commit, KHÔNG push.
## QUYẾT ĐỊNH B    OQ-1 quá hạn ≤ 30 ngày; OQ-2 phương án A (1 approval có guard total>0); OQ-3 gộp 1 tin/assignee; OQ-4 PAT vận hành.
## CONSTRAINTS     rules §0/§3/§5/§6/§13; PG-only test (AGENTOS_TEST_PG_URL); không sửa TECHDEBT.md (đã ghi TD-2190..2192).

## STAGES
### Stage 1 (song song)
| Agent | T | FILES TO WRITE |
| A | T-1 notify_send digest | services/runtime/activities/notify_send.py (+ module helper mới nếu file vượt budget), test mới services/tests/test_notify_send_digest.py, chỗ lint shape config.digest |
| B | T-2 mock + library | tools/mcp_mock/fixtures/jira.json, services/runtime/workforce_seed/packs/library-atlassian-aegis.json, test mock/aegis liên quan |
Exit: pytest các test chạm + test_teach_rec_notify*.py xanh.

### Stage 2
| C | T-3 + T-4 | packs (drafts/authoring/finished) ams-w1-ticket-coordination.json, docs/specs/_tools/dwf-tool-bindings.json, golden wf_ams_w1_03(.jsonl, _broken), test_s1_w1_pack.py/test_s1_w1_seed.py nếu cần, tracker |
Exit: test_s1_w1_pack.py + test_s1_w1_seed.py xanh, lint 0.

### Cuối: senior review → scan → commit từng phần (không TECHDEBT, không push)
