# Stage 2 done — ams-approval-card-ticket-info (#2310)

Chi tiết: `-stage-2-T5.md`, `-stage-2-T6.md`.

| Task | Trạng thái | Kiểm tại máy (2026-11-20) |
|---|---|---|
| T-5 nguồn 4 — `approval_ticket_read.py` (mới, 109 LOC), `_reader_for` trong `approval_ticket.py` (330) | ✅ code | pytest `--noconftest`: 69 passed (3 file `test_approval_ticket*`); ruff sạch |
| T-6 nối hai engine — `approval_payload.py` (+`step_id`, gọi `enrich_card`), `workflow.py` +1/−1 (2218 = ratchet), `approval_card_enrich.py` (mới, cho `handle_approval` + `settle_in_process`), `approval_amendments.py` 500 dòng, `executor_governance.py` 487, `_approval_filters` dùng `ISSUE_KEY_RE` | ✅ code | 14 test thuần pass; ruff sạch |

File mới ngoài danh sách D-9 (do giới hạn 500 dòng, đúng hướng spec cho phép tách): `services/runtime/approval_ticket_read.py`, `services/runtime/approval_card_enrich.py`.

**Exit gate EKS stage 2: CHƯA CHẠY.** Cần PG: `test_approval_ticket_engines.py` phần tích hợp, `test_notification_feed.py` (ca R-7 mới), `test_approval_payload_manager.py`, `test_approval_amendments.py`, `test_approval_auto_rules.py`, `test_governance_policy_enforcement.py`, `test_mre_risk_gating.py`, `test_pre_action_audit_gate.py`, `test_approval_filters.py`, `test_approval_actor_ready.py`.
