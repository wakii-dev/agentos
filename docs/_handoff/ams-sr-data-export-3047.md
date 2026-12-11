# ams-sr-data-export #3047 — Execution Prompt
> Plan: docs/specs/ams-sr-data-export.html (approved 2026-12-10, R-24…R-28, AD-43…AD-47, T-10…T-14) · Stages: 2 · Deliverables: 5

## TASK            Gắn cuối W7 sau mail đồng ý (PL/Epic/nhãn + phiếu AMS nhập Assignee), chữ comment W7/mail, ẩn ô PL/Epic phiếu monitor_only.
## WORKING DIR     tmp/wt-3047, branch fix/3047-ams-sr-data-export (từ origin/ci a8c618510)
## CONTEXT         Pack hoàn chỉnh + overlay authoring/ (sửa cả hai như tiền lệ); test offline golden engine; pytest chạy trên EKS (scripts/test-eks.sh).
## OWNER DECISIONS <to> = account (bỏ @…); Assignee AMS tự nhập account + mã Inside (mã chỉ lưu); ẩn PL/Epic mọi UC monitor_only.
## CONSTRAINTS     G0/P1.2 không if theo mã UC; không commit; UC khác byte-cho-byte như cũ.

## STAGES
### Stage 1 (song song)
| Agent | T | FILES TO WRITE |
| A | T-10, T-13 | packs/ams-w1-ticket-coordination.json, packs/authoring/ams-w1-ticket-coordination.json, services/tests/test_ams_3047_w1_02_*.py (mới), fixtures golden wf_ams_w1_02*.jsonl, test sửa version W1-02 |
| B | T-11, T-12 | packs/ams-w7-data-export.json, packs/authoring/ams-w7-data-export.json + fragments/blocks W7, packs/mail-worker.json, activities/mail_flows.py, services/tests/test_ams_3047_w7_*.py (mới), test_mail_flows.py, golden wf_ams_sr_0{6,7,8}_1*, wf_ams_sr_data_export_mail_result* |
- Exit gate: scripts/test-eks.sh trên test liên quan xanh; handoff stage-1-done.
### Final: full test EKS, review, scan, chờ B test rồi commit (T-14).
