# v3-stage3-unblock — Stage 1 done

| T | Kết quả | Handoff |
|---|---|---|
| T-1 O-1a | detect tất định từ `business_rules[].check` + ngưỡng vào `reconcile.tolerance` + bước rename ghép cột khác tên; 125 test, đỏ-khi-gỡ 4 nhóm | `v3-stage3-unblock-T-1-done.md` |
| T-2 O-1b | kết quả cổng hợp đồng trả về model trong cùng lượt (`_chat_contract_feedback.py`); 39 test | `…-T-2-done.md` |
| T-3 O-2 | `write_effects: "grant"` xuyên contract→server→Cowork; `ask` giữ nghĩa; 257 cargo + 82 pytest | `…-T-3-done.md` |
| T-4 O-3 | `_workflow_owner.py` dùng chung; `worker_id` trên **PUT** `/workflows/{id}` (spec sửa PATCH→PUT); 102 test | `…-T-4-done.md` |
| T-5 O-4 | chỉ chủ phiên/admin capture; đỏ sẵn chứng minh trên HEAD; 83 test | `…-T-5-done.md` |
| DevOps | `docs/devops-deployment/agentos-v3-environment.{md,html}` (3 SVG) | — |

Orchestrator đã áp: IR T-1 (fan-out `intake_column_thread`), delta OpenAPI T-4 + `make contracts-gen` (idempotent, chỉ `.pyc` khác),
sửa race sweep của harness (run id trong tên clone). Ledger TD-0545…TD-0553.

Cổng (lệnh thật): 22 file pytest gộp `-n 4` → **501 passed, 5 skipped** · cowork `cargo test` 257/0 · edge-gateway 72/0 ·
`lint-guardrails.sh` 0 BLOCKED.

Chưa đo (thuộc Stage 4): tỷ lệ kích hoạt O-1 với model thật, tải tệp thật trên máy (O-2), E2E API qua ingress cho O-3/O-4.
