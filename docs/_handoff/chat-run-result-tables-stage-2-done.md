# chat-run-result-tables — stage 2 done (2026-11-04)

Gộp 4 handoff con: `-stage-2-b.md` (backend builder + 3 cửa), `-stage-2-c.md` (Portal), `-stage-2-d.md` (Cowork), `-stage-2-e.md` (pack INC-08.1 1.4.0).

## Cổng gộp (orchestrator chạy lại bằng lệnh trên cây chung)
- Backend non-PG, từng file (cùng tập stage 0): đỏ mới so baseline = 1 dòng — `test_run_summary_row_enrich.py::test_the_pushed_chat_card_carries_the_declared_result_tables` (test PG mới, ERROR setup vì thiếu `pg_store`). Không test nào chuyển đỏ. 10 file cần PG ngay khi import: như baseline.
- `test_run_result_chat.py` 21 xanh · `grep _bare_result services/` = 0 · `grep LLMService|ai.gateway run_result_chat.py` = 0 · ruff sạch.
- ui-v2: `check:fe` exit 0; vitest toàn bộ 2545 xanh / 2 đỏ — cả 2 đỏ sẵn trên base `b6c78028` (chạy lại trên worktree sạch), đã có issue #1792.
- Cowork: `typecheck` 0; vitest 410/410; `cargo test contracts` 3/3.
- `make contracts-check` (index tạm) OK · `lint-guardrails.sh --staged` (index tạm) ALL CLEAN · `secret-scan` toàn bộ file đổi: BLOCK 0, WARN 0, INFO 2 (mã đơn INC-08.1 trong spec, whitelist).
- `.githooks/pre-commit` `STAGED_CONTRACTS` thêm `chat_card_run_result.py` (orchestrator).

## Chưa chạy (cần PG — máy không có dev EKS, RUN_CI kẹt #1815)
- `test_kb_chat_run_followup.py` (2 test mới), test PG mới ở `test_run_summary_row_enrich.py`, test cài pack ở `test_s3_w2_pack.py`.

## Ghi vào spec
- §Tasks T-2…T-5 ✅ kèm bằng chứng; AD-13…AD-15 (quyết định tự chọn của B, C/D); R-5 sửa cho khớp §7.
